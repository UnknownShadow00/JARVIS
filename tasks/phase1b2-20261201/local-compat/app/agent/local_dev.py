"""Initialize or serve an explicitly disposable, loopback-only JARVIS store."""
from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
import secrets
import sys
from uuid import UUID, uuid4

from app.agent.authority import Authority, AuthorityError
from app.agent.enrollment import EMPTY_HEAD, OfflineEnrollment, policy
from app.agent.ledger import LedgerGuard, encode, private_directory, publish_file, read_file, strict_json
from app.agent.recovery import OperatorPermits
from app.agent.runtime import SERVICE_ACTOR, open_enrolled_store
from app.agent.storage_paths import StorageAncestry


def initialize(directory: Path) -> None:
    directory = directory.absolute()
    StorageAncestry(directory.parent)
    directory.mkdir(mode=0o700, exist_ok=False)
    private_directory(directory)
    trust = directory / "development-custody"
    anchors = directory / "anchors"
    custody = directory / "enrollment"
    for path in (trust, anchors, custody):
        path.mkdir(mode=0o700)

    ledger_key = secrets.token_bytes(32)
    publish_file(trust / "ledger.key", ledger_key)
    publish_file(trust / "observation.key", secrets.token_bytes(32))
    guard = LedgerGuard(anchors, ledger_key, str(uuid4()), initialize=True, recovery=True)
    now = datetime.now(UTC)
    reservation = dict(format="jarvis-empty-store-reservation-v1", enrollment_id=str(uuid4()),
                       store_id=guard.store_id, key_id=guard.key_id, trust_id=str(uuid4()),
                       destination=str(directory / "store"), custody=str(custody), checkpoints=str(anchors),
                       policy=policy(guard), initial_checkpoint=EMPTY_HEAD, issued_at=now.isoformat(),
                       expires_at=(now + timedelta(minutes=4)).isoformat(), disposable_only=True)
    permits = OperatorPermits(secrets.token_bytes(32))
    service = OfflineEnrollment(guard, custody, reservation, permits)
    permit = permits.issue(request_id=reservation["enrollment_id"], principal="disposable-local-initializer",
                           scope=SERVICE_ACTOR.scope, command="enroll_authority", payload=service.payload,
                           checkpoint=EMPTY_HEAD, issued_at=reservation["issued_at"], expires_at=reservation["expires_at"])
    try:
        guard.acquire(service.destination / "state.sqlite")
        witness = service.enroll(SERVICE_ACTOR, permit, disposable=True)["witness"]
        publish_file(trust / "witness.json", encode(witness))
    finally:
        guard.close()

    import yaml
    template = Path(__file__).resolve().parents[2] / "config.yaml.example"
    config = yaml.safe_load(template.read_text(encoding="utf-8"))
    config["server"].update(host="127.0.0.1", remote_access_enabled=False, enable_hotkey_listener=False,
                            enable_voice_on_startup=False, ue5_enabled=False, api_token="")
    config["models"]["ollama_base_url"] = "http://127.0.0.1:1"
    from app.memory.conversations import ConversationStore
    ConversationStore.initialize(directory / "conversations")
    config["paths"]["conversations_dir"] = str(directory / "conversations")
    config["paths"]["skills_file"] = str(directory / "skills.md")
    config["logging"]["audit_log"] = str(directory / "audit.jsonl")
    config["resource_mode"]["enabled"] = False
    publish_file(directory / "config.yaml", yaml.safe_dump(config).encode())


def open_store(directory: Path, *, observations=False) -> Authority:
    directory = private_directory(directory)
    trust = private_directory(directory / "development-custody")
    witness = strict_json(read_file(trust / "witness.json"))
    if (not isinstance(witness, dict) or witness.get("destination") != str(directory / "store")
            or witness.get("custody") != str(directory / "enrollment")):
        raise AuthorityError("enrollment_witness_mismatch")
    authority = open_enrolled_store(directory / "store/state.sqlite", directory / "anchors",
                                    read_file(trust / "ledger.key", 128), witness)
    try:
        if observations:
            verifier = OperatorPermits(read_file(trust / "observation.key", 128))
            authority.enable_capacity_observations(verifier)
        return authority
    except BaseException:
        authority.close()
        raise


