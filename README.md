# Vera Bot — magicpin AI Challenge

A deterministic-first, LLM-phrased WhatsApp engagement bot for local merchants and their customers. Built with **Python 3.11**, **FastAPI**, and **uvicorn** (single worker, in-memory state).

## Approach

Every outbound message flows through a **5-step composer** (`composer/`):

1. **Fact sheet (`composer/facts.py`)** — Pure Python extracts only verified facts from the 4 contexts (`CategoryContext`, `MerchantContext`, `TriggerContext`, optional `CustomerContext`). Resolves `top_item_id` / `digest_item_id` / `alert_id`, attaches relevant category digest items (e.g., Saturday IPL data, seasonal demand), cleans `"Dr."` prefixes (never `"Dr. Dr."`), strips `placeholder` keys, separates live merchant offers from catalog suggestions, and strips private merchant metrics on customer-facing calls.
2. **Strategy (`composer/strategies.py`)** — Dedicated strategy for all **26 dataset trigger kinds** (19 merchant + 7 customer) plus generic merchant/customer fallbacks for unseen judge triggers. Each defines lead facts, compulsion lever, concrete work Vera offers, judgment call, and single CTA shape.
3. **Write (`composer/llm.py`)** — Provider-agnostic HTTP client (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `temperature=0`, SHA-256 input-hash cache). Uses `gemini-4-hydrogen` (`thinkingBudget: 0`, `responseSchema`) by default; identical context produces identical output and version updates produce fresh output.
4. **Validate (`composer/validator.py`)** — Deterministic gate checking traceable numbers, taboo words, no URLs, no preambles, no raw signal/ID leaks, source citations on research/compliance/alerts, customer privacy & medical-claim bans, language rules (Roman-script Hinglish for `hi`), single CTA in the last sentence, and anti-repetition. Fails trigger 1 targeted retry.
5. **Fallback (`composer/fallbacks.py`)** — Hand-written grounded templates for all 26 kinds + generic fallback, invoked on LLM error, timeout, `LLM_ENABLED=false`, or 2nd validation failure. Keeps the bot fast and accurate even under API rate limits.

Multi-turn replies (`conversation_handlers.py`) run **rules first**: (1) opt-out/abuse → `end` + suppress merchant, (2) auto-reply detection tracked **per merchant across conversation IDs** (1st: short owner note, 2nd: `wait` 86400s, 3rd+: `end`), (3) exact customer slot confirmation, (4) immediate action draft on commitment (zero qualifying questions, honest non-sent wording), (5) busy/later → `wait`, (6) off-topic one-line decline + redirect, (7) context-only Q&A, (8) turn-5 polite close + dynamic Hinglish switching.

## Tradeoffs

- **No invented facts over higher word-count flair**: Placeholder triggers (`75/100` generated, `13/30` test pairs) omit missing times, drugs, or competitor names rather than fabricating them. This caps raw specificity on thin triggers but guarantees zero hallucination penalties.
- **In-memory single worker**: Zero external DB dependencies and instant `/v1/healthz` + `/v1/teardown`, at the cost of requiring `--workers 1` and an always-on host (no scale-to-zero).
- **Strict validator + deterministic fallbacks**: Slight latency overhead on retry, traded for a hard **40/50** quality floor (`judge_simulator.py` `full_evaluation`, 0 LLM calls) and zero malformed responses.
- **No URLs in bodies**: `api-call-examples.md` F.4 penalizes URLs (`-3`), so the validator blocks all URLs despite the softer note in `challenge-brief.md`.

## What Extra Context Would Have Helped Most

- **Per-merchant SKU/service catalog with real prices & hours**: lets the bot quote real prices and exact open times on `appointment_tomorrow` and `active_planning_intent` instead of staying vague or suggesting generic catalog items.
- **Actual patient/customer batch-level tags & booked appointment metadata**: enables real affected-customer counts on `supply_alert` (without estimating) and exact slot/service confirmation on reminders.
- **Prior outbound message topics + merchant communication preferences**: prevents repeating angles across separate ticks and honors channel/time-of-day windows.
- **Local demand/competitor feed per pincode**: sharpens `perf_dip`, `competitor_opened`, and `curious_ask_due` with verifiable hyperlocal numbers.

## Endpoints & Verification

| Endpoint | Behavior |
|---|---|
| `GET /v1/healthz` | Live counts per scope + uptime |
| `GET /v1/metadata` | Team metadata from env (`TEAM_NAME`, `TEAM_MEMBERS`, `CONTACT_EMAIL`) |
| `POST /v1/context` | Atomic replace on higher `version`; `409 stale_version` on ≤ version; `400` on invalid scope |
| `POST /v1/tick` | Max 20 actions, 1/merchant/tick, urgency desc, consent + opt-out + dedup, ignores `expires_at`, parallel `<12s` |
| `POST /v1/reply` | Returns `send`, `wait`, or `end` |
| `POST /v1/teardown` | Wipes all in-memory state |

```bash
pytest -q
python make_submission.py --no-llm   # or drop --no-llm with active LLM quota
python validate.py
```

Scores: `pytest` **25/25 pass**, `validate.py` **30/30 pass**, `judge_simulator.py all` **pass**, `full_evaluation` **40/50 (80%)** on pure deterministic floor (`supply_alert` 47/50).

## Deploying to an Always-On HTTPS Host

**Render (Docker)**: push repo (ensure `.env` is ignored) → New Web Service → Environment: Docker → set **1 instance (no scale-to-zero / free sleep during eval)** → add env vars: `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_ENABLED`, `TEAM_NAME`, `TEAM_MEMBERS`, `CONTACT_EMAIL`.

> Note: On free-tier Gemini keys, `gemini-4-hydrogen` may hit HTTP 429 during bursts; swap `LLM_MODEL=gemini-3.1-flash-lite` (or attach billing) for live wording while keeping deterministic fallbacks active.
