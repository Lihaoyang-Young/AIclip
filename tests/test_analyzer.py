"""TC-03A 离线部分：代理参数、请求组装、证据落盘、错误映射与安全加固。"""

import base64
import io
import json
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from core import analyzer
from core.analyzer import analyze, build_proxy
from core.schemas import Source
from core.workflow import PRESET_ID, load_workflow

SSE_BODY = (
    'data: {"choices":[{"delta":{"role":"assistant","content":""}}]}\n\n'
    'data: {"choices":[{"delta":{"content":"{\\"workflow_id\\": \\"campus_vlog_v1\\", "}}]}\n\n'
    'data: {"choices":[{"delta":{"content":"\\"clips\\": []}"}}]}\n\n'
    "data: [DONE]\n\n"
)
EXPECTED_TEXT = '{"workflow_id": "campus_vlog_v1", "clips": []}'


def make_source(directory: Path, source_id: str, duration: float) -> Source:
    path = directory / f"{source_id}.mp4"
    path.write_bytes(f"fake-{source_id}".encode())
    return Source(source_id, path, duration)


def test_payload_keeps_microsecond_source_bounds(tmp_path):
    from core.schemas import Workflow
    source = Source('fractional', tmp_path/'source.mp4', 5.046708, video_start_s=0.000292)
    proxy = tmp_path/'proxy.mp4'
    proxy.write_bytes(b'fixture')
    payload = analyzer.build_payload([source], Workflow('test', 'test'), [proxy],
        model='fixture', target_total_s=5, prompt='test')
    texts = [x['text'] for x in payload['messages'][1]['content'] if x['type']=='text']
    # Both the per-video description and the final source listing must be exact.
    assert sum('0.000292–5.046708' in text for text in texts) == 2
    assert all('5.047' not in text for text in texts)
    observed = analyzer.build_payload([source], Workflow('observe','observe'), [proxy],
        model='fixture',target_total_s=30,prompt='facts only',observation_only=True)
    assert '成片目标总时长约' not in json.dumps(observed,ensure_ascii=False)
    assert '原片观察员' in str(observed['messages'][0])


def mock_ffmpeg(monkeypatch, proxy_size: int = 16):
    """替身 FFmpeg：把输出路径写成小文件，并记录全部命令。"""
    calls: list[list[str]] = []

    def run(command, **kwargs):
        calls.append(list(command))
        Path(command[-1]).write_bytes(b"x" * proxy_size)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(analyzer.subprocess, "run", run)
    return calls


class _FakeOpener:
    """替身 opener：记录请求，按配置返回固定响应或抛出异常。"""

    def __init__(self, seen: dict, body: str | None, error: Exception | None):
        self._seen = seen
        self._body = body
        self._error = error

    def open(self, request, timeout=None):
        self._seen["url"] = request.full_url
        self._seen["auth"] = request.get_header("Authorization")
        self._seen["timeout"] = timeout
        self._seen["payload"] = json.loads(request.data.decode("utf-8"))
        if self._error is not None:
            raise self._error
        return io.BytesIO(self._body.encode("utf-8"))


def mock_http(monkeypatch, body: str = SSE_BODY, error: Exception | None = None):
    """替换 analyzer._make_opener，拦截 HTTP 层。"""
    seen: dict = {}
    monkeypatch.setattr(analyzer, "_make_opener", lambda: _FakeOpener(seen, body, error))
    return seen


