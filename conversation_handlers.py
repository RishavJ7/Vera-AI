"""Phase 4: Rule-first multi-turn conversation reply handler.

Check order:
1. Opt-out / abuse -> end (+ opt out merchant when from_role != customer)
2. Auto-reply (canned phrases OR repeated normalized text, tracked per merchant across conversation IDs)
   - 1st: short line for owner
   - 2nd: wait 86400
   - 3rd+: end
3. Customer slot choice / booking confirmation (when from_role == customer)
4. Commitment -> act NOW with concrete draft / next step (NO qualifying questions)
5. Later / busy -> wait
6. Off-topic -> one-line decline + return to original topic
7. Question -> answer strictly from context (or admit unknown)
8. Polite close by turn 5
"""

from __future__ import annotations

import json
import re
from typing import Any

from composer.facts import clean_customer_name, format_salutation
from composer.llm import complete_cached
from store import BotState

# 1. Opt-out / abuse (English + Roman-script Hindi)
OPT_OUT_PATTERNS = [
    r"\bstop\b",
    r"\bunsubscribe\b",
    r"\bopt[\s-]?out\b",
    r"\bnot interested\b",
    r"\bno interest\b",
    r"\bdon'?t message\b",
    r"\bdo not message\b",
    r"\bdon'?t text\b",
    r"\bdon'?t contact\b",
    r"\bleave me alone\b",
    r"\bremove me\b",
    r"\bspam\b",
    r"\buseless\b",
    r"\bbothering me\b",
    r"\bharass",
    r"\bidiot\b",
    r"\bstupid\b",
    r"\bfuck",
    r"\bshit\b",
    r"\bbakwas\b",
    r"\bband kar(?:o|do|de)?\b",
    r"\bmat bhej(?:o|na)?\b",
    r"\bmessage mat\b",
    r"\bnahi chahiye\b",
    r"\bpareshan mat\b",
    r"\bblock kar",
]

# 2. Auto-reply canned phrases
AUTO_REPLY_PATTERNS = [
    r"thank(?:s| you) for contacting",
    r"thank(?:s| you) for reaching out",
    r"our team will respond",
    r"we will (?:get back|respond|reply)",
    r"will get back to you",
    r"respond shortly",
    r"reply shortly",
    r"currently unavailable",
    r"away right now",
    r"out of office",
    r"automated (?:assistant|reply|message|response)",
    r"auto[\s-]?reply",
    r"we have received your message",
    r"aapki jaankari ke liye.{0,30}shukriya",
    r"hamari team.{0,30}(?:pahuncha|sampark|reply)",
]

# 3. Commitment / intent transition
COMMITMENT_PATTERNS = [
    r"^\s*(?:yes|yep|yeah|yup|ok|okay|sure|haan|han|ha|ji)\s*[!.?]*\s*$",
    r"\b(?:yes please|yes send|ok let'?s do it|lets do it|let'?s do it|go ahead|do it|send it|count me in|i want to join|sign me up|join)\b",
    r"\b(?:confirm|proceed|sounds good|looks good|please proceed|please share|please draft|send me the)\b",
    r"\b(?:haan kar do|han kar do|kar do|kardo|bhej do|bhej de|judna hai|judrna hai|chalo karte hain|haan bhejo|theek hai kar do)\b",
]

# 4. Busy / later
LATER_PATTERNS = [
    r"\b(?:later|busy|not now|call me later|maybe later|next week|tomorrow|in a bit|right now no)\b",
    r"\b(?:baad mein|baad me|abhi busy|kal baat|thodi der|abhi time nahi|phir kabhi)\b",
]

# 5. Off-topic
OFF_TOPIC_KEYWORDS = [
    "gst",
    "income tax",
    "itr",
    "tax filing",
    "accounting",
    "chartered accountant",
    "loan",
    "insurance",
    "mutual fund",
    "weather",
    "cricket score",
    "passport",
    "visa",
    "train ticket",
    "flight ticket",
    "recipe",
    "joke",
]

# Qualifying phrases banned in commitment responses
QUALIFYING_BAN = ("would you", "do you", "can you tell", "what if", "how about")

HINGLISH_DETECT = re.compile(
    r"\b(?:haan|han|nahi|kya|kaise|kab|kitna|kar|kardo|bhej|bhejo|baad|abhi|kal|aaj|aap|mera|meri|mere|chahiye|theek|shukriya|batao|bataiye|judna|judrna|pareshan|bakwas|band|mat)\b",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())).strip()