def serve(directory, port, observations):
    from app.agent import runtime
    if not os.environ.get("JARVIS_API_TOKEN", "").strip():
        raise AuthorityError("set_JARVIS_API_TOKEN_before_serving")
    directory = private_directory(directory)
    os.environ["JARVIS_CONFIG_PATH"] = str(directory / "config.yaml")
    import uvicorn
    from app.config import settings
    from app.server import app
    settings.models.nexus_cpu_profile = True
    authority = open_store(directory, observations=observations)
    try:
        runtime.bind_authority(authority)
        try:
            uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)
        finally:
            runtime.close_authority()
    finally:
        authority.close()


def read_capacity(directory, port, task_id, request_id):
    """Local operator action for one existing task and one fixed capability."""
    import httpx
    from app.agent.observations import CAPABILITY, binding
    from app.agent.authority import identifier

    for value in (task_id, request_id):
        if UUID(identifier(value)).version != 4:
            raise AuthorityError("invalid_public_request_identifier")
    trust = private_directory(private_directory(directory) / "development-custody")
    witness = strict_json(read_file(trust / "witness.json"))
    token = os.environ.get("JARVIS_API_TOKEN", "")
    if not token.strip():
        raise AuthorityError("set_JARVIS_API_TOKEN_before_reading")
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"Authorization": "Bearer " + token},
                          timeout=5, trust_env=False, follow_redirects=False) as client:
            status = client.get("/execution/status").raise_for_status().json()
            enrollment = status["enrollment"]
            if (enrollment.get("verified") is not True or enrollment["enrollment_id"] != witness["enrollment_id"]
                    or enrollment["genesis"] != witness["genesis"] or CAPABILITY not in status["observation_capabilities"]):
                raise AuthorityError("observation_store_or_capability_mismatch")
            previous = client.get("/requests/" + request_id)
            if previous.status_code == 200:
                receipt = previous.json()
                if receipt["operation"] != CAPABILITY or receipt["result"]["task_id"] != task_id:
                    raise AuthorityError("request_conflict")
                return {**receipt, "replayed": True}
            if previous.status_code != 404:
                previous.raise_for_status()
            task = client.get("/tasks/" + task_id).raise_for_status().json()
            if task["status"] != "pending" or task.get("execution") or task.get("cancel_requested"):
                raise AuthorityError("observation_task_not_held")
            head = {k: status["ledger_integrity"][k] for k in ("sequence", "sha256", "checkpoint_hash")}
            now = datetime.now(UTC)
            permit = OperatorPermits(read_file(trust / "observation.key", 128)).issue(
                request_id=request_id, principal="disposable-local-operator", scope=SERVICE_ACTOR.scope,
                command=CAPABILITY, payload=binding(witness["store_id"], status["owner_generation"], task_id),
                checkpoint=head, issued_at=now.isoformat(), expires_at=(now + timedelta(seconds=45)).isoformat())
            receipt = client.post("/execution/observations", json=dict(
                request_id=request_id, task_id=task_id, capability=CAPABILITY, permit=permit)).raise_for_status().json()
            saved = client.get("/requests/" + request_id).raise_for_status().json()
            if saved != {k: v for k, v in receipt.items() if k != "replayed"}:
                raise AuthorityError("observation_receipt_mismatch")
            return receipt
    except httpx.HTTPStatusError as exc:
        raise AuthorityError(f"observation_http_{exc.response.status_code}") from None
    except httpx.RequestError:
        raise AuthorityError("observation_service_unavailable") from None
    except (KeyError, TypeError, ValueError):
        raise AuthorityError("observation_invalid_service_response") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init").add_argument("directory", type=Path)
    server = commands.add_parser("serve")
    server.add_argument("directory", type=Path)
    server.add_argument("--port", type=int, default=8000)
    server.add_argument("--enable-observations", action="store_true")
    observe = commands.add_parser("read-capacity", help="approve and read capacity for one held development task")
    observe.add_argument("directory", type=Path)
    observe.add_argument("--port", type=int, required=True)
    observe.add_argument("--task-id", required=True)
    observe.add_argument("--request-id", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            initialize(args.directory)
        else:
            if not 0 <= args.port <= 65535:
                parser.error("port must be in 0..65535")
            if args.command == "serve":
                serve(args.directory, args.port, args.enable_observations)
            else:
                print(json.dumps(read_capacity(args.directory, args.port, args.task_id, args.request_id), indent=2))
    except FileExistsError:
        parser.exit(1, "Initialization requires a new directory. Preserve existing state for restart or inspection.\n")
    except (AuthorityError, OSError) as exc:
        code = exc.code if isinstance(exc, AuthorityError) else type(exc).__name__
        parser.exit(1, f"Local application {args.command} failed ({code}). Check private state, custody and configuration.\n")


if __name__ == "__main__":
    sys.exit(main())
