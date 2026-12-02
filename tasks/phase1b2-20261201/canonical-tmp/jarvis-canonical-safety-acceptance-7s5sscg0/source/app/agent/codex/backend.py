"""Authority-owned, receipt-bound Codex runs. Only trusted local embedding configures a worker."""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import hashlib
import hmac
import os
from pathlib import Path
import stat
import re
import json
import threading
import time
import uuid

from app.agent.authority import AuthorityError, canonical, identifier, text
from app.agent.recovery import OperatorPermits
from app.brain.kill_switch import is_active
from .policy import Stop
from .session import CREDENTIAL, LAUNCH, MODEL, Session

from .worker import trusted_release
from .records import BUSY, COMMAND, FINAL, KIND, TRANSITIONS


def now():
    return datetime.now(UTC).isoformat()


def demand(ok, reason):
    if not ok:
        raise AuthorityError(reason)


def status(authority, actor, request_id):
    scope = authority._scope(actor)
    with authority._mutex:
        authority._fence()
        row = authority._get(KIND, identifier(request_id), scope)
        if row["generation"] != authority.generation and row["state"] not in FINAL | {"UNKNOWN"}:
            row.update(state="UNKNOWN", reason="owner_generation_changed")
        return {k: v for k, v in row.items() if k not in ("account_binding", "owner", "instance")}


class InstalledPermit(OperatorPermits):
    """The root issuer publishes an immutable signed envelope. No signing key enters the service."""
    path = Path("/etc/jarvis-phase1b2-window/active/one.permit")

    def __init__(self):
        pass

    def issue(self, **_):
        raise AuthorityError("operator_issuer_required")

    def authenticate(self, permit):
        try:
            for parent in self.path.parents:
                st = parent.lstat()
                demand(stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022,
                       "operator_authentication_failed")
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as stream:
                st = os.fstat(fd)
                demand(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_gid == os.getgid()
                       and st.st_nlink == 1 and stat.S_IMODE(st.st_mode) == 0o440
                       and st.st_size <= 32768, "operator_authentication_failed")
                expected = stream.read(32769)
            from app.agent.ledger import encode
            demand(hmac.compare_digest(expected, encode(permit)), "operator_authentication_failed")
            return permit["body"]
        except (OSError, ValueError, KeyError, TypeError):
            raise AuthorityError("operator_authentication_failed") from None


