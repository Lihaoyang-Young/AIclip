"""成员 1 负责真实模型调用及代理视频处理。（WP-01 / P0-03）

契约 v1：analyze(sources, workflow, job_dir) -> str
返回未经信任的模型响应正文，由成员 4 的 validate_plan 校验。
默认代理视频压缩为 480p、12 fps、CRF 30，不裁切、不变速，
时间基准与对应原片的 0 秒一致。
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from math import isfinite
from pathlib import Path

from .schemas import Source, Workflow
from .filesystem import io_path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "campus_vlog.txt"

DEFAULT_MODEL = "qwen3.8-omni-flash"
DEFAULT_API_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
# TC-03A 实测 46 秒素材单次调用 152 秒；流式返回下该值是"相邻数据块
# 之间"的最长等待，放宽到 300 秒给 D4 更长/多条素材留余量。
DEFAULT_TIMEOUT_S = 300.0
DEFAULT_TARGET_TOTAL_S = 30.0

PROXY_BOX = 480
PROXY_FPS = 12
PROXY_CRF = "30"
PROXY_TIMEOUT_S = 600.0
# DashScope 要求单个文件 Base64 编码后小于 10 MB（Qwen-Omni 文档）。
# 上限针对编码后的字符串，这里连同 data URI 前缀一并估算。
MAX_ENCODED_BYTES = 10 * 1024 * 1024
_DATA_URI_PREFIX = "data:video/mp4;base64,"


def _read_env_file(path: Path) -> dict[str, str]:
    """解析 KEY=VALUE 形式的 .env；文件缺失时返回空表。"""
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        values[name.strip()] = value.strip().strip("'\"")
    return values


def _api_key(*, allow_dotenv: bool = True) -> str:
    key = os.environ.get("DASHSCOPE_API_KEY", "").strip()
    if not key and allow_dotenv:
        key = _read_env_file(PROJECT_ROOT / ".env").get("DASHSCOPE_API_KEY", "").strip()
    if not key:
        if allow_dotenv:
            raise RuntimeError("缺少 DASHSCOPE_API_KEY：请复制 .env.example 为 .env 并填入密钥")
        raise RuntimeError("服务端未配置 DASHSCOPE_API_KEY，且已禁用仓库 .env 回退")
    return key


_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _is_secure_url(url: str) -> bool:
    """仅允许 https，或主机名恰为回环地址的 http（本地调试）。

    用 urlparse 精确校验主机名，避免 http://localhost.evil.com 之类
    以合法前缀开头的地址被误放行。
    """
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https":
        return True
    if parsed.scheme == "http":
        return (parsed.hostname or "") in _LOOPBACK_HOSTS
    return False


def _encoded_size(raw_bytes: int) -> int:
    """估算 Base64 编码后的 data URI 长度（标准编码无换行，含前缀）。"""
    return len(_DATA_URI_PREFIX) + 4 * ((raw_bytes + 2) // 3)


def speech_sources(source: Source, windows: list[tuple[int,int]], folder: Path) -> list[Source]:
    """Partition an observation copy. Keep original timeline and media for export."""
    io_path(folder).mkdir(parents=True, exist_ok=True)
    result = []
    video = "0:V:0" if source.video_stream_index is None else f"0:{source.video_stream_index}"
    audio = "0:a:0" if source.audio_stream_index is None else f"0:{source.audio_stream_index}"
    for index,(start,end) in enumerate(windows,1):
        path = folder / f"speech_{index}.mp4"
        duration = (end-start)/1e6
        subprocess.run(["ffmpeg","-nostdin","-y","-v","error","-ss",f"{start/1e6:.6f}",
                        "-i",str(source.path),"-t",f"{duration:.6f}","-map",video,"-map",audio,
                        "-vf","scale=480:480:force_original_aspect_ratio=decrease:force_divisible_by=2",
                        "-c:v","libx264","-preset","veryfast","-crf","20","-c:a","aac","-b:a","128k",
                        str(path)],check=True,capture_output=True,timeout=PROXY_TIMEOUT_S)
        result.append(Source(f"part_{index}",path,duration,has_audio=True))
    (folder/"speech_windows.json").write_text(json.dumps(windows),encoding="utf-8")
    return result


def build_proxy(source: Source, job_dir: Path, *, detail: bool = False, source_clock: bool = False) -> Path:
    """默认长边 480。短运动镜头优先保留细节，超出传输限制则回退。"""
    box, crf = (1280, "20") if detail else (PROXY_BOX, PROXY_CRF)
    io_path(job_dir).mkdir(parents=True, exist_ok=True)
    output = job_dir / f"proxy_{source.source_id}.mp4"
    label = f"素材 {source.source_id}"
    video_map = "0:V:0" if source.video_stream_index is None else f"0:{source.video_stream_index}"
    audio_map = "0:a:0?" if source.audio_stream_index is None else f"0:{source.audio_stream_index}"
    command = [
        "ffmpeg", "-y", "-v", "error",
        "-i", str(source.path),
        "-map", video_map, "-map", audio_map,
        "-vf", (
            f"scale={box}:{box}:"
            "force_original_aspect_ratio=decrease:force_divisible_by=2"
            + (f",fps={PROXY_FPS},pad=iw:ih+36:0:36,drawtext=text=%{{pts}}:fontsize=24:fontcolor=white:x=10:y=5"
               if source_clock else "")
        ),
        *(["-fps_mode", "passthrough"] if detail else ["-r", str(PROXY_FPS)]),
        "-c:v", "libx264", "-crf", crf, "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        str(output),
    ]
    try:
        subprocess.run(
            command,
            check=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=PROXY_TIMEOUT_S,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("找不到 FFmpeg，请检查安装和 PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"{label} 的代理生成超时") from exc
    except subprocess.CalledProcessError as exc:
        if source_clock and "drawtext" in (exc.stderr or "").lower():
            return build_proxy(source, job_dir, detail=detail)
        tail = (exc.stderr or "").strip()[-400:]
        raise RuntimeError(f"{label} 的代理生成失败：{tail or f'退出码 {exc.returncode}'}") from exc
    if not io_path(output).is_file() or io_path(output).stat().st_size == 0:
        raise RuntimeError(f"{label} 的代理生成失败：没有输出文件")
    # 契约要求发送前检查编码后大小；DashScope 限制单个 Base64 文件 < 10 MB。
    encoded_size = _encoded_size(io_path(output).stat().st_size)
    if encoded_size > MAX_ENCODED_BYTES:
        io_path(output).unlink(missing_ok=True)
        if detail or source_clock:
            return build_proxy(source, job_dir)
        raise ValueError(
            f"{label} 的代理 Base64 编码后约 {encoded_size / 1048576:.1f} MB，"
            f"超过 DashScope {MAX_ENCODED_BYTES / 1048576:.0f} MB 上限，请缩短素材或降低码率"
        )
    return output


def _data_uri(path: Path) -> str:
    return _DATA_URI_PREFIX + base64.b64encode(io_path(path).read_bytes()).decode("ascii")


def _tail_stills(source: Source, directory: Path) -> list[tuple[float, Path]]:
    """Independent samples of the same shot, never appended to the timeline."""
    frames = []
    stream = "0:V:0" if source.video_stream_index is None else f"0:{source.video_stream_index}"
    for index, offset in enumerate((1.0, 0.55, 0.28, 0.09)):
        at = source.duration_s - offset
        if at < source.video_start_s:
            continue
        path = directory / f"tail_{source.source_id}_{index}.jpg"
        try:
            result = subprocess.run([
                "ffmpeg", "-v", "error", "-ss", f"{at:.6f}", "-i", str(source.path),
                "-map", stream, "-frames:v", "1", "-vf",
                "scale=1280:1280:force_original_aspect_ratio=decrease:force_divisible_by=2",
                "-q:v", "2", "-f", "image2pipe", "-c:v", "mjpeg", "-",
            ], capture_output=True, stdin=subprocess.DEVNULL, timeout=PROXY_TIMEOUT_S)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("末段画面提取超时") from exc
        if result.returncode:
            raise RuntimeError("无法提取末段画面")
        if result.stdout and _encoded_size(len(result.stdout)) <= MAX_ENCODED_BYTES:
            path.write_bytes(result.stdout)
            frames.append((at, path))
    return frames


def _attach_tail_stills(payload: dict, frames: list[tuple[float, Path]]) -> None:
    content = payload["messages"][1]["content"]
    parts = []
    for at, path in frames:
        parts.extend([
            {"type": "text", "text": f"上方同一视频约 {at:.3f} 秒原帧，按时间顺序复核球与篮圈、网的位置。"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," +
                base64.b64encode(path.read_bytes()).decode("ascii")}},
        ])
    content[-1:-1] = parts


def build_payload(
    sources: list[Source],
    workflow: Workflow,
    proxies: list[Path],
    *,
    model: str,
    target_total_s: float,
    prompt: str,
    response_contract: str | None = None,
    observation_only: bool = False,
    video_fps: int | None = None,
) -> dict:
    """组装 DashScope OpenAI 兼容格式的多模态请求（视频以 base64 内嵌）。"""
    listing = [
        f"- source_id={source.source_id}，可剪视频区间 {source.video_start_s:.6f}–{source.duration_s:.6f} 秒"
        for source in sources
    ]
    content: list[dict] = []
    for source, proxy in zip(sources, proxies):
        content.append({
            "type": "text",
            "text": (
                f"素材 {source.source_id}：可剪视频区间 "
                f"{source.video_start_s:.6f}–{source.duration_s:.6f} 秒。"
                "下面是它的代理视频，未裁切、未变速，时间与原片同起点。"
            ),
        })
        video = {"type": "video_url", "video_url": {"url": _data_uri(proxy)}}
        if video_fps is not None:
            if not observation_only or not 1 <= video_fps <= 10:
                raise ValueError("观察抽帧率须在 1–10 fps 内")
            video["fps"] = video_fps
        content.append(video)
    content.append({
        "type": "text",
        "text": (
            f"{prompt}\n\n"
            f"workflow_id 固定为 {workflow.workflow_id}。\n"
            "素材清单（按上传顺序）：\n"
            + "\n".join(listing)
            + ("\n\n完整记录原片事实，不做剪辑取舍，也没有成片目标时长。\n" if observation_only else f"\n\n成片目标总时长约 {target_total_s:g} 秒，围绕它做取舍。\n")
             + (response_contract or (
                 '只输出一个 JSON 对象，形如 {"workflow_id": "...", "clips": '
                 '[{"source_id": "...", "start": 0.0, "end": 0.0, "reason": "..."}]}'
             ))
             + "。不要输出解释或代码块标记。"
        ),
    })
    return {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": [{
                    "type": "text",
                    "text": "你是原片观察员，只记录可见可听事实，不按期望目标补全内容。" if observation_only else "你是视频粗剪助手，只依据画面与声音中可见可听的事实做取舍。",
                }],
            },
            {"role": "user", "content": content},
        ],
        "stream": True,
        "stream_options": {"include_usage": True},
        "modalities": ["text"],
    }


def _delta_texts(event: dict) -> list[str]:
    texts: list[str] = []
    for choice in event.get("choices") or []:
        if not isinstance(choice, dict):
            continue
        for key in ("delta", "message"):
            chunk = choice.get(key)
            if not isinstance(chunk, dict):
                continue
            content = chunk.get("content")
            if isinstance(content, str):
                texts.append(content)
            elif isinstance(content, list):
                for item in content:
                    if isinstance(item, dict) and isinstance(item.get("text"), str):
                        texts.append(item["text"])
    return texts


def _extract_text(raw: str, usage: dict | None = None) -> str:
    """聚合一次性 JSON 或流式（SSE）响应中的正文文本。"""
    stripped = raw.strip()
    lines = raw.splitlines()
    # 一次性 JSON 信封：以 "{" 开头即按 JSON 解析，
    # 正文里出现字面量 "data:" 时不会被误判为 SSE 而丢正文。
    if stripped.startswith("{"):
        try:
            event = json.loads(stripped)
            if usage is not None and isinstance(event.get("usage"), dict):
                usage.update(event["usage"])
            return "".join(_delta_texts(event))
        except ValueError:
            return stripped
    # 流式 SSE：聚合所有 data: 行的正文。
    if any(line.strip().startswith("data:") for line in lines):
        parts: list[str] = []
        for line in lines:
            line = line.strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                event = json.loads(data)
                if usage is not None and isinstance(event.get("usage"), dict):
                    usage.update(event["usage"])
                parts.extend(_delta_texts(event))
            except ValueError:
                continue
        return "".join(parts)
    # 既非 JSON 信封也非 SSE：原样返回，交由下游校验给出可读错误。
    return stripped


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """禁止自动跟随重定向，避免把 Authorization 头转发到非预期的源。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(
            req.full_url, code,
            f"模型服务要求重定向到 {newurl}，已阻止以保护 API Key",
            headers, fp,
        )