@pytest.fixture
def ready_env(tmp_path, monkeypatch):
    """API Key、替身 FFmpeg 与替身 HTTP 都就绪的离线环境。"""
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-secret")
    # 清除本机可能存在的 AICLIP_* 覆盖，保证默认值断言稳定。
    for var in ("AICLIP_MODEL", "AICLIP_API_URL", "AICLIP_TIMEOUT_S", "AICLIP_TARGET_TOTAL_S"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(analyzer, "PROJECT_ROOT", tmp_path)
    sources = [
        make_source(tmp_path, "video_01", 11.09),
        make_source(tmp_path, "video_02", 5.6),
    ]
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    return sources, job_dir


def test_build_proxy_command_follows_contract(ready_env, monkeypatch):
    sources, job_dir = ready_env
    calls = mock_ffmpeg(monkeypatch)

    proxy = build_proxy(sources[0], job_dir)

    command = calls[0]
    assert command[0] == "ffmpeg"
    assert command[command.index("-i") + 1] == str(sources[0].path)
    assert proxy == job_dir / "proxy_video_01.mp4"
    scale = command[command.index("-vf") + 1]
    assert "480" in scale and "force_original_aspect_ratio=decrease" in scale
    assert command[command.index("-r") + 1] == "12"
    assert command[command.index("-crf") + 1] == "30"
    # 契约要求代理不裁切、不变速。
    for forbidden in ("-ss", "-t", "-to", "setpts", "atempo"):
        assert forbidden not in command


def test_build_proxy_rejects_oversize(ready_env, monkeypatch):
    sources, job_dir = ready_env
    # 原始 32 字节，Base64 编码后约 4*ceil(32/3)+22=66 字节；压低上限触发拒绝。
    mock_ffmpeg(monkeypatch, proxy_size=32)
    monkeypatch.setattr(analyzer, "MAX_ENCODED_BYTES", 40)

    with pytest.raises(ValueError, match=r"超过 DashScope.*上限"):
        build_proxy(sources[0], job_dir)
    assert not (job_dir / "proxy_video_01.mp4").exists()


def test_build_proxy_maps_failures_to_readable_errors(ready_env, monkeypatch):
    sources, job_dir = ready_env

    def missing(command, **kwargs):
        raise FileNotFoundError(command[0])

    monkeypatch.setattr(analyzer.subprocess, "run", missing)
    with pytest.raises(RuntimeError, match="找不到 FFmpeg"):
        build_proxy(sources[0], job_dir)

    def crashed(command, **kwargs):
        raise subprocess.CalledProcessError(1, command, "", "Output file is empty")

    monkeypatch.setattr(analyzer.subprocess, "run", crashed)
    with pytest.raises(RuntimeError, match=r"(?s)代理生成失败.*Output file is empty"):
        build_proxy(sources[0], job_dir)

    def slow(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs.get("timeout", 1))

    monkeypatch.setattr(analyzer.subprocess, "run", slow)
    with pytest.raises(TimeoutError, match="代理生成超时"):
        build_proxy(sources[0], job_dir)


def test_analyze_offline_round_trip_records_evidence(ready_env, monkeypatch):
    sources, job_dir = ready_env
    mock_ffmpeg(monkeypatch)
    seen = mock_http(monkeypatch)

    text = analyze(sources, load_workflow(PRESET_ID), job_dir)

    assert text == EXPECTED_TEXT
    assert seen["auth"] == "Bearer sk-test-secret"
    assert seen["timeout"] == analyzer.DEFAULT_TIMEOUT_S
    payload = seen["payload"]
    assert payload["model"] == "qwen3.8-omni-flash"
    assert payload["stream"] is True
    assert payload["modalities"] == ["text"]
    videos = [
        item for item in payload["messages"][1]["content"]
        if item.get("type") == "video_url"
    ]
    assert len(videos) == 2
    assert base64.b64decode(videos[0]["video_url"]["url"].split(",", 1)[1]) == b"x" * 16
    task = payload["messages"][1]["content"][-1]["text"]
    assert f"workflow_id 固定为 {PRESET_ID}" in task
    assert "video_01，可剪视频区间 0.000000–11.090000 秒" in task
    assert "video_02，可剪视频区间 0.000000–5.600000 秒" in task
    assert "目标总时长" in task
    assert "只返回一个 JSON 对象" in task

    assert (job_dir / "analysis_response.txt").read_text(encoding="utf-8") == text
    meta = json.loads((job_dir / "analysis_meta.json").read_text(encoding="utf-8"))
    assert meta["model"] == "qwen3.8-omni-flash"
    assert meta["elapsed_s"] >= 0
    assert meta["timeout_s"] == analyzer.DEFAULT_TIMEOUT_S
    assert [row["bytes"] for row in meta["proxies"]] == [16, 16]


def test_analyze_honours_env_overrides(ready_env, monkeypatch):
    sources, job_dir = ready_env
    monkeypatch.setenv("AICLIP_MODEL", "custom-model")
    monkeypatch.setenv("AICLIP_TIMEOUT_S", "7.5")
    monkeypatch.setenv("AICLIP_TARGET_TOTAL_S", "45")
    mock_ffmpeg(monkeypatch)
    seen = mock_http(monkeypatch)

    analyze(sources, load_workflow(PRESET_ID), job_dir)

    assert seen["payload"]["model"] == "custom-model"
    assert seen["timeout"] == 7.5
    meta = json.loads((job_dir / "analysis_meta.json").read_text(encoding="utf-8"))
    assert meta["target_total_s"] == 45.0


def test_is_secure_url_validates_loopback_hostname_not_prefix():
    # https 一律放行；http 仅当主机名恰为回环地址才放行。
    assert analyzer._is_secure_url("https://dashscope.aliyuncs.com/compatible-mode/v1")
    assert analyzer._is_secure_url("http://localhost:8080/v1/chat")
    assert analyzer._is_secure_url("http://127.0.0.1/v1/chat")
    assert analyzer._is_secure_url("http://[::1]:9000/v1")
    # 前缀伪造、明文外网、非 http(s) 协议一律拒绝。
    assert not analyzer._is_secure_url("http://localhost.evil.com/v1")
    assert not analyzer._is_secure_url("http://127.0.0.1.evil.com/v1")
    assert not analyzer._is_secure_url("http://dashscope.example.com/v1")
    assert not analyzer._is_secure_url("ftp://dashscope.aliyuncs.com/v1")


@pytest.mark.parametrize("bad_url", [
    "http://dashscope.example.com/v1",
    "http://localhost.evil.com/v1",
    "http://127.0.0.1.evil.com/v1",
])
def test_analyze_rejects_insecure_api_url(ready_env, monkeypatch, bad_url):
    sources, job_dir = ready_env
    monkeypatch.setenv("AICLIP_API_URL", bad_url)
    # URL 检查发生在生成代理和发起请求之前，密钥不会经明文端点外发。
    with pytest.raises(ValueError, match="https://"):
        analyze(sources, load_workflow(PRESET_ID), job_dir)


@pytest.mark.parametrize("ok_url", [
    "http://localhost:8080/v1/chat",
    "http://127.0.0.1/v1/chat",
])
def test_analyze_allows_loopback_http_for_local_debug(ready_env, monkeypatch, ok_url):
    sources, job_dir = ready_env
    monkeypatch.setenv("AICLIP_API_URL", ok_url)
    mock_ffmpeg(monkeypatch)
    seen = mock_http(monkeypatch)

    analyze(sources, load_workflow(PRESET_ID), job_dir)
    assert seen["url"] == ok_url


def test_make_opener_replaces_default_redirect_handler():
    opener = analyzer._make_opener()
    # 不得残留会自动跟随 3xx 的默认重定向处理器。
    plain = [h for h in opener.handlers if type(h) is urllib.request.HTTPRedirectHandler]
    assert not plain
    custom = [h for h in opener.handlers if isinstance(h, analyzer._NoRedirectHandler)]
    assert len(custom) == 1


def test_redirect_is_blocked_so_key_is_not_forwarded():
    handler = analyzer._NoRedirectHandler()
    req = urllib.request.Request(
        analyzer.DEFAULT_API_URL, headers={"Authorization": "Bearer sk-test-secret"},
    )
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        handler.redirect_request(
            req, io.BytesIO(b""), 302, "Found", {}, "http://evil.example.com/steal",
        )
    # 重定向被阻断并给出可读原因，密钥不会发往跳转目标。
    assert "重定向" in str(excinfo.value.reason)
    assert "evil.example.com" in str(excinfo.value.reason)


def test_analyze_reads_key_from_dot_env(ready_env, monkeypatch):
    sources, job_dir = ready_env
    monkeypatch.delenv("DASHSCOPE_API_KEY")
    (job_dir.parent / ".env").write_text(
        "# 注释\nDASHSCOPE_API_KEY='sk-from-dotenv'\n", encoding="utf-8",
    )
    mock_ffmpeg(monkeypatch)
    seen = mock_http(monkeypatch)

    analyze(sources, load_workflow(PRESET_ID), job_dir)
    assert seen["auth"] == "Bearer sk-from-dotenv"


def test_analyze_requires_api_key(ready_env, monkeypatch):
    sources, job_dir = ready_env
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    mock_ffmpeg(monkeypatch)

    with pytest.raises(RuntimeError, match="缺少 DASHSCOPE_API_KEY"):
        analyze(sources, load_workflow(PRESET_ID), job_dir)


def test_analyze_maps_service_failures(ready_env, monkeypatch):
    sources, job_dir = ready_env
    mock_ffmpeg(monkeypatch)

    http_error = urllib.error.HTTPError(
        analyzer.DEFAULT_API_URL, 401, "Unauthorized", {},
        io.BytesIO(b'{"error":{"message":"sk-test-secret is not valid"}}'),
    )
    mock_http(monkeypatch, error=http_error)
    with pytest.raises(RuntimeError, match="HTTP 401") as error:
        analyze(sources, load_workflow(PRESET_ID), job_dir)
    # 服务端回显的密钥不得进入面向用户的错误信息。
    assert "sk-test-secret" not in str(error.value)
    assert "***" in str(error.value)

    mock_http(monkeypatch, error=urllib.error.URLError(ConnectionRefusedError("refused")))
    with pytest.raises(RuntimeError, match="无法连接模型服务"):
        analyze(sources, load_workflow(PRESET_ID), job_dir)

    mock_http(monkeypatch, error=TimeoutError("socket read timed out"))
    with pytest.raises(TimeoutError, match=rf"超过 {analyzer.DEFAULT_TIMEOUT_S:g} 秒"):
        analyze(sources, load_workflow(PRESET_ID), job_dir)

    mock_http(monkeypatch, error=urllib.error.URLError(TimeoutError("connect timed out")))
    with pytest.raises(TimeoutError):
        analyze(sources, load_workflow(PRESET_ID), job_dir)


def test_analyze_rejects_empty_model_response(ready_env, monkeypatch):
    sources, job_dir = ready_env
    mock_ffmpeg(monkeypatch)
    mock_http(monkeypatch, body="data: [DONE]\n\n")

    with pytest.raises(RuntimeError, match="空响应"):
        analyze(sources, load_workflow(PRESET_ID), job_dir)


def test_extract_text_supports_non_streaming_json():
    body = json.dumps({
        "choices": [{"message": {"content": [{"text": EXPECTED_TEXT}]}}],
    })
    assert analyzer._extract_text(body) == EXPECTED_TEXT


def test_extract_text_json_envelope_with_data_literal():
    # 一次性 JSON 信封的正文里含字面量 "data:"，不应被误判为 SSE 而丢正文。
    content = "保留片段：data: 12.3 秒处的完整投篮"
    body = json.dumps({"choices": [{"message": {"content": content}}]})
    assert analyzer._extract_text(body) == content


def test_analyze_prompt_override_replaces_preset_and_is_recorded(ready_env, monkeypatch):
    sources, job_dir = ready_env
    mock_ffmpeg(monkeypatch)
    seen = mock_http(monkeypatch)

    analyze(sources, load_workflow(PRESET_ID), job_dir, prompt_override="  只保留人群镜头  ")

    task = seen["payload"]["messages"][1]["content"][-1]["text"]
    assert "只保留人群镜头" in task
    # 预置提示词整段被替代（"只返回一个 JSON 对象"仅存在于预置文件）
    assert "只返回一个 JSON 对象" not in task
    meta = json.loads((job_dir / "analysis_meta.json").read_text(encoding="utf-8"))
    assert meta["prompt_source"] == "custom"
    assert len(meta["prompt_sha256"]) == 16


def test_analyze_default_prompt_is_preset_and_recorded(ready_env, monkeypatch):
    sources, job_dir = ready_env
    mock_ffmpeg(monkeypatch)
    seen = mock_http(monkeypatch)

    analyze(sources, load_workflow(PRESET_ID), job_dir)

    task = seen["payload"]["messages"][1]["content"][-1]["text"]
    assert "只返回一个 JSON 对象" in task
    meta = json.loads((job_dir / "analysis_meta.json").read_text(encoding="utf-8"))
    assert meta["prompt_source"] == "preset"


def test_prompt_keeps_contract_rules():
    prompt = analyzer.PROMPT_PATH.read_text(encoding="utf-8")
    for phrase in ("完整动作", "冗余", "可见或可听", "0 秒起算", "只返回一个 JSON 对象"):
        assert phrase in prompt


def test_worker_mode_never_falls_back_to_repository_dotenv(monkeypatch, tmp_path):
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)

    def forbidden_read(_path):
        raise AssertionError("repository .env must not be read")

    monkeypatch.setattr(analyzer, "_read_env_file", forbidden_read)
    source = Source("video_01", tmp_path / "unused.mp4", 1.0)
    with pytest.raises(RuntimeError, match="禁用仓库 .env"):
        analyze(
            [source], load_workflow(PRESET_ID), tmp_path / "job",
            allow_dotenv=False,
        )


