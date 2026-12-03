# Verify and retire the outstanding grant

Run this single block in a Nexus terminal as nexus. It authorizes one persistent change: retiring the existing, hash-matched history grant with the already installed reviewed admin tool. The verification driver stays unprivileged, requests sudo authentication once, and uses individual fixed commands. It does not install a privileged helper. It prints an admin-receipt-*.jsonl path under this recovery directory and writes checkpoints there.

```bash
cd '/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS/tasks/phase1b3-20261202/recovery' &&
printf '%s  %s\n' 7f8ba5ee79bf68cb67d65a498c45ed369787bf297e287f9365f7118bcf3012d8 verify_and_retire.py | /usr/bin/sha256sum --strict -c - &&
/usr/bin/python3.14 -IB ./verify_and_retire.py --verify-and-retire
```

The expected rule from the reviewed package is:

```sudoers
jarvis-backend-stage nexus-services = (codex-jarvis:codex-jarvis) NOPASSWD: NOSETENV: /usr/bin/python3.14 -IB /opt/jarvis-provider/phase1b/worker.py --history-only
```

The driver verifies the protected installer SHA-256 8cd60e8b02d9427c52aaae781043bd6a71f965b18fe12389108c75353b2d4549, the active history file SHA-256 be180df388f1cd6f5ef353dd70e52b77d98ff435ca3b1aeac828f81d5ac92332, ancestors relevant to its use, file modes and the empty retired destination. It checks syntax, records sudo I/O configuration, checks the installed image and worker, parses the actual stage command listing, and checks exact positive/negative requests. Only the existing unarmed grant may launch the fixed diagnostic and the installed backend's initialization probe. No real auth or provider operation is required. UNKNOWN capture results remain visible for a later live decision.

Once the active grant is identified and pinned, a finally block attempts the reviewed disable-history action even when a diagnostic or policy check fails. The action renames the rule to /etc/sudoers.d/.jarvis-phase1b-history.disabled. It rechecks syntax, both active paths, retired hash, zero effective grants, both denied modes, worker cleanup and the absent authorization window. If the rule was already retired it verifies that state without regranting it. A mismatched rule or untrusted helper stops mutation. A failed or interrupted retirement must be reconciled from its receipt and actual paths. Do not rerun an uncertain mutation or delete a retired marker.

Return the printed receipt path. PASS/FAIL/UNVERIFIED decisions are automatic. No manual interpretation or privacy attestation is requested.
