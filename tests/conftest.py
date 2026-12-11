import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))  # repo root

_RELEASE_CONTEXT = (
    "FETTLE_STATE_DIR",
    "FETTLE_POLICY_CAPSULE",
    "FETTLE_ASSESSMENT_ID",
    "FETTLE_ASSESSMENT_NONCE",
)


def pytest_configure():
    """Keep release context out of environment snapshots made during collection."""
    for name in _RELEASE_CONTEXT:
        os.environ.pop(name, None)


@pytest.fixture(autouse=True)
def isolate_fettle_state(tmp_path_factory, monkeypatch):
    """Keep every test away from the user's process-global Fettle state."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path_factory.mktemp("xdg-state")))
    monkeypatch.delenv("FETTLE_STATE_DIR", raising=False)
    monkeypatch.delenv("FETTLE_POLICY_CAPSULE", raising=False)
    monkeypatch.delenv("FETTLE_ASSESSMENT_ID", raising=False)
    monkeypatch.delenv("FETTLE_ASSESSMENT_NONCE", raising=False)
