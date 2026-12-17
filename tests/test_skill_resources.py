"""Validate the project-level Skill scope and its on-demand resource pointers."""
import re
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".agents" / "skills"
EXPECTED = {"problem-analyzer", "mathematical-modeler", "optimization-solver", "reviewer", "data-researcher", "experiment-runner", "scientific-plotter", "paper-writer"}


def test_only_project_packages():
    assert {item.name for item in SKILLS.iterdir() if item.is_dir()} == EXPECTED


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_skill_metadata_and_links(name):
    path = SKILLS / name / "SKILL.md"
    markdown = path.read_text(encoding="utf-8")
    first, header, body = markdown.split("---", 2)
    assert first == ""
    assert f"name: {name}" in header.splitlines()
    assert re.search(r"(?m)^description:\s*\S.{0,349}$", header)
    assert "[TODO:" not in body
    links = re.findall(r"\]\((?:<([^>]+)>|([^\s()]+))\)", body)
    assert links
    for angled, ordinary in links:
        href = unquote(angled or ordinary).split("#", 1)[0]
        assert not re.match(r"^[A-Za-z]+:", href)
        resource = (path.parent / href).resolve()
        assert resource.is_relative_to(ROOT) and resource.is_file(), href
