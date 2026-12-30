"""CLAUDE.md stays short, and its table leads to every rules file (Group 74).

CLAUDE.md is read at the start of every chat and by every helper a chat starts. It had grown to
566,000 characters, about 210,000 tokens, most of it about code the task never touched. Since
Group 74 it is a short file with a table, and each topic's rules are in .claude/rules/<topic>.md.
Claude Code loads such a file by itself when a file its `paths:` names is opened, and cuts it at
40,000 characters; one with no `paths:` would load at every start again."""
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CLAUDE_MD = REPO / "CLAUDE.md"
RULES = sorted((REPO / ".claude" / "rules").glob("*.md"))
NAMES = [p.name for p in RULES]

SHORT = 25_000          # CLAUDE.md, characters
CUT = 40_000            # a rules file, characters
LINE = 4_000            # one line: a paragraph `grep` or `sed -n` can show


def _text(path):
    return path.read_text(encoding="utf-8")


def _table():
    """The table's rows: (what one works on, [rules files], [code it names])."""
    rows = [[c.strip() for c in ln.strip().strip("|").split(" | ")]
            for ln in _text(CLAUDE_MD).splitlines() if re.match(r"\| .*`[a-z-]+\.md`", ln)]
    return [(r[0], re.findall(r"`([a-z-]+\.md)`", r[1]), re.findall(r"`([^`]+)`", r[2])) for r in rows]


@pytest.fixture(scope="module")
def tracked():
    out = subprocess.run(["git", "-C", str(REPO), "ls-files"], capture_output=True, text=True, encoding="utf-8")
    if out.returncode:
        pytest.skip("no git here to list the repo's files")
    return [f for f in out.stdout.splitlines() if (REPO / f).exists()]


def test_claude_md_is_short():
    size = len(_text(CLAUDE_MD))
    assert size <= SHORT, (
        f"CLAUDE.md is {size} characters; {SHORT} is the most. Every chat and every helper reads all of it. Put a "
        "topic's rule in its file in .claude/rules/, and the story behind it in completed-archive.md.")


@pytest.mark.parametrize("path", RULES, ids=NAMES)
def test_a_rules_file_is_read_whole(path):
    size = len(_text(path))
    assert size <= CUT, (
        f"{path.name} is {size} characters. Claude Code cuts a rules file it loads by itself at {CUT}: split it by "
        "topic, or take out the story behind its rules (completed-archive.md has it).")


@pytest.mark.parametrize("path", [CLAUDE_MD, *RULES], ids=["CLAUDE.md", *NAMES])
def test_its_paragraphs_can_be_read_one_by_one(path):
    long = [f"line {n}: {len(ln)}" for n, ln in enumerate(_text(path).splitlines(), 1) if len(ln) > LINE]
    assert not long, f"{path.name} has lines over {LINE} characters, too long to search or show: {long}. Break them at a sentence's end."


@pytest.mark.parametrize("path", RULES, ids=NAMES)
def test_a_rules_file_waits_for_its_code(path, tracked):
    """With no `paths:` it would load at every start; a path that matches nothing never loads it."""
    head = re.match(r"---\npaths:\n((?:  - \"[^\"\n]+\"\n)+)---\n# ", _text(path))
    assert head, f'{path.name} must start with ---, paths: and its files (  - "inventory-hub/..."), ---, then "# <title>".'
    for glob in re.findall(r'"([^"]+)"', head.group(1)):
        start = glob[:-2] if glob.endswith("/**") else None
        assert any(f.startswith(start) if start else f == glob for f in tracked), f"{path.name}: paths: {glob} is no file of the repo's."


@pytest.mark.parametrize("path", [CLAUDE_MD, *RULES], ids=["CLAUDE.md", *NAMES])
def test_its_pointers_lead_somewhere(path, tracked):
    """The files send a reader to one another: a file that is named is there, and so is a section named as
    "The section" in `file.md`, or as "The section" below. (Seen when this one was split: "the row above", with the
    row in another file.)"""
    text, known = _text(path), {f.split("/")[-1] for f in tracked} | set(NAMES)
    gone = sorted({n for n in re.findall(r"(?<![\w/.<>-])([a-z][a-z-]*\.md)\b", text) if n not in known})
    assert not gone, f"{path.name} names files that aren't there: {gone}. Were they renamed?"
    named = re.findall(r'"([^"\n]{3,90})"(?: in `([a-z-]+\.md)`|,? below)', text)
    lost = [f'"{head}" in {name or path.name}' for head, name in named if not name or name in NAMES
            if not re.search(rf"(?m)^## {re.escape(head)}\s*$", _text(path.parent / name if name else path))]
    assert not lost, f"{path.name} sends a reader to sections that aren't there: {lost}. Name the section as its \"## \" line has it."


def test_the_table_leads_to_every_rules_file():
    named = [n for _, files, _ in _table() for n in files]
    assert sorted(named) == NAMES, (
        f"CLAUDE.md's table and .claude/rules/ differ: only in the table {sorted(set(named) - set(NAMES))}, only in the "
        f"folder {sorted(set(NAMES) - set(named))}, twice {sorted({n for n in named if named.count(n) > 1})}.")


def test_the_table_names_code_that_is_there(tracked):
    known = {part for f in tracked for part in f.split("/")}
    gone = [(work, code) for work, _, codes in _table() for code in codes if code.strip("/").split("/")[-1] not in known]
    assert not gone, f"CLAUDE.md's table names files the repo doesn't have: {gone}"
