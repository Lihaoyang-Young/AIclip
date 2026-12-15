#!/usr/bin/env python3
"""DU-01 后端骨架测试（P3-R002 / P3-AT002 后端部分）。

覆盖：健康、元信息四阶段、固定基线 SHA、build_commit 默认与覆盖、静态深链
回退、API 未知路径 JSON 404、前端未构建的明确 JSON、无宽松 CORS、真实
OpenAPI 契约、export_openapi.py 的写出/比对行为。

运行方式
--------
1. pytest（依赖锁环境）::

       python -m pytest tests/p3/test_du01.py -v

2. 本开发机直跑（本机无 pytest/httpx 亦真实执行；TestClient 依赖 httpx，
   故这里用最小 ASGI 直连驱动真实 app，无业务替身、无 Mock 端点）::

       python tests/p3/test_du01.py
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
import tempfile
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fastapi import FastAPI  # noqa: E402

from server.app import create_app  # noqa: E402
from server.models import BASELINE_COMMIT, BUILD_COMMIT_ENV  # noqa: E402

FIXED_SHA: str = "7bdbd350568eac7f90bbe74253e5bc8818bc9aea"
EXPECTED_STAGES: tuple[tuple[str, str], ...] = (
    ("planning", "拍摄规划"),
    ("assets", "素材准备"),
    ("editing", "智能剪辑"),
    ("delivery", "成片交付"),
)


# ---------------------------------------------------------------------------
# 最小 ASGI 直连客户端（真实执行路由/模型/静态挂载，不经过网络与替身）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ClientResponse:
    status: int
    headers: list[tuple[str, str]]
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8")

    @property
    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))

    def header(self, name: str) -> str:
        lowered = name.lower()
        for key, value in self.headers:
            if key.lower() == lowered:
                return value
        return ""

    @property
    def is_json(self) -> bool:
        return self.header("content-type").lower().startswith("application/json")

    @property
    def is_html(self) -> bool:
        return "text/html" in self.header("content-type").lower()


def asgi_request(
    app: FastAPI,
    method: str,
    path: str,
    headers: Iterable[tuple[str, str]] = (),
) -> ClientResponse:
    """按 ASGI 协议直接驱动 app 一次，返回状态/头/体。"""

    async def drive() -> ClientResponse:
        scope: dict[str, Any] = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("utf-8"),
            "query_string": b"",
            "root_path": "",
            "client": ("127.0.0.1", 54321),
            "server": ("testserver", 80),
            "headers": [(b"host", b"testserver")]
            + [(k.lower().encode(), v.encode()) for k, v in headers],
        }
        captured: dict[str, Any] = {"status": 0, "headers": []}
        chunks: list[bytes] = []
        request_delivered: bool = False

        async def receive() -> dict[str, Any]:
            # 真实服务器的语义：请求体只投递一次，之后连接视为已断开。
            # （Starlette>=1.x 的 FileResponse 在 spec<2.4 时会持续等待
            # http.disconnect，必须如实返回而不是重复 http.request。）
            nonlocal request_delivered
            if not request_delivered:
                request_delivered = True
                return {"type": "http.request", "body": b"", "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                captured["status"] = message["status"]
                captured["headers"] = [
                    (k.decode("latin-1"), v.decode("latin-1"))
                    for k, v in message.get("headers", [])
                ]
            elif message["type"] == "http.response.body":
                chunks.append(bytes(message.get("body", b"")))

        await app(scope, receive, send)
        return ClientResponse(
            status=captured["status"],
            headers=captured["headers"],
            body=b"".join(chunks),
        )

    return asyncio.run(drive())


def make_fake_dist(root: Path) -> Path:
    """构造一个真实的最小前端构建目录（静态托管测试输入，不是业务 Mock）。"""
    dist = root / "dist"
    (dist / "assets").mkdir(parents=True, exist_ok=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><head><title>AIclip</title></head>"
        "<body><div id=\"root\">SPA-SHELL</div>"
        "<script type=\"module\" src=\"/assets/app.js\"></script></body></html>",
        encoding="utf-8",
    )
    (dist / "assets" / "app.js").write_text(
        "console.log('aclip-du01');", encoding="utf-8"
    )
    return dist


class _env_var:
    """上下文：设置/删除 AICLIP_BUILD_COMMIT，退出后精确恢复原环境。"""

    def __init__(self, value: str | None) -> None:
        self.value = value
        self._saved: str | None = None
        self._had: bool = False

    def __enter__(self) -> "_env_var":
        self._had = BUILD_COMMIT_ENV in os.environ
        self._saved = os.environ.get(BUILD_COMMIT_ENV)
        if self.value is None:
            os.environ.pop(BUILD_COMMIT_ENV, None)
        else:
            os.environ[BUILD_COMMIT_ENV] = self.value
        return self

    def __exit__(self, *exc: object) -> None:
        if self._had and self._saved is not None:
            os.environ[BUILD_COMMIT_ENV] = self._saved
        else:
            os.environ.pop(BUILD_COMMIT_ENV, None)


# ---------------------------------------------------------------------------
# 测试用例
# ---------------------------------------------------------------------------


def test_health_returns_ok_json() -> None:
    app = create_app(web_dist=Path(tempfile.gettempdir()) / "aclip-absent-dist")
    resp = asgi_request(app, "GET", "/api/health")
    assert resp.status == 200, resp.text
    assert resp.is_json
    assert resp.json == {"status": "ok", "app_name": "AIclip"}


def test_meta_reports_app_name_and_current_du04_build() -> None:
    with _env_var(None):
        app = create_app(web_dist=Path(tempfile.gettempdir()) / "aclip-absent-dist")
    meta = asgi_request(app, "GET", "/api/meta").json
    assert meta["app_name"] == "AIclip"
    assert meta["phase"] == "phase3"
    assert meta["du"] == "DU-05"
    assert meta["release_stage"] == "skeleton"
    assert meta["version"] == "3.0.0-du05"


def test_meta_lists_four_stages_with_chinese_labels() -> None:
    with _env_var(None):
        app = create_app(web_dist=Path(tempfile.gettempdir()) / "aclip-absent-dist")
    resp = asgi_request(app, "GET", "/api/meta")
    assert resp.status == 200 and resp.is_json
    stages = resp.json["stages"]
    assert [(s["key"], s["label"]) for s in stages] == list(EXPECTED_STAGES)
    assert all(s["status"] == "planned" for s in stages), "导航不得冒充已实现业务"


def test_meta_fixes_baseline_sha() -> None:
    with _env_var("does-not-affect-baseline"):
        app = create_app(web_dist=Path(tempfile.gettempdir()) / "aclip-absent-dist")
    meta = asgi_request(app, "GET", "/api/meta").json
    assert meta["baseline_commit"] == FIXED_SHA
    assert BASELINE_COMMIT == FIXED_SHA, "模型常量必须与任务书固定基线一致"


def test_build_commit_defaults_to_local() -> None:
    with _env_var(None):
        app = create_app(web_dist=Path(tempfile.gettempdir()) / "aclip-absent-dist")
    meta = asgi_request(app, "GET", "/api/meta").json
    assert meta["build_commit"] == "local"


def test_build_commit_env_override_is_honest() -> None:
    injected = "0123456789abcdef0123456789abcdef01234567"
    with _env_var(f"  {injected}  "):  # 首尾空白应被裁剪
        app = create_app(web_dist=Path(tempfile.gettempdir()) / "aclip-absent-dist")
    meta = asgi_request(app, "GET", "/api/meta").json
    assert meta["build_commit"] == injected, "构建注入值必须原样透出（去空白后）"
    assert meta["build_commit"] != "local"


def test_spa_deep_link_falls_back_to_index_html() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        dist = make_fake_dist(Path(tmp))
        app = create_app(web_dist=dist)
        for path in ("/", "/projects", "/projects/p1/timeline", "/delivery/export"):
            resp = asgi_request(app, "GET", path)
            assert resp.status == 200, f"{path} -> {resp.status}"
            assert resp.is_html, f"{path} 应回退为 HTML"
            assert "SPA-SHELL" in resp.text, f"{path} 未回退到 index.html"


def test_static_files_served_directly() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        dist = make_fake_dist(Path(tmp))
        (dist / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
        app = create_app(web_dist=dist)
        js = asgi_request(app, "GET", "/assets/app.js")
        assert js.status == 200 and "aclip-du01" in js.text
        assert not js.is_html
        icon = asgi_request(app, "GET", "/favicon.svg")
        assert icon.status == 200 and "svg" in icon.text
        # 越界路径不得泄露 dist 之外文件：按 SPA 规则回退 index.html
        escape = asgi_request(app, "GET", "/../server/models.py")
        assert escape.status == 200 and "SPA-SHELL" in escape.text
        assert "BASELINE_COMMIT" not in escape.text
        not_in_dist = asgi_request(app, "GET", "/server/models.py")
        assert "SPA-SHELL" in not_in_dist.text and "BASELINE_COMMIT" not in not_in_dist.text
        # /assets 挂载内的越界尝试由 StaticFiles 拒绝，同样不得回退成 HTML
        mount_escape = asgi_request(app, "GET", "/assets/..%2Fserver%2Fmodels.py")
        assert not mount_escape.is_html


def test_unknown_api_path_is_json_404_not_html() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        dist = make_fake_dist(Path(tmp))
        app = create_app(web_dist=dist)
        for method in ("GET", "POST", "DELETE"):
            resp = asgi_request(app, method, "/api/definitely-not-here")
            assert resp.status == 404, f"{method} -> {resp.status}"
            assert resp.is_json, f"{method} 未知 API 路径不能回退 HTML"
            assert resp.json.get("error") == "api_not_found"
        # 未构建状态下同样必须 JSON，而不是页面回退负载
        absent = create_app(web_dist=Path(tmp) / "no-such-dist")
        resp = asgi_request(absent, "GET", "/api/projects/1/not-a-real-api")
        assert resp.status == 404 and resp.is_json and not resp.is_html


def test_not_built_returns_clear_json_and_api_still_works() -> None:
    with tempfile.TemporaryDirectory() as tmp, _env_var(None):
        app = create_app(web_dist=Path(tmp) / "web" / "dist")
        page = asgi_request(app, "GET", "/")
        assert page.status == 503, f"未构建页面应 503，实际 {page.status}"
        assert page.is_json and not page.is_html
        assert page.json["error"] == "web_not_built"
        assert "index.html" in page.json["message"]
        assert "web_dist" not in page.json
        assert str(Path(tmp).resolve()) not in page.text, "错误响应不得泄露服务器绝对路径"
        deep = asgi_request(app, "GET", "/projects/p1")
        assert deep.status == 503 and deep.is_json
        health = asgi_request(app, "GET", "/api/health")
        assert health.status == 200 and health.json["status"] == "ok"


def test_same_origin_no_relaxed_cors() -> None:
    app = create_app(web_dist=Path(tempfile.gettempdir()) / "aclip-absent-dist")
    middleware_names = [
        str(getattr(item, "cls", item)) for item in app.user_middleware
    ]
    assert not any("CORS" in name for name in middleware_names), (
        f"DU-01 要求同源且不配置宽松 CORS，实际: {middleware_names}"
    )
    resp = asgi_request(app, "GET", "/api/health")
    assert resp.header("access-control-allow-origin") == ""


def test_openapi_documents_real_contract() -> None:
    with _env_var(None):
        app = create_app(web_dist=Path(tempfile.gettempdir()) / "aclip-absent-dist")
    schema: dict[str, Any] = app.openapi()
    assert schema["info"]["title"], "OpenAPI title 不能为空"
    assert schema["info"]["version"] == "3.0.0-du05"
    assert "/api/health" in schema["paths"] and "/api/meta" in schema["paths"]
    meta_schema = json.dumps(schema, ensure_ascii=False)
    for field_name in ("baseline_commit", "build_commit", "stages", "release_stage"):
        assert field_name in meta_schema, f"契约缺少字段 {field_name}"
    resp = asgi_request(app, "GET", "/openapi.json")
    assert resp.status == 200 and resp.is_json


def test_export_openapi_script_write_check_and_drift() -> None:
    script = REPO_ROOT / "scripts" / "export_openapi.py"
    spec = importlib.util.spec_from_file_location("export_openapi", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "openapi.json"
        # 缺文件 --check → 非零且不创建文件
        assert module.main(["--check", "--out", str(target)]) == 1
        assert not target.exists(), "--check 绝不能创建或修改文件"
        # 写出 → 内容等于真实 app.openapi()
        assert module.main(["--out", str(target)]) == 0
        written = json.loads(target.read_text(encoding="utf-8"))
        assert written == module.app.openapi()
        assert "/api/meta" in written["paths"]
        # 一致 --check → 0；随后人为制造漂移 → 1 且文件保持漂移内容不被改写
        assert module.main(["--check", "--out", str(target)]) == 0
        corrupted = json.loads(json.dumps(written))
        del corrupted["paths"]["/api/meta"]
        target.write_text(json.dumps(corrupted), encoding="utf-8")
        before = target.read_bytes()
        assert module.main(["--check", "--out", str(target)]) == 1
        assert target.read_bytes() == before, "--check 不允许修改快照"


# ---------------------------------------------------------------------------
# 无 pytest 时的直跑入口（本机环境如实记录，见文件尾输出）
# ---------------------------------------------------------------------------


def _run_all() -> int:
    tests: list[tuple[str, Callable[[], None]]] = sorted(
        (
            (name, fn)
            for name, fn in globals().items()
            if name.startswith("test_") and callable(fn)
        ),
        key=lambda item: item[0],
    )
    failed: list[str] = []
    for name, fn in tests:
        try:
            fn()
            print(f"PASS  {name}")
        except Exception:
            failed.append(name)
            print(f"FAIL  {name}")
            traceback.print_exc()
    print(f"\n{len(tests) - len(failed)}/{len(tests)} passed "
          f"(python {sys.version.split()[0]}, direct ASGI harness)")
    if failed:
        print("failed: " + ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(_run_all())
