"""Isolated real-process Worker fixture.  Never used by the production app."""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from server.config import Settings
from server.database import Database
from server.jobs import ClaimedJob
from server.services import ProjectService
from server.worker import JobContext, JobOutcome, Worker


def fixture_handler(claimed: ClaimedJob, context: JobContext) -> JobOutcome:
    started = Path(claimed.input["started"])
    started.write_text(claimed.job_id, encoding="utf-8")
    while claimed.attempt == 1:
        context.check()
        time.sleep(0.05)
    marker = Path(claimed.input["marker"])
    marker.write_text(claimed.job_id, encoding="utf-8")
    return JobOutcome("succeeded", {"done": True})


def main() -> None:
    settings = Settings.from_env()
    database = Database(settings)
    projects = ProjectService(database)
    worker = Worker(settings, database, projects, {"fixture_process": fixture_handler})
    worker.recover()
    if "--once" in sys.argv:
        worker.run_once()
    else:
        worker.run_forever()


if __name__ == "__main__":
    main()
