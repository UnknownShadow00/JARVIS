# Phase 1B.2 staging decision

**Approve the release for an attended, unarmed host qualification. Live execution requires a separate decision.** On December 1 the staged Nexus backend admitted an owner-approved synthetic task, committed launch and provider intent, received native Codex progress, verified the expected text against the signed result digest, and reopened the original authority in another process. An independent loopback responder counted one request per scenario. Restart, duplicate submission and history together added zero.

The three final native outcomes were **COMPLETED**, **CANCELLED** and **UNKNOWN**. The same result and IDs survived restart. All four supervised workers and all four native children exited zero without a forced kill. No subscription turn, API-key call, credential export, production deployment, service restart or privileged host change occurred.

The test suites passed 1091 cases across their primary runs (1091 distinct identities), plus 415 qualifying repeat executions and 59 gate controls. See TEST_RESULTS.md for the accounting. The review groups 16 corrected behaviors, including defects caught while developing this candidate. An independent Astra High reviewer rechecked the five release findings and the native exit-status evidence on the final commit.

The launch transport uses a disposable stand-in for sudo and sibling namespaces. Actual host sudo, service UID, PAM/TTY privacy, credential-store compatibility and provider entitlement remain owner gates. The root installer can install the worker and support image without issuing a live permit. A separate history-only preflight returns kernel identity before opening the worker home.

Source starts at `92f3e81ed4a94012b3c3c02ffddbaced2d64d37f` and ends at `fd652f2a7f99dfdda5684a36be852f6f3aa1d9bb`. The final tree is `8eb312fb86bc068fded779411da7a0dba27bf737`. The incremental Git bundle contains the staged commits. INSTALL_INVENTORY.csv enumerates every persistent release file. The owner can make five separate decisions in OWNER_APPROVALS.md.
