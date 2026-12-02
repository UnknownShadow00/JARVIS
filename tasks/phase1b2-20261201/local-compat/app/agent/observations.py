"""Fixed local observations on explicitly approved, held authority tasks."""
from __future__ import annotations

from hashlib import sha256
import os
import uuid

from app.agent.authority import AuthorityError, identifier
from app.agent.ledger import encode
from app.agent.recovery import OperatorPermits, analyze, snapshot


CAPABILITY = "host.capacity.v1"


def sample_capacity() -> dict[str, int]:
    """POSIX CPU count and physical memory capacity, with no caller input."""
    cpus = os.sysconf("SC_NPROCESSORS_ONLN")
    pages = os.sysconf("SC_PHYS_PAGES")
    page_size = os.sysconf("SC_PAGE_SIZE")
    if min(cpus, pages, page_size) < 1:
        raise AuthorityError("observation_unavailable")
    return {"online_cpus": cpus, "physical_memory_bytes": pages * page_size}


def binding(store_id, generation, task_id):
    return {"store_id": store_id, "owner_generation": generation,
            "task_id": task_id, "capability": CAPABILITY}


class ObservationExecutor:
    """Opt-in trusted embedding. The HTTP credential alone cannot invoke a read."""

    def __init__(self, authority, permits):
        if (type(permits) is not OperatorPermits or authority._ledger is None
                or authority._enrollment_status.get("verified") is not True
                or authority._ledger._key == permits._key):
            raise AuthorityError("observation_independent_authorization_required")
        self.authority = authority
        self.permits = permits

    def execute(self, actor, request_id, task_id, permit):
        authority = self.authority
        if uuid.UUID(identifier(request_id)).version != 4 or uuid.UUID(identifier(task_id)).version != 4:
            raise AuthorityError("invalid_public_request_identifier")
        auth = self.permits.authenticate(permit)
        if actor.scope != "local-service" or (auth["scope"], auth["command"], auth["request_id"]) != (
                actor.scope, CAPABILITY, request_id):
            raise AuthorityError("operator_permit_binding_mismatch")
        # Bind retries to the exact original signed request. _mutate verifies the
        # ledger before returning an existing receipt, including after a restart.
        payload = {"task_id": task_id, "capability": CAPABILITY,
                   "permit_sha256": sha256(encode(permit)).hexdigest()}

        def effect(scope):
            expected = binding(authority._ledger.store_id, authority.generation, task_id)
            self.permits.verify(permit, actor, request_id, CAPABILITY, expected)
            if auth["checkpoint"] != authority._ledger._head:
                raise AuthorityError("stale_operator_permit")
            decisions = authority.recovery_decision_status()
            if decisions.get("configured") and not decisions["verified"]:
                raise AuthorityError("recovery_reconciliation_required")
            if not analyze(snapshot(authority), scope)["consistent"]:
                raise AuthorityError("ledger_inconsistent")
            task = authority._get("task", task_id, scope)
            admission = authority.receipt(actor, task_id)
            if (task["status"] != "pending" or task["cancel_requested"] or task.get("execution")
                    or not admission or admission["operation"] != "submit"):
                raise AuthorityError("observation_task_not_held")
            try:
                result = sample_capacity()
            except (OSError, ValueError) as exc:
                raise AuthorityError("observation_unavailable") from exc
            # Never publish a sample collected after the permit deadline.
            self.permits.verify(permit, actor, request_id, CAPABILITY, expected)
            task.update(status="observed", result=result, observation_receipt_id=request_id)
            authority._put("task", task_id, scope, task)
            authority._conn.execute("UPDATE outbox SET state='observed' WHERE task_id=?", (task_id,))
            return {**payload, "binding": expected, "observation": result, "authorization": auth}

        return authority._mutate(actor, request_id, CAPABILITY, payload, effect)
