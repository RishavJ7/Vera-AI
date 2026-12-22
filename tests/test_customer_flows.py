"""Dedicated customer-facing flow tests (since judge_simulator full_evaluation skips customers)."""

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
    for p in (DATASET / "categories").glob("*.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        bot.STATE.upsert_context("category", d["slug"], 1, d)
    for m in json.loads((DATASET / "merchants_seed.json").read_text(encoding="utf-8"))["merchants"]:
        bot.STATE.upsert_context("merchant", m["merchant_id"], 1, m)
    for c in json.loads((DATASET / "customers_seed.json").read_text(encoding="utf-8"))["customers"]:
        bot.STATE.upsert_context("customer", c["customer_id"], 1, c)
    for t in json.loads((DATASET / "triggers_seed.json").read_text(encoding="utf-8"))["triggers"]:
        bot.STATE.upsert_context("trigger", t["id"], 1, t)
    return TestClient(bot.app)


def test_all_seed_customer_triggers_privacy_and_slots(client):
    customer_trgs = [
        "trg_003_recall_due_priya",
        "trg_007_bridal_followup_kavya",
        "trg_015_winback_rashmi",
        "trg_017_kids_yoga_trial_followup_karthik",
        "trg_019_chronic_refill_grandfather",
    ]
    res = client.post("/v1/tick", json={"now": "2026-12-22T12:00:00Z", "available_triggers": customer_trgs}).json()
    actions = res["actions"]
    # All 5 belong to different merchants, so all 5 fire in one tick!
    assert len(actions) == 5
    by_trg = {a["trigger_id"]: a for a in actions}

    for tid, a in by_trg.items():
        assert a["send_as"] == "merchant_on_behalf"
        low = a["body"].lower()
        for priv in ("ctr", "peer median", "views", "leads", "directions", "retention", "churn"):
            assert priv not in low, f"{tid} leaked private metric '{priv}': {a['body']}"

    # Priya: exact slots + hi-en mix + live offer
    priya = by_trg["trg_003_recall_due_priya"]
    assert "Wed 5 Nov, 6pm" in priya["body"] and "Thu 6 Nov, 5pm" in priya["body"]
    assert "Dental Cleaning @ ₹299" in priya["body"]

    # Kavya: wedding date + exact countdown 196 days (not recomputed)
    kavya = by_trg["trg_007_bridal_followup_kavya"]
    assert "196" in kavya["body"] and "2026-11-08" in kavya["body"]

    # Rashmi: zero-shame + exact 57 days + active offer
    rashmi = by_trg["trg_015_winback_rashmi"]
    assert "57" in rashmi["body"] and "3 FREE Trial Classes" in rashmi["body"]

    # Karthik Jr: addressed to parent Sumitra + exact slot
    karthik = by_trg["trg_017_kids_yoga_trial_followup_karthik"]
    assert "Sumitra" in karthik["body"] and "Sat 3 May, 8am" in karthik["body"]

    # Mr. Sharma: molecule list + run-out date + Namaste
    sharma = by_trg["trg_019_chronic_refill_grandfather"]
    for mol in ("metformin", "atorvastatin", "telmisartan"):
        assert mol in sharma["body"].lower()
    assert "2026-04-28" in sharma["body"]
    assert "namaste" in sharma["body"].lower()
