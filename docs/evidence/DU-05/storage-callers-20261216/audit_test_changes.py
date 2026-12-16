"""Audit fixture-only changes against merged fixed Unicode boundary 002a4df."""
from __future__ import annotations
import ast
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
BASE = "002a4df9a02d8799cf01faf3b29192c6b5e632d8"


def assertions(tree):
    return [ast.dump(node, include_attributes=False) for node in ast.walk(tree) if isinstance(node, ast.Assert)]


def main():
    names = subprocess.check_output(
        ["git", "diff", BASE, "--name-only", "--", "tests"], cwd=ROOT, text=True,
    ).splitlines()
    output = {}
    for name in names:
        old = ast.parse(subprocess.check_output(["git", "show", BASE + ":" + name], cwd=ROOT).decode("utf-8"))
        new = ast.parse((ROOT / name).read_text(encoding="utf-8"))
        a, b = assertions(old), assertions(new)
        item = {
            "old_assert_count": len(a), "new_assert_count": len(b),
            "same_assert_AST": a == b,
            "changed_original_assertions": [value for value in a if value not in b],
            "new_or_adjusted_assertions": [value for value in b if value not in a],
        }
        if name.endswith("test_storage_unicode_paths.py"):
            # Precondition portability: same-root path may be LONGER than
            # 238 chars; minimum/astral-gap/component constraints stay enforced.
            assert len(a) == 26 and len(b) == 27, item
            assert len(item["changed_original_assertions"]) == 2, item
            assert len(item["new_or_adjusted_assertions"]) == 3, item
        elif name.endswith("test_du04_proxy_recovery.py"):
            assert len(a) == len(b), item
            assert len(item["changed_original_assertions"]) == 1, item
            assert len(item["new_or_adjusted_assertions"]) == 1, item
            assert "comparison_path" in item["new_or_adjusted_assertions"][0], item
        else:
            assert a == b, (name, item)
        # No test additions/removals/renaming in these existing modules.
        functions = lambda tree: [
            node.name for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test")
        ]
        assert functions(old) == functions(new), name
        output[name] = item
    filename = sys.argv[1] if len(sys.argv) > 1 else "fixture-assertions-final.json"
    with (HERE / filename).open("x", encoding="utf-8") as stream:
        json.dump(output, stream, indent=2)
    print(json.dumps({name: {key: value for key, value in row.items() if "assertions" not in key} for name, row in output.items()}, indent=2))


if __name__ == "__main__":
    main()
