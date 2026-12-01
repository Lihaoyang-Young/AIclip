"""通过第一阶段的实际管线生成 V0.0 剪辑基线。"""

import argparse
import json
import subprocess
from dataclasses import asdict
from pathlib import Path
from tempfile import mkdtemp

from core.pipeline import run_pipeline
from core.schemas import Upload
from core.workflow import PRESET_ID


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("videos", nargs="+", type=Path)
    args = parser.parse_args()
    output_root = Path("outputs")
    output_root.mkdir(exist_ok=True)
    job_dir = Path(mkdtemp(prefix="phase2-v00-", dir=output_root))
    print(f"任务目录 {job_dir}", flush=True)

    uploads = [Upload(f"video_{index:02d}", path) for index, path in enumerate(args.videos, 1)]
    result = run_pipeline(uploads, PRESET_ID, job_dir)
    if result.status != "success" or result.plan is None or result.output_path is None:
        print(result.error or "管线没有返回完整结果")
        return 1

    plan = asdict(result.plan)
    (job_dir / "validated_plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json",
         str(result.output_path)],
        check=True, capture_output=True, encoding="utf-8",
    )
    (job_dir / "ffprobe.json").write_text(probe.stdout, encoding="utf-8")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-xerror", "-i", str(result.output_path),
         "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"],
        check=True,
    )
    duration = float(json.loads(probe.stdout)["format"]["duration"])
    planned = sum(clip.end - clip.start for clip in result.plan.clips)
    print(f"方案 {len(result.plan.clips)} 段，{planned:.3f} 秒，成片 {duration:.3f} 秒，音视频解码通过")
    print(result.output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
