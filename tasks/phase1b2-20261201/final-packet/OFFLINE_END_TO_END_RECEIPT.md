# Final offline receipt

The real Backend used the production sudo argument vector, a fresh enrolled authority and a root-published synthetic service permit. A local socket stood in for the privilege transition. The supervisor used the shipping mount builder and native relay, the pinned binary and a real app-server speaking stdio. The fixture substituted account/quota RPCs and the inference URL. External routing and real credentials were absent. Exec-side and history-side transport checks ran in the actual private runtime layout. Outer host UID transition, root issuer ceremony and external TLS were tested only as separately identified fixtures or left for approval.

The native endpoint independently recorded the model and tool count. The controller verified that the durable launch-intent timestamp preceded each launch, reopened each database in a new OS process, replayed the original submission, and used only the original IDs. The one authorized synthetic computation per scenario had an exact expected text of 17.

| Scenario | Before restart | After restart | Native POSTs | Added by restart |
|---|---|---|---:|---:|
| Normal plus fresh history process | COMPLETED, streamed delta, exact answer and signed digest verified | COMPLETED, same thread/turn, same answer | 1 | 0 |
| Cancellation after the endpoint received the request | CANCELLED with independently read interrupted history | CANCELLED | 1 | 0 |
| Native accepted work; acknowledgement deliberately interrupted | UNKNOWN with durable thread and possible turn send | UNKNOWN; repeated reconciliation created no work | 1 | 0 |

Four worker launches and four native children exited zero. None required forced termination. The image/UID, caps, resource limits, clean environment, no-route and zero-tool assertions ran in the child. Evidence with per-case IDs, stage timings, independent counts, progress and exit codes is in evidence/handoff-integration.json. The Phase 1B HTTP fixture also exercised the authenticated application routes with a synthetic stdio provider. Its evidence is in evidence/handoff-backend.json.

## Reproduction on the qualified Nexus host

Run from the extracted, verified packet. This creates a fresh temporary worktree and disposable databases. It uses already installed dependencies and the pinned binary. It does not invoke host sudo, mount worker credentials or open an external model connection.

```bash
set -euo pipefail
umask 077
J='/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS'
P="$PWD"
(cd "$P" && sha256sum --strict -c SHA256SUMS >/dev/null)
git -C "$J" bundle verify "$P/PHASE1B2.bundle"
T=$(mktemp -d /tmp/jarvis-1b2-replay-XXXXXXXX)
git clone --quiet --no-checkout --shared "$J" "$T/source"
git -C "$T/source" fetch --quiet "$P/PHASE1B2.bundle" refs/heads/staging/phase1b2-20261201
git -C "$T/source" checkout --quiet --detach FETCH_HEAD
cd "$T/source"
test "$(git rev-parse HEAD)" = fd652f2a7f99dfdda5684a36be852f6f3aa1d9bb
/usr/bin/python3.14 -IB qualification/phase1b2/offline.py
/usr/bin/python3.14 -IB qualification/phase1b/rehearse.py
/usr/bin/python3.14 -IB qualification/phase1b/runtime_rehearsal.py
mkdir -m 0700 "$T/tmp"
TMPDIR="$T/tmp" /usr/bin/python3.14 -IB scripts/offline_acceptance.py --output-dir "$T/gates"
```