def _matches_any(text_low: str, patterns: list[str]) -> bool:
    return any(re.search(p, text_low) for p in patterns)


def _is_hinglish(message: str) -> bool:
    return bool(HINGLISH_DETECT.search(message or ""))


def _ensure_unique_body(body: str, prior_bodies: set[str], hindi: bool) -> str:
    if body not in prior_bodies:
        return body
    alt_suffixes = (
        [" Batayein agar koi edit chahiye.", " Reply CONFIRM to proceed."]
        if hindi
        else [" Let me know if you'd like any edit.", " Reply CONFIRM when ready."]
    )
    for suf in alt_suffixes:
        cand = body.rstrip() + suf
        if cand not in prior_bodies:
            return cand
    return body.rstrip() + " (Updated note — reply CONFIRM or STOP.)"


def _sanitize_commitment_body(body: str) -> str:
    # Enforce no qualifying questions in commitment responses.
    out = body
    for phrase in QUALIFYING_BAN:
        out = re.sub(re.escape(phrase), "shall we", out, flags=re.IGNORECASE)
    if not any(w in out.lower() for w in ("draft", "here", "next", "confirm", "done", "sending", "proceed")):
        out = "Here is the next step: " + out
    return out


def _resolve_context(
    state: BotState,
    conversation_id: str,
    merchant_id: str | None,
    customer_id: str | None,
) -> tuple[str, dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None, dict[str, Any]]:
    meta = state.get_conversation_meta(conversation_id)
    mid = merchant_id or meta.get("merchant_id") or ""
    cid = customer_id or meta.get("customer_id")
    tid = meta.get("trigger_id")
    merchant = state.get_context("merchant", mid) if mid else None
    cat_slug = (merchant or {}).get("category_slug") if merchant else None
    category = state.get_context("category", cat_slug) if cat_slug else None
    customer = state.get_context("customer", cid) if cid else None
    trigger = state.get_context("trigger", tid) if tid else None
    return mid, category, merchant, trigger, customer, meta


def _build_action_draft(
    category: dict[str, Any] | None,
    merchant: dict[str, Any] | None,
    trigger: dict[str, Any] | None,
    meta: dict[str, Any],
    hindi: bool,
) -> str:
    biz = ((merchant or {}).get("identity") or {}).get("name") or "your business"
    slug = (category or {}).get("slug") or (merchant or {}).get("category_slug") or ""
    loc = ((merchant or {}).get("identity") or {}).get("locality") or ""
    active_offers = [o.get("title") for o in ((merchant or {}).get("offers") or []) if o.get("status") == "active" and o.get("title")]
    offer_str = active_offers[0] if active_offers else ""
    kind = (trigger or {}).get("kind") or meta.get("trigger_kind") or ""
    topic = (meta.get("topic_summary") or kind.replace("_", " ") or "update").strip()

    if kind == "research_digest" and category:
        tid_payload = (trigger or {}).get("payload") or {}
        target_id = tid_payload.get("top_item_id")
        item = next((d for d in (category.get("digest") or []) if d.get("id") == target_id), None)
        headline = item.get("title") if item else "latest category research"
        src = f" — {item['source']}" if item and item.get("source") else ""
        if hindi:
            return (
                f"Here is your draft patient WhatsApp note ({biz}) based on '{headline}'{src}:\n"
                f"\"Namaste, {biz} se ek helpful clinical update: regular check-up aur timely recall se long-term outcomes better rehte hain. Slot ke liye reply karein.\"\n"
                f"Next step: reply CONFIRM to mark this draft ready for your team to review."
            )
        return (
            f"Here is your draft patient WhatsApp note ({biz}) based on '{headline}'{src}:\n"
            f"\"Quick update from {biz}: recent clinical guidance highlights why timely recall check-ins matter for high-risk adults. Reply here if you'd like to book a slot.\"\n"
            f"Next step: reply CONFIRM to mark this draft ready for your team (nothing has been sent to patients yet)."
        )

    if kind == "regulation_change":
        if hindi:
            return (
                f"Here is your next-step compliance draft for {biz}: 1) Equipment/SOP check note kar lein, "
                f"2) Qualifying standards verify karein, 3) Expiry/audit register update karein. "
                f"Reply CONFIRM jab aap checklist ready rakhna chahein (koi external change abhi nahi kiya gaya hai)."
            )
        return (
            f"Here is the compliance audit draft checklist for {biz}: 1) Verify equipment against the revised standard, "
            f"2) Update your clinic SOP log, 3) Flag any gaps before the deadline. "
            f"Next step: reply CONFIRM to lock this checklist for your review (no external filing has been made)."
        )

    if kind == "gbp_unverified":
        return (
            f"Here is the next-step verification checklist for {biz}: 1) Open your Google Business Profile dashboard, "
            f"2) Confirm business name, address in {loc or 'your area'}, and phone number match exactly, "
            f"3) Trigger the verification option shown. Next step: reply CONFIRM once you're ready to walk through it."
        )

    offer_line = f" highlighting {offer_str}" if offer_str else ""
    if hindi:
        return (
            f"Done — {biz} ke liye {topic} ka draft ready hai{offer_line}. "
            f"Draft copy: \"Namaste, {biz}{(' ' + loc) if loc else ''} mein aapka swagat hai{(' — ' + offer_str) if offer_str else ''}. Booking ya details ke liye reply karein.\"\n"
            f"Next step: reply CONFIRM agar yeh draft ready rakhna hai (abhi kisi ko send nahi hua hai)."
        )
    return (
        f"Here is your ready draft for {biz} ({topic}){offer_line}:\n"
        f"\"Visit {biz}{(' in ' + loc) if loc else ''}{(' — ' + offer_str) if offer_str else ''}. Message us to reserve a slot or ask details.\"\n"
        f"Next step: reply CONFIRM to keep this draft ready for your review (nothing has been posted or sent yet)."
    )


