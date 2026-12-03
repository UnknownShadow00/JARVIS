# Observed results
| Check | Result | Environment |
|---|---|---|
| Release CRC, hashes, inventory, native pins, visible preflight | Pass | Real VM161, ordinary account |
| Native version | codex-cli 0.171.0 | Real binary, empty isolated home, no network |
| Phase 1B.2 worker boundary suite | 19 passed, 0 failed, 0 skipped on final run | Disposable namespace and verified release |
| Command parser/transport fixture | 8 denied, 2 positive controls accepted | Stand-in only, network isolated |
| Disposable staging database | Enrolled, reopened twice, two empty local receipt lookups, no ledger-head change across either read | Released stage image, ephemeral custody and synthetic keys |
| Owner Bash driver syntax | Pass | bash -n, no root commands executed |
| Actual service identity, worker path, policy, pipes and cleanup | Blocked | Owner terminal required |

The initial boundary-suite invocation mounted the image at /stage while the bundled tests expect /image, causing four fixture errors. Correcting the mount left one fixture permission error under the calling shell’s group-writable umask. Applying the private umask to the disposable harness produced 19/19. No release file changed. The stand-in's execute positive control consumed a synthetic transport opcode, with no real grant or provider. The prior 1,091 tests are historical and excluded from these counts.

On the actual host the driver separately tests the installed image with disposable databases, repeats the history-only backend initialization, checks zero exits and final absence of processes. A malformed input receives only the same fixed unarmed diagnostic. The worker does not parse it or return a history result. The real backend must reject the diagnostic as unexpected_rpc_id. A real provider history lookup needs an authorized original thread/turn and is outside this checkpoint.
