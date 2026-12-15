"""Independent R-04 R2 real-media probe: manual Timeline edit -> frozen IR -> real FFmpeg export.

Generates local synthetic media, exercises real FastAPI/SQLite/Worker/FFmpeg,
then independently checks FFprobe, full decode, frames/colors, burned subtitles,
PCM timing/tones, and source immutability. No paid provider/private media.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from server.app import CSRF_COOKIE, create_app  # noqa: E402
from server.worker import Worker  # noqa: E402

EVIDENCE = Path(__file__).resolve().parent
FRAME_DIR = EVIDENCE / "reviewer-r2-media"
REPORT_PATH = EVIDENCE / "reviewer-r2-media-report.json"
PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"
FPS = 30
SR = 48_000


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
    return subprocess.run(args, check=True, capture_output=True, **kwargs)


def make_three_part_media(path: Path) -> Path:
    run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "color=c=red:s=320x180:r=30:d=1",
        "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=30:d=1",
        "-f", "lavfi", "-i", "color=c=green:s=320x180:r=30:d=1",
        "-f", "lavfi", "-i", "sine=frequency=500:sample_rate=48000:duration=1",
        "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:duration=1",
        "-f", "lavfi", "-i", "sine=frequency=1500:sample_rate=48000:duration=1",
        "-filter_complex",
        "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v];[3:a][4:a][5:a]concat=n=3:v=0:a=1[a]",
        "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(path),
    ], timeout=60)
    return path


def make_music(path: Path) -> Path:
    run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=44100:duration=1",
        str(path),
    ], timeout=60)
    return path


def csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(CSRF_COOKIE)
    assert token
    return {"Origin": ORIGIN, "X-CSRF-Token": token}


def project_rev(client: TestClient, pid: str) -> int:
    return int(client.get(f"/api/projects/{pid}").json()["project_revision"])


def upload(client: TestClient, pid: str, path: Path, *, media_type: str = "video") -> dict[str, Any]:
    r = client.post(
        f"/api/projects/{pid}/assets",
        data={
            "expected_revision": str(project_rev(client, pid)),
            "idempotency_key": f"upload-{path.name}",
            "media_type": media_type,
        },
        files={"file": (path.name, path.read_bytes(), "audio/wav" if media_type == "audio" else "video/mp4")},
        headers=csrf(client),
    )
    assert r.status_code == 201, r.text
    return r.json()


def cmd(client: TestClient, pid: str, env: dict[str, Any], commands: list[dict[str, Any]], key: str) -> dict[str, Any]:
    tl = env["timeline"]
    r = client.post(
        f"/api/projects/{pid}/commands",
        json={"timeline_id": tl["id"], "expected_revision": tl["revision"], "idempotency_key": key, "commands": commands},
        headers=csrf(client),
    )
    assert r.status_code == 200, r.text
    return r.json()


def clips(env: dict[str, Any], role: str) -> list[dict[str, Any]]:
    tl = env["timeline"] if "timeline" in env else env
    return sorted(next(t for t in tl["tracks"] if t["role"] == role)["clips"], key=lambda c: (c["timeline_start"], c["id"]))


def extract_frame(path: Path, seconds: float, out_png: Path) -> None:
    run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-ss", f"{seconds:.6f}",
        "-i", str(path), "-frames:v", "1", str(out_png),
    ], timeout=60)


def read_frame_rgb(path: Path, seconds: float) -> np.ndarray:
    raw = run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-ss", f"{seconds:.6f}",
        "-i", str(path), "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ], timeout=60).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(720, 1280, 3)


def tone_amplitude(samples: np.ndarray, start_s: float, duration_s: float, hz: float) -> float:
    a = int(round(start_s * SR))
    b = int(round((start_s + duration_s) * SR))
    chunk = samples[a:b]
    if chunk.size == 0:
        return 0.0
    # Hann window reduces leakage from adjacent tones.
    window = np.hanning(chunk.size)
    spectrum = np.abs(np.fft.rfft(chunk * window))
    freqs = np.fft.rfftfreq(chunk.size, 1 / SR)
    band = np.abs(freqs - hz) <= 12.0
    return float(spectrum[band].max() / (chunk.size / 4)) if band.any() else 0.0


def rms(samples: np.ndarray, start_s: float, duration_s: float) -> float:
    a = int(round(start_s * SR))
    b = int(round((start_s + duration_s) * SR))
    chunk = samples[a:b]
    return float(np.sqrt(np.mean(chunk ** 2))) if chunk.size else 0.0


def main() -> None:
    report: dict[str, Any] = {"started_utc": now()}
    FRAME_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="aiclip-reviewer-media-") as temp:
        tmp = Path(temp)
        source = make_three_part_media(tmp / "three-colors-tones.mp4")
        music = make_music(tmp / "music-300.wav")
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        music_hash = hashlib.sha256(music.read_bytes()).hexdigest()
        source_probe = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(source)]).stdout)
        report["source"] = {"sha256": source_hash, "duration": source_probe["format"]["duration"]}
        report["music"] = {"sha256": music_hash}

        app = create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data", secure_cookies=False)
        worker = Worker(
            app.state.settings, app.state.database, app.state.project_service,
            {**app.state.analysis_service.handlers(), **app.state.timeline_service.handlers()},
        )
        with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as client:
            r = client.post("/api/auth/register", json={"username": "ReviewerMedia", "password": PASSWORD}, headers={"Origin": ORIGIN})
            assert r.status_code == 201, r.text
            r = client.post("/api/projects", json={"name": "ReviewerMedia", "start_mode": "assets", "idempotency_key": "ReviewerMedia"}, headers=csrf(client))
            assert r.status_code == 201, r.text
            pid = r.json()["project_id"]
            video_asset = upload(client, pid, source)
            music_asset = upload(client, pid, music, media_type="audio")
            env = client.get(f"/api/projects/{pid}/timeline").json()

            env = cmd(client, pid, env, [
                {"type": "add_clip", "track_id": "video-v1", "asset_id": video_asset["asset_id"],
                 "source_in": 1_100_000, "source_out": 2_600_000, "timeline_start": 300_000},
                {"type": "add_clip", "track_id": "audio-music", "asset_id": music_asset["asset_id"],
                 "source_in": 0, "source_out": 1_000_000, "timeline_start": 1_500_000, "loop": True},
                {"type": "subtitle", "text": "REVIEW 中文 SUBTITLE", "timeline_start": 500_000, "timeline_end": 1_200_000},
            ], "batch-1")
            music_clip = clips(env, "music")[0]
            first_original = clips(env, "original")[0]
            env = cmd(client, pid, env, [
                {"type": "trim_clip", "clip_id": music_clip["id"], "timeline_end_us": 3_000_000},
                {"type": "set_audio", "clip_id": first_original["id"], "volume": 0.5, "muted": False},
                {"type": "add_clip", "track_id": "video-v1", "asset_id": video_asset["asset_id"],
                 "source_in": 200_000, "source_out": 800_000, "timeline_start": 2_100_000},
                {"type": "subtitle", "text": "SECOND <&>", "timeline_start": 2_200_000, "timeline_end": 2_600_000},
            ], "batch-2")
            second_original = clips(env, "original")[1]
            env = cmd(client, pid, env, [
                {"type": "set_audio", "clip_id": second_original["id"], "volume": 0.5},
                {"type": "set_audio", "clip_id": music_clip["id"], "volume": 0.25},
            ], "batch-3")
            expected = {
                "videos": [(c["timeline_start"], c["duration_us"], c["source_in"], c["source_out"]) for c in clips(env, "video")],
                "music": [(c["timeline_start"], c["duration_us"], c["source_in"], c["source_out"], c["volume"], c["loop"]) for c in clips(env, "music")],
                "originals": [(c["timeline_start"], c["duration_us"], c["source_in"], c["source_out"], c["volume"]) for c in clips(env, "original")],
                "subtitles": [(c["timeline_start"], c["duration_us"], c["text"]) for c in clips(env, "subtitle")],
                "timeline_revision": env["timeline"]["revision"],
                "timeline_duration_us": env["timeline"]["duration_us"],
            }
            export = client.post(
                f"/api/projects/{pid}/export-jobs",
                json={"timeline_id": env["timeline"]["id"], "expected_revision": env["timeline"]["revision"], "idempotency_key": "reviewer-media-export"},
                headers=csrf(client),
            )
            assert export.status_code == 202, export.text
            job_id = export.json()["job"]["job_id"]
            assert worker.run_once() is True
            ws = client.get(f"/api/projects/{pid}/workspace").json()
            job = next(j for j in ws["jobs"] if j["job_id"] == job_id)
            report["expected_ir"] = expected
            report["job"] = {"status": job["status"], "error": job.get("error_message"), "result": job.get("result")}
            if job["status"] != "succeeded":
                report["ended_utc"] = now()
                REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                print(json.dumps(report, ensure_ascii=False, indent=2))
                return
            artifact = next(a for a in ws["artifacts"] if a["job_id"] == job_id)
            download = client.get(artifact["download_url"])
            assert download.status_code == 200
            output = tmp / "reviewer-export.mp4"
            output.write_bytes(download.content)
            report["artifact"] = {
                "artifact_id": artifact["artifact_id"], "current": artifact["current"],
                "content_hash": artifact["content_hash"],
                "download_hash_matches": hashlib.sha256(download.content).hexdigest() == artifact["content_hash"],
                "size_bytes": len(download.content),
            }

            probe = json.loads(run([
                "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(output),
            ], timeout=60).stdout)
            v = next(s for s in probe["streams"] if s["codec_type"] == "video")
            a = next(s for s in probe["streams"] if s["codec_type"] == "audio")
            decode = run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(output), "-f", "null", "-"], timeout=60)
            report["output_probe"] = {
                "video": {k: v.get(k) for k in ("codec_name", "pix_fmt", "width", "height", "r_frame_rate", "nb_read_frames", "duration")},
                "audio": {k: a.get(k) for k in ("codec_name", "sample_rate", "channels", "duration")},
                "format": {k: probe["format"].get(k) for k in ("duration", "size", "format_name")},
                "full_decode_ok": decode.returncode == 0,
                "vtt": job["result"].get("subtitles_vtt"),
                "warnings": job["result"].get("warnings"),
                "effects": job["result"].get("effects"),
            }

            frames_info: dict[str, Any] = {}
            for label, at in (("0.10_gap", 0.10), ("0.60_blue_sub", 0.60), ("1.00_blue_sub", 1.00),
                              ("1.30_green_nosub", 1.30), ("1.90_gap_music", 1.90),
                              ("2.30_red_sub2", 2.30), ("2.80_tail", 2.80)):
                png = FRAME_DIR / f"frame-{label}.png"
                extract_frame(output, at, png)
                rgb = read_frame_rgb(output, at)
                top = rgb[:360].mean(axis=(0, 1))
                bottom = rgb[360:]
                bright = int(np.sum(np.all(bottom > 170, axis=2)))
                frames_info[label] = {
                    "time_s": at, "png": str(png.relative_to(ROOT)).replace("\\", "/"),
                    "top_mean_rgb": [round(float(x), 2) for x in top],
                    "bottom_bright_pixels": bright,
                }
            report["frames"] = frames_info

            pcm_raw = run([
                "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(output),
                "-ac", "1", "-ar", str(SR), "-f", "s16le", "-",
            ], timeout=60).stdout
            pcm = np.frombuffer(pcm_raw, dtype=np.int16).astype(np.float64) / 32768.0
            windows = {
                "pre_gap_0.05_0.25": (0.05, 0.20),
                "clip1_1000Hz_0.50_0.90": (0.50, 0.40),
                "clip1_1500Hz_1.30_1.45": (1.30, 0.15),
                "gap_music_only_1.85_2.05": (1.85, 0.20),
                "clip2_plus_music_2.18_2.55": (2.18, 0.37),
                "tail_music_only_2.75_2.95": (2.75, 0.20),
            }
            tones: dict[str, Any] = {}
            for name, (start, dur) in windows.items():
                tones[name] = {
                    "rms": round(rms(pcm, start, dur), 6),
                    "500": round(tone_amplitude(pcm, start, dur, 500), 6),
                    "300": round(tone_amplitude(pcm, start, dur, 300), 6),
                    "1000": round(tone_amplitude(pcm, start, dur, 1000), 6),
                    "1500": round(tone_amplitude(pcm, start, dur, 1500), 6),
                }
            # 10ms RMS around major onsets/seams to look for accidental silence/dropouts.
            step = 0.010
            onset_scan = []
            for start in np.arange(0.0, 3.0, step):
                onset_scan.append((round(float(start), 3), round(rms(pcm, float(start), step), 6)))
            report["audio"] = {
                "decoded_samples": int(pcm.size),
                "decoded_duration_s": round(pcm.size / SR, 4),
                "peak": round(float(np.max(np.abs(pcm))) if pcm.size else 0.0, 6),
                "windows": tones,
                "rms_10ms_0.24_0.36": [x for x in onset_scan if 0.24 <= x[0] <= 0.36],
                "rms_10ms_1.16_1.24": [x for x in onset_scan if 1.16 <= x[0] <= 1.24],
                "rms_10ms_1.76_1.86": [x for x in onset_scan if 1.76 <= x[0] <= 1.86],
                "rms_10ms_2.06_2.16": [x for x in onset_scan if 2.06 <= x[0] <= 2.16],
                "min_rms_continuous_0.33_1.76": round(min(v for t, v in onset_scan if 0.33 <= t < 1.76), 6),
            }
            report["immutability"] = {
                "source_unchanged": hashlib.sha256(source.read_bytes()).hexdigest() == source_hash,
                "music_unchanged": hashlib.sha256(music.read_bytes()).hexdigest() == music_hash,
                "last_success_artifact_id": ws.get("last_success_artifact_id"),
                "artifact_id": artifact["artifact_id"],
            }
    report["ended_utc"] = now()
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
