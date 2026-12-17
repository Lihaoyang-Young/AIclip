#!/usr/bin/env bash
set -euo pipefail
repo=/mnt/c/Users/lpp/AppData/Local/Temp/opencode/AIclip-du07-pr26-review-20261217
ev="$repo/docs/evidence/DU-07/pr26-main-integration-review-20261217"
export PYTHONDONTWRITEBYTECODE=1
PY=/home/lpp/aiclip-pr26-linux/.venv/bin/python
export PATH="/home/lpp/ffmpeg-ubuntu-8.0.1/rootfs/usr/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export LD_LIBRARY_PATH="/home/lpp/ffmpeg-ubuntu-8.0.1/rootfs/usr/lib/x86_64-linux-gnu:/home/lpp/ffmpeg-ubuntu-8.0.1/rootfs/lib/x86_64-linux-gnu"
{
  "$PY" --version
  ffmpeg -version | head -n 1
  ffprobe -version | head -n 1
  "$PY" "$repo/docs/evidence/DU-07/pr26-main-integration-20261217/aac_tail_probe.py" "$repo" /home/lpp/pr26-review-aac-801-02
} > "$ev/aac-probe-8.0.1-r2-final.log" 2>&1
cp /home/lpp/pr26-review-aac-801-02/result.json "$ev/aac-probe-8.0.1-r2-final.json"
export PATH="/home/lpp/ffmpeg-btbn-9.1-pinned/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
unset LD_LIBRARY_PATH
{
  "$PY" --version
  ffmpeg -version | head -n 1
  ffprobe -version | head -n 1
  "$PY" "$repo/docs/evidence/DU-07/pr26-main-integration-20261217/aac_tail_probe.py" "$repo" /home/lpp/pr26-review-aac-91-02
} > "$ev/aac-probe-9.1-r2-final.log" 2>&1
cp /home/lpp/pr26-review-aac-91-02/result.json "$ev/aac-probe-9.1-r2-final.json"
