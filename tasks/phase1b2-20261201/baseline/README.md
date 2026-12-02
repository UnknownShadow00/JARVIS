# JARVIS Phase 1B.1 worker launch review

**Decision requested:** approve or decline a dedicated staging principal, the pinned release, two independently revocable sudo rules, trust-key custody and one attended subscription turn. Offline preparation passed. No installation, account change, live turn or production rollout occurred.

The source is the clean Phase 1B worktree at commit `92f3e81ed4a94012b3c3c02ffddbaced2d64d37f`. Nine of the ten worker files match the commit byte for byte. The only candidate change moves the namespace environment reset before the launcher's logging override. The baseline child lost `RUST_LOG=off`. The corrected child retained it. See WORKER_DELTA.patch and evidence/policy.json. The backend, Aurora and the pinned Codex binary were unchanged.

## Identity and launch decision

On nexus-services, codex-jarvis has UID and primary GID 1002, with no supplementary group outside 1002. The last documented backend ran the local development entry point as nexus (UID 1000) on loopback port 18080. At inspection there was no matching running process, listener, system or user service, or named/Compose backend container. A current service UID could not be verified. The nexus account has administrative group memberships. The proposed rules therefore name a new, dedicated nologin staging identity, jarvis-backend-stage. The owner must approve that identity before using the host procedure. The packaged canary instantiates the existing backend directly under that identity and opens a disposable enrolled database. It does not register a production service or expose an HTTP route.

## Review order

1. Read OFFLINE_RESULTS.md for the receipts and coverage limits.
2. Review INSTALL_AND_ROLLBACK.md, release_admin.py, both files under policy/, WORKER_SHA256SUMS and WORKER_DELTA.patch. Worker files install root-owned and read-only to both runtime identities. Privileged administrators retain the ability to replace a release.
3. Read CUSTODY_AND_CANARY.md and review staging/issuer.py, staging/canary.py and staging/settings.json before approving custody or a turn. Both feature flags default to false. The one-shot staging CLI enables the requested operation only for its own lifetime.
4. Use the release and archive digests to verify the materials. The first host credentialed launch, effective sudo permissions, expected account binding and real subscription quota are outstanding acceptance items. Only the owner can authorize those operations.

The ZIP contains reviewable source and bounded offline evidence. build_stage_image.py reconstructs the larger qualification runtime locally from pinned Git source and previously installed dependencies. offline-check.sh replays the offline gates without installing the worker. All IDs in the supplied provider receipts are synthetic.
