# Staged source changes

| Component | Behavior in this release |
|---|---|
| backend.py and records.py | Commit launch intent before fork. Bind a validated turn notice, reverse mapping and acknowledgement state atomically, including cancellation state. Preserve confirmed IDs if the RPC reply disappears. Verify a signed expected-result digest for an attended run and check completed results during ledger integrity analysis. Repeated identical UNKNOWN recovery stops writing new checkpoints. |
| session.py and wire.py | Enforce single-flight response IDs, bounded frames/session duration, per-send guards, safe recovery-only reads, numeric quota-window telemetry, secret-pattern withholding and process-group shutdown. |
| worker.py and containment | Require a root-issued worker window, exact UID/group and protected files. Atomically reserve one isolated native store, check auth-file identity on later lookup and constrain runtime resources. Open the execution origin gate only on the execution path. |
| native.py | Validate requests and responses on both sides of stdio. Enforce account, quota, personal reserve, expiry, approved text, current thread/turn and terminal cleanup. The underlying model provider has explicit zero HTTP/stream retries. |
| issuer.py, canary.py, release_admin.py | Use a root-private issuer key and a single publication point. Recheck the full canary predicate after restart. Independently revoke fixed sudo grants. Prevent re-enabling a retired grant. Support an unarmed diagnostic through the existing history command. |
| Qualification | Real app-server plus independent loopback counting, simulated account/quota replies, three real backend restarts, owner publication failure, explicit denial/error, hard process death, malformed streams, duplicate admission, resource and exit assertions. Updated source digests preserve all existing canonical test identities. |

The Git bundle starts at `92f3e81ed4a94012b3c3c02ffddbaced2d64d37f` and ends at `fd652f2a7f99dfdda5684a36be852f6f3aa1d9bb`. FILES_CHANGED.csv gives both source digests for modified files. INSTALL_INVENTORY.csv and evidence/release.json identify the shipping bytes separately from test-only fixtures. Aurora rendering, production deployment and dependency versions were outside this source change.
