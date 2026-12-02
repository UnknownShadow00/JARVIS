# Offline acceptance and open gates

**PASS for offline launch preparation.** The final full rehearsal completed from a fresh directory on the archive disk. It used commit 92f3e81ed4a94012b3c3c02ffddbaced2d64d37f. All provider traffic in these tests stayed with synthetic peers. The real subscription, worker custody directory, sudo policy and service configuration were untouched.

| Gate | Verified result | Receipt |
| --- | --- | --- |
| Phase 1B backend regression and demonstration | 58 tests passed, zero errors, failures or skips. Completion yielded 17 with streamed progress. Reopening the backend preserved the result. Duplicate added zero turns. Cancellation had independently read interrupted history. Ambiguous delivery with a missing turn ID remained UNKNOWN. | evidence/backend-offline.json |
| Native protocol and tool boundary | The installed pinned 0.171.0 runtime sent one request to the isolated loopback responder and advertised zero tools. A fresh process read the original result. Account and quota responses were synthetic. | evidence/native-offline.json |
| Aurora compatibility | 19 tests passed, zero failed or skipped. Actual Electron dashboard and security suites ran using read-only source from local-application revision 5db098ba2460c5228000294e73ddc70cc4617cf9. | evidence/aurora.tap |
| Worker process and network | In a disposable user/network namespace the generated proxy and edge used a synthetic stdio child. Inner UID/GID 65534, zero capabilities, no-new-privileges, a read-only repo, masked skills/log, no default route and no upstream gate were observed. The parser accepted only the two approved HTTPS authorities. Completion and cancellation matched history. The history-only worker refused a start. Process groups were gone after shutdown. | evidence/worker-layout.json |
| Fixed backend command and restart | The existing backend invoked its literal sudo argv for execution and history. A sudo stand-in enforced exact arguments. Two child processes were reaped. A newly opened backend and independent history child recovered the original IDs with a single synthetic submission in total. | evidence/fixed-launch.json |
| Host policy preparation | The installed sudo-rs and sudo.ws parsers accepted both files. The parsed command specifications were checked. A child process reproduced the missing logging override in the original layout and the correct value after the one-line move. | evidence/policy.json |
| Root-owned installer | Root mapped inside a single-ID disposable namespace installed and checked exact bytes/modes, rejected overwrite, installed/revoked grants independently, rejected tampered bytes and retired the release with disabled rules preserved. No host sudoers write. | evidence/installer.json |
| Enrollment and owner authorization | Disposable enrollment, registry verification and actual Phase 1B permit verification passed. Disabled admission created no receipt. Seven altered bindings were rejected and an already issued permit could not be replaced. | evidence/owner-controls.json |
| Backend/worker identity | UID/GID 1002 verified. Only historical evidence identifies nexus as the old development backend. At observation no correlated active service or listener could identify a current backend UID. | evidence/identity.json |

The 77 counted unit/regression cases are the 58 backend and 19 Aurora cases. The additional receipt-based checks are reported separately. The earlier 922-case regression gate was outside this focused rerun. Neither the production GUI nor a deployed production backend participated.

## Reproduce without host installation

Run from the Nexus account on the same qualified workstation, with its existing unprivileged user namespaces, both sudo parsers, pinned runtime, offline dependency bundle and clean base worktree. The script creates a new private HDD results directory, prints its path on success and returns nonzero on a failed gate. It regenerates an allowlisted staging image and verifies its deterministic digest. It never executes the host worker launcher. Review the script and its fixtures before replaying.

```bash
set -euo pipefail
P=/mnt/nexus-archive/shared/audits/JARVIS-Phase-1B1-FEqpYkIj/packet
(cd "$P" && sha256sum --strict -c SHA256SUMS)
bash "$P/offline-check.sh"
```

## Outstanding before a real launch

- Approve and establish the dedicated staging identity. Effective sudo policy, actual service UID to UID 1002 transition, PAM/TTY I/O privacy, nested sandbox availability and process cleanup across the real privilege boundary require host verification. The disposable root namespace provided a single mapped UID and no-new-privileges. The tested stand-in did not exercise setuid or host authentication.
- Approve installation of the immutable worker and both independent fixed-command policies, the custody ceremony and the attended one-turn window. A narrow command grant still gives the trusted backend access to that command while installed. Service-account compromise is outside the owner-permit guarantee.
- Verify a trusted expected account/workspace binding. The actual account, quota, external TLS route/CA compatibility, existing private store layout and provider-assigned history IDs remain unverified in this release. No secret inventory or live probe was used.
- Retain fail-closed behavior for absent IDs, an expired witness, unexpected native runtime state, or a stale/unconfirmed account. A production rollout, persistent service and witness-renewal procedure need a separate decision after canary review.
