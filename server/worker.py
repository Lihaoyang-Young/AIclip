"""DU-03 independent persistent-job worker process."""

from __future__ import annotations

import threading
from concurrent.futures import Future, ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Callable, Literal

from server.artifacts import ArtifactService
from server.assets import AssetService
from server.config import Settings
from server.database import Database
from server.jobs import ClaimedJob, JobService, LeaseLost
from server.services import ProjectService, ServiceError


class JobCancelled(RuntimeError):
    """Cooperative cancellation requested by the user, deletion or lease loss."""


@dataclass(frozen=True, slots=True)
class JobOutcome:
    status: Literal["succeeded", "waiting_approval"]
    result: dict
    progress: float = 1.0


class JobContext:
    """Worker-only heartbeat/cancellation context passed to real handlers."""

    def __init__(self, service: JobService, claimed: ClaimedJob, settings: Settings) -> None:
        self.service = service
        self.claimed = claimed
        self.settings = settings
        self.cancel_event = threading.Event()

    def check(self, *, progress: float | None = None) -> None:
        if self.cancel_event.is_set() or self.service.should_cancel(self.claimed):
            raise JobCancelled("job cancelled")
        if not self.service.heartbeat(
            self.claimed,
            lease_seconds=self.settings.job_lease_seconds,
            progress=progress,
        ):
            self.cancel_event.set()
            raise JobCancelled("job cancelled")


Handler = Callable[[ClaimedJob, JobContext], JobOutcome]


class Worker:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        projects: ProjectService,
        handlers: dict[str, Handler] | None = None,
    ) -> None:
        self.settings = settings
        self.database = database
        self.projects = projects
        self.jobs = JobService(database, projects)
        self.assets = AssetService(database, settings, projects)
        self.artifacts = ArtifactService(database, settings, projects, self.jobs)
        self.handlers = handlers or {}
        self.timelines = None
        if {"timeline_export", "generation", "generation_reconcile"} & set(self.handlers):
            from server.timeline import TimelineService
            self.timelines = TimelineService(database, projects, self.assets, self.jobs)
        self.worker_id = f"worker-{threading.get_ident()}-{id(self):x}"
        self._stop = threading.Event()
        self._analysis_semaphore = threading.BoundedSemaphore(settings.analysis_concurrency)
        self._render_semaphore = threading.BoundedSemaphore(settings.render_concurrency)

    def recover(self) -> dict[str, int]:
        recovered = self.jobs.recover()
        seen: set[int] = set()
        for handler in self.handlers.values():
            service = getattr(handler, "__self__", None)
            recover_generation = getattr(service, "recover_interrupted", None)
            if callable(recover_generation) and id(service) not in seen:
                seen.add(id(service))
                recovered.update(recover_generation())
        recovered.update(self.assets.reconcile_files())
        recovered["deleting_finalized"] = self.projects.reconcile_deleting()
        recovered["orphan_files_removed"] = self.artifacts.reconcile_files()
        return recovered

    def _recover_generation_cancel(self, claimed: ClaimedJob) -> None:
        handler = self.handlers.get(claimed.type)
        service = getattr(handler, "__self__", None)
        recover = getattr(service, "recover_cancelled", None)
        if callable(recover):
            try:
                recover(claimed)
            except ServiceError:
                # Deletion may already have fenced/removed the owned documents.
                pass

    def _heartbeat_loop(self, context: JobContext, stop: threading.Event) -> None:
        while not stop.wait(self.settings.job_heartbeat_seconds):
            try:
                if not self.jobs.heartbeat(
                    context.claimed,
                    lease_seconds=self.settings.job_lease_seconds,
                ):
                    context.cancel_event.set()
                    return
            except (LeaseLost, OSError, RuntimeError):
                context.cancel_event.set()
                return

    def _execute(self, claimed: ClaimedJob) -> None:
        context = JobContext(self.jobs, claimed, self.settings)
        heartbeat_stop = threading.Event()
        heartbeat = threading.Thread(
            target=self._heartbeat_loop,
            args=(context, heartbeat_stop),
            daemon=True,
        )
        heartbeat.start()
        try:
            handler = self.handlers.get(claimed.type)
            if handler is None:
                raise ServiceError(
                    422, "unsupported_job_type", "当前任务类型尚未开放",
                )
            if claimed.type in {"render", "timeline_export", "timeline_preview"}:
                semaphore = self._render_semaphore
            elif claimed.type in {
                "assessment", "selection", "timeline_subtitles",
                "generation", "generation_reconcile", "generation_suggestion",
            }:
                semaphore = self._analysis_semaphore
            else:
                semaphore = nullcontext()
            with semaphore:
                context.check(progress=0.05)
                outcome = handler(claimed, context)
                # Artifact publication may have committed Job+Artifact atomically.
                if not self.jobs.is_running(claimed):
                    return
                context.check(progress=outcome.progress)
            if outcome.status == "waiting_approval":
                self.jobs.wait_approval(
                    claimed, outcome.result, progress=outcome.progress,
                )
            else:
                completed = self.jobs.complete(claimed, outcome.result)
                if completed.status == "cancelled":
                    self._recover_generation_cancel(claimed)
        except JobCancelled:
            self._recover_generation_cancel(claimed)
            try:
                self.jobs.fail(
                    claimed, code="cancelled", message="任务已取消", progress=0,
                )
            except LeaseLost:
                pass
        except LeaseLost:
            # A fenced old worker must not overwrite a newer owner or recovery.
            pass
        except ServiceError as exc:
            try:
                failed = self.jobs.fail(claimed, code=exc.code, message=exc.message)
                if failed.status == "cancelled":
                    self._recover_generation_cancel(claimed)
            except LeaseLost:
                pass
        except Exception:
            # Do not expose raw provider/FFmpeg exceptions or filesystem paths.
            try:
                failed = self.jobs.fail(
                    claimed,
                    code="internal_error",
                    message="任务执行失败，可安全重试",
                )
                if failed.status == "cancelled":
                    self._recover_generation_cancel(claimed)
            except LeaseLost:
                pass
        finally:
            heartbeat_stop.set()
            heartbeat.join(timeout=2)
            # The last producer finalizes deletion; late replies remain fenced.
            self.projects.reconcile_deleting()

    def run_once(self) -> bool:
        claimed = self.jobs.claim(
            worker_id=self.worker_id,
            lease_seconds=self.settings.job_lease_seconds,
        )
        if claimed is None:
            return False
        self._execute(claimed)
        return True

    def stop(self) -> None:
        self._stop.set()

    def run_forever(self) -> None:
        self.recover()
        futures: set[Future[None]] = set()
        with ThreadPoolExecutor(max_workers=self.settings.worker_concurrency) as pool:
            while not self._stop.is_set():
                while len(futures) < self.settings.worker_concurrency and not self._stop.is_set():
                    claimed = self.jobs.claim(
                        worker_id=self.worker_id,
                        lease_seconds=self.settings.job_lease_seconds,
                    )
                    if claimed is None:
                        break
                    futures.add(pool.submit(self._execute, claimed))
                if not futures:
                    self._stop.wait(self.settings.worker_poll_seconds)
                    continue
                done, futures = wait(
                    futures,
                    timeout=self.settings.worker_poll_seconds,
                    return_when=FIRST_COMPLETED,
                )
                for future in done:
                    future.result()


