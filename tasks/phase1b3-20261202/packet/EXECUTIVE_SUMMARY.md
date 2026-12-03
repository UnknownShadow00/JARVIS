# VM161 unarmed qualification checkpoint
Observed on nexus-services at 2026-12-02T18:43:49-06:00 as nexus (UID 1000). Phase 1B.3 remains open. The authorized operator step requires interactive sudo authentication. No privileged installation command ran in this session.

| Gate | Result |
|---|---|
| Public release, host, pins and available destination checks | PASS |
| Root-owned installation | BLOCKED, both destination trees absent |
| Staging identity | BLOCKED, account and group absent |
| Effective staging sudo policy | UNTESTED |
| Real service to UID 1002 transition | UNTESTED |
| Private host stdio and PAM/session recording | UNVERIFIED |
| Installed history diagnostic, backend Session and shutdown | UNTESTED |
| Revoke temporary history grant | INAPPLICABLE so far, never installed |
| Execution and reconciliation defaults | Both false. Execute grant and live window absent. Zero provider turns. |

Run the single terminal block in RELEASE_INSTALLATION_RESULT.md. Return the operator receipt path. A failure leaves a restart point for inspection. Check the live paths and effective policy at that time before accepting a later result.
