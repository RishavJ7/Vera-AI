"""Phase 3 tests: all 26 trigger kinds, placeholders, cross-category traps, and unknown kinds."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import composer
import config
from composer.facts import build_fact_sheet
from composer.strategies import STRATEGIES, get_strategy
from composer.validator import validate_message

ROOT = Path(__file__).resolve().parent.parent
EXPANDED = ROOT / "expanded"


def _load_expanded():
    cats = {
        p.stem: json.loads(p.read_text(encoding="utf-8"))
        for p in (EXPANDED / "categories").glob("*.json")
    }
    merchants = {
        json.loads(p.read_text(encoding="utf-8"))["merchant_id"]: json.loads(p.read_text(encoding="utf-8"))
        for p in (EXPANDED / "merchants").glob("*.json")
    }
    customers = {
        json.loads(p.read_text(encoding="utf-8"))["customer_id"]: json.loads(p.read_text(encoding="utf-8"))
        for p in (EXPANDED / "customers").glob("*.json")
    }
    triggers = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted((EXPANDED / "triggers").glob("*.json"))
    ]
    return cats, merchants, customers, triggers


def test_every_expanded_trigger_kind_has_strategy_and_valid_fallback():
    cats, merchants, customers, triggers = _load_expanded()
    seen_kinds = {t["kind"] for t in triggers}
    assert len(seen_kinds) == 26
    assert seen_kinds.issubset(STRATEGIES.keys())

    with patch.object(config, "LLM_ENABLED", False):
        failures = []
        for t in triggers:
            m = merchants[t["merchant_id"]]
            c = cats[m["category_slug"]]
            cust = customers.get(t["customer_id"]) if t.get("scope") == "customer" and t.get("customer_id") else None
            msg = composer.compose(c, m, t, cust)
            fs = build_fact_sheet(c, m, t, cust)
            strat = get_strategy(t["kind"], msg["send_as"])
            errs = validate_message(msg["body"], msg["cta"], msg["rationale"], fs, strat)
            if errs:
                failures.append((t["id"], t["kind"], errs, msg["body"]))
        assert failures == [], f"Fallback validation failures: {failures[:5]}"


def test_unknown_trigger_kind_uses_generic_fallback():
    cats, merchants, customers, _ = _load_expanded()
    meera = merchants["m_001_drmeera_dentist_delhi"]
    trg = {
        "id": "trg_future_new_kind",
        "scope": "merchant",
        "kind": "monsoon_power_outage_alert",
        "source": "external",
        "merchant_id": meera["merchant_id"],
        "customer_id": None,
        "payload": {"placeholder": True},
        "urgency": 3,
        "suppression_key": "future:1",
    }
    with patch.object(config, "LLM_ENABLED", False):
        msg = composer.compose(cats["dentists"], meera, trg, return_meta=True)
    assert msg["_meta"]["strategy"] == "generic_merchant"
    assert "placeholder" not in msg["body"].lower()
    assert "Dr. Meera" in msg["body"]


def test_ipl_saturday_gives_contrarian_delivery_advice_without_case_study_copy():
    cats, merchants, _, triggers = _load_expanded()
    ipl = next(t for t in triggers if t["kind"] == "ipl_match_today")
    m = merchants[ipl["merchant_id"]]
    with patch.object(config, "LLM_ENABLED", False):
        msg = composer.compose(cats[m["category_slug"]], m, ipl)
    assert "delivery" in msg["body"].lower()
    assert "DC vs MI" in msg["body"]
    assert "12%" not in msg["body"]  # case-study number not leaked


def test_seasonal_dip_advises_retention_not_ads():
    cats, merchants, _, triggers = _load_expanded()
    sd = next(t for t in triggers if t["kind"] == "seasonal_perf_dip")
    m = merchants[sd["merchant_id"]]
    with patch.object(config, "LLM_ENABLED", False):
        msg = composer.compose(cats[m["category_slug"]], m, sd)
    assert "245" in msg["body"]
    assert "expected" in msg["body"].lower()
    assert "acquisition" in msg["body"].lower() or "retention" in msg["body"].lower()


def test_supply_alert_does_not_invent_affected_count():
    cats, merchants, _, triggers = _load_expanded()
    sa = next(t for t in triggers if t["kind"] == "supply_alert")
    m = merchants[sa["merchant_id"]]
    with patch.object(config, "LLM_ENABLED", False):
        msg = composer.compose(cats[m["category_slug"]], m, sa)
    assert "AT2024-1102" in msg["body"]
    assert "AT2024-1108" in msg["body"]
    assert "CDSCO" in msg["body"]
    assert "22 " not in msg["body"]  # case-study hallucinated count not present
    assert "240" in msg["body"]


def test_priya_recall_uses_exact_slots_and_hi_en_mix():
    cats, merchants, customers, triggers = _load_expanded()
    rec = next(t for t in triggers if t["id"] == "trg_003_recall_due_priya")
    m = merchants[rec["merchant_id"]]
    cust = customers[rec["customer_id"]]
    with patch.object(config, "LLM_ENABLED", False):
        msg = composer.compose(cats[m["category_slug"]], m, rec, cust)
    assert msg["send_as"] == "merchant_on_behalf"
    assert "Wed 5 Nov, 6pm" in msg["body"]
    assert "Thu 6 Nov, 5pm" in msg["body"]
    assert "Dental Cleaning @ ₹299" in msg["body"]
