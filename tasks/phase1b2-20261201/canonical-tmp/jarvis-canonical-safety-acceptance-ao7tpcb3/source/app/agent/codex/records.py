"""Provider-specific semantic checks for the existing ledger and archive verifier."""
import hashlib
import json
import re

from app.agent.authority import AuthorityError, canonical, identifier, instant

KIND = "codex_run_v1"
COMMAND = "codex_text_v1"
FINAL = {"COMPLETED", "CANCELLED", "FAILED"}
BUSY = ("PENDING", "DISPATCH_INTENT", "RUNNING", "CANCEL_REQUESTED", "UNKNOWN")
TRANSITIONS = {
    "PENDING": {"DISPATCH_INTENT", "CANCELLED", "FAILED", "UNKNOWN"},
    "DISPATCH_INTENT": {"RUNNING", "CANCEL_REQUESTED", "FAILED", "CANCELLED", "UNKNOWN"},
    "RUNNING": FINAL | {"CANCEL_REQUESTED", "UNKNOWN"},
    "CANCEL_REQUESTED": FINAL | {"UNKNOWN"},
    "UNKNOWN": FINAL,
}


def inspect(rows, receipts, scope, generation, issue):
    runs = {}
    reverse = {}
    for row in rows:
        kind, rid = row["kind"], row["id"]
        if kind not in (KIND, "codex_thread_v1", "codex_turn_v1"):
            continue
        try:
            data = json.loads(row["data"])
            identifier(rid)
            if kind == KIND:
                runs[rid] = (row["scope"], data)
            else:
                reverse[(kind, rid)] = (row["scope"], identifier(data["request_id"]))
        except (ValueError, AuthorityError, TypeError, KeyError):
            issue("invalid_provider_record", rid)
    summary = {"count": 0, "unresolved": 0, "failed": 0, "unknown": 0, "cancel_requested": 0}
    for rid, (owner_scope, row) in runs.items():
        try:
            receipt = receipts[rid]
            state = row["state"]
            digest = row["digest"]
            expected = hashlib.sha256(canonical([owner_scope, COMMAND, {"digest": digest}]).encode()).hexdigest()
            valid = (row["scope"] == owner_scope and row["request_id"] == rid and row["operation"] == COMMAND
                     and state in (*BUSY, *FINAL) and receipt["scope"] == owner_scope and receipt["operation"] == COMMAND
                     and receipt["owner_generation"] == row["generation"] and receipt["payload_hash"] == expected
                     and receipt["result"] == {"task_id":rid, "state":"PENDING", "provider":row["provider"]}
                     and row["worker_uid"] == 1002 and row["provider"] in ("codex","codex_fixture")
                     and all(re.fullmatch("[0-9a-f]{64}", row[key]) for key in ("digest","permit_sha256","account_binding")))
            instant(row["created"])
            instant(row["updated"])
            for field in ("thread", "turn"):
                value = row[field+"_id"]
                if value is not None:
                    valid &= reverse.get(("codex_"+field+"_v1", identifier(value))) == (owner_scope, rid)
            if row["turn_id"] is not None or state == "RUNNING" or row["evidence"] == "provider_history":
                valid &= bool(row["thread_id"] and row["turn_id"] and row["dispatch"] == "acknowledged")
            expected_result = row.get("expected_result_sha256")
            if expected_result is not None:
                valid &= bool(re.fullmatch("[0-9a-f]{64}", expected_result))
                if state == "COMPLETED":
                    valid &= (row.get("result_verified") is True and isinstance(row["result"], str)
                              and hashlib.sha256(row["result"].encode()).hexdigest() == expected_result)
            if state == "COMPLETED":
                delivered = type(row["result"]) is str and 0 < len(row["result"].encode()) <= 16384
                withheld = row.get("result_withheld") is True and row["reason"] == "sensitive_output_withheld" and row["result"] is None
                valid &= row["observed"] == "completed" and row["evidence"] == "provider_history" and (delivered or withheld)
            elif state == "CANCELLED":
                valid &= ((row["evidence"] == "provider_history" and row["observed"] == "interrupted") or
                          (row["cancel_requested"] and row["turn_id"] is None and row["evidence"] in
                           ("local_before_dispatch","local_before_turn")))
            if not valid:
                issue("invalid_provider_binding", rid)
            if owner_scope == scope:
                summary["count"] += 1
                summary["unresolved"] += state not in FINAL
                summary["failed"] += state == "FAILED"
                summary["unknown"] += state == "UNKNOWN" or state not in FINAL and row["generation"] != generation
                summary["cancel_requested"] += row["cancel_requested"] is True
        except (AuthorityError, AttributeError, TypeError, ValueError, KeyError):
            issue("invalid_provider_record", rid)
    for (kind, value), (owner_scope, rid) in reverse.items():
        run = runs.get(rid)
        field = "thread_id" if kind == "codex_thread_v1" else "turn_id"
        if run is None or run[0] != owner_scope or not isinstance(run[1], dict) or run[1].get(field) != value:
            issue("unbound_provider_identity", rid)
    for rid, receipt in receipts.items():
        if receipt["operation"] == COMMAND and rid not in runs:
            issue("provider_run_missing", rid)
    return summary
