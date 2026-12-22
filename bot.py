"""Vera bot HTTP API and compose() entry point for the magicpin AI Challenge."""

from __future__ import annotations

import concurrent.futures
import time
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import config
import conversation_handlers
from composer import compose as _compose_impl
from composer.validator import _split_sentences
from store import BotState

app = FastAPI(title="Vera Bot — magicpin AI Challenge", version=config.APP_VERSION)
STATE = BotState()

# Map customer-scoped trigger kinds to acceptable consent scopes.
CUSTOMER_CONSENT_MAP: dict[str, set[str]] = {
    "recall_due": {"recall_reminders", "appointment_reminders"},
    "appointment_tomorrow": {"appointment_reminders", "recall_reminders"},
    "chronic_refill_due": {"refill_reminders", "recall_reminders", "appointment_reminders"},
    "wedding_package_followup": {"bridal_package_followup", "appointment_reminders", "promotional_offers"},
    "trial_followup": {"kids_program_updates", "program_updates", "appointment_reminders", "promotional_offers"},
    "customer_lapsed_soft": {"recall_reminders", "winback_offers", "renewal_reminders", "promotional_offers"},
    "customer_lapsed_hard": {"winback_offers", "renewal_reminders", "recall_reminders", "promotional_offers"},
}


def has_customer_consent(customer: dict[str, Any], trigger_kind: str) -> bool:
    """Return True only if customer opted in to this kind of outreach."""
    prefs = customer.get("preferences") or {}
    if prefs.get("reminder_opt_in") is False:
        return False
    consent = customer.get("consent") or {}
    if not consent.get("opted_in_at"):
        return False
    scopes = set(consent.get("scope") or [])
    if not scopes:
        return False
    if prefs.get("channel") == "none_recorded":
        return False
    allowed = CUSTOMER_CONSENT_MAP.get(trigger_kind)
    if allowed is None:
        return "promotional_offers" in scopes or "recall_reminders" in scopes
    return bool(scopes & allowed)


def _salutation_for(category: dict[str, Any], merchant: dict[str, Any]) -> str:
    identity = merchant.get("identity") or {}
    owner = (identity.get("owner_first_name") or "").strip()
    biz = (identity.get("name") or "team").strip()
    slug = (category.get("slug") or merchant.get("category_slug") or "").lower()
    if owner:
        if slug == "dentists":
            clean = owner
            while clean.lower().startswith("dr."):
                clean = clean[3:].strip()
            while clean.lower().startswith("dr "):
                clean = clean[3:].strip()
            return f"Dr. {clean}" if clean else biz
        return owner
    return biz


def compose(
    category: dict[str, Any],
    merchant: dict[str, Any],
    trigger: dict[str, Any],
    customer: dict[str, Any] | None = None,
    *,
    avoid_bodies: set[str] | None = None,
) -> dict[str, Any]:
    """Compose a WhatsApp message from the 4 contexts."""
    return _compose_impl(
        category,
        merchant,
        trigger,
        customer,
        avoid_bodies=avoid_bodies,
    )


def _build_template(
    trigger: dict[str, Any],
    merchant: dict[str, Any],
    composed: dict[str, Any],
    customer: dict[str, Any] | None,
) -> tuple[str, list[str]]:
    kind = (trigger.get("kind") or "generic").lower()
    prefix = "merchant" if composed.get("send_as") == "merchant_on_behalf" else "vera"
    template_name = f"{prefix}_{kind}_v1"
    recipient = (
        ((customer or {}).get("identity") or {}).get("name")
        if composed.get("send_as") == "merchant_on_behalf"
        else ((merchant.get("identity") or {}).get("owner_first_name") or (merchant.get("identity") or {}).get("name"))
    ) or "there"
    body = composed.get("body", "")
    # Split body into concise template params (safe for {{1}}/{{2}}/{{3}} shape).
    parts = _split_sentences(body.replace("\n", " "))
    hook = parts[0] if parts else body[:120]
    tail = parts[-1] if len(parts) > 1 else "Reply YES or STOP."
    return template_name, [str(recipient), hook[:200], tail[:200]]


class ContextRequest(BaseModel):
    scope: str
    context_id: str
    version: int
    payload: dict[str, Any]
    delivered_at: str | None = None


class TickRequest(BaseModel):
    now: str | None = None
    available_triggers: list[str] = Field(default_factory=list)


class ReplyRequest(BaseModel):
    conversation_id: str
    merchant_id: str | None = None
    customer_id: str | None = None
    from_role: str = "merchant"
    message: str
    received_at: str | None = None
    turn_number: int = 1


@app.get("/v1/healthz")
async def healthz() -> dict[str, Any]:
    return {
        "status": "ok",
        "uptime_seconds": STATE.uptime_seconds(),
        "contexts_loaded": STATE.counts_by_scope(),
    }


@app.get("/v1/metadata")
async def metadata() -> dict[str, Any]:
    return {
        "team_name": config.TEAM_NAME,
        "team_members": config.TEAM_MEMBERS,
        "model": config.LLM_MODEL if config.LLM_ENABLED else "fallback-deterministic",
        "approach": config.APPROACH_SUMMARY,
        "contact_email": config.CONTACT_EMAIL,
        "version": config.APP_VERSION,
        "submitted_at": config.SUBMITTED_AT,
    }


@app.post("/v1/context")
async def push_context(req: ContextRequest) -> JSONResponse:
    status_code, payload = STATE.upsert_context(
        req.scope, req.context_id, req.version, req.payload
    )
    return JSONResponse(status_code=status_code, content=payload)


