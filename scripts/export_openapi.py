#!/usr/bin/env python3
"""导出/校验真实 OpenAPI 契约快照（DU-01）。

契约来源是运行中的 FastAPI 实例本身：``app.openapi()``，即实际请求响应的
机器可读定义（docs/ARCHITECTURE.md），而不是手工维护的平行 JSON。

用法（仓库根目录）::

    python scripts/export_openapi.py             # 写入 contracts/openapi.json
    python scripts/export_openapi.py --check     # 比较，不修改任何文件
    python scripts/export_openapi.py --out X.json [--check]

退出码：0 = 一致/写入成功；1 = 漂移、缺文件或生成失败。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from server.app import app  # noqa: E402  （必须先补 sys.path）

DEFAULT_TARGET: Path = REPO_ROOT / "contracts" / "openapi.json"


def render_openapi() -> str:
    """从真实 app 生成 OpenAPI 文档文本（UTF-8、2 空格缩进、保留键序）。"""
    schema: dict[str, Any] = app.openapi()
    return json.dumps(schema, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="只比较现有快照与当前 app.openapi()，不写入/修改文件。",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_TARGET,
        help=f"快照路径（默认 {DEFAULT_TARGET.relative_to(REPO_ROOT)}）。",
    )
    args: argparse.Namespace = parser.parse_args(argv)

    try:
        rendered: str = render_openapi()
    except Exception as exc:  # 生成失败必须显式可见，不能静默
        print(f"ERROR: 生成 app.openapi() 失败: {exc}", file=sys.stderr)
        return 1
    generated: dict[str, Any] = json.loads(rendered)

    if args.check:
        if not args.out.is_file():
            print(
                f"CHECK FAILED: 快照不存在 {args.out}"
                "（先运行 python scripts/export_openapi.py 生成）",
                file=sys.stderr,
            )
            return 1
        try:
            current: dict[str, Any] = json.loads(args.out.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"CHECK FAILED: 无法解析现有快照 {args.out}: {exc}", file=sys.stderr)
            return 1
        if current == generated:
            print(f"CHECK OK: {args.out} 与 app.openapi() 一致 "
                  f"(paths={len(generated.get('paths', {}))})")
            return 0
        missing: list[str] = sorted(
            set(generated.get("paths", {})) - set(current.get("paths", {}))
        )
        extra: list[str] = sorted(
            set(current.get("paths", {})) - set(generated.get("paths", {}))
        )
        print(f"CHECK FAILED: {args.out} 与当前 app.openapi() 漂移", file=sys.stderr)
        if missing:
            print(f"  缺少路径: {', '.join(missing)}", file=sys.stderr)
        if extra:
            print(f"  多余路径: {', '.join(extra)}", file=sys.stderr)
        if not missing and not extra:
            print("  paths 相同但内容漂移，请重新导出快照。", file=sys.stderr)
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(rendered, encoding="utf-8", newline="\n")
    print(f"WROTE {args.out} (paths={len(generated.get('paths', {}))})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