class Backend:
    def __init__(self, authority, actor, permits, principal, identity_key, expected_identity, *,
                 execute=False, reconcile=False, daily_budget=2, concurrency=1, timeout=60,
                 pause_seconds=300, fixture=None, expected_result=None):
        demand(authority._ledger and authority._enrollment_status.get("state") == "VERIFIED",
               "enrollment_required")
        demand(type(permits) in (OperatorPermits, InstalledPermit) and type(identity_key) is bytes and len(identity_key) >= 32
               and isinstance(expected_identity, str) and re.fullmatch("[0-9a-f]{64}", expected_identity),
               "provider_trust_required")
        demand(identity_key != authority._ledger._key and
               (type(permits) is InstalledPermit or permits._key not in (identity_key, authority._ledger._key)),
               "provider_independent_keys_required")
        for value, low, high in ((daily_budget, 1, 1000), (concurrency, 1, 8), (timeout, 1, 120),
                                 (pause_seconds, 1, 86400)):
            demand(type(value) is int and low <= value <= high, "provider_invalid_limit")
        demand(type(execute) is bool and type(reconcile) is bool, "provider_invalid_flag")
        demand(fixture is None or authority.allow_simulation, "provider_fixture_forbidden")
        demand(expected_result is None or type(expected_result) is str and 0 < len(expected_result.encode()) <= 16384,
               "invalid_expected_result")
        self.result_digest = hashlib.sha256(expected_result.encode()).hexdigest() if expected_result is not None else None
        self.a, self.actor, self.permits = authority, actor, permits
        self.scope = authority._scope(actor)
        self.principal, self.key, self.tag = text(principal, 128), identity_key, expected_identity
        self.execute, self.reconciliation = execute, reconcile
        self.daily, self.capacity, self.timeout, self.pause = daily_budget, concurrency, timeout, pause_seconds
        self.argv = LAUNCH if fixture is None else tuple(fixture)
        self.provider = "codex" if fixture is None else "codex_fixture"
        self.instance = str(uuid.uuid4())
        self.lock = threading.RLock()
        self.jobs = {}
        self.stopping = threading.Event()
        self.failure = False
        self.pool = ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="jarvis-codex")

    def readiness(self):
        worker_present = self.provider == "codex_fixture" or trusted_release()
        return {"worker_release_available": worker_present, "subscription_checked_now": False,
                "execution_enabled": self.execute and not self.stopping.is_set(),
                "reconciliation_enabled": self.reconciliation and not self.stopping.is_set(),
                "provider": self.provider, "worker_failure": self.failure, "subscription_checked_per_job": True,
                "worker_uid": 1002, "max_concurrent": self.capacity, "daily_budget": self.daily}

    def binding(self, request_id, prompt):
        demand(uuid.UUID(identifier(request_id)).version == 4, "invalid_public_request_identifier")
        text(prompt)
        demand(not CREDENTIAL.search(prompt), "provider_sensitive_input")
        return {**({"expected_result_sha256": self.result_digest} if self.result_digest else {}),
                "operation": COMMAND, "request_id": request_id, "scope": self.scope,
                "store": self.a._ledger.store_id, "generation": self.a.generation,
                "model": MODEL, "provider": self.provider, "worker_uid": 1002, "account_binding": self.tag,
                "digest": hashlib.sha256(prompt.encode()).hexdigest()}

    def _authorize(self, request_id, payload, permit, fresh=False):
        boundary = self.a.recovery_decision_status()
        demand(boundary.get("verified"), "recovery_reconciliation_required")
        demand(is_active(), "provider_shutdown")
        demand(self.provider == "codex_fixture" or trusted_release(), "provider_launcher_unavailable")
        body = self.permits.verify(permit, self.actor, request_id, COMMAND, payload)
        demand(body["principal"] == self.principal, "provider_owner_required")
        if fresh:
            from app.agent.recovery import analyze, snapshot
            demand(analyze(snapshot(self.a), self.scope)["consistent"], "ledger_inconsistent")
            demand(body["checkpoint"] == self.a._ledger._head, "stale_operator_permit")

    def _count(self, clause, params=()):
        return self.a._conn.execute("SELECT count(*) FROM records WHERE kind=? AND " + clause,
                                    (KIND, *params)).fetchone()[0]

    def _capacity(self):
        return self._count("json_extract(data,'$.state') IN (?,?,?,?,?)", BUSY)

    def _check_pause(self):
        row = self.a._conn.execute("SELECT json_extract(data,'$.until') FROM records "
                                   "WHERE kind='codex_pause_v1' AND id='subscription'").fetchone()
        demand(not row or row[0] <= time.time(), "provider_rate_pause")

    def _limit(self):
        self._check_pause()
        count = self._count("json_extract(data,'$.budget_day')=?", (now()[:10],))
        demand(count < self.daily, "provider_daily_budget")

    def submit(self, actor, request_id, prompt, permit):
        demand(self.a._scope(actor) == self.scope, "provider_scope_denied")
        payload = self.binding(request_id, prompt)
        permit = json.loads(canonical(permit))
        def effect(scope):
            demand(self.execute and not self.stopping.is_set(), "provider_disabled")
            self._authorize(request_id, payload, permit, fresh=True)
            self._limit()
            demand(self._capacity() < self.capacity and len(self.jobs) < self.capacity, "provider_capacity")
            stamp = now()
            row = {**payload, "instance": self.instance, "owner": self.a.owner_id,
                   "principal": self.principal, "authorized_until": permit["body"]["expires_at"],
                   "permit_sha256": hashlib.sha256(canonical(permit).encode()).hexdigest(),
                   "state": "PENDING", "thread_id": None, "turn_id": None, "dispatch": "none",
                   "cancel_requested": False, "interrupt_intent": False, "evidence": None,
                   "observed": None, "progress": {}, "usage": {}, "created": stamp, "updated": stamp,
                   "result": None, "reason": None, "budget_day": None}
            # Keyed subscription binding permits a scoped recovery after restart.
            self.a._create(KIND, request_id, scope, row)
            return {"task_id": request_id, "state": "PENDING", "provider": self.provider}
        with self.lock:
            # Stable logical digest deliberately excludes the rotating generation.
            receipt = self.a._mutate(actor, request_id, COMMAND, {"digest": payload["digest"]}, effect)
            if not receipt["replayed"]:
                future = self.pool.submit(self._work, request_id, prompt, permit, payload)
                self.jobs[request_id] = future
                future.add_done_callback(lambda completed: self._finished(request_id, completed))
        return receipt

    def _finished(self, request_id, completed):
        with self.lock:
            self.jobs.pop(request_id, None)
            if completed.exception() is not None:
                self.failure = True
                self.stopping.set()

    def _write(self, row, **fields):
        target = fields.get("state", row["state"])
        demand(target == row["state"] or target in TRANSITIONS.get(row["state"], ()), "provider_invalid_transition")
        if target != row["state"]:
            row.setdefault("state_times", {})[target] = now()
        row.update(fields, updated=now())
        self.a._put(KIND, row["request_id"], self.scope, row)
        return row

    def _owned(self, rid):
        row = self.a._get(KIND, rid, self.scope)
        demand(row["instance"] == self.instance and row["generation"] == self.a.generation
               and row["owner"] == self.a.owner_id and row["state"] not in FINAL, "provider_claim_lost")
        return row

    def _guard_send(self, rid, permit, binding):
        row = self._owned(rid)
        demand(self.execute and not self.stopping.is_set(), "provider_shutdown")
        demand(not row["cancel_requested"], "provider_local_cancel")
        self._authorize(rid, binding, permit)
        return row

    def _bind_id(self, rid, kind, value):
        row = self._owned(rid)
        self.a._create("codex_" + kind + "_v1", value, self.scope, {"request_id": rid})
        self._write(row, **{kind + "_id": value})

    @staticmethod
    def _verify_result(row, final):
        expected = row.get("expected_result_sha256")
        if expected and final["state"] == "COMPLETED":
            value = final.get("result")
            if type(value) is not str or hashlib.sha256(value.encode()).hexdigest() != expected:
                return dict(state="UNKNOWN", reason="expected_result_mismatch", observed="completed",
                            evidence="provider_history", review_required=True, result=None)
            final["result_verified"] = True
        return final

    def _pause_on_denial(self, category):
        if category == "denied":
            self.a._put("codex_pause_v1", "subscription", self.scope, {"until": time.time() + self.pause})

    def _work(self, rid, prompt, permit, binding):
        session = None
        try:
            with self.a._transaction():
                row = self._guard_send(rid, permit, binding)
                self._write(row, launch_intent_at=now())
            session = Session(self.argv, self.key, self.tag, self.timeout)
            session.open()
            @contextmanager
            def effect_guard():
                # Serialize local cancellation and the first write, never the provider acknowledgement.
                with self.a._mutex:
                    self.a._fence()
                    session.check()
                    self._guard_send(rid, permit, binding)
                    self._check_pause()
                    yield
            session.effect_guard = effect_guard
            with self.a._transaction():
                row = self._guard_send(rid, permit, binding)
                self._limit()
                self._write(row, state="DISPATCH_INTENT", dispatch="thread_possible", budget_day=now()[:10],
                            quota_windows=session.windows)
            tid = session.start_thread()
            with self.a._transaction():
                self._bind_id(rid, "thread", tid)
            def before_turn():
                with self.a._transaction():
                    row = self._guard_send(rid, permit, binding)
                    self._check_pause()
                    self._write(row, dispatch="turn_possible")
            def bind_notice(uid):
                with self.a._transaction():
                    row = self._owned(rid)
                    demand(row["dispatch"] == "turn_possible", "unexpected_turn")
                    self._bind_id(rid, "turn", uid)
                    row = self._owned(rid)
                    self._write(row, state="CANCEL_REQUESTED" if row["cancel_requested"] else "RUNNING",
                                dispatch="acknowledged")

            session.on_turn_notice = bind_notice
            uid = session.start_turn(prompt, before_turn)
            with self.a._transaction():
                row = self._owned(rid)
                if row["turn_id"] is None:
                    self._bind_id(rid, "turn", uid)
                    row = self._owned(rid)
                demand(row["turn_id"] == uid, "unexpected_turn")
                self._write(row, state="CANCEL_REQUESTED" if row["cancel_requested"] else "RUNNING",
                            dispatch="acknowledged", observed=session.observed)
            next_publication = 0
            while True:
                session.check()
                demand(not self.stopping.is_set() and is_active(), "provider_shutdown")
                with self.a._transaction():
                    row = self._owned(rid)
                    interrupt = row["cancel_requested"] and not row["interrupt_intent"] and not session.observed
                    if interrupt:
                        self._write(row, interrupt_intent=True)
                    if session.observed or time.monotonic() >= next_publication:
                        if row["progress"] != session.progress or row["observed"] != session.observed:
                            self._write(row, progress=session.progress, observed=session.observed, usage=session.usage)
                        next_publication = time.monotonic() + 1
                if session.observed:
                    break
                if interrupt:
                    acknowledged = session.interrupt()
                    with self.a._transaction():
                        self._write(self._owned(rid), interrupt_acknowledged=acknowledged)
                else:
                    session.poll()
            final = session.history(session.observed)
            with self.a._transaction():
                self._pause_on_denial(final.get("category"))
                row = self._owned(rid)
                self._write(row, **self._verify_result(row, final), usage=session.usage, progress=session.progress)
        except Exception as exc:
            reason = exc.reason if isinstance(exc, Stop) else exc.code if isinstance(exc, AuthorityError) else "provider_unavailable"
            category = exc.category if isinstance(exc, Stop) else "local"
            with self.a._transaction():
                row = self.a._get(KIND, rid, self.scope)
                if row["state"] not in FINAL:
                    self._owned(rid)
                    state = "UNKNOWN" if row["dispatch"] != "none" else "FAILED"
                    if row["cancel_requested"] and row["dispatch"] in ("none", "thread_possible") and reason == "provider_local_cancel":
                        state = "CANCELLED"
                    self._pause_on_denial(category)
                    self._write(row, state=state, category=category, reason=reason,
                                review_required=category == "security" or reason in
                                ("terminal_disagreement","terminal_unverified","unexpected_turn","unexpected_thread",
                                 "unexpected_second_turn","turn_history_mismatch","unexpected_rpc_id","identifier_collision"),
                                observed=row["observed"] or (session.observed if session and row["turn_id"] == session.turn else None),
                                evidence="local_before_turn" if state != "UNKNOWN" else "possible_send")
        finally:
            if session:
                session.wire.close()

    def cancel(self, actor, request_id, rid):
        demand(self.a._scope(actor) == self.scope, "provider_scope_denied")
        identifier(rid)
        def effect(scope):
            row = self.a._get(KIND, rid, scope)
            if row["state"] not in FINAL:
                demand(self.execute and not self.stopping.is_set(), "provider_disabled")
                if row["state"] == "PENDING":
                    self._write(row, state="CANCELLED", cancel_requested=True, evidence="local_before_dispatch")
                elif row["instance"] == self.instance and row["state"] != "UNKNOWN":
                    self._write(row, state="CANCEL_REQUESTED", cancel_requested=True)
                else:
                    self._write(row, state="UNKNOWN", cancel_requested=True, reason=row["reason"] or "owner_or_delivery_uncertain")
            return {"task_id": rid, "state": row["state"]}
        return self.a._mutate(actor, request_id, "codex_cancel_v1", {"task_id": rid}, effect)

    def recover(self, actor, rid):
        demand(self.a._scope(actor) == self.scope and self.reconciliation, "provider_reconcile_disabled")
        with self.lock:
            demand(not self.stopping.is_set() and not self.jobs, "provider_busy")
            with self.a._transaction():
                row = self.a._get(KIND, identifier(rid), self.scope)
                demand(row["provider"] == self.provider and row["account_binding"] == self.tag
                       and row["principal"] == self.principal and row["store"] == self.a._ledger.store_id
                       and row["model"] == MODEL and row["worker_uid"] == 1002, "provider_binding_mismatch")
                if row["state"] in FINAL or row.get("review_required"):
                    return row
                if not row["turn_id"] or not row["thread_id"]:
                    if row["state"] == "UNKNOWN" and row["reason"] == "no_confirmed_provider_identity":
                        return row
                    if row["dispatch"] == "none":
                        return self._write(row, state="FAILED", reason="abandoned_before_dispatch", evidence="local_before_dispatch")
                    return self._write(row, state="UNKNOWN", reason="no_confirmed_provider_identity")
                demand(self.a.recovery_decision_status().get("verified"), "recovery_reconciliation_required")
                self._check_pause()
                demand(self.provider == "codex_fixture" or trusted_release(), "provider_launcher_unavailable")
                for field in ("thread", "turn"):
                    inverse = self.a._get("codex_" + field + "_v1", row[field + "_id"], self.scope)
                    demand(inverse.get("request_id") == rid, "provider_binding_mismatch")
            session = None
            try:
                argv = (*self.argv, "--history-only")
                session = Session(argv, self.key, self.tag, self.timeout)
                session.open()
                session.thread, session.turn = row["thread_id"], row["turn_id"]
                final = session.history(row["observed"])
            except Exception as exc:
                final = {"state": "UNKNOWN", "reason": exc.reason if isinstance(exc, Stop) else "provider_unavailable",
                         "category": exc.category if isinstance(exc, Stop) else "local"}
            finally:
                if session:
                    session.wire.close()
            with self.a._transaction():
                current = self.a._get(KIND, rid, self.scope)
                self._pause_on_denial(final.get("category"))
                if final.get("reason") in ("terminal_unverified", "turn_history_mismatch") and current["observed"]:
                    final["review_required"] = True
                final = self._verify_result(current, final)
                if all(current.get(k) == v for k, v in final.items()) and current.get("reconciled_generation") == self.a.generation:
                    return current
                return self._write(current, **final, reconciled_generation=self.a.generation)

    def close(self):
        with self.lock:
            self.stopping.set()
        self.pool.shutdown(wait=True)
