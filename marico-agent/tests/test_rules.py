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
    sess = CallSession(load_store(), "R039")   # Anand Stores, Patna, distributor D004
    sess.run_tool("verify_identity", {"status": "confirmed"})
    return sess


def test_privacy_gate_before_identity():
    sess = CallSession(load_store(), "R039")
    assert sess.run_tool("get_account_context", {})["error"] == "IDENTITY_NOT_CONFIRMED"
    assert sess.run_tool("set_order_line", {"sku_id": "P003", "quantity": 5})["error"] == "IDENTITY_NOT_CONFIRMED"
    r = sess.run_tool("verify_identity", {"status": "wrong_person"})
    assert "do NOT reveal" in r["instruction"]
    assert sess.run_tool("get_account_context", {})["ok"] is False


@pytest.mark.parametrize("words", ["Main Anand ke beta hoon, papa ka shop sambhal raha hoon",
                                   "Main unki wife hoon", "Malik abhi dukaan pe nahi hain", "I'm his son, I just work here"])
def test_not_owner_cannot_be_confirmed(words):           # CS15: privacy enforced in code
    from agent.llm import not_owner_words
    sess = CallSession(load_store(), "R039")
    sess.not_owner_said = not_owner_words(words)
    assert sess.not_owner_said, words
    r = sess.run_tool("verify_identity", {"status": "confirmed"})
    assert r["error"] == "SPEAKER_SAID_NOT_OWNER" and sess.identity != "confirmed"
    assert sess.run_tool("get_account_context", {})["error"] == "IDENTITY_NOT_CONFIRMED"


@pytest.mark.parametrize("words", ["Haan ji, main hi malik hoon", "haan beta bolo, main Anand Stores se", "Yes, I own this shop"])
def test_owner_phrases_are_not_blocked(words):
    from agent.llm import not_owner_words
    assert not_owner_words(words) is None, words


@pytest.mark.parametrize("words,sku,blocked", [
    ("500 ml ke 15 aur 200 ml ke 10 de dijiye.", "P009", True),   # seen live: ml order written as oats 500 g
    ("500 ml ke 15 aur 200 ml ke 10 de dijiye.", "P001", False),
    ("Haan, 10 litre bhej dena.", "P006", False),                  # litres of a 1-litre pack are fine
    ("oats 12 kar do aur 200 ml ke 10", "P010", False),            # product named: trust the choice
    ("2 kg wala bhej do", "P003", True),
    ("15 bhej do", "P009", False),                                 # no size said: nothing to check
])
def test_size_mismatch_blocks_wrong_item(words, sku, blocked):
    sess = CallSession(load_store(), "R039")
    sess.run_tool("verify_identity", {"status": "confirmed"})
    sess.retailer_text = words
    r = sess.run_tool("set_order_line", {"sku_id": sku, "quantity": 10})
    assert (r.get("error") == "SIZE_MISMATCH") is blocked, r


def test_account_context_matches_brief_example(s):
    ctx = s.run_tool("get_account_context", {})
    hist = {h["sku"]: h for h in ctx["history"]}
    assert hist["P001"]["last_qty"] == 16 and hist["P002"]["last_qty"] == 8   # Parachute 500 ml / 200 ml
    assert ctx["cross_sell"]["sku"] == "P006"


def test_quantity_change_replaces_not_adds(s):            # CS04
    s.run_tool("set_order_line", {"sku_id": "P001", "quantity": 10, "spoken_unit": "piece"})
    s.run_tool("set_order_line", {"sku_id": "P001", "quantity": 15, "spoken_unit": "piece"})
    assert s.order_view()["lines"][0]["quantity"] == 15


def test_box_is_never_guessed(s):                        # CS07
    r = s.run_tool("set_order_line", {"sku_id": "P001", "quantity": 2, "spoken_unit": "box"})
    assert r["error"] == "NEEDS_CLARIFICATION" and not s.lines


def test_dozen_and_litre_conversion(s):
    assert s.run_tool("set_order_line", {"sku_id": "P002", "quantity": 1, "spoken_unit": "dozen"})["line"]["quantity"] == 12
    assert s.run_tool("set_order_line", {"sku_id": "P006", "quantity": 10, "spoken_unit": "litre"})["line"]["quantity"] == 10  # README: 10 litres = 10 units
    assert s.run_tool("set_order_line", {"sku_id": "P007", "quantity": 10, "spoken_unit": "litre"})["line"]["quantity"] == 2
    assert s.run_tool("set_order_line", {"sku_id": "P001", "quantity": 1.3, "spoken_unit": "litre"})["error"] == "NEEDS_CLARIFICATION"


def test_out_of_stock_rejected_with_alternative():      # CS03: Livon Serum 100 ml has zero stock at D001
    sess = CallSession(load_store(), "R001".replace("1", "4"))  # R004 -> D001, where P012 is out of stock
    assert sess.distributor_id == "D001"
    sess.run_tool("verify_identity", {"status": "confirmed"})
    r = sess.run_tool("set_order_line", {"sku_id": "P012", "quantity": 3, "spoken_unit": "pack"})
    assert r["error"] == "OUT_OF_STOCK" and r["alternatives"] and not sess.lines


def test_stock_cap(s):                                  # CS13
    units, _ = s.store.stock("D004", "P002")          # Parachute 200 ml: 19 at D004
    r = s.run_tool("set_order_line", {"sku_id": "P002", "quantity": units + 5, "spoken_unit": "piece"})
    assert r["error"] == "EXCEEDS_STOCK" and r["available_units"] == units


def test_unusually_large_needs_reconfirm(s):            # CS18-style mishearing
    r = s.run_tool("set_order_line", {"sku_id": "P001", "quantity": 80, "spoken_unit": "piece"})
    assert r["error"] == "UNUSUALLY_LARGE"
    r = s.run_tool("set_order_line", {"sku_id": "P001", "quantity": 80, "spoken_unit": "piece", "confirm_large": True})
    assert r["ok"]


def test_readback_required_and_invalidated_by_change(s):  # CS17
    s.run_tool("set_order_line", {"sku_id": "P001", "quantity": 15, "spoken_unit": "piece"})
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
    assert rec["retailer_id"] == "R039" and rec["distributor_id"] == "D004"
    assert rec["order_value_inr"] == 15 * 176 + 10 * 84          # Distributor_Billing_Price_INR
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


def test_official_workbook_is_used():
    st = load_store()
    assert st.product_label("P001") == "Parachute Coconut Oil 500 ml" and st.product_label("P006") == "Saffola Gold 1 litre"
    assert len(st.history) == 1000 and len(st.retailers) == 100
    assert st.retailer("R059")["Salutation"] == "Sharma ji" and st.retailer("R039")["Salutation"] == ""
