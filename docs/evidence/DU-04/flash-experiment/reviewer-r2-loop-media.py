"""Independent R-04 R2 real-media F03 check: loop music source trim keeps 3s and loops new range."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("r2probes", HERE / "reviewer-r2-probes.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)  # type: ignore[union-attr]


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="aiclip-reviewer-r2-loop-") as temp:
        tmp = Path(temp)
        video_path = mod.make_video(tmp / "loop-video.mp4", color="blue", duration=3.0, audio=False)
        # 1s four-tone music; select the 800Hz quarter (250..500ms) and loop 3s.
        music_path = tmp / "loop-music.wav"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
            "-f", "lavfi", "-i", "sine=frequency=400:sample_rate=48000:duration=0.25",
            "-f", "lavfi", "-i", "sine=frequency=800:sample_rate=48000:duration=0.25",
            "-f", "lavfi", "-i", "sine=frequency=1200:sample_rate=48000:duration=0.25",
            "-f", "lavfi", "-i", "sine=frequency=1600:sample_rate=48000:duration=0.25",
            "-filter_complex", "[0:a][1:a][2:a][3:a]concat=n=4:v=0:a=1[m]", "-map", "[m]",
            str(music_path),
        ], check=True, capture_output=True, timeout=60)
        music_hash = hashlib.sha256(music_path.read_bytes()).hexdigest()
        app = mod.create_app(web_dist=tmp / "no-dist", data_dir=tmp / "data-loop", secure_cookies=False)
        with mod.client_for(app) as client:
            mod.register(client, "R2LoopMedia")
            project = mod.create_project(client, "R2LoopMedia")
            pid = project["project_id"]
            video = mod.upload(client, pid, video_path, revision=1)
            music = mod.upload(client, pid, music_path, media_type="audio", key="music-up")
            env = mod.timeline_get(client, pid)
            r = mod.command_raw(client, pid, env, [
                {"type": "add_clip", "track_id": "video-v1", "asset_id": video["asset_id"]},
                {"type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"],
                 "source_in": 0, "source_out": 1_000_000, "timeline_start": 0, "loop": True},
            ], "add")
            assert r.status_code == 200, r.text
            env = r.json()
            clip = mod.clips(env, "music")[0]
            env = mod.command_raw(client, pid, env, [
                {"type": "trim_clip", "clip_id": clip["id"], "timeline_end_us": 3_000_000},
            ], "extend").json()
            env = mod.command_raw(client, pid, env, [
                {"type": "set_audio", "clip_id": clip["id"], "volume": 0.4, "muted": False},
            ], "vol").json()
            env = mod.command_raw(client, pid, env, [
                {"type": "trim_clip", "clip_id": clip["id"], "source_in": 250_000, "source_out": 500_000},
            ], "trim-source").json()
            after = mod.clips(env, "music")[0]
            exp = mod.export_raw(client, pid, env, "export-loop")
            assert exp.status_code == 202, exp.text
            job_id = exp.json()["job"]["job_id"]
            assert mod.worker_for(app).run_once() is True
            ws = mod.workspace(client, pid)
            job = next(j for j in ws["jobs"] if j["job_id"] == job_id)
            assert job["status"] == "succeeded", job
            artifact = next(a for a in ws["artifacts"] if a["job_id"] == job_id)
            download = client.get(artifact["download_url"])
            out = HERE / "reviewer-r2-loop-output.mp4"
            out.write_bytes(download.content)
            mod.decode(out)
            probe = json.loads(subprocess.run([
                "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(out),
            ], check=True, capture_output=True, timeout=60).stdout)
            v = next(s for s in probe["streams"] if s["codec_type"] == "video")
            a = next(s for s in probe["streams"] if s["codec_type"] == "audio")
            pcm = subprocess.run([
                "ffmpeg", "-v", "error", "-i", str(out), "-ac", "1", "-ar", "48000", "-f", "s16le", "-",
            ], check=True, capture_output=True, timeout=60).stdout
            samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float64)
            quarters = []
            for q in range(12):
                start = int((q * 0.25 + 0.04) * 48000)
                end = int((q * 0.25 + 0.17) * 48000)
                chunk = samples[start:end]
                spectrum = np.abs(np.fft.rfft(chunk * np.hanning(chunk.size)))
                freqs = np.fft.rfftfreq(chunk.size, 1 / 48000)
                amps = {hz: float(spectrum[np.abs(freqs - hz) <= 12].max()) for hz in (400, 800, 1200, 1600)}
                dominant = max(amps, key=amps.get)
                ratio = amps[800] / max(amps[400], amps[1200], amps[1600], 1e-9)
                quarters.append({"quarter": q, "dominant": dominant, "ratio_800": round(ratio, 2), "amps": {str(k): round(val, 2) for k, val in amps.items()}})
            report = {
                "sha": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip(),
                "ir_after_trim": {"loop": after["loop"], "source_in": after["source_in"], "source_out": after["source_out"],
                                  "duration_us": after["duration_us"], "volume": after["volume"]},
                "job_status": job["status"], "artifact_current": artifact["current"],
                "download_status": download.status_code,
                "video": {"codec": v["codec_name"], "pix_fmt": v["pix_fmt"], "w": v["width"], "h": v["height"],
                          "fps": v["r_frame_rate"], "frames": v["nb_read_frames"], "duration": v["duration"]},
                "audio": {"codec": a["codec_name"], "rate": a["sample_rate"], "channels": a["channels"], "duration": a["duration"]},
                "decode_ok": True,
                "pcm_samples": int(samples.size),
                "quarters_all_800hz": all(x["dominant"] == 800 and x["ratio_800"] > 10 for x in quarters),
                "quarters": quarters,
                "music_unchanged": hashlib.sha256(music_path.read_bytes()).hexdigest() == music_hash,
            }
            print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
