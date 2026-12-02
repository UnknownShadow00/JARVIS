# One attended subscription turn

Budget requested: **one turn maximum**, one active job, no fallback, no retry on uncertainty. Use two private operator terminals. Make a new explicit approval decision for this exact request after A–D pass. The verified preflight need not consume any turn.

- Request ID: b3e12b20-50f7-4af4-970d-f4737a47ac5b
- Authorized task: `Return exactly the integer 17.`
- Model: gpt-6.2-sol, pinned 0.171.0 subscription runtime.
- Required evidence: durable launch and dispatch intent, returned thread and turn, at least one streamed delta, matching provider terminal history, exact expected result and fresh recovery that creates no turn.
- State: isolated /var/lib/jarvis-phase1b2 campaign; no HTTP listener, scheduler or permanent service activation.

## Terminal A

Continue in the shell from EXACT_INSTALL_COMMANDS.md. The exit trap revokes remaining grants, including after failed checks. Keep this terminal open. If this shell or host is lost, use the explicit rollback procedure immediately after regaining access.

```bash
set -euo pipefail
cd /
close_window() {
    for g in execute history; do
        if sudo /usr/bin/test -f "/etc/sudoers.d/jarvis-phase1b-$g"; then
            admin "disable-$g" || echo "Operator revocation required for $g" >&2
        fi
    done
}
trap close_window EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if pgrep -u codex-jarvis >/dev/null; then exit 1; fi
admin verify-release
admin install-execute < "$Z"
allows
allows --history-only
deny allows extra
deny allows --history-only extra
sudo /usr/bin/sudo -ll -U "$S"
stage enroll
sudo -u "$S" -- /usr/bin/cat /var/lib/jarvis-phase1b2/witness.request | owner seal-witness
stage await-one
admin disable-execute
deny allows
stage lookup
stage history
admin disable-history
sudo /usr/sbin/visudo -c
deny allows --history-only
if pgrep -u codex-jarvis >/dev/null; then exit 1; fi
trap - EXIT INT TERM
```

## Terminal B

Wait for Terminal A to display awaiting_owner and the expected request ID. Read the private prompt. Only after an affirmative decision, type AUTHORIZE ONE. This single command publishes both envelopes together. Appropriately private terminal and audit settings are essential.

```bash
set -euo pipefail
cd /
sudo -u jarvis-backend-stage -- /usr/bin/cat /var/lib/jarvis-phase1b2/one.challenge | sudo /usr/bin/python3.14 -IB /opt/jarvis-provider/qualification-1b2/staging/issuer.py authorize-one
```

If time expires, a grant is partial, cancellation is uncertain, the CLI exits unsuccessfully, or the answer/history disagrees, retain the campaign and use local status. Do not rerun submit, issue another request ID, clear the interlock or increase the budget. An owner-approved later history-only lookup can inspect the original pair while its authorization remains valid. The prior Phase 1A budget and this offline qualification authorize zero live turns.
