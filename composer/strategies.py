"""Step 2: Trigger strategies for all 26 dataset trigger kinds + generic fallbacks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Strategy:
    kind: str
    lead_facts: str
    compulsion_lever: str
    vera_offer: str
    cta_type: str  # "open_ended", "binary_yes_no", "multi_choice_slot", "binary_confirm_cancel"
    cta_instruction: str
    judgment_note: str = ""
    require_source_citation: bool = False


STRATEGIES: dict[str, Strategy] = {
    # --- Merchant-scoped (19 kinds) ---
    "research_digest": Strategy(
        kind="research_digest",
        lead_facts=(
            "Resolved digest item headline + key trial/stat number + exact source citation, "
            "paired with the sharpest merchant fact (e.g. high_risk_adult_count, lapsed patients, "
            "chronic_rx_count, active members, or CTR vs peer median)."
        ),
        compulsion_lever="Curiosity + reciprocity + peer credibility via exact source citation.",
        vera_offer="Offer to share the short summary and draft a patient/customer WhatsApp note they can forward.",
        cta_type="open_ended",
        cta_instruction="End with ONE open question offering to pull the summary and draft the shareable note.",
        judgment_note="Specify which segment this actually applies to (e.g. high-risk vs low-risk).",
        require_source_citation=True,
    ),
    "regulation_change": Strategy(
        kind="regulation_change",
        lead_facts=(
            "Exact regulatory update from resolved digest item (e.g. dose limit change, qualifying/non-qualifying equipment), "
            "effective deadline from payload/digest, and exact source citation."
        ),
        compulsion_lever="Compliance urgency + effort externalization (risk reduction before deadline).",
        vera_offer="Offer to draft a quick compliance checklist / SOP note to audit their setup before the deadline.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES if I should send the audit checklist or STOP to skip.",
        judgment_note="State clearly what passes vs what needs updating so the owner knows immediately if it affects them.",
        require_source_citation=True,
    ),
    "supply_alert": Strategy(
        kind="supply_alert",
        lead_facts=(
            "Exact molecule, affected batch numbers, manufacturer, sub-potency/safety framing from resolved alert digest, "
            "exact source citation, and merchant's chronic_rx_count (do NOT invent affected-customer counts)."
        ),
        compulsion_lever="Urgency + precision + protecting patient trust.",
        vera_offer="Offer to draft the replacement-pickup WhatsApp note and a filter workflow for their chronic Rx list.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES for the draft customer note + pickup workflow, or STOP to skip.",
        judgment_note="Stay calm and precise (note sub-potency vs safety risk strictly per digest summary; never fabricate exact affected counts).",
        require_source_citation=True,
    ),
    "cde_opportunity": Strategy(
        kind="cde_opportunity",
        lead_facts=(
            "Exact event title, speaker/organizer, date/time, credits, fee (free for members vs non-member fee), "
            "and exact source citation from resolved digest item."
        ),
        compulsion_lever="Peer learning + low-friction calendar convenience + reciprocity.",
        vera_offer="Offer to send the short agenda/notes and set a reminder before the session.",
        cta_type="open_ended",
        cta_instruction="End with ONE open question asking if they want the session summary or a reminder set.",
        require_source_citation=True,
    ),
    "perf_dip": Strategy(
        kind="perf_dip",
        lead_facts=(
            "Exact metric dip from payload (metric, delta_pct, window, vs_baseline) or merchant delta_7d, "
            "plus current 30d views/calls/CTR vs peer stats and any concrete issue (unverified GBP, stale posts, no active offer)."
        ),
        compulsion_lever="Loss aversion + clear root-cause diagnosis + effort externalization.",
        vera_offer="Offer to draft 1 concrete fix (a fresh GBP post, verification steps, or a new service+price catalog offer).",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES to review the draft fix or STOP to skip.",
        judgment_note="If active_offers is empty, only suggest a category catalog offer as NEW (never call it live).",
    ),
    "seasonal_perf_dip": Strategy(
        kind="seasonal_perf_dip",
        lead_facts=(
            "Exact dip number (metric, delta_pct, window), seasonal context from category digest/seasonal_beats "
            "(April-June lowest acquisition window), and merchant's total_active_members / retention metric."
        ),
        compulsion_lever="Anxiety pre-emption + contrarian judgment (don't waste ad spend) + retention pivot.",
        vera_offer="Offer to draft a member-retention note or challenge to keep existing members engaged through the dip.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES for the retention draft or STOP to skip.",
        judgment_note="Explicitly advise NOT overspending on acquisition ads during this expected seasonal lull; pivot to retaining active members.",
    ),
    "perf_spike": Strategy(
        kind="perf_spike",
        lead_facts=(
            "Exact positive shift from payload (metric, delta_pct, window, vs_baseline, likely_driver) or merchant delta_7d, "
            "plus 30d views/calls/CTR vs peer stats."
        ),
        compulsion_lever="Momentum + locking in the winning driver + curiosity.",
        vera_offer="Offer to draft a follow-up GBP post doubling down on what is driving the spike.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES if I should draft the follow-up post or STOP to skip.",
    ),
    "milestone_reached": Strategy(
        kind="milestone_reached",
        lead_facts=(
            "Exact milestone progress from payload (value_now, milestone_value, remaining gap) OR real merchant stats "
            "(views, calls, directions, total_unique_ytd, review themes) if placeholder."
        ),
        compulsion_lever="Pride + social proof + low-effort nudge to cross/celebrate the milestone.",
        vera_offer="Offer to draft a short customer thank-you/review-request WhatsApp or a celebration GBP post.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES to review the draft or STOP to skip.",
    ),
    "renewal_due": Strategy(
        kind="renewal_due",
        lead_facts=(
            "Exact days_remaining, plan, renewal_amount from payload (or merchant subscription fields), "
            "paired with 30d performance/customer count so the owner sees what stays active."
        ),
        compulsion_lever="Continuity / loss aversion anchored on real merchant visibility numbers.",
        vera_offer="Offer to share a quick renewal summary of their 30-day listing performance and next steps.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES for the renewal summary or STOP to skip.",
    ),
    "winback_eligible": Strategy(
        kind="winback_eligible",
        lead_facts=(
            "Exact days_since_expiry, perf_dip_pct, and lapsed_customers_added_since_expiry from payload, "
            "plus merchant's 30d views/calls and total lapsed count."
        ),
        compulsion_lever="Concrete missed opportunity (loss aversion) + low-friction restart path.",
        vera_offer="Offer to draft a reactivation post and a customer winback note they can review.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES to see the restart plan or STOP to skip.",
    ),
    "dormant_with_vera": Strategy(
        kind="dormant_with_vera",
        lead_facts=(
            "Exact days_since_last_merchant_message and last_topic from payload (if present), "
            "paired with fresh merchant performance numbers (views, calls, delta_7d, CTR vs peer) or active/lapsed counts."
        ),
        compulsion_lever="Fresh value upfront (no guilt-tripping) + curiosity + effort externalization.",
        vera_offer="Offer one quick, concrete deliverable (e.g. fresh GBP post draft or a quick listing check).",
        cta_type="open_ended",
        cta_instruction="End with ONE short open question asking what's been the biggest priority this week or whether to share the draft.",
    ),
    "curious_ask_due": Strategy(
        kind="curious_ask_due",
        lead_facts=(
            "Merchant's name, recent strong signal/review theme/active offer/customer metric, "
            "and a smart specific guess tied to their business (no fabricated stats)."
        ),
        compulsion_lever="Asking the merchant (peer expertise) + reciprocity upfront.",
        vera_offer="Turn their one-line answer into a ready GBP post + a short WhatsApp pricing reply.",
        cta_type="open_ended",
        cta_instruction="End with ONE crisp open question asking what service/item is most requested this week.",
    ),
    "review_theme_emerged": Strategy(
        kind="review_theme_emerged",
        lead_facts=(
            "Exact review theme, sentiment, occurrences_30d, and common_quote from payload (or merchant review_themes), "
            "paired with business locality/performance."
        ),
        compulsion_lever="Reputation protection (loss aversion) + concrete operational fix + effort externalization.",
        vera_offer="Offer to draft a calm review-reply template and a quick customer-facing expectation note.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES for the drafted reply template or STOP to skip.",
        judgment_note="If no review theme exists (placeholder), flag that reviews/CTR are worth checking using real listing stats without inventing quotes.",
    ),
    "competitor_opened": Strategy(
        kind="competitor_opened",
        lead_facts=(
            "Exact competitor_name, distance_km, their_offer, opened_date from payload (if present), "
            "paired with this merchant's own active offer, CTR/views vs peer, or top positive review theme."
        ),
        compulsion_lever="Competitive awareness (loss aversion + curiosity) + defending margin (don't undercut blindly).",
        vera_offer="Offer to draft a differentiating GBP post highlighting the merchant's strengths (not a price war).",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES to review the draft post or STOP to skip.",
        judgment_note="If payload is a placeholder without competitor name, NEVER invent one; anchor on local search competition and the merchant's current CTR/active offers.",
    ),
    "festival_upcoming": Strategy(
        kind="festival_upcoming",
        lead_facts=(
            "Exact festival name, date, and days_until from payload (do NOT recompute days_until!), "
            "plus merchant's active offer (or a category catalog offer suggested as new) and relevant seasonal beat."
        ),
        compulsion_lever="Timing advantage (prep early before rush) + effort externalization.",
        vera_offer="Offer to draft a festive campaign post + WhatsApp broadcast ready ahead of the date.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES to review the draft campaign or STOP to skip.",
        judgment_note="Use payload days_until verbatim; for gyms where festival_upcoming may be off-peak, suggest a practical community/consistency angle.",
    ),
    "ipl_match_today": Strategy(
        kind="ipl_match_today",
        lead_facts=(
            "Exact match, venue, city, match time from payload, is_weeknight flag, "
            "plus resolved category digest insight (Saturday IPL shifts covers to home-watch vs weeknight +18% covers), "
            "and merchant's active offer."
        ),
        compulsion_lever="Contrarian operator judgment (saves them from a weak dine-in promo) + existing offer leverage.",
        vera_offer="Offer to draft a delivery-focused promo caption/post using their live offer (if Saturday) or dine-in combo note (if weeknight).",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES to review the drafted copy or STOP to skip.",
        judgment_note="CRITICAL: When is_weeknight=false (weekend/Saturday), explicitly advise skipping a dine-in match-night promo and pivoting to delivery using their active offer (use ONLY digest stats, never case-study numbers).",
    ),
    "active_planning_intent": Strategy(
        kind="active_planning_intent",
        lead_facts=(
            "Exact intent_topic and merchant_last_message from payload/history, "
            "paired with the merchant's real active offer/stats/locality."
        ),
        compulsion_lever="Momentum + delivering the starter blueprint immediately (zero extra work for merchant).",
        vera_offer="Deliver a concrete 2-3 bullet starter concept in the message itself (using only real/safe facts; never fabricate building names or prices not in context) and offer to draft the launch post/WhatsApp.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES if I should draft the launch post + customer WhatsApp, or STOP to pause.",
    ),
    "category_seasonal": Strategy(
        kind="category_seasonal",
        lead_facts=(
            "Exact season name and demand trends from payload (e.g. ORS +40%, sunscreen +38%, antifungal +45%, cold/cough -60%), "
            "plus resolved seasonal digest insight and merchant's repeat/chronic customer count or active offers."
        ),
        compulsion_lever="Shelf/inventory timing + protecting margin + operational clarity.",
        vera_offer="Offer to draft a quick shelf-priority checklist and a customer-facing seasonal essentials note.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES for the checklist + customer draft or STOP to skip.",
    ),
    "gbp_unverified": Strategy(
        kind="gbp_unverified",
        lead_facts=(
            "Unverified GBP status, verification_path, estimated_uplift_pct from payload, "
            "paired with merchant's current 30d views/calls/directions and locality."
        ),
        compulsion_lever="Unlocked visibility upside (loss aversion) + step-by-step effort reduction.",
        vera_offer="Offer to send the exact verification checklist and help prep the profile right away.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES to start the verification checklist or STOP to skip.",
    ),
    # --- Customer-scoped (7 kinds, send_as = merchant_on_behalf) ---
    "recall_due": Strategy(
        kind="recall_due",
        lead_facts=(
            "Introduce the business clearly, greet the customer by name, state the recall reason (service_due / last_visit / due_date from payload if present), "
            "exact available_slots labels if provided, and merchant's active offer (only if live and category-appropriate)."
        ),
        compulsion_lever="Personal care continuity + matching preferred_slots + effortless booking.",
        vera_offer="Give the customer an instant 1/2 slot choice (if slots exist) or simple YES/time reply.",
        cta_type="multi_choice_slot",
        cta_instruction="If slots exist, end with: Reply 1 for [slot 1 label], 2 for [slot 2 label], or share another time. Otherwise end with: Reply YES to request a slot or STOP to opt out.",
        judgment_note="Never expose private merchant metrics or make medical claims. Adapt wording to category (e.g. session check-in for gyms, dental recall for dentists).",
    ),
    "appointment_tomorrow": Strategy(
        kind="appointment_tomorrow",
        lead_facts=(
            "Introduce the business, greet the customer by name, and remind them about their upcoming appointment tomorrow "
            "(include exact time/service ONLY if present in payload — NEVER invent a time!)."
        ),
        compulsion_lever="Convenience + peace of mind + effortless confirmation.",
        vera_offer="Let them confirm in one word or ask to reschedule.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE simple ask: Reply YES to confirm your visit or STOP to pause reminders.",
    ),
    "chronic_refill_due": Strategy(
        kind="chronic_refill_due",
        lead_facts=(
            "Introduce the pharmacy/business respectfully (Namaste for senior/hi), list exact molecule_list and stock_runs_out_iso date from payload if present, "
            "mention saved delivery address and active delivery/senior offers ONLY if in active_offers."
        ),
        compulsion_lever="Respectful precision + zero run-out anxiety + convenience (delivery to saved address).",
        vera_offer="Ready to dispatch/prepare once confirmed.",
        cta_type="binary_confirm_cancel",
        cta_instruction="End with ONE simple ask: Reply YES to confirm (or CONFIRM) — or STOP to pause reminders.",
        judgment_note="If payload has no molecule_list (placeholder or non-pharmacy merchant), write an honest follow-up check-in without inventing any drug names or doses.",
    ),
    "customer_lapsed_soft": Strategy(
        kind="customer_lapsed_soft",
        lead_facts=(
            "Introduce the business warmly, acknowledge customer's name and past visits/service/favourite_dish if present, "
            "mention any active relevant offer (only if in active_offers)."
        ),
        compulsion_lever="Warm familiarity + low-friction return nudge (no guilt-tripping).",
        vera_offer="Invite them back with a single easy reply to book/check availability.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES if you'd like to book/see details or STOP to opt out.",
    ),
    "customer_lapsed_hard": Strategy(
        kind="customer_lapsed_hard",
        lead_facts=(
            "Introduce the business warmly (owner name + business name), acknowledge days_since_last_visit / previous_focus / membership history from payload with zero shame, "
            "and share merchant's active offer (e.g. '3 FREE Trial Classes') only if live."
        ),
        compulsion_lever="Zero-judgment empathy + tailored to past goal + risk-free comeback.",
        vera_offer="Hold a trial/welcome-back spot with no commitment.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES to hold a spot or STOP to opt out.",
        judgment_note="Zero guilt, zero shaming, never invent class schedules or dates not in context.",
    ),
    "trial_followup": Strategy(
        kind="trial_followup",
        lead_facts=(
            "Introduce the business, address the parent/customer cleanly (e.g. Sumitra for Karthik's kids yoga trial if parent_name present), "
            "cite exact trial_date and next_session_options slot labels if present."
        ),
        compulsion_lever="Continuity right after the trial + exact easy slot confirmation.",
        vera_offer="Offer to lock in the next session slot.",
        cta_type="multi_choice_slot",
        cta_instruction="If next_session_options exist, ask them to reply YES to confirm that exact slot (or 1/2 if two). Otherwise ask them to reply YES for next available slots or STOP to opt out.",
    ),
    "wedding_package_followup": Strategy(
        kind="wedding_package_followup",
        lead_facts=(
            "Introduce the business (owner + salon name), reference customer's name, trial_completed date, wedding_date, "
            "exact days_to_wedding (do NOT recompute!), next_step_window_open, and preferred_slots."
        ),
        compulsion_lever="Relationship continuity + wedding-date timing urgency + personalized slot preference.",
        vera_offer="Offer to block their preferred day slot to kick off the prep window.",
        cta_type="binary_yes_no",
        cta_instruction="End with ONE binary ask: Reply YES to reserve a consultation/first session slot or STOP to opt out.",
        judgment_note="Do NOT invent package prices not present in active_offers.",
    ),
}

GENERIC_MERCHANT_STRATEGY = Strategy(
    kind="generic_merchant",
    lead_facts="Trigger's real facts (or trigger event context if placeholder) paired with 1-2 verifiable merchant facts (performance, 7d delta, peer comparison, or customer aggregate).",
    compulsion_lever="Specificity + effort externalization.",
    vera_offer="Offer a concrete, ready-to-review draft or checklist Vera will prepare.",
    cta_type="binary_yes_no",
    cta_instruction="End with ONE crisp ask: Reply YES to review the draft or STOP to skip.",
    require_source_citation=False,
)

GENERIC_CUSTOMER_STRATEGY = Strategy(
    kind="generic_customer",
    lead_facts="Business name introduction, customer's name, relationship context, and any exact trigger payload facts/slots.",
    compulsion_lever="Personal relevance + low-friction reply.",
    vera_offer="Make it effortless to confirm or pick a preferred time.",
    cta_type="binary_yes_no",
    cta_instruction="End with ONE simple ask (Reply YES or STOP, or slot choice 1/2 if slots are provided).",
    require_source_citation=False,
)


def get_strategy(trigger_kind: str, send_as: str) -> Strategy:
    kind = (trigger_kind or "").lower()
    if kind in STRATEGIES:
        strat = STRATEGIES[kind]
        # Downgrade slot CTA if slots are absent (handled in render_strategy_instructions / fallback).
        return strat
    if send_as == "merchant_on_behalf":
        return GENERIC_CUSTOMER_STRATEGY
    return GENERIC_MERCHANT_STRATEGY


def render_strategy_instructions(strategy: Strategy, fact_sheet: dict[str, Any]) -> str:
    slots = fact_sheet.get("trigger", {}).get("slots") or []
    cta_type = strategy.cta_type
    if cta_type == "multi_choice_slot" and not slots:
        cta_type = "binary_yes_no"

    lines = [
        f"Trigger kind: {fact_sheet['trigger']['kind']} (strategy: {strategy.kind})",
        f"Is placeholder payload: {fact_sheet['trigger']['is_placeholder']} (if True, DO NOT print 'placeholder' or invent missing event details — anchor on real merchant/customer/category facts!)",
        f"Lead with: {strategy.lead_facts}",
        f"Compulsion lever: {strategy.compulsion_lever}",
        f"Concrete work Vera offers: {strategy.vera_offer}",
        f"CTA type: {cta_type}",
        f"CTA rule: {strategy.cta_instruction}",
    ]
    if strategy.judgment_note:
        lines.append(f"Judgment call: {strategy.judgment_note}")
    if strategy.require_source_citation:
        src = fact_sheet.get("_meta", {}).get("source_citation")
        if src:
            lines.append(f"MUST cite exact source verbatim: {src}")
    return "\n".join(lines)
