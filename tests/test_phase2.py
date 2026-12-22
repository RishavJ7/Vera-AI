"""Phase 2 tests: Dr. Meera research_digest fact sheet, validator, cache, and fallback."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import composer
import config
from composer.facts import build_fact_sheet
from composer.llm import clear_cache
from composer.strategies import get_strategy
from composer.validator import validate_message

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "dataset"


def _load_meera_case():
    cat = json.loads((DATASET / "categories" / "dentists.json").read_text(encoding="utf-8"))
    merchants = json.loads((DATASET / "merchants_seed.json").read_text(encoding="utf-8"))["merchants"]
    meera = next(m for m in merchants if m["merchant_id"] == "m_001_drmeera_dentist_delhi")
    triggers = json.loads((DATASET / "triggers_seed.json").read_text(encoding="utf-8"))["triggers"]
    trg = next(t for t in triggers if t["id"] == "trg_001_research_digest_dentists")
    return cat, meera, trg


def test_fact_sheet_resolves_digest_item_and_blocks_internal_leaks():
    cat, meera, trg = _load_meera_case()
    fs = build_fact_sheet(cat, meera, trg)
    assert fs["merchant_public"]["salutation"] == "Dr. Meera"
    assert fs["resolved_digest_item"]["id"] == "d_2026W17_jida_fluoride"
    assert fs["resolved_digest_item"]["trial_n"] == 2100
    assert fs["resolved_digest_item"]["source"] == "JIDA Oct 2026, p.14"
    assert fs["merchant_private"]["customer_aggregate"]["high_risk_adult_count"] == 124
    assert fs["merchant_private"]["expired_offers_not_live"][0]["title"] == "Deep Cleaning @ ₹499"
    assert "d_2026W17_jida_fluoride" in fs["_meta"]["forbidden_ids"]


def test_fallback_research_digest_passes_validator():
    cat, meera, trg = _load_meera_case()
    with patch.object(config, "LLM_ENABLED", False):
        msg = composer.compose(cat, meera, trg, return_meta=True)
    assert msg["_meta"]["source"] == "fallback"
    assert msg["send_as"] == "vera"
    assert msg["cta"] == "open_ended"
    assert msg["suppression_key"] == "research:dentists:2026-W17"
    assert "Dr. Meera" in msg["body"]
    assert "Dr. Dr." not in msg["body"]
    assert "JIDA Oct 2026, p.14" in msg["body"]
    assert "2,100" in msg["body"] or "2100" in msg["body"]
    assert "124" in msg["body"]
    fs = build_fact_sheet(cat, meera, trg)
    strat = get_strategy("research_digest", "vera")
    errs = validate_message(msg["body"], msg["cta"], msg["rationale"], fs, strat)
    assert errs == [], f"Fallback failed validation: {errs}"


def test_validator_rejects_bad_outputs():
    cat, meera, trg = _load_meera_case()
    fs = build_fact_sheet(cat, meera, trg)
    strat = get_strategy("research_digest", "vera")

    # Hallucinated number + double Dr. + preamble + missing source + raw signal + URL
    bad = (
        "Dr. Dr. Meera, I hope you are well! A 9,876-patient study shows 77% improvement "
        "and your ctr_below_peer_median. Read https://example.com. Guaranteed cure!"
    )
    errs = validate_message(bad, "open_ended", "test", fs, strat)
    assert any("double_dr_prefix" in e for e in errs)
    assert any("preamble_detected" in e for e in errs)
    assert any("url_in_body" in e for e in errs)
    assert any("raw_signal_leaked" in e for e in errs)
    assert any("untraced_numbers" in e for e in errs)
    assert any("missing_source_citation" in e for e in errs)
    assert any("taboo_word" in e for e in errs)


def test_llm_retry_and_cache_behavior():
    clear_cache()
    cat, meera, trg = _load_meera_case()
    calls = []

    def fake_complete(sys_p, usr_p, **kwargs):
        calls.append(usr_p)
        if len(calls) == 1:
            return json.dumps({
                "body": "Dr. Meera, hope you are well! A 9999-patient trial ran. Want details?",
                "cta": "open_ended",
                "rationale": "bad first try",
            })
        return json.dumps({
            "body": "Dr. Meera, JIDA Oct 2026, p.14 reports a 2,100-patient trial where 3-month fluoride varnish recall cut caries recurrence 38% more than 6-month recall in high-risk adults — relevant to your 124 high-risk adult patients. Low-risk patients showed no added effect. Want me to pull the summary and draft a patient WhatsApp note?",
            "cta": "open_ended",
            "rationale": "Cites JIDA Oct 2026, p.14 and ties trial data to Dr. Meera's 124 high-risk adult patients.",
        })

    with patch("composer.complete_cached", side_effect=fake_complete):
        msg = composer.compose(cat, meera, trg, return_meta=True)
    assert len(calls) == 2
    assert msg["_meta"]["source"] == "llm"
    assert "PREVIOUS ATTEMPT FAILED VALIDATION" in calls[1]
    assert "JIDA Oct 2026, p.14" in msg["body"]


def test_llm_double_failure_falls_back():
    cat, meera, trg = _load_meera_case()

    def always_bad(sys_p, usr_p, **kwargs):
        return json.dumps({
            "body": "Dr. Meera, guaranteed 9999% miracle! https://evil.test",
            "cta": "open_ended",
            "rationale": "always bad",
        })

    with patch("composer.complete_cached", side_effect=always_bad):
        msg = composer.compose(cat, meera, trg, return_meta=True)
    assert msg["_meta"]["source"] == "fallback"
    assert "JIDA Oct 2026, p.14" in msg["body"]
