# Lifecycle results

| Durable or observed condition | Verified decision |
|---|---|
| Death before dispatch intent | Abandoned PENDING is locally failed during reconciliation. No provider turn. |
| Thread dispatch intent followed by death before confirmed IDs | UNKNOWN. The provider never receives an automatic retry. |
| Death after a possible turn send without its ID | Retain thread/possible-send state. Duplicate admission returns the original receipt. Identical recovery stops advancing ledger checkpoints. |
| Turn notice before acknowledgement | Bind the turn, inverse mapping and live/cancelling state in one transaction. An actual backend process was terminated immediately after this commit. Fresh history resolved the same ID without resubmission. |
| Worker loss after acknowledgement | Preserve known IDs and uncertainty. An unavailable history read leaves UNKNOWN; a later matching terminal history can finalize. |
| Repeated status or recovery | Existing terminal states are read locally. Active or unresolved observations use the history-only entry. No turns are submitted by that entry. |
| Cancellation before launch | Local receipt proves cancellation before dispatch. |
| Cancellation while running | Persist cancel intent and at most one interrupt. Acknowledgement by itself never proves cancellation. Verified interrupted history establishes CANCELLED. |
| Cancellation after completion or racing with success | Original completion persists when confirmed. Calling cancel again cannot introduce another provider turn. |
| Lost interrupt acknowledgement or worker loss while cancelling | A missing terminal observation remains UNKNOWN; any later state must match history. |
| Corrupt/contradictory history or wrong answer | Hold for review. Integrity checks refuse conflicting IDs and committed results that do not satisfy their signed expected digest. |

The 20-client duplicate barrier produced exactly one fresh admission and one provider turn. Reuse of the request ID with a changed payload failed. Separate tests covered scope, stale generation, expired permit, quota denial/unknown, logout, account change, network/stdio failure, malformed provider ID, malformed JSON and truncated frames. See the named checks in evidence/backend-tests.txt and the native end-to-end receipt. A provider's statement about external work is insufficient evidence of that external effect; this mission's accepted action is a bounded text result with an independent deterministic verifier.