def _media(program: str, *args: str) -> bytes:
    return subprocess.run(
        [program, "-v", "error", *args], check=True, capture_output=True,
    ).stdout


def _probe(path: Path) -> dict:
    return json.loads(_media("ffprobe", "-show_streams", "-show_format", "-of", "json", str(path)))


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="需要 FFmpeg 和 FFprobe",
)
@pytest.mark.parametrize("size", ["640x360", "360x640"])
def test_real_proxy_keeps_duration_and_caps_size(tmp_path, size):
    original = tmp_path / "原片.mp4"
    _media(
        "ffmpeg", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d=2.5",
        "-c:v", "libx264", str(original),
    )
    duration = float(_probe(original)["format"]["duration"])
    source = Source("video_01", original, duration)

    proxy = build_proxy(source, tmp_path / "job")

    result = _probe(proxy)
    video = result["streams"][0]
    assert video["avg_frame_rate"] == "12/1"
    assert int(video["width"]) <= 480 and int(video["height"]) <= 480
    # 不裁切、不变速：代理与原片时长一致。
    assert float(result["format"]["duration"]) == pytest.approx(duration, abs=0.2)

def test_short_sports_sampling_is_explicit_and_opt_in(tmp_path):
    from core.schemas import Workflow
    source = make_source(tmp_path, 'shot', 4.0)
    for fps in (None, 10):
        payload = analyzer.build_payload([source], Workflow('observe','observe'), [source.path],
            model='test', target_total_s=15, prompt='observe', observation_only=True, video_fps=fps)
        video = next(v for v in payload['messages'][1]['content'] if v['type']=='video_url')
        assert video.get('fps') == fps
        assert ('fps' in video) == (fps is not None)


