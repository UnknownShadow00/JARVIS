# Attended one-turn staging qualification

**Current state:** execution and reconciliation are off. This procedure needs fresh owner approval for host changes and a single subscription turn. The two previous Phase 1A turns supplied no authorization for this canary. The database and request ID belong exclusively to this staging campaign.

## Custody before activation

Complete the protected installation and history-only grant in INSTALL_AND_ROLLBACK.md. Use a private local TTY without input/session recording, screen sharing, shell tracing or output redirection. The trusted root issuer uses only Python's standard library. Run in the same owner shell as the installation commands.

```bash
cd /
Q=/opt/jarvis-provider/qualification-1b1
stage() { sudo -u jarvis-backend-stage -- /usr/bin/env -i PATH=/usr/bin:/bin HOME=/var/lib/jarvis-phase1b1 /usr/bin/python3.14 -IB "$Q/staging/canary.py" "$@"; }
owner() { sudo /usr/bin/python3.14 -IB "$Q/staging/issuer.py" "$@"; }
stage settings
owner prepare-custody
owner bind-account
```

Expect execute=false, reconcile=false, budget=1 and concurrency=1. The issuer verifies the dedicated nologin principal and private group, creates an empty 0700 campaign directory and four independent 32-byte keys. Under /etc/jarvis-phase1b1 the keys and approvals are root-owned, group-readable by the trusted backend and inaccessible to UID 1002. The four keys serve ledger integrity, recovery authorization, task permits and account identity binding. Only the owner writes to this directory. The backend uses symmetric verification and is inside the trusted computing base. A compromised backend able to read the signing key is outside this protection. Production key separation or a signing service needs an independent design decision.

At the private prompts enter independently verified app-server userId and quota accountId for the intended account and workspace. Only their keyed tag is retained. Neither value is an email, login code, API key or token. If authoritative expected values are unavailable, stop before bind-account and request a separately authorized, read-only identity enrollment ceremony. Do not guess them, decode authentication storage or adopt an unverified first response. The canary requires existing subscription authentication.

The keys, binding tag, signed permits, witness and SQLite state stay on the protected host. Keep them out of reports, chat, shell arguments and provenance bundles. Root and the trusted service account are the custody boundary. Handle compromise or loss by revoking both rules and preserving the campaign, then seeking owner review of rotation, witness continuity and any secured backup. Replacing a key mid-campaign invalidates identity or integrity checks.

## Window and expected result

The only approved content is “Return exactly the integer 17.” The fixed request ID is b87d329c-544a-4fe3-891c-144246871c22. Execution accepts one permit bound to the request digest, scope, enrolled store, generation, checkpoint, account tag, worker and model. Daily budget and concurrency are each one. Quota and stable subscription identity are checked inside the worker flow before a provider turn can start.

After a positive owner decision, use the execution permission block in INSTALL_AND_ROLLBACK.md. Have two terminals ready. The disposable trust reference lasts about 235 seconds and the task permit 90 seconds. Complete the authorization promptly without extending the limits or resetting the campaign.

**Terminal A** creates the private staging authority, asks root to retain its witness and waits for the owner. Leave this process open while signing from B. The CLI enables execution only for this invocation. No scheduler, network listener or persistent feature toggle is involved.

```bash
set -euo pipefail
stage enroll
sudo -u jarvis-backend-stage -- /usr/bin/cat /var/lib/jarvis-phase1b1/witness.request | owner seal-witness
stage await-one
```

**Terminal B** waits until A reports awaiting_owner=true. Use this command once and type AUTHORIZE ONE at the private TTY only after reading the exact task and request ID. The challenge is passed directly to the fixed issuer on stdin. Never paste it into a report.

```bash
set -euo pipefail
cd /
sudo -u jarvis-backend-stage -- /usr/bin/cat /var/lib/jarvis-phase1b1/one.challenge | sudo /usr/bin/python3.14 -IB /opt/jarvis-provider/qualification-1b1/staging/issuer.py authorize-one
```

**Terminal A** displays sanitized progress, token counters where available, thread/turn IDs, terminal evidence and an expected-answer boolean. A qualifying completion requires a streamed message delta, both durable IDs, independently read terminal history and result 17. A small fast task can publish several counters together. Accept only the evidence actually observed. Await the process exit before opening the same ledger again. On a failed await-one with shell errexit, start an owner shell and restore the path/function definitions from the installation and custody sections without rerunning any installation, enrollment or signing step.

Run after exit, including after an uncertain result. If a step fails, revoke remaining grants with the rollback instructions. The lookup opens the same disposable store under a fresh backend generation. History access receives only the fixed history-only grant. A verified completed pair is read again from a fresh provider process. For nonterminal rows, recovery uses the existing backend reconciler. It may return UNKNOWN. Neither path may create another turn.

```bash
admin disable-execute
if allows; then exit 1; fi
allows --history-only
stage lookup
stage history
admin disable-history
sudo /usr/sbin/visudo -c
if allows --history-only; then exit 1; fi
if pgrep -u codex-jarvis >/dev/null; then exit 1; fi
```

Retain only the sanitized outcome, provider IDs, counters, lifecycle timings if observed and verification status in the canary review. Do not capture raw stdio, identity RPCs, signed grants, full provider history or authentication files. Leave production and both persistent feature flags off.

## Failure handling

| Observation | Operator action and evidence |
| --- | --- |
| Missing or expired witness, changed keyed binding, login required, account/workspace unresolved, or quota unavailable or explicitly denied | Stop. Record the redacted reason and dispatch state. Confirm the original ledger entry. Separate a denied allowance from unavailable telemetry. No reauthentication or automatic retry. |
| sudo, release digest, UID, CA, mount, tool or origin gate mismatch | Close admission, retain the failure category and review the release and effective host policy. Do not broaden the grant or enable extra tools. |
| Timeout, broken stdio, or possible send with incomplete IDs | Preserve intent and UNKNOWN. Use only the original receipt. A missing identifier can prevent reconciliation. Do not issue another permit or choose another ID. |
| Contradictory terminal history, missing delta, unexpected result or missing provider IDs | Mark the canary incomplete, preserve evidence and revoke the two grants. A plausible answer alone cannot qualify the path. |
| Cancellation, shutdown or a completion/cancellation race | Report the independently observed terminal state or UNKNOWN. Do not force an extra live turn to reproduce offline races. |
| Witness expires before history lookup, or the CLI exits after publishing a challenge | Preserve the campaign and its single-use files. Seek a reviewed witness renewal or investigation with explicit owner approval. Do not re-enroll, overwrite a permit or remove the challenge. |
| Any unexpected security, subscription or cleanup behavior | Withdraw both grants, cease qualification and retain the receipt. An already running child needs independent process verification. |
