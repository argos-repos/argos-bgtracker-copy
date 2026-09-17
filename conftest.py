"""Keep release tests offline; fixtures contain only synthetic code."""

import subprocess

import pytest
import requests


@pytest.fixture(autouse=True)
def offline_tools(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    original_run = subprocess.run

    def run(command, *args, **kwargs):
        if command and command[0] == "npx":
            raise FileNotFoundError("npx disabled in offline tests")
        return original_run(command, *args, **kwargs)

    def network_disabled(*args, **kwargs):
        raise AssertionError("Network access is forbidden in release tracker tests")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(requests, "get", network_disabled)