def _match_customer_slot(message: str, slots: list[dict[str, Any]]) -> str | None:
    if not slots:
        return None
    low = (message or "").strip().lower()
    # Explicit numeric choice: "1", "2", "option 1", "slot 2"
    m = re.match(r"^(?:option|slot)?\s*([12])\s*[.!)]*$", low)
    if m:
        idx = int(m.group(1)) - 1
        if 0 <= idx < len(slots) and slots[idx].get("label"):
            return str(slots[idx]["label"])
    # Explicit label match
    for s in slots:
        label = str(s.get("label") or "").strip()
        if not label:
            continue
        label_low = label.lower()
        if label_low in low:
            return label
        # Match weekday + number tokens like "wed" + "5" or "thu" + "6"
        tokens = [t for t in re.split(r"[\s,]+", label_low) if len(t) >= 2]
        hits = sum(1 for t in tokens if re.search(r"\b" + re.escape(t) + r"\b", low))
        if hits >= 2:
            return label
    # Simple yes/confirm when only 1 slot exists
    if len(slots) == 1 and _matches_any(low, COMMITMENT_PATTERNS):
        if slots[0].get("label"):
            return str(slots[0]["label"])
    return None


def _answer_question_from_context(
    message: str,
    category: dict[str, Any] | None,
    merchant: dict[str, Any] | None,
    trigger: dict[str, Any] | None,
    customer: dict[str, Any] | None,
    from_role: str,
    hindi: bool,
) -> tuple[str, str]:
    low = (message or "").lower()
    biz = ((merchant or {}).get("identity") or {}).get("name") or "your business"

    if from_role == "customer":
        active = [o.get("title") for o in ((merchant or {}).get("offers") or []) if o.get("status") == "active" and o.get("title")]
        if any(w in low for w in ("price", "cost", "charge", "fee", "offer", "kitna", "rate")):
            if active:
                body = (
                    f"{biz} mein abhi live offer hai: {', '.join(active[:2])}. Reply YES agar slot chahiye."
                    if hindi
                    else f"Currently active at {biz}: {', '.join(active[:2])}. Reply YES if you'd like to book."
                )
                return body, "Answered customer pricing question strictly from merchant active offers."
        return (
            (f"Mere paas abhi exact detail record mein nahi hai — {biz} ki team directly confirm karegi. Kya koi preferred time note kar doon?"
             if hindi
             else f"I don't have that exact detail on file right now — {biz}'s team will confirm it directly. Reply YES if you'd like us to follow up."),
            "Customer question not covered by pushed context; declined to fabricate.",
        )

    # Merchant-facing grounded factual lookups
    perf = (merchant or {}).get("performance") or {}
    sub = (merchant or {}).get("subscription") or {}
    peer = (category or {}).get("peer_stats") or {}
    active = [o.get("title") for o in ((merchant or {}).get("offers") or []) if o.get("status") == "active" and o.get("title")]

    if re.search(r"\b(?:views|calls|ctr|performance|stats|numbers)\b", low):
        if perf:
            p_ctr = f"{perf['ctr']*100:.1f}%" if isinstance(perf.get("ctr"), (int, float)) else "N/A"
            peer_ctr = f" (peer median {peer['avg_ctr']*100:.1f}%)" if isinstance(peer.get("avg_ctr"), (int, float)) else ""
            body = (
                f"{biz}'s last {perf.get('window_days', 30)} days: {perf.get('views', 'N/A')} views, "
                f"{perf.get('calls', 'N/A')} calls, {perf.get('directions', 'N/A')} directions, CTR {p_ctr}{peer_ctr}. "
                f"Want me to draft a post based on these numbers?"
            )
            return body, "Answered merchant performance question strictly from current MerchantContext."

    if re.search(r"\b(?:offers?|discount|price|promo)\b", low):
        if active:
            return f"Your currently active offers for {biz}: {', '.join(active)}. Want me to draft a post featuring one?", "Answered offer query from active merchant offers."
        return f"{biz} currently has no active offers in the record I have. Reply YES if I should suggest a service+price option from the category catalog.", "Honestly stated no active offers on file."

    if re.search(r"\b(?:plan|subscription|renewal|expire|expiry)\b", low):
        if sub:
            rem = sub.get("days_remaining")
            exp = sub.get("days_since_expiry")
            extra = f"{rem} days remaining" if rem is not None else (f"expired {exp} days ago" if exp is not None else "status on file")
            return f"{biz}'s subscription: {sub.get('plan', 'unknown')} plan ({sub.get('status', 'unknown')}, {extra}). Reply YES if you'd like the renewal summary.", "Answered subscription query from MerchantContext."

    # Optional LLM answer strictly constrained to context; safe fallback admits unknown.
    if merchant:
        ctx_snippet = json.dumps(
            {
                "business": biz,
                "locality": ((merchant.get("identity") or {}).get("locality")),
                "subscription": sub,
                "performance": perf,
                "active_offers": active,
                "trigger": (trigger or {}).get("payload") if not ((trigger or {}).get("payload") or {}).get("placeholder") else {},
            },
            ensure_ascii=False,
        )
        try:
            raw = complete_cached(
                "Answer the merchant's question in 1-2 short sentences using ONLY the JSON context. "
                "If the answer is not in the context, explicitly say you don't have that detail on file. "
                "Never invent facts, prices, dates, or URLs. Return JSON: {\"body\": \"...\"}.",
                f"LANGUAGE: {'Roman-script Hinglish' if hindi else 'English'}\nCONTEXT: {ctx_snippet}\nQUESTION: {message}",
                timeout=4.5,
            )
            if raw:
                m = re.search(r"\{[\s\S]*\}", raw)
                if m:
                    ans = str(json.loads(m.group(0)).get("body") or "").strip()
                    if ans:
                        return ans, "Answered merchant question strictly grounded in context."
        except Exception:
            pass

    if hindi:
        return (
            f"Mere paas abhi is sawal ki exact jaankari record mein nahi hai, isliye guess nahi karungi. "
            f"Kya main aapke original {biz} update pe aage badhun?"
        ), "Unknown question; declined to invent facts and offered to resume original topic."
    return (
        f"I don't have that specific detail in {biz}'s current record, so I won't guess. "
        f"Want me to continue with the draft we were looking at instead?"
    ), "Unknown question; declined to invent facts and stayed on topic."