def main() -> None:
    """Run the real independent process; production handlers are wired by DU-03."""
    settings = Settings.from_env()
    database = Database(settings)
    projects = ProjectService(database)
    # Import lazily so Worker unit fixtures never import or trigger Provider setup.
    from server.agent import AgentService
    from server.analysis import AnalysisService
    from server.assets import AssetService
    from server.generation import GenerationService
    from server.matching import MatchingService
    from server.plans import PlanService
    from server.shooting import ShootingService
    from server.timeline import TimelineService

    assets = AssetService(database, settings, projects)
    jobs = JobService(database, projects)
    artifacts = ArtifactService(database, settings, projects, jobs)
    timelines = TimelineService(database, projects, assets, jobs)
    plans = PlanService(database, projects, jobs, timelines)
    analysis = AnalysisService(
        settings, database, projects, assets, jobs, plans, artifacts, timelines,
    )
    agents = AgentService(settings, database, projects, assets, jobs, timelines)
    shooting = ShootingService(database, projects, settings)
    matching = MatchingService(database, projects, assets, shooting, settings)
    generation = GenerationService(
        settings, database, projects, assets, jobs, timelines, agents, matching,
    )
    worker = Worker(
        settings, database, projects,
        {
            **analysis.handlers(), **timelines.handlers(), **agents.handlers(),
            **generation.handlers(),
        },
    )
    print(
        f"AIclip worker ready: concurrency={settings.worker_concurrency}, "
        f"analysis={settings.analysis_concurrency}, render={settings.render_concurrency}",
        flush=True,
    )
    try:
        worker.run_forever()
    except KeyboardInterrupt:
        worker.stop()


if __name__ == "__main__":
    main()
