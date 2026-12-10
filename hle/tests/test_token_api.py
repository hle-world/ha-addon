"""The agent token is stored 0600, never returned unmasked, option wins."""

from __future__ import annotations

import json
import os
import stat

import pytest
from fastapi.testclient import TestClient

from panel import config
from panel import main

INGRESS = (main.INGRESS_PROXY_IP, 50000)
TOKEN = "hle_1234567890abcdef1234567890abcdef"


@pytest.fixture(autouse=True)
def _data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "hle_config.json")
    monkeypatch.setattr(config, "OPTIONS_FILE", tmp_path / "options.json")
    monkeypatch.setattr(config, "AGENT_LOG", tmp_path / "logs" / "agent.log")
    monkeypatch.setattr(config, "RESTART_SENTINEL", tmp_path / "restart_needed")
    monkeypatch.delenv("HLE_AGENT_TOKEN", raising=False)
    monkeypatch.setattr(main.ha_proxy, "find_config", lambda: None)
    return tmp_path


def test_saved_token_is_0600_and_masked(_data_dir) -> None:
    client = TestClient(main.app, client=INGRESS)

    resp = client.post("/api/token", json={"token": TOKEN})
    assert resp.status_code == 200

    path = _data_dir / "hle_config.json"
    assert json.loads(path.read_text())["agent_token"] == TOKEN
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600

    state = client.get("/api/state").json()
    assert state["token_set"] is True
    assert TOKEN not in json.dumps(state)
    assert state["token_masked"] == TOKEN[:5] + "…" + TOKEN[-4:]


def test_option_token_wins_over_saved(_data_dir, monkeypatch) -> None:
    monkeypatch.setenv("HLE_AGENT_TOKEN", "hlea_optiontoken1234567890")
    config.save_token("hle_savedtoken1234567890")

    assert config.effective_token() == "hlea_optiontoken1234567890"


def test_state_reports_option_token(_data_dir, monkeypatch) -> None:
    monkeypatch.setenv("HLE_AGENT_TOKEN", "hlea_optiontoken1234567890")
    client = TestClient(main.app, client=INGRESS)

    state = client.get("/api/state").json()
    assert state["token_set"] is True
    assert state["option_token"] is True


def test_delete_clears_saved_token(_data_dir) -> None:
    config.save_token(TOKEN)
    client = TestClient(main.app, client=INGRESS)

    resp = client.delete("/api/token")

    assert resp.status_code == 200
    assert resp.json()["token_set"] is False
    assert config.saved_token() == ""


def test_empty_token_is_rejected(_data_dir) -> None:
    client = TestClient(main.app, client=INGRESS)

    resp = client.post("/api/token", json={"token": "   "})

    assert resp.status_code == 422
