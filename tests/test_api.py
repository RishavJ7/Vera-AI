"""Phase 1 tests: API contract, context store, tick rules, and teardown."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import bot

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "dataset"


def _load_seed():
    cats = {}
    for p in (DATASET / "categories").glob("*.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        cats[d["slug"]] = d
    merchants = {
        m["merchant_id"]: m
        for m in json.loads((DATASET / "merchants_seed.json").read_text(encoding="utf-8"))["merchants"]
    }
    customers = {
        c["customer_id"]: c
        for c in json.loads((DATASET / "customers_seed.json").read_text(encoding="utf-8"))["customers"]
    }
    triggers = {
        t["id"]: t
        for t in json.loads((DATASET / "triggers_seed.json").read_text(encoding="utf-8"))["triggers"]
    }
    return cats, merchants, customers, triggers


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(bot.config, "LLM_ENABLED", False)
    bot.STATE.teardown()
    return TestClient(bot.app)


def _push(client: TestClient, scope: str, cid: str, version: int, payload: dict):
    return client.post(
        "/v1/context",
        json={
            "scope": scope,
            "context_id": cid,
            "version": version,
            "payload": payload,
            "delivered_at": "2026-04-26T10:00:00Z",
        },
    )


def test_healthz_and_metadata(client: TestClient):
    r = client.get("/v1/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert isinstance(body["uptime_seconds"], int)
    assert body["contexts_loaded"] == {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}

    m = client.get("/v1/metadata")
    assert m.status_code == 200
    md = m.json()
    for field in ("team_name", "team_members", "model", "approach", "contact_email", "version", "submitted_at"):
        assert field in md


def test_context_versioning_and_invalid_scope(client: TestClient):
    cats, merchants, _, _ = _load_seed()
    assert _push(client, "bad_scope", "x", 1, {}).status_code == 400

    r1 = _push(client, "category", "dentists", 1, cats["dentists"])
    assert r1.status_code == 200
    assert r1.json()["accepted"] is True

    # Same version -> 409 stale_version with current_version
    r_same = _push(client, "category", "dentists", 1, cats["dentists"])
    assert r_same.status_code == 409
    assert r_same.json() == {"accepted": False, "reason": "stale_version", "current_version": 1}

    # Lower version -> 409
    meera = merchants["m_001_drmeera_dentist_delhi"]
    assert _push(client, "merchant", meera["merchant_id"], 3, meera).status_code == 200
    r_low = _push(client, "merchant", meera["merchant_id"], 2, meera)
    assert r_low.status_code == 409
    assert r_low.json()["current_version"] == 3

    # Higher version replaces
    updated = dict(meera)
    updated["performance"] = dict(meera["performance"], views=9999)
    r_up = _push(client, "merchant", meera["merchant_id"], 4, updated)
    assert r_up.status_code == 200
    assert bot.STATE.get_context("merchant", meera["merchant_id"])["performance"]["views"] == 9999

    hz = client.get("/v1/healthz").json()["contexts_loaded"]
    assert hz == {"category": 1, "merchant": 1, "customer": 0, "trigger": 0}


def test_tick_rules_urgency_dedup_consent_and_schema(client: TestClient):
    cats, merchants, customers, triggers = _load_seed()
    for slug, cat in cats.items():
        _push(client, "category", slug, 1, cat)
    for mid, m in merchants.items():
        _push(client, "merchant", mid, 1, m)
    for cid, c in customers.items():
        _push(client, "customer", cid, 1, c)
    for tid, t in triggers.items():
        _push(client, "trigger", tid, 1, t)

    # Dr. Meera has 4 triggers: urgency 4 (regulation_change), 3 (recall_due), 2 (research_digest, competitor_opened), 1 (cde_opportunity).
    meera_trgs = [
        "trg_001_research_digest_dentists",
        "trg_002_compliance_dci_radiograph",
        "trg_003_recall_due_priya",
        "trg_022_cde_webinar_dentists",
    ]
    r = client.post("/v1/tick", json={"now": "2026-12-22T12:00:00Z", "available_triggers": meera_trgs})
    assert r.status_code == 200
    actions = r.json()["actions"]
    # Max 1 action per merchant per tick, highest urgency first (regulation_change urgency 4).
    assert len(actions) == 1
    a = actions[0]
    assert a["trigger_id"] == "trg_002_compliance_dci_radiograph"
    for field in (
        "conversation_id",
        "merchant_id",
        "customer_id",
        "send_as",
        "trigger_id",
        "template_name",
        "template_params",
        "body",
        "cta",
        "suppression_key",
        "rationale",
    ):
        assert field in a
    assert isinstance(a["template_params"], list) and len(a["template_params"]) >= 1

    # Re-sending same suppression_key is skipped; next highest urgency fires (recall_due for Priya).
    r2 = client.post("/v1/tick", json={"now": "2026-12-22T12:05:00Z", "available_triggers": meera_trgs})
    actions2 = r2.json()["actions"]
    assert len(actions2) == 1
    assert actions2[0]["trigger_id"] == "trg_003_recall_due_priya"
    assert actions2[0]["send_as"] == "merchant_on_behalf"
    assert actions2[0]["customer_id"] == "c_001_priya_for_m001"


def test_tick_skips_missing_and_unconsented_and_opted_out(client: TestClient):
    cats, merchants, customers, triggers = _load_seed()
    _push(client, "category", "pharmacies", 1, cats["pharmacies"])
    _push(client, "merchant", "m_010_sunrisepharm_pharmacy_lucknow", 1, merchants["m_010_sunrisepharm_pharmacy_lucknow"])
    _push(client, "customer", "c_015_anonymous_for_m010", 1, customers["c_015_anonymous_for_m010"])

    # Unconsented customer trigger must be skipped.
    _push(
        client,
        "trigger",
        "trg_unconsented",
        1,
        {
            "id": "trg_unconsented",
            "scope": "customer",
            "kind": "recall_due",
            "source": "internal",
            "merchant_id": "m_010_sunrisepharm_pharmacy_lucknow",
            "customer_id": "c_015_anonymous_for_m010",
            "payload": {},
            "urgency": 3,
            "suppression_key": "unconsented:1",
            "expires_at": "2026-01-01T00:00:00Z",
        },
    )
    # Missing merchant trigger must be skipped.
    _push(
        client,
        "trigger",
        "trg_missing_m",
        1,
        {
            "id": "trg_missing_m",
            "scope": "merchant",
            "kind": "perf_dip",
            "source": "internal",
            "merchant_id": "m_nonexistent",
            "customer_id": None,
            "payload": {},
            "urgency": 5,
            "suppression_key": "missing_m:1",
            "expires_at": "2026-01-01T00:00:00Z",
        },
    )
    r = client.post("/v1/tick", json={"now": "2026-12-22T12:00:00Z", "available_triggers": ["trg_unconsented", "trg_missing_m"]})
    assert r.json()["actions"] == []

    # Opted-out merchant must be skipped even for valid expired-date synthetic trigger.
    _push(client, "trigger", "trg_021_unverified_gbp_sunrise", 1, triggers["trg_021_unverified_gbp_sunrise"])
    bot.STATE.opt_out_merchant("m_010_sunrisepharm_pharmacy_lucknow")
    r2 = client.post("/v1/tick", json={"now": "2026-12-22T12:00:00Z", "available_triggers": ["trg_021_unverified_gbp_sunrise"]})
    assert r2.json()["actions"] == []


def test_tick_caps_at_20_actions(client: TestClient):
    cats, merchants, _, _ = _load_seed()
    _push(client, "category", "dentists", 1, cats["dentists"])
    base = merchants["m_001_drmeera_dentist_delhi"]
    tids = []
    for i in range(25):
        mid = f"m_bulk_{i:02d}"
        m = dict(base, merchant_id=mid)
        _push(client, "merchant", mid, 1, m)
        tid = f"trg_bulk_{i:02d}"
        _push(
            client,
            "trigger",
            tid,
            1,
            {
                "id": tid,
                "scope": "merchant",
                "kind": "perf_dip",
                "source": "internal",
                "merchant_id": mid,
                "customer_id": None,
                "payload": {},
                "urgency": (i % 5) + 1,
                "suppression_key": f"bulk:{i}",
                "expires_at": "2025-01-01T00:00:00Z",
            },
        )
        tids.append(tid)
    r = client.post("/v1/tick", json={"now": "2026-12-22T12:00:00Z", "available_triggers": tids})
    actions = r.json()["actions"]
    assert len(actions) == 20
    # Urgency sorted descending.
    assert actions[0]["trigger_id"] in {f"trg_bulk_{i:02d}" for i in range(25) if (i % 5) + 1 == 5}


def test_reply_and_teardown(client: TestClient):
    r = client.post(
        "/v1/reply",
        json={
            "conversation_id": "conv_1",
            "merchant_id": "m_001_drmeera_dentist_delhi",
            "customer_id": None,
            "from_role": "merchant",
            "message": "Hello",
            "received_at": "2026-12-22T12:00:00Z",
            "turn_number": 2,
        },
    )
    assert r.status_code == 200
    assert r.json()["action"] in ("send", "wait", "end")

    cats, _, _, _ = _load_seed()
    _push(client, "category", "dentists", 1, cats["dentists"])
    assert client.get("/v1/healthz").json()["contexts_loaded"]["category"] == 1
    assert client.post("/v1/teardown").status_code == 200
    assert client.get("/v1/healthz").json()["contexts_loaded"]["category"] == 0
