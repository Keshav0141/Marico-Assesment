"""End-to-end plumbing through the real Agent loop + server, with the scripted fake client."""
import os

import pytest
from fastapi.testclient import TestClient

import agent.store as store_mod


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(store_mod, "OUTPUTS", tmp_path)
    monkeypatch.setenv("MARICO_FAKE_LLM", "1")


def test_sharma_call_end_to_end():
    import server
    c = TestClient(server.app)
    assert c.post("/api/calls", json={"retailer_id": "R001"}).status_code == 409   # DNC blocked
    r = c.post("/api/calls", json={"retailer_id": "R039"}).json()
    cid = r["call_id"]
    assert "Anand Stores" in r["agent_text"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "Haan bataiye. Parachute ka stock thoda kam hai."}).json()
    assert r["state"]["identity"] == "confirmed" and "16" in r["agent_text"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "500 ml ke 15 aur 200 ml ke 10 de dijiye."}).json()
    assert {l["sku_id"]: l["quantity"] for l in r["state"]["order"]["lines"]} == {"P001": 15, "P002": 10}
    r = c.post(f"/api/calls/{cid}/say", json={"text": "Haan, 10 litre bhej dena."}).json()
    assert r["state"]["order"]["read_back_current"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "Haan, confirm kar dijiye."}).json()
    rec = r["state"]["order_record"]
    assert rec["confirmation_status"] == "CONFIRMED_BY_RETAILER" and r["state"]["ended"]
    assert rec["order_value_inr"] == 15 * 176 + 10 * 84 + 10 * 168
    log = c.post(f"/api/calls/{cid}/hangup").json()["call_log"]
    assert log["outcome"] == "order_placed" and log["order_id"] == rec["order_id"]
