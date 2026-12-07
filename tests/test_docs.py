"""Checks the docs the Claude.ai Project reads: experiment-log front matter,
skill front matter (Claude.ai upload rules) and relative markdown links."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

LOG_KEYS = {"date", "project", "question", "commit", "compute", "seeds", "status", "verdict"}
SKILL_KEYS = {"name", "description"}


def front_matter(path):
    """Top-level keys and raw values of a file's YAML front matter, or None."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    keys = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return keys
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            keys[m.group(1)] = m.group(2).strip()
        elif line.strip() and not line.startswith((" ", "\t", "-")):
            raise AssertionError(f"{path}: cannot parse front matter line {line!r}")
    return None  # no closing ---


def experiment_logs():
    return sorted(p for p in (ROOT / "experiments").glob("*.md") if p.name != "README.md")


def skill_files():
    return sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md"))


def markdown_files():
    files = [ROOT / "README.md"]
    files += (ROOT / "docs").rglob("*.md")
    files += (ROOT / "experiments").glob("*.md")
    files += (ROOT / "projects").glob("*/README.md")
    return sorted(set(files))


LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")


def relative_links(path):
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"```.*?```", "", text, flags=re.S)   # fenced code
    text = re.sub(r"`[^`\n]*`", "", text)                # inline code
    for target in LINK.findall(text):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("#"):
            continue  # http(s), mailto and in-page anchors
        yield target


def rel(p):
    return p.relative_to(ROOT).as_posix()


@pytest.mark.parametrize("log", experiment_logs(), ids=rel)
def test_experiment_log_front_matter(log):
    keys = front_matter(log)
    assert keys is not None, f"{rel(log)} has no front matter"
    missing = LOG_KEYS - keys.keys()
    assert not missing, f"{rel(log)} is missing {sorted(missing)}"
    empty = [k for k in LOG_KEYS if not keys[k]]
    assert not empty, f"{rel(log)} has empty {sorted(empty)}"


@pytest.mark.skipif(not skill_files(), reason="no .claude/skills/*/SKILL.md in the repo yet")
@pytest.mark.parametrize("skill", skill_files() or [None], ids=lambda p: rel(p) if p else "none")
def test_skill_front_matter(skill):
    keys = front_matter(skill)
    assert keys is not None, f"{rel(skill)} has no front matter"
    assert set(keys) == SKILL_KEYS, f"{rel(skill)} front matter must have only name and description, has {sorted(keys)}"
    assert "<" not in keys["description"] and ">" not in keys["description"], \
        f"{rel(skill)} description contains < or >"


@pytest.mark.parametrize("md", markdown_files(), ids=rel)
def test_relative_links_resolve(md):
    broken = []
    for target in relative_links(md):
        target_path = target.split("#", 1)[0].split("?", 1)[0]
        if not target_path:
            continue
        if not (md.parent / target_path).exists():
            broken.append(target)
    assert not broken, f"{rel(md)} has broken links: {broken}"
