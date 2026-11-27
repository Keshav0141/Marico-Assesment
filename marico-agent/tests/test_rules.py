"""Deterministic tests of the hard business rules (no LLM, no API key needed)."""
import pytest

import agent.store as store_mod
from agent import logic
from agent.session import CallSession
from agent.store import load_store


@pytest.fixture(autouse=True)
def tmp_outputs(tmp_path, monkeypatch):
    monkeypatch.setattr(store_mod, "OUTPUTS", tmp_path)


@pytest.fixture
def s():
    sess = CallSession(load_store(), "R039")   # Sharma ji, distributor D003
    sess.run_tool("verify_identity", {"status": "confirmed"})
    return sess


def test_privacy_gate_before_identity():
    sess = CallSession(load_store(), "R039")
    assert sess.run_tool("get_account_context", {})["error"] == "IDENTITY_NOT_CONFIRMED"
    assert sess.run_tool("set_order_line", {"sku_id": "P003", "quantity": 5})["error"] == "IDENTITY_NOT_CONFIRMED"
    r = sess.run_tool("verify_identity", {"status": "wrong_person"})
    assert "do NOT reveal" in r["instruction"]
    assert sess.run_tool("get_account_context", {})["ok"] is False


def test_account_context_matches_brief_example(s):
    ctx = s.run_tool("get_account_context", {})
    hist = {h["sku"]: h for h in ctx["history"]}
    assert hist["P003"]["last_qty"] == 12 and hist["P002"]["last_qty"] == 8
    assert ctx["cross_sell"]["sku"] == "P006"


def test_quantity_change_replaces_not_adds(s):            # CS04
    s.run_tool("set_order_line", {"sku_id": "P003", "quantity": 10, "spoken_unit": "piece"})
    s.run_tool("set_order_line", {"sku_id": "P003", "quantity": 15, "spoken_unit": "piece"})
    assert s.order_view()["lines"][0]["quantity"] == 15


def test_box_is_never_guessed(s):                        # CS07
    r = s.run_tool("set_order_line", {"sku_id": "P003", "quantity": 2, "spoken_unit": "box"})
    assert r["error"] == "NEEDS_CLARIFICATION" and not s.lines


def test_dozen_and_litre_conversion(s):
    assert s.run_tool("set_order_line", {"sku_id": "P002", "quantity": 1, "spoken_unit": "dozen"})["line"]["quantity"] == 12
    assert s.run_tool("set_order_line", {"sku_id": "P006", "quantity": 10, "spoken_unit": "litre"})["line"]["quantity"] == 10
    assert s.run_tool("set_order_line", {"sku_id": "P007", "quantity": 10, "spoken_unit": "litre"})["line"]["quantity"] == 2
    assert s.run_tool("set_order_line", {"sku_id": "P003", "quantity": 1.3, "spoken_unit": "litre"})["error"] == "NEEDS_CLARIFICATION"


def test_out_of_stock_rejected_with_alternative():      # CS03
    sess = CallSession(load_store(), "R001".replace("1", "4"))  # R004 -> D001, where P012 is out of stock
    assert sess.distributor_id == "D001"
    sess.run_tool("verify_identity", {"status": "confirmed"})
    r = sess.run_tool("set_order_line", {"sku_id": "P012", "quantity": 3, "spoken_unit": "pack"})
    assert r["error"] == "OUT_OF_STOCK" and r["alternatives"] and not sess.lines


def test_stock_cap(s):                                  # CS13
    units, _ = s.store.stock("D003", "P001")
    r = s.run_tool("set_order_line", {"sku_id": "P001", "quantity": units + 5, "spoken_unit": "piece"})
    assert r["error"] == "EXCEEDS_STOCK" and r["available_units"] == units


def test_unusually_large_needs_reconfirm(s):            # CS18-style mishearing
    r = s.run_tool("set_order_line", {"sku_id": "P003", "quantity": 80, "spoken_unit": "piece"})
    assert r["error"] == "UNUSUALLY_LARGE"
    r = s.run_tool("set_order_line", {"sku_id": "P003", "quantity": 80, "spoken_unit": "piece", "confirm_large": True})
    assert r["ok"]


def test_readback_required_and_invalidated_by_change(s):  # CS17
    s.run_tool("set_order_line", {"sku_id": "P003", "quantity": 15, "spoken_unit": "piece"})
    assert s.run_tool("confirm_order", {"retailer_confirmation_quote": "haan"})["error"] == "READ_BACK_REQUIRED"
    s.run_tool("read_back_order", {})
    s.run_tool("set_order_line", {"sku_id": "P002", "quantity": 10, "spoken_unit": "piece"})
    assert s.run_tool("confirm_order", {"retailer_confirmation_quote": "haan"})["error"] == "READ_BACK_REQUIRED"
    s.run_tool("read_back_order", {})
    assert s.run_tool("confirm_order", {"retailer_confirmation_quote": "haan"})["error"] == "WAIT_FOR_RETAILER"
    s.turn += 1                                   # the retailer answers in their own turn
    r = s.run_tool("confirm_order", {"retailer_confirmation_quote": "haan confirm kar dijiye"})
    assert r["ok"]
    rec = s.order_record
    assert rec["retailer_id"] == "R039" and rec["distributor_id"] == "D003"
    assert rec["order_value_inr"] == 15 * 193 + 10 * 82
    assert s.run_tool("set_order_line", {"sku_id": "P001", "quantity": 1})["error"] == "ORDER_ALREADY_CONFIRMED"


def test_no_discount_tool_exists():                     # CS08
    from agent.session import TOOLS
    assert not any("discount" in t["name"] for t in TOOLS)


def test_call_list_excludes_dnc():
    cl = logic.call_list(load_store())
    dnc = [c["retailer_id"] for c in cl if c["do_not_call"]]
    assert set(dnc) == {"R001", "R025", "R082"}
    assert all(c["priority_score"] == 0 for c in cl if c["do_not_call"])


def test_end_call_requires_confirmed_order_for_order_outcome(s):
    assert s.run_tool("end_call", {"outcome": "order_placed", "summary": "x"})["ok"] is False


def test_speech_cleanup_brands_and_gender():
    from agent.llm import clean_speech
    assert clean_speech("मैं मारico से बोल रहा हूँ") == "मैं Marico से बोल रही हूँ"
    assert clean_speech("मैं मैरिको से, पैराशूट और सफ़ोला भेज सकता हूँ") == "मैं Marico से, Parachute और Saffola भेज सकती हूँ"
    assert clean_speech("நான் மாரிகோவில் இருந்து") == "நான் மாரிகோவில் இருந்து"   # no half-Latin words
    assert clean_speech("Calling from Marico about Parachute 500 ml.") == "Calling from Marico about Parachute 500 ml."
    assert clean_speech("अभी पैrachut coconut oil") == "अभी Parachute coconut oil"   # half-Latin brand
    assert clean_speech("ชर्मा जी, धन्यवाद।") == "जी, धन्यवाद।"   # a stray Thai letter: drop the garbled word
    assert clean_speech("شर्मा जी, आपका आर्डर पक्का हो गया है") == "जी, आपका आर्डर पक्का हो गया है"   # or Arabic
    assert clean_speech("অর্ডার ଅର୍ଡର ఆర్డర్ ఆർഡർ") == "অর্ডার ଅର୍ଡର ఆర్డర్ ఆർഡർ"   # Indian scripts are kept