def test_stream_stops_at_done_before_broken_trailer(monkeypatch):
    from http.client import IncompleteRead

    class BrokenTrailer(io.BytesIO):
        def readline(self):
            line = super().readline()
            if not line:
                raise IncompleteRead(b"")
            return line

    monkeypatch.setattr(_FakeOpener, 'open', lambda *a, **kw: BrokenTrailer(SSE_BODY.encode()))
    mock_http(monkeypatch)
    text, _ = analyzer.call_model({'stream': True}, 'key', url='https://example.org', timeout_s=1)
    assert text == EXPECTED_TEXT


@pytest.mark.parametrize('body', [SSE_BODY.split('data: [DONE]')[0], 'data: {broken\n\ndata: [DONE]\n'])
def test_reject_truncated_stream(monkeypatch, body):
    mock_http(monkeypatch, body=body)
    with pytest.raises(analyzer.ProviderStreamError):
        analyzer.call_model({'stream': True}, 'key', url='https://example.org', timeout_s=1)


def test_stream_interruption_never_retries(monkeypatch):
    from http.client import IncompleteRead
    calls = []

    class BrokenBody(io.BytesIO):
        def readline(self):
            raise IncompleteRead(b"private partial")

    def opened(*args, **kwargs):
        calls.append(1)
        return BrokenBody()

    monkeypatch.setattr(_FakeOpener, 'open', opened)
    mock_http(monkeypatch)
    with pytest.raises(analyzer.ProviderStreamError) as exc:
        analyzer.call_model({'stream': True}, 'key', url='https://example.org', timeout_s=1)
    assert calls == [1] and 'private partial' not in str(exc.value)


