"""The vault's tests must not depend on the Claude session that runs them.

The scripts read the calling session from the environment (its context decides
whether a slow suite is held, whether a continuation is refused, whether a
relay session marks the cut). A test that wants a session sets it explicitly.
"""
import pytest


@pytest.fixture(autouse=True)
def _no_host_session(monkeypatch):
    for name in ("CLAUDE_CODE_SESSION_ID", "KURAKA_RELEVO", "CLAUDECODE"):
        monkeypatch.delenv(name, raising=False)
