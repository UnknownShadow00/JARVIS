"""Lazy shared authority for the existing server and local CLI facades."""
from pathlib import Path
import os
import threading
from app.agent.authority import Actor, Authority, AuthorityError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SERVICE_ACTOR = Actor("local-service")
_authority = None
_execution_worker = None
_mutex = threading.RLock()


def open_enrolled_store(database, checkpoints, key, witness, *, trust_context=None, legacy_paths=()):
    """Open only with the exact externally supplied enrollment and ledger policy."""
    from app.agent.ledger import LedgerGuard
    if (type(witness) is not dict or type(witness.get("policy")) is not dict
            or witness.get("destination") != str(Path(database).absolute().parent)):
        raise AuthorityError("enrollment_witness_mismatch")
    policy = witness["policy"]
    fields = {"rollover", "epoch_capacity", "max_epochs", "recovery"}
    if set(policy) != fields | {"schema_sha256"}:
        raise AuthorityError("enrollment_invalid_checkpoint_policy")
    guard = LedgerGuard(checkpoints, key, witness.get("store_id"), trust_context=trust_context,
                        **{field: policy[field] for field in fields})
    return Authority(database, ledger=guard, enrollment_context=witness, legacy_paths=legacy_paths)


def _descriptor_bytes(name, limit):
    try:
        number = int(os.environ[name])
        if number < 3:
            raise ValueError()
        with os.fdopen(os.dup(number), "rb") as stream:
            data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError()
        return data
    except (KeyError, ValueError, OverflowError, OSError) as exc:
        raise AuthorityError("enrollment_descriptor_invalid") from exc


def _open_configured_authority():
    legacy = (PROJECT_ROOT / "data/agent_tasks.json", PROJECT_ROOT / "data/scheduled_jobs.json")
    if not any(name in os.environ for name in ("JARVIS_AUTHORITY_BINDING_FD", "JARVIS_LEDGER_KEY_FD")):
        return Authority(PROJECT_ROOT / "data/authority/queue.sqlite", legacy_paths=legacy)
    from app.agent.ledger import strict_json
    context = strict_json(_descriptor_bytes("JARVIS_AUTHORITY_BINDING_FD", 32768))
    if (not isinstance(context, dict) or set(context) != {"database", "checkpoints", "witness", "trust_context"}
            or any(type(context[k]) is not str or not Path(context[k]).is_absolute()
                   for k in ("database", "checkpoints"))):
        raise AuthorityError("enrollment_binding_invalid")
    return open_enrolled_store(**context, key=_descriptor_bytes("JARVIS_LEDGER_KEY_FD", 128), legacy_paths=legacy)


def get_authority():
    global _authority
    with _mutex:
        if _authority is None:
            _authority = _open_configured_authority()
        return _authority


def bind_authority(authority):
    """Trusted local embedding/test hook; never exposed through HTTP."""
    global _authority
    with _mutex:
        if _authority is not None:
            raise AuthorityError("authority_already_bound")
        _authority = authority


def close_authority():
    global _authority, _execution_worker
    with _mutex:
        if _execution_worker is not None and _execution_worker._task is not None:
            raise AuthorityError("execution_worker_must_stop")
        _execution_worker = None
        if _authority is not None:
            try:
                _authority.close()
            finally:
                _authority = None


def bind_offline_execution(policy, *, max_pending=128, transport=None):
    """Trusted embedding opt-in only; no environment/HTTP live execution switch."""
    global _execution_worker
    from app.agent.execution import ExecutionPipeline, ExecutionWorker
    with _mutex:
        if _execution_worker is not None:
            raise AuthorityError("execution_already_bound")
        pipeline = ExecutionPipeline(get_authority(), policy, enabled=True, max_pending=max_pending, transport=transport)
        _execution_worker = ExecutionWorker(pipeline, SERVICE_ACTOR)
        return _execution_worker


def get_execution_worker():
    with _mutex:
        return _execution_worker


def execution_readiness():
    worker = get_execution_worker()
    status = worker.readiness() if worker else {
        "synthetic_execution_enabled": False, "execution_worker_ready": False,
        "execution_worker_failure": None, "real_execution_enabled": False,
        "transport": {"configured": False, "mode": "disabled", "real_execution_enabled": False},
    }
    with _mutex:
        status["real_execution_enabled"] = getattr(_authority, "observation_executor", None) is not None
    return status


def get_execution_pipeline():
    worker = get_execution_worker()
    if worker is None:
        raise AuthorityError("execution_disabled")
    if worker.failure is not None:
        raise AuthorityError("execution_worker_reconcile_required")
    if not worker.readiness()["execution_worker_ready"]:
        raise AuthorityError("execution_worker_not_ready")
    return worker.pipeline
