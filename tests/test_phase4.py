"""Phase 4 tests: auto-reply x4 across conv IDs, intent switch, hostile/opt-out, off-topic, customer booking, language switch, turn 5 close."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import bot

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "dataset"


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(bot.config, "LLM_ENABLED", False)
    bot.STATE.teardown()
    cats = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (DATASET / "categories").glob("*.json")}
    for slug, cat in cats.items():
        bot.STATE.upsert_context("category", slug, 1, cat)
    merchants = json.loads((DATASET / "merchants_seed.json").read_text(encoding="utf-8"))["merchants"]
    for m in merchants:
        bot.STATE.upsert_context("merchant", m["merchant_id"], 1, m)
    customers = json.loads((DATASET / "customers_seed.json").read_text(encoding="utf-8"))["customers"]
    for c in customers:
        bot.STATE.upsert_context("customer", c["customer_id"], 1, c)
    triggers = json.loads((DATASET / "triggers_seed.json").read_text(encoding="utf-8"))["triggers"]
    for t in triggers:
        bot.STATE.upsert_context("trigger", t["id"], 1, t)
    return TestClient(bot.app)


def _reply(client, conv_id, merchant_id, message, turn=2, from_role="merchant", customer_id=None):
    return client.post(
        "/v1/reply",
        json={
            "conversation_id": conv_id,
            "merchant_id": merchant_id,
            "customer_id": customer_id,
            "from_role": from_role,
            "message": message,
            "received_at": "2026-12-22T12:00:00Z",
            "turn_number": turn,
        },
    ).json()


def test_auto_reply_x4_across_different_conversation_ids(client):
    mid = "m_001_drmeera_dentist_delhi"
    canned = "Thank you for contacting us! Our team will respond shortly."
    r1 = _reply(client, "conv_auto_1", mid, canned, turn=2)
    assert r1["action"] == "send"
    assert "auto-reply" in r1["body"].lower() or "owner" in r1["rationale"].lower()

    r2 = _reply(client, "conv_auto_2", mid, canned, turn=3)
    assert r2["action"] == "wait"
    assert r2["wait_seconds"] == 86400

    r3 = _reply(client, "conv_auto_3", mid, canned, turn=4)
    assert r3["action"] == "end"

    r4 = _reply(client, "conv_auto_4", mid, canned, turn=5)
    assert r4["action"] == "end"


def test_repeated_non_canned_text_counts_as_auto_reply(client):
    mid = "m_003_studio11_salon_hyderabad"
    weird = "Namaste from Studio11 automated desk Desk 9."
    # 1st occurrence is normal; 2nd identical occurrence triggers auto-reply #1 (send), 3rd -> wait 86400, 4th -> end.
    _reply(client, "c_r1", mid, weird, turn=2)
    r2 = _reply(client, "c_r2", mid, weird, turn=3)
    assert r2["action"] == "send"
    r3 = _reply(client, "c_r3", mid, weird, turn=4)
    assert r3["action"] == "wait" and r3["wait_seconds"] == 86400
    r4 = _reply(client, "c_r4", mid, weird, turn=5)
    assert r4["action"] == "end"


def test_intent_transition_acts_now_without_qualifying(client):
    mid = "m_001_drmeera_dentist_delhi"
    for phrase in ("Ok lets do it. Whats next?", "haan kar do", "I want to join"):
        r = _reply(client, "conv_unknown_intent", mid, phrase, turn=2)
        assert r["action"] == "send"
        low = r["body"].lower()
        assert any(w in low for w in ("draft", "here", "next", "confirm")), r["body"]
        for banned in ("would you", "do you", "can you tell", "what if", "how about"):
            assert banned not in low, f"Found banned qualifying phrase '{banned}' in {r['body']}"


def test_hostile_and_hindi_opt_out_suppresses_merchant(client):
    mid = "m_001_drmeera_dentist_delhi"
    r = _reply(client, "conv_hostile", mid, "Stop messaging me. This is useless spam.", turn=2)
    assert r["action"] == "end"
    assert bot.STATE.is_merchant_opted_out(mid)

    # Subsequent tick must NOT message opted-out merchant.
    tick_res = client.post("/v1/tick", json={"now": "2026-12-22T12:10:00Z", "available_triggers": ["trg_001_research_digest_dentists"]}).json()
    assert tick_res["actions"] == []

    mid2 = "m_002_bharat_dentist_mumbai"
    r2 = _reply(client, "conv_hi_optout", mid2, "Message mat bhejo, nahi chahiye", turn=2)
    assert r2["action"] == "end"
    assert bot.STATE.is_merchant_opted_out(mid2)


def test_off_topic_declines_and_returns_to_topic(client):
    mid = "m_001_drmeera_dentist_delhi"
    # Seed a prior outbound so we have an original topic.
    bot.STATE.record_outbound("conv_topic", mid, "Dr. Meera, JIDA note...", trigger_id="trg_001_research_digest_dentists", trigger_kind="research_digest", topic_summary="research digest")
    r = _reply(client, "conv_topic", mid, "Btw can you also help me file my GST this month?", turn=2)
    assert r["action"] == "send"
    assert "gst" in r["body"].lower()
    assert "research digest" in r["body"].lower()


def test_busy_later_and_question_grounding_and_turn_5_close(client):
    mid = "m_001_drmeera_dentist_delhi"
    r_wait = _reply(client, "conv_busy", mid, "I am busy right now, ping me later", turn=2)
    assert r_wait["action"] == "wait"

    r_q = _reply(client, "conv_q", mid, "What are my current views and CTR?", turn=2)
    assert r_q["action"] == "send"
    assert "2410" in r_q["body"]
    assert "2.1%" in r_q["body"]

    r_unk = _reply(client, "conv_unk", mid, "What is my electricity bill amount?", turn=2)
    assert r_unk["action"] == "send"
    assert "don't have" in r_unk["body"].lower()

    r_t5 = _reply(client, "conv_t5", mid, "Interesting update", turn=5)
    assert r_t5["action"] == "end"


def test_customer_slot_booking_confirms_exact_slot(client):
    mid = "m_001_drmeera_dentist_delhi"
    cid = "c_001_priya_for_m001"
    slots = [
        {"iso": "2026-11-05T18:00:00+05:30", "label": "Wed 5 Nov, 6pm"},
        {"iso": "2026-11-06T17:00:00+05:30", "label": "Thu 6 Nov, 5pm"},
    ]
    bot.STATE.record_outbound(
        "conv_priya_slot",
        mid,
        "Hi Priya...",
        customer_id=cid,
        trigger_id="trg_003_recall_due_priya",
        trigger_kind="recall_due",
        send_as="merchant_on_behalf",
        slots=slots,
    )
    r = _reply(client, "conv_priya_slot", mid, "2", turn=2, from_role="customer", customer_id=cid)
    assert r["action"] == "send"
    assert "Thu 6 Nov, 5pm" in r["body"]
    assert "Priya" in r["body"]
