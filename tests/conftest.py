"""Shared project-local work area for CSV comparison tests."""
from uuid import uuid4

import pytest

import protocol


@pytest.fixture
def comparison_dir(monkeypatch):
    # Keep project-relative input rules in force. Replacing experiment.ROOT
    # affects other command modules imported by the CLI during registration.
    folder = protocol.RUNS / "comparison-tests" / uuid4().hex
    folder.mkdir(parents=True)
    monkeypatch.setattr(protocol, "RUNS", folder/"runs")
    return folder