@app.post("/v1/teardown")
async def teardown() -> dict[str, Any]:
    STATE.teardown()
    return {"status": "ok", "cleared": True}


def _select_tick_candidates(available_triggers: list[str]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen_trigs: set[str] = set()
    for trg_id in available_triggers:
        if trg_id in seen_trigs:
            continue
        seen_trigs.add(trg_id)
        trg = STATE.get_context("trigger", trg_id)
        if not trg:
            continue
        merchant_id = trg.get("merchant_id") or (trg.get("payload") or {}).get("merchant_id")
        if not merchant_id or STATE.is_merchant_opted_out(merchant_id):
            continue
        supp_key = trg.get("suppression_key") or ""
        if supp_key and STATE.is_suppression_key_used(supp_key):
            continue
        merchant = STATE.get_context("merchant", merchant_id)
        if not merchant:
            continue
        cat_slug = merchant.get("category_slug") or (trg.get("payload") or {}).get("category")
        category = STATE.get_context("category", cat_slug)
        if not category:
            continue
        customer = None
        customer_id = trg.get("customer_id") or (trg.get("payload") or {}).get("customer_id")
        if trg.get("scope") == "customer":
            if not customer_id:
                continue
            customer = STATE.get_context("customer", customer_id)
            if not customer or not has_customer_consent(customer, trg.get("kind", "")):
                continue
        urgency = int(trg.get("urgency", 1) or 1)
        candidates.append(
            {
                "trigger_id": trg_id,
                "trigger": trg,
                "merchant_id": merchant_id,
                "merchant": merchant,
                "category": category,
                "customer_id": customer_id if trg.get("scope") == "customer" else None,
                "customer": customer,
                "urgency": urgency,
                "suppression_key": supp_key,
            }
        )

    # Highest urgency first; stable tie-break by trigger_id.
    candidates.sort(key=lambda c: (-c["urgency"], c["trigger_id"]))

    # Max 1 action per merchant per tick, max 20 actions total.
    selected: list[dict[str, Any]] = []
    seen_merchants: set[str] = set()
    for c in candidates:
        mid = c["merchant_id"]
        if mid in seen_merchants:
            continue
        seen_merchants.add(mid)
        selected.append(c)
        if len(selected) >= config.MAX_ACTIONS_PER_TICK:
            break
    return selected


@app.post("/v1/tick")
async def tick(req: TickRequest) -> dict[str, Any]:
    started = time.monotonic()
    deadline = started + config.TICK_BUDGET_SECONDS
    selected = _select_tick_candidates(req.available_triggers)
    if not selected:
        return {"actions": []}

    actions: list[dict[str, Any]] = []
    max_workers = max(1, min(config.MAX_PARALLEL_COMPOSERS, len(selected)))

    def _run_one(item: dict[str, Any]) -> dict[str, Any]:
        return compose(
            item["category"],
            item["merchant"],
            item["trigger"],
            item["customer"],
            avoid_bodies=STATE.get_sent_bodies_for_merchant(item["merchant_id"]),
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map = {pool.submit(_run_one, item): item for item in selected}
        remaining = max(0.5, deadline - time.monotonic())
        done, not_done = concurrent.futures.wait(future_map.keys(), timeout=remaining)
        for fut in not_done:
            fut.cancel()
        # Preserve urgency order among completed futures.
        for item in selected:
            fut = next((f for f, v in future_map.items() if v is item), None)
            if fut is None or fut not in done:
                continue
            try:
                composed = fut.result()
            except Exception:
                continue
            body_text = (composed.get("body") or "").strip()
            if not body_text:
                continue
            supp_key = composed.get("suppression_key") or item["suppression_key"] or f"{item['trigger']['kind']}:{item['merchant_id']}:{item['trigger_id']}"
            if STATE.is_suppression_key_used(supp_key):
                continue
            template_name, template_params = _build_template(
                item["trigger"], item["merchant"], composed, item["customer"]
            )
            conv_id = f"conv_{item['merchant_id']}_{item['trigger_id']}"
            slots = (item["trigger"].get("payload") or {}).get("available_slots") or (
                (item["trigger"].get("payload") or {}).get("next_session_options") or []
            )
            STATE.record_outbound(
                conv_id,
                item["merchant_id"],
                body_text,
                customer_id=item["customer_id"],
                trigger_id=item["trigger_id"],
                trigger_kind=item["trigger"].get("kind"),
                send_as=composed["send_as"],
                cta=composed["cta"],
                suppression_key=supp_key,
                topic_summary=(item["trigger"].get("kind") or "").replace("_", " "),
                slots=slots,
            )
            actions.append(
                {
                    "conversation_id": conv_id,
                    "merchant_id": item["merchant_id"],
                    "customer_id": item["customer_id"],
                    "send_as": composed["send_as"],
                    "trigger_id": item["trigger_id"],
                    "template_name": template_name,
                    "template_params": template_params,
                    "body": body_text,
                    "cta": composed["cta"],
                    "suppression_key": supp_key,
                    "rationale": composed["rationale"],
                }
            )

    return {"actions": actions}


@app.post("/v1/reply")
async def reply(req: ReplyRequest) -> dict[str, Any]:
    return conversation_handlers.handle_reply(
        STATE,
        conversation_id=req.conversation_id,
        merchant_id=req.merchant_id,
        customer_id=req.customer_id,
        from_role=req.from_role,
        message=req.message,
        received_at=req.received_at or "",
        turn_number=req.turn_number,
    )