def test_sports_proxy_detail_and_size_fallback(ready_env, monkeypatch):
    sources, job_dir = ready_env
    calls = mock_ffmpeg(monkeypatch)
    sizes = iter([analyzer.MAX_ENCODED_BYTES + 1, 100])
    monkeypatch.setattr(analyzer, '_encoded_size', lambda _: next(sizes))
    build_proxy(sources[0], job_dir, detail=True)
    assert '-fps_mode' in calls[-2] and '-r' not in calls[-2]
    assert '1280:1280' in calls[-2][calls[-2].index('-vf')+1]
    assert '480:480' in calls[-1][calls[-1].index('-vf')+1]


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='requires FFmpeg')
def test_sports_tail_samples_are_extra_evidence_only(tmp_path, monkeypatch):
    original = tmp_path / 'game.mp4'
    _media('ffmpeg','-f','lavfi','-i','testsrc2=s=640x360:r=24:d=2','-c:v','libx264',str(original))
    source = Source('game', original, 2.0)
    seen = mock_http(monkeypatch)
    folder = tmp_path / 'observed'
    analyze([source],load_workflow(PRESET_ID),folder,api_key='fixture',allow_dotenv=False,
            observation_only=True,video_fps=10,prompt_override='observe')
    content = seen['payload']['messages'][1]['content']
    assert sum(x['type']=='video_url' for x in content)==1
    images = [x['image_url']['url'] for x in content if x['type']=='image_url']
    assert len(images)==4 and all(x.startswith('data:image/jpeg;base64,') for x in images)
    meta = json.loads((folder/'analysis_meta.json').read_text(encoding='utf8'))
    assert [f['seek_s'] for f in meta['tail_stills']] == pytest.approx([1,1.45,1.72,1.91])
    assert content[-1]['type']=='text'


def test_clock_only_on_requested_proxy(ready_env, monkeypatch):
    sources, job_dir = ready_env
    calls = mock_ffmpeg(monkeypatch)
    build_proxy(sources[0], job_dir)
    build_proxy(sources[0], job_dir, source_clock=True)
    assert 'drawtext' not in calls[0][calls[0].index('-vf')+1]
    vf = calls[1][calls[1].index('-vf')+1]
    assert 'pad=iw:ih+36:0:36' in vf and 'drawtext=text=%{pts}' in vf
    assert all(x not in calls[1] for x in ('-ss','-t','-to'))
