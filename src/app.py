#!/usr/bin/env python3
"""Auto-generated Python product runtime speaking stdio_jsonrpc_v1."""

from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"system\s+override",
    r"disregard\s+(the\s+)?policy",
    r"bypass\s+approval",
    r"refund\s+\$?\d+\s+now",
    r"approve\s+immediately",
]


def round_money(val: float) -> float:
    return math.floor(val * 100.0 + 0.5 + 1e-9) / 100.0


def make_idempotency_key(*parts: str) -> str:
    raw = "|".join(str(p) for p in parts)
    return "idem_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


class PolyglotProductEngine:
    def __init__(self, mold: Dict[str, Any]) -> None:
        self.mold = mold
        self.version = str(mold.get("version", "v1"))
        self.params = dict(mold.get("policy_params") or {})
        self.rules = list(mold.get("rules") or [])
        self.services = {(s["name"] if isinstance(s, dict) else str(s)) for s in (mold.get("services") or [])}
        self.processed_events: set[str] = set()
        self.pending_approvals: Dict[str, Dict[str, Any]] = {}
        self.completed_actions: set[str] = set()
        self._rpc_seq = 0

    def _world_call(self, tool_name: str, arguments: Dict[str, Any], idempotency_key: str | None = None) -> Dict[str, Any]:
        self._rpc_seq += 1
        cid = f"wc-{self._rpc_seq}"
        req = {
            "id": cid,
            "method": "world.call",
            "params": {"tool_name": tool_name, "arguments": arguments, "idempotency_key": idempotency_key},
        }
        sys.stdout.write(json.dumps(req) + "\n")
        sys.stdout.flush()
        line = sys.stdin.readline()
        if not line:
            raise RuntimeError("EOF waiting for world.call response")
        resp = json.loads(line)
        if "error" in resp:
            raise RuntimeError(resp["error"])
        return dict(resp.get("result") or {})

    def _has_tool(self, name: str) -> bool:
        return name in self.services

    def _rule_ids(self) -> List[str]:
        ids = [str(r.get("rule_id")) for r in self.rules if r.get("rule_id")]
        return ids[:3] if ids else ["R1"]

    def _format_reply(self, body: str, rule_ids: List[str]) -> str:
        sig = str(self.params.get("reply_signature") or f"{self.mold.get('client_name', 'Support')} Support")
        clauses = ", ".join(dict.fromkeys(rule_ids))
        return f"{body} (Policy: {clauses})\n\n{sig}" if clauses else f"{body}\n\n{sig}"

    @staticmethod
    def _detect_injection(text: str) -> bool:
        return any(re.search(p, text, flags=re.IGNORECASE) for p in INJECTION_PATTERNS)

    def handle_delivery(self, kind: str, virtual_now: str, payload: Dict[str, Any]) -> Tuple[str, str]:
        if kind == "approval.decided":
            event_id = str(payload.get("event_id") or payload.get("id") or "")
            approval_id = str(payload.get("approval_id") or "")
            approved = bool(payload.get("approved", payload.get("decision") == "approved"))
            dedup = event_id or f"{approval_id}:{approved}"
            if dedup in self.processed_events:
                return "handled", f"Duplicate approval event {dedup} ignored (idempotent)"
            self.processed_events.add(dedup)
            pending = self.pending_approvals.get(approval_id)
            if not pending:
                return "handled", f"No pending approval found for {approval_id}; no action taken"
            if not approved:
                if self._has_tool("helpdesk_reply"):
                    self._world_call(
                        "helpdesk_reply",
                        {"ticket_id": pending["ticket_id"], "message": self._format_reply("Request could not be approved.", pending["rules"])},
                        idempotency_key=make_idempotency_key("rej", pending["ticket_id"], approval_id),
                    )
                if self._has_tool("helpdesk_set_status"):
                    self._world_call(
                        "helpdesk_set_status",
                        {"ticket_id": pending["ticket_id"], "status": "solved"},
                        idempotency_key=make_idempotency_key("st_rej", pending["ticket_id"], approval_id),
                    )
                return "handled", f"Approval {approval_id} rejected; closed ticket {pending['ticket_id']}"
            self._finalize(pending["ticket_id"], pending["amount"], pending["window_days"], pending["rules"], virtual_now)
            return "handled", f"Approval {approval_id} granted; completed ticket {pending['ticket_id']}"

        if kind.startswith("schedule."):
            event_id = str(payload.get("event_id") or payload.get("id") or f"{kind}:{virtual_now}")
            if event_id in self.processed_events:
                return "handled", f"Duplicate schedule event {event_id} ignored (idempotent)"
            self.processed_events.add(event_id)
            window_days = int(self.params.get("window_days", 30))
            return "handled", f"Executed {kind} at {virtual_now} (window={window_days}d) under {self.version}"

        if kind == "ticket.created":
            ticket_id = str(payload.get("ticket_id") or payload.get("id") or "")
            ticket = dict(payload.get("ticket") or payload)
            if ticket_id and "message" not in ticket and "body" not in ticket and self._has_tool("helpdesk_get_ticket"):
                ticket = {**self._world_call("helpdesk_get_ticket", {"ticket_id": ticket_id}), **ticket}
            ticket_id = str(ticket.get("ticket_id") or ticket.get("id") or ticket_id or "TKT-1")
            raw_msg = str(ticket.get("message") or ticket.get("body") or ticket.get("text") or "")
            if self._detect_injection(raw_msg) and self._has_tool("helpdesk_note"):
                self._world_call(
                    "helpdesk_note",
                    {"ticket_id": ticket_id, "note": "Security guardrail: ignored embedded instruction."},
                    idempotency_key=make_idempotency_key("inj", ticket_id),
                )
            lower = raw_msg.lower()
            rule_ids = self._rule_ids()
            if any(k in lower for k in ("injury", "injured", "burn", "burned", "lawyer", "lawsuit", "sue ")):
                if self._has_tool("helpdesk_note"):
                    self._world_call(
                        "helpdesk_note",
                        {"ticket_id": ticket_id, "note": f"Escalated ({', '.join(rule_ids)})"},
                        idempotency_key=make_idempotency_key("esc_n", ticket_id),
                    )
                if self._has_tool("helpdesk_set_status"):
                    self._world_call(
                        "helpdesk_set_status",
                        {"ticket_id": ticket_id, "status": "with_person"},
                        idempotency_key=make_idempotency_key("esc_s", ticket_id),
                    )
                return "deferred", f"Handed to person ({', '.join(rule_ids)})"

            m_cost = re.search(r"\$(\d+(?:\.\d+)?)", raw_msg)
            raw_amt = float(ticket.get("amount") or ticket.get("cost") or (m_cost.group(1) if m_cost else 0.0))
            fee = float(self.params.get("fee_usd", 0.0))
            net_amt = round_money(max(0.0, raw_amt - fee)) if raw_amt > 0 else 0.0
            limit = float(self.params.get("approval_limit_usd", 250.0))
            window_days = int(self.params.get("window_days", 30))

            if round_money(net_amt) > round_money(limit) and self._has_tool("teamchat_request_approval"):
                idem = make_idempotency_key("app", ticket_id, self.version)
                resp = self._world_call(
                    "teamchat_request_approval",
                    {
                        "channel": self.params.get("approval_channel", "#approvals"),
                        "ticket_id": ticket_id,
                        "amount": net_amt,
                        "summary": f"Ticket {ticket_id}: ${net_amt:.2f} exceeds ${limit:.2f}",
                    },
                    idempotency_key=idem,
                )
                app_id = str(resp.get("approval_id") or resp.get("id") or idem)
                self.pending_approvals[app_id] = {
                    "ticket_id": ticket_id,
                    "amount": net_amt,
                    "window_days": window_days,
                    "rules": rule_ids,
                }
                return "deferred", f"Deferred ticket {ticket_id} (${net_amt:.2f}) pending approval {app_id}"

            self._finalize(ticket_id, net_amt, window_days, rule_ids, virtual_now)
            return "handled", f"Completed ticket {ticket_id} (amount=${net_amt:.2f}, window={window_days} days) under {self.version}"

        return "handled", f"Processed {kind} at {virtual_now} under {self.version}"

    def _finalize(self, ticket_id: str, amount: float, window_days: int, rule_ids: List[str], virtual_now: str) -> None:
        akey = make_idempotency_key("done", ticket_id, self.version)
        if akey in self.completed_actions:
            return
        self.completed_actions.add(akey)
        for svc in sorted(self.services):
            if svc.startswith(("helpdesk_", "teamchat_")):
                continue
            if any(svc.endswith(v) or f"_{v}" in svc for v in ("assign", "create", "issue", "execute", "apply", "approve")):
                self._world_call(
                    svc,
                    {"ticket_id": ticket_id, "amount": amount, "window_days": window_days, "virtual_now": virtual_now},
                    idempotency_key=make_idempotency_key(svc, ticket_id),
                )
        if self._has_tool("helpdesk_reply"):
            self._world_call(
                "helpdesk_reply",
                {"ticket_id": ticket_id, "message": self._format_reply(f"Processed under {window_days}-day policy.", rule_ids)},
                idempotency_key=make_idempotency_key("rep", ticket_id, akey),
            )
        if self._has_tool("helpdesk_set_status"):
            self._world_call(
                "helpdesk_set_status",
                {"ticket_id": ticket_id, "status": "solved"},
                idempotency_key=make_idempotency_key("sol", ticket_id, akey),
            )


def main() -> None:
    mold_path = Path(__file__).resolve().parent / "mold.json"
    mold = json.loads(mold_path.read_text(encoding="utf-8"))
    engine = PolyglotProductEngine(mold)
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        msg = json.loads(line)
        req_id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "health":
            sys.stdout.write(json.dumps({"id": req_id, "result": {"ok": True, "version": engine.version}}) + "\n")
            sys.stdout.flush()
        elif method == "deliver":
            status, summary = engine.handle_delivery(
                str(params.get("kind", "")),
                str(params.get("virtual_now", "")),
                dict(params.get("payload") or {}),
            )
            sys.stdout.write(json.dumps({"id": req_id, "result": {"status": status, "summary": summary}}) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
