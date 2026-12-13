"""核对第三阶段基线历史、需求映射和活动文档链接。"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

BASELINE = "7bdbd350568eac7f90bbe74253e5bc8818bc9aea"
ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
EXPLICIT_ANCHOR = re.compile(r"<a\s+id=[\"']([^\"']+)[\"']\s*>\s*</a>", re.I)
HISTORICAL_EVIDENCE = {"Phase2Handoff.md", "PublicFootage.md", "V0.0.md", "V0.1.md", "Workspace.md"}


def git(*args: str) -> str:
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True, encoding="utf-8").strip()


def check_history(errors: list[str]) -> int:
    tag_target = git("rev-parse", "phase2-final-20261208^{}")
    if tag_target != BASELINE:
        errors.append(f"phase2-final-20261208 指向 {tag_target}，应为 {BASELINE}")
    count = 0
    manifest = ROOT / "docs/SOURCE_MANIFEST.md"
    for line in manifest.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"\| ([^|]+?) \| ([0-9a-f]{40}) \| (\d+) \| .*", line)
        if not match:
            continue
        relative, expected, size_text = match.groups()
        path = ROOT / "history/phase2" / relative
        if not path.is_file():
            errors.append(f"缺少历史文件 {relative}")
            continue
        data = path.read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()
        count += 1
        if actual != expected or len(data) != int(size_text):
            errors.append(f"历史 blob 已改变 {relative}")
        if git("rev-parse", f"{BASELINE}:{relative}") != expected:
            errors.append(f"Git 基线 blob 与清单不符 {relative}")
    if count != 54:
        errors.append(f"历史清单有 {count} 项，应为 54 项")
    return count


def check_requirements(errors: list[str]) -> tuple[int, int]:
    prd = (ROOT / "docs/PRD.md").read_text(encoding="utf-8")
    acceptance = (ROOT / "docs/ACCEPTANCE.md").read_text(encoding="utf-8")
    rtm = (ROOT / "docs/RTM.md").read_text(encoding="utf-8")
    requirement_ids = re.findall(r'<a id="p3-r(\d{3})"></a>P3-R\1', prd)
    acceptance_ids = re.findall(r'<a id="p3-at(\d{3})"></a>P3-AT\1', acceptance)
    expected_requirements = [f"{number:03d}" for number in range(1, 63)]
    if requirement_ids != expected_requirements:
        errors.append("PRD 的 P3-R001–062 锚点不连续、重复或顺序异常")
    if acceptance_ids != expected_requirements:
        errors.append("ACCEPTANCE 的 P3-AT001–062 锚点不连续、重复或顺序异常")
    mapped = re.findall(r"\| \[P3-R(\d{3})\]\(PRD\.md#p3-r\1\) \| \[DU-(\d{2})\]\([^)]*\) \| \[P3-AT(\d{3})\]\(ACCEPTANCE\.md#p3-at\3\)", rtm)
    if [item[0] for item in mapped] != expected_requirements:
        errors.append("RTM 未逐一且仅一次映射全部 62 条需求")
    for requirement, du, case in mapped:
        if requirement != case:
            errors.append(f"P3-R{requirement} 错配 P3-AT{case}")
        if not (ROOT / f"tasks/DU-{du}.md").is_file():
            errors.append(f"P3-R{requirement} 指向不存在的 DU-{du}")
    roadmap = (ROOT / "docs/ROADMAP.md").read_text(encoding="utf-8")
    roadmap_dus = re.findall(r"\[DU-(\d{2})\]\(\.\./tasks/DU-\1\.md\)", roadmap)
    if sorted(set(roadmap_dus)) != [f"{number:02d}" for number in range(1, 15)]:
        errors.append("ROADMAP 未完整关联 DU-01–14")
    for number in range(1, 15):
        task = (ROOT / f"tasks/DU-{number:02d}.md").read_text(encoding="utf-8")
        checkpoints = re.findall(r"^## Human Checkpoint HC-\d{2}", task, re.M)
        if len(checkpoints) != 1:
            errors.append(f"DU-{number:02d} 的常规 Human Checkpoint 标题数量为 {len(checkpoints)}")
    return len(requirement_ids), len(roadmap_dus)


def anchors(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    result = set(EXPLICIT_ANCHOR.findall(text))
    for heading in re.findall(r"^#{1,6}\s+(.+?)\s*#*\s*$", text, re.M):
        plain = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", heading)
        plain = re.sub(r"<[^>]+>", "", plain).strip().lower()
        slug = "".join(character if character.isalnum() or character in " -_" else "" for character in plain)
        result.add(slug.replace(" ", "-"))
    return result


def check_links(errors: list[str]) -> int:
    files = [ROOT / "AGENTS.md", ROOT / "README.md"]
    for directory in ("docs", "tasks", "templates"):
        files.extend((ROOT / directory).rglob("*.md"))
    checked = 0
    anchor_cache: dict[Path, set[str]] = {}
    for source in sorted(set(files)):
        relative_source = source.relative_to(ROOT)
        if "history" in relative_source.parts or (
            relative_source.parts[:2] == ("docs", "evidence") and source.name in HISTORICAL_EVIDENCE
        ):
            continue
        text = source.read_text(encoding="utf-8")
        for raw_target in LINK.findall(text):
            target_text = raw_target.strip().split(maxsplit=1)[0].strip("<>")
            if not target_text or target_text.startswith("#") or re.match(r"^[a-z][a-z0-9+.-]*:", target_text, re.I):
                continue
            path_text, _, fragment = target_text.partition("#")
            target = (source.parent / unquote(path_text)).resolve()
            checked += 1
            try:
                target.relative_to(ROOT)
            except ValueError:
                errors.append(f"{source.relative_to(ROOT)} 的链接越出仓库：{raw_target}")
                continue
            if not target.exists():
                errors.append(f"{source.relative_to(ROOT)} 的链接不存在：{raw_target}")
                continue
            if fragment and target.suffix.lower() == ".md":
                if target not in anchor_cache:
                    anchor_cache[target] = anchors(target)
                if unquote(fragment).lower() not in anchor_cache[target]:
                    errors.append(f"{source.relative_to(ROOT)} 的锚点不存在：{raw_target}")
    return checked


def main() -> int:
    errors: list[str] = []
    history_count = check_history(errors)
    requirement_count, du_count = check_requirements(errors)
    link_count = check_links(errors)
    print(f"本地 Tag 与历史 Git blob：{history_count} 项")
    print(f"需求/验收映射：{requirement_count} 条；DU：{du_count} 个")
    print(f"活动文档相对链接：{link_count} 条")
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("第三阶段基线、ID 覆盖和链接检查通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