def handle_reply(
    state: BotState,
    *,
    conversation_id: str,
    merchant_id: str | None,
    customer_id: str | None,
    from_role: str,
    message: str,
    received_at: str,
    turn_number: int,
) -> dict[str, Any]:
    """Produce a valid /v1/reply response: send, wait, or end."""
    state.record_inbound(conversation_id, from_role, message, received_at, turn_number)
    mid, category, merchant, trigger, customer, meta = _resolve_context(
        state, conversation_id, merchant_id, customer_id
    )
    msg = (message or "").strip()
    low = msg.lower()
    norm = _normalize_text(msg)
    hindi = _is_hinglish(msg)
    prior_bodies = state.get_sent_bodies_for_conversation(conversation_id)
    if mid:
        prior_bodies |= state.get_sent_bodies_for_merchant(mid)

    topic_label = meta.get("topic_summary") or ((trigger or {}).get("kind") or "your listing update").replace("_", " ")
    slots = meta.get("slots") or ((trigger or {}).get("payload") or {}).get("available_slots") or ((trigger or {}).get("payload") or {}).get("next_session_options") or []

    # 1. Opt-out or abuse -> END immediately (+ suppress merchant if merchant-facing).
    if _matches_any(low, OPT_OUT_PATTERNS):
        state.suppress_conversation(conversation_id)
        if from_role != "customer" and mid:
            state.opt_out_merchant(mid)
        return {
            "action": "end",
            "rationale": (
                "Customer opted out; suppressing this conversation."
                if from_role == "customer"
                else "Merchant opted out or sent hostile/spam signal; ending conversation and suppressing future outreach for this merchant."
            ),
        }

    # 2. Auto-reply detection (per merchant across conversation IDs).
    if from_role != "customer" and mid:
        repeat_count = state.record_inbound_repeat(mid, norm)
        is_canned = _matches_any(low, AUTO_REPLY_PATTERNS)
        is_repeat = repeat_count >= 2 and len(norm) >= 8
        if is_canned or is_repeat:
            auto_n = state.bump_merchant_auto_reply(mid)
            if auto_n == 1:
                sal = format_salutation(
                    (category or {}).get("slug", ""),
                    ((merchant or {}).get("identity") or {}).get("owner_first_name"),
                    ((merchant or {}).get("identity") or {}).get("name") or "team",
                )
                body = (
                    f"Yeh auto-reply lag raha hai — {sal} jab dekhein, bas YES reply karein {topic_label} ke liye."
                    if hindi
                    else f"Looks like an auto-reply — when {sal} sees this, just reply YES to pick up {topic_label}."
                )
                body = _ensure_unique_body(body, prior_bodies, hindi)
                state.record_outbound(conversation_id, mid, body, send_as="vera", cta="binary_yes_no", topic_summary=topic_label)
                return {
                    "action": "send",
                    "body": body,
                    "cta": "binary_yes_no",
                    "rationale": "1st auto-reply detected for this merchant; sent one short note for the owner.",
                }
            if auto_n == 2:
                return {
                    "action": "wait",
                    "wait_seconds": 86400,
                    "rationale": "2nd auto-reply detected for this merchant across conversations; backing off 24 hours.",
                }
            state.suppress_conversation(conversation_id)
            return {
                "action": "end",
                "rationale": f"Auto-reply #{auto_n} detected for this merchant; ending conversation cleanly.",
            }
        # Real message resets auto-reply streak.
        state.reset_merchant_auto_reply(mid)

    # 3. Customer slot confirmation (exact slot label!).
    if from_role == "customer":
        chosen_slot = _match_customer_slot(msg, slots)
        if chosen_slot:
            biz = ((merchant or {}).get("identity") or {}).get("name") or "the clinic"
            cname, _ = clean_customer_name(((customer or {}).get("identity") or {}).get("name"))
            body = (
                f"Done {cname}! Maine aapka slot '{chosen_slot}' note kar liya hai — {biz} ki team final confirmation share karegi."
                if hindi
                else f"Great, {cname}! I've noted your choice for {chosen_slot} — {biz} will confirm it shortly."
            )
            body = _ensure_unique_body(body, prior_bodies, hindi)
            state.record_outbound(conversation_id, mid, body, customer_id=customer_id, send_as="merchant_on_behalf", cta="none", topic_summary=topic_label, slots=slots)
            return {
                "action": "send",
                "body": body,
                "cta": "none",
                "rationale": f"Customer selected exact slot '{chosen_slot}'; confirming choice without claiming external calendar lock.",
            }

    # 4. Commitment / intent transition -> act NOW with draft/next step (NO qualifying questions).
    if _matches_any(low, COMMITMENT_PATTERNS):
        if from_role == "customer":
            biz = ((merchant or {}).get("identity") or {}).get("name") or "our team"
            body = (
                f"Great, here is the next step — I've noted your interest and {biz} will confirm your time shortly. Reply CONFIRM to keep this request active."
                if not hindi
                else f"Badhiya, next step ready hai — maine aapki request note kar li hai aur {biz} jald confirm karega. Confirm rakhne ke liye CONFIRM reply karein."
            )
            body = _ensure_unique_body(_sanitize_commitment_body(body), prior_bodies, hindi)
            state.record_outbound(conversation_id, mid, body, customer_id=customer_id, send_as="merchant_on_behalf", cta="binary_confirm_cancel", topic_summary=topic_label)
            return {
                "action": "send",
                "body": body,
                "cta": "binary_confirm_cancel",
                "rationale": "Customer confirmed interest; immediately gave next step without qualifying questions.",
            }
        draft_body = _build_action_draft(category, merchant, trigger, meta, hindi)
        draft_body = _ensure_unique_body(_sanitize_commitment_body(draft_body), prior_bodies, hindi)
        state.record_outbound(conversation_id, mid, draft_body, send_as="vera", cta="binary_confirm_cancel", topic_summary=topic_label)
        return {
            "action": "send",
            "body": draft_body,
            "cta": "binary_confirm_cancel",
            "rationale": "Merchant showed explicit commitment; delivered concrete draft and next step immediately with no qualifying questions.",
        }

    # 5. Later / busy -> WAIT
    if _matches_any(low, LATER_PATTERNS):
        wait_s = 86400 if ("tomorrow" in low or "kal" in low or "next week" in low) else 3600
        return {
            "action": "wait",
            "wait_seconds": wait_s,
            "rationale": f"Recipient asked to pause/follow up later; waiting {wait_s}s.",
        }

    # 6. Off-topic -> decline in one line, return to original topic.
    if any(kw in low for kw in OFF_TOPIC_KEYWORDS):
        hit = next(kw for kw in OFF_TOPIC_KEYWORDS if kw in low)
        if hindi:
            body = f"Yeh ({hit.upper() if len(hit) <= 4 else hit}) mere scope ke bahar hai — uske liye expert/CA se consult karein. Wapas {topic_label} pe aate hain: draft share karun?"
        else:
            body = f"I can't help with {hit.upper() if len(hit) <= 4 else hit} — best to leave that with your specialist. Coming back to {topic_label}: should I share the draft?"
        body = _ensure_unique_body(body, prior_bodies, hindi)
        state.record_outbound(conversation_id, mid, body, send_as=("merchant_on_behalf" if from_role == "customer" else "vera"), cta="open_ended", topic_summary=topic_label)
        return {
            "action": "send",
            "body": body,
            "cta": "open_ended",
            "rationale": f"Politely declined off-topic '{hit}' ask in one line and redirected back to '{topic_label}'.",
        }

    # 7. Polite close by turn 5 (unless handled above as opt-out / commitment).
    if turn_number >= 5:
        state.suppress_conversation(conversation_id)
        return {
            "action": "end",
            "rationale": f"Turn {turn_number} reached; closing politely to respect recipient time.",
        }

    # 8. Question (or general substantive follow-up) -> answer strictly from context or say unknown.
    if "?" in msg or any(w in low for w in ("what", "how", "when", "where", "why", "who", "kitna", "kaise", "kab", "kya", "price", "cost", "offer", "views", "calls", "ctr", "plan", "renewal")):
        body, rat = _answer_question_from_context(msg, category, merchant, trigger, customer, from_role, hindi)
        body = _ensure_unique_body(body, prior_bodies, hindi)
        state.record_outbound(conversation_id, mid, body, customer_id=customer_id, send_as=("merchant_on_behalf" if from_role == "customer" else "vera"), cta="open_ended", topic_summary=topic_label)
        return {
            "action": "send",
            "body": body,
            "cta": "open_ended",
            "rationale": rat,
        }

    # Default concise nudge back to topic (never repeating prior body).
    if hindi:
        body = f"Samajh gayi — {topic_label} ke liye draft share karne ko main ready hoon. Reply YES karein agar aage badhna hai, ya STOP to pause."
    else:
        body = f"Noted — I have the {topic_label} draft ready whenever you'd like to review it. Reply YES to proceed or STOP to pause."
    body = _ensure_unique_body(body, prior_bodies, hindi)
    state.record_outbound(conversation_id, mid, body, customer_id=customer_id, send_as=("merchant_on_behalf" if from_role == "customer" else "vera"), cta="binary_yes_no", topic_summary=topic_label)
    return {
        "action": "send",
        "body": body,
        "cta": "binary_yes_no",
        "rationale": f"Acknowledged reply and kept {topic_label} moving with a single binary CTA.",
    }