def _make_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_NoRedirectHandler)


class ProviderStreamError(RuntimeError):
    """No complete provider reply. Never retry implicitly."""


def _read_stream(response) -> bytes:
    # A complete SSE terminator can precede a broken HTTP chunk trailer.
    lines = []
    saw_data = False
    while True:
        line = response.readline()
        if not line:
            if saw_data:
                raise ProviderStreamError("模型响应流缺少结束标记，未自动重试")
            return b"".join(lines)
        lines.append(line)
        if not line.strip().startswith(b"data:"):
            continue
        saw_data = True
        data = line.strip()[5:].strip()
        if data == b"[DONE]":
            return b"".join(lines)
        try:
            if not isinstance(json.loads(data), dict):
                raise ValueError
        except (ValueError, UnicodeError):
            raise ProviderStreamError("模型响应流数据不完整，未自动重试") from None


def _request_model(payload: dict, api_key: str, *, url: str, timeout_s: float) -> tuple[str, float]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    opener = _make_opener()
    started = time.monotonic()
    try:
        with opener.open(request, timeout=timeout_s) as response:
            raw = _read_stream(response) if payload.get("stream") else response.read()
    except (http.client.IncompleteRead, ConnectionError) as exc:
        raise ProviderStreamError("模型响应传输中断，未自动重试") from exc
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace").strip()[-400:]
        except (OSError, http.client.IncompleteRead):
            pass
        if detail:
            # 服务端可能回显请求内容，密钥不得进入面向用户的错误信息。
            detail = detail.replace(api_key, "***")
        raise RuntimeError(f"模型服务返回 HTTP {exc.code}：{detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise TimeoutError(f"等待模型响应超过 {timeout_s:g} 秒") from exc
        raise RuntimeError(f"无法连接模型服务：{exc.reason}") from exc
    except TimeoutError as exc:
        raise TimeoutError(f"等待模型响应超过 {timeout_s:g} 秒") from exc
    return raw.decode("utf-8", "replace"), time.monotonic() - started


def call_model(
    payload: dict, api_key: str, *, url: str, timeout_s: float, usage: dict | None = None,
) -> tuple[str, float]:
    """标准库 HTTP 调用模型，返回（响应正文，耗时秒）。"""
    raw, elapsed = _request_model(payload, api_key, url=url, timeout_s=timeout_s)
    text = _extract_text(raw, usage)
    if not text.strip():
        raise RuntimeError("模型返回了空响应")
    return text, elapsed


def analyze(
    sources: list[Source],
    workflow: Workflow,
    job_dir: Path,
    prompt_override: str | None = None,
    *,
    allow_reorder: bool = False,
    target_total_s: float | None = None,
    prompt_source: str | None = None,
    response_contract: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    api_url: str | None = None,
    timeout_s: float | None = None,
    allow_dotenv: bool = True,
    observation_only: bool = False,
    video_fps: int | None = None,
    detailed_video: bool = False,
    source_clock: bool = False,
) -> str:
    """返回模型原始 JSON 正文，时间基准为各自原片的 0 秒。

    prompt_override 非空时替代预置提示词；来源与指纹记入证据元数据。
    服务端组合预置规则时可显式传 prompt_source="preset"，避免把内部
    prompt_override 误记为用户自定义；独立Core调用仍按是否覆盖自动判断。
    """
    if not sources:
        raise ValueError("没有可分析的素材")
    api_key = (api_key or "").strip() or _api_key(allow_dotenv=allow_dotenv)
    model = model or os.environ.get("AICLIP_MODEL") or DEFAULT_MODEL
    url = api_url or os.environ.get("AICLIP_API_URL") or DEFAULT_API_URL
    if not _is_secure_url(url):
        raise ValueError("AICLIP_API_URL 必须以 https:// 开头（本地调试可用 http://localhost）")
    timeout_s = timeout_s if timeout_s is not None else float(
        os.environ.get("AICLIP_TIMEOUT_S") or DEFAULT_TIMEOUT_S
    )
    if timeout_s <= 0 or not isfinite(timeout_s):
        raise ValueError("模型超时必须为正数")
    if target_total_s is None:
        target_total_s = float(os.environ.get("AICLIP_TARGET_TOTAL_S") or DEFAULT_TARGET_TOTAL_S)
    if not 0 < target_total_s < float("inf"):
        raise ValueError("目标时长必须为正数")

    io_path(job_dir).mkdir(parents=True, exist_ok=True)
    custom = (prompt_override or "").strip()
    prompt_text = custom or PROMPT_PATH.read_text(encoding="utf-8").strip()
    prompt_source = prompt_source or ("custom" if custom else "preset")
    if prompt_source not in {"custom", "preset"}:
        raise ValueError("prompt_source 仅接受 custom 或 preset")
    if allow_reorder:
        prompt_text += (
            "\n播放顺序以 clips 数组为准，可为叙事跨素材重排。"
            "按剪辑目标组织镜头，无需遵循上传顺序。"
        )
    elif not custom:
        prompt_text += "\n片段按素材上传顺序组织，同一素材内按起始时间递增。"
    proxies = [
        build_proxy(source, job_dir, detail=bool(observation_only and (detailed_video or (video_fps == 10
                    and source.video_duration_s <= 15))), source_clock=observation_only and source_clock)
        for source in sources
    ]
    payload = build_payload(
        sources, workflow, proxies, model=model, target_total_s=target_total_s,
        prompt=prompt_text, response_contract=response_contract,
        observation_only=observation_only, video_fps=video_fps,
    )
    frames = []
    if observation_only and video_fps == 10 and len(sources) == 1 and sources[0].video_duration_s <= 15:
        frames = _tail_stills(sources[0], job_dir)
        _attach_tail_stills(payload, frames)
    usage: dict = {}
    text, elapsed = call_model(payload, api_key, url=url, timeout_s=timeout_s, usage=usage)

    io_path(job_dir / "analysis_response.txt").write_text(text, encoding="utf-8")
    meta = {
        "model": model,
        "api_url": url,
        "timeout_s": timeout_s,
        "target_total_s": target_total_s,
        "prompt_source": prompt_source,
        "prompt_sha256": hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()[:16],
        "elapsed_s": round(elapsed, 3),
        "usage": usage or None,
        "observation_only": observation_only,
        "video_fps": video_fps,
        "tail_stills": [{"seek_s": at, "file": path.name} for at, path in frames],
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "sources": [
            {"source_id": s.source_id, "duration_s": s.duration_s} for s in sources
        ],
        "proxies": [
            {"source_id": s.source_id, "file": p.name, "bytes": io_path(p).stat().st_size}
            for s, p in zip(sources, proxies)
        ],
    }
    io_path(job_dir / "analysis_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    return text
