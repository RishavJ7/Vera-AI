"""Thread-safe in-memory state store for the Vera bot."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any

from config import VALID_SCOPES


def utc_now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


class BotState:
    """Single-worker in-memory store for contexts, suppression, and conversations."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.start_time = time.time()
        self.contexts: dict[tuple[str, str], dict[str, Any]] = {}
        self.used_suppression_keys: set[str] = set()
        self.opted_out_merchants: set[str] = set()
        self.suppressed_conversations: set[str] = set()
        self.conversations: dict[str, list[dict[str, Any]]] = {}
        self.conversation_meta: dict[str, dict[str, Any]] = {}
        # Track auto-replies per merchant across conversation IDs
        self.merchant_auto_reply_count: dict[str, int] = {}
        self.merchant_last_inbound_norm: dict[str, str] = {}
        self.merchant_last_inbound_repeat_count: dict[str, int] = {}
        # Anti-repetition tracking
        self.sent_bodies_by_conversation: dict[str, set[str]] = {}
        self.sent_bodies_by_merchant: dict[str, set[str]] = {}
        self.all_sent_bodies: set[str] = set()

    def teardown(self) -> None:
        with self._lock:
            self.contexts.clear()
            self.used_suppression_keys.clear()
            self.opted_out_merchants.clear()
            self.suppressed_conversations.clear()
            self.conversations.clear()
            self.conversation_meta.clear()
            self.merchant_auto_reply_count.clear()
            self.merchant_last_inbound_norm.clear()
            self.merchant_last_inbound_repeat_count.clear()
            self.sent_bodies_by_conversation.clear()
            self.sent_bodies_by_merchant.clear()
            self.all_sent_bodies.clear()

    def upsert_context(
        self, scope: str, context_id: str, version: int, payload: dict[str, Any]
    ) -> tuple[int, dict[str, Any]]:
        if scope not in VALID_SCOPES:
            return 400, {
                "accepted": False,
                "reason": "invalid_scope",
                "details": f"scope must be one of {list(VALID_SCOPES)}, got {scope!r}",
            }
        if not context_id or not isinstance(context_id, str):
            return 400, {
                "accepted": False,
                "reason": "invalid_context_id",
                "details": "context_id must be a non-empty string",
            }
        key = (scope, context_id)
        with self._lock:
            cur = self.contexts.get(key)
            if cur is not None and version <= cur["version"]:
                return 409, {
                    "accepted": False,
                    "reason": "stale_version",
                    "current_version": cur["version"],
                }
            self.contexts[key] = {"version": version, "payload": payload}
        return 200, {
            "accepted": True,
            "ack_id": f"ack_{context_id}_v{version}",
            "stored_at": utc_now_iso(),
        }

    def get_context(self, scope: str, context_id: str | None) -> dict[str, Any] | None:
        if not context_id:
            return None
        with self._lock:
            entry = self.contexts.get((scope, context_id))
            return entry["payload"] if entry else None

    def get_context_version(self, scope: str, context_id: str | None) -> int:
        if not context_id:
            return 0
        with self._lock:
            entry = self.contexts.get((scope, context_id))
            return entry["version"] if entry else 0

    def counts_by_scope(self) -> dict[str, int]:
        counts = {s: 0 for s in VALID_SCOPES}
        with self._lock:
            for scope, _ in self.contexts:
                counts[scope] = counts.get(scope, 0) + 1
        return counts

    def uptime_seconds(self) -> int:
        return int(time.time() - self.start_time)

    def is_merchant_opted_out(self, merchant_id: str) -> bool:
        with self._lock:
            return merchant_id in self.opted_out_merchants

    def opt_out_merchant(self, merchant_id: str | None) -> None:
        if not merchant_id:
            return
        with self._lock:
            self.opted_out_merchants.add(merchant_id)

    def is_suppression_key_used(self, key: str) -> bool:
        if not key:
            return False
        with self._lock:
            return key in self.used_suppression_keys

    def mark_suppression_key_used(self, key: str) -> None:
        if not key:
            return
        with self._lock:
            self.used_suppression_keys.add(key)

    def record_outbound(
        self,
        conversation_id: str,
        merchant_id: str,
        body: str,
        *,
        customer_id: str | None = None,
        trigger_id: str | None = None,
        trigger_kind: str | None = None,
        send_as: str = "vera",
        cta: str = "open_ended",
        suppression_key: str = "",
        topic_summary: str = "",
        slots: list[dict[str, Any]] | None = None,
    ) -> None:
        with self._lock:
            if suppression_key:
                self.used_suppression_keys.add(suppression_key)
            if body:
                self.sent_bodies_by_conversation.setdefault(conversation_id, set()).add(body)
                self.sent_bodies_by_merchant.setdefault(merchant_id, set()).add(body)
                self.all_sent_bodies.add(body)
            self.conversations.setdefault(conversation_id, []).append(
                {"role": "bot", "body": body, "cta": cta, "send_as": send_as}
            )
            meta = self.conversation_meta.setdefault(conversation_id, {})
            meta.update(
                {
                    "merchant_id": merchant_id,
                    "customer_id": customer_id,
                    "trigger_id": trigger_id or meta.get("trigger_id"),
                    "trigger_kind": trigger_kind or meta.get("trigger_kind"),
                    "send_as": send_as,
                    "topic_summary": topic_summary or meta.get("topic_summary", ""),
                    "slots": slots if slots is not None else meta.get("slots", []),
                }
            )

    def record_inbound(
        self,
        conversation_id: str,
        from_role: str,
        message: str,
        received_at: str,
        turn_number: int,
    ) -> None:
        with self._lock:
            self.conversations.setdefault(conversation_id, []).append(
                {
                    "role": from_role,
                    "body": message,
                    "received_at": received_at,
                    "turn_number": turn_number,
                }
            )

    def get_sent_bodies_for_merchant(self, merchant_id: str) -> set[str]:
        with self._lock:
            return set(self.sent_bodies_by_merchant.get(merchant_id, set()))

    def get_sent_bodies_for_conversation(self, conversation_id: str) -> set[str]:
        with self._lock:
            return set(self.sent_bodies_by_conversation.get(conversation_id, set()))

    def get_conversation_turns(self, conversation_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return list(self.conversations.get(conversation_id, []))

    def get_conversation_meta(self, conversation_id: str) -> dict[str, Any]:
        with self._lock:
            return dict(self.conversation_meta.get(conversation_id, {}))

    def suppress_conversation(self, conversation_id: str) -> None:
        with self._lock:
            self.suppressed_conversations.add(conversation_id)

    def is_conversation_suppressed(self, conversation_id: str) -> bool:
        with self._lock:
            return conversation_id in self.suppressed_conversations

    def bump_merchant_auto_reply(self, merchant_id: str) -> int:
        with self._lock:
            count = self.merchant_auto_reply_count.get(merchant_id, 0) + 1
            self.merchant_auto_reply_count[merchant_id] = count
            return count

    def record_inbound_repeat(self, merchant_id: str, normalized_text: str) -> int:
        with self._lock:
            last = self.merchant_last_inbound_norm.get(merchant_id)
            if normalized_text and last == normalized_text:
                count = self.merchant_last_inbound_repeat_count.get(merchant_id, 1) + 1
            else:
                count = 1
                self.merchant_last_inbound_norm[merchant_id] = normalized_text
            self.merchant_last_inbound_repeat_count[merchant_id] = count
            return count

    def reset_merchant_auto_reply(self, merchant_id: str) -> None:
        with self._lock:
            self.merchant_auto_reply_count[merchant_id] = 0
