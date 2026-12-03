# VM161 recovery result

The original driver has exited. Its receipt ends at 19:54:00 local time immediately after a positive history policy listing. There is no final exit, diagnostic or retirement milestone. The earlier receipt from another attempt stopped before installation. The cause of the later driver's exit is undetermined. **The history grant is still installed.** Preserve the release and stage account.

| Requirement | Assessment | Observed evidence |
|---|---|---|
| Release installed, correct bytes, owners and modes | PASS | Pinned 1B.2 ZIP. All 16 worker and 290 qualification files matched, each a single-link regular file, root:root 0444. The 36 expected directories were root:root 0555. No extra entries. Existing executable ancestry passed. CSV includes every installed file. |
| Stage and worker identities | PASS | NSS gives jarvis-backend-stage 999:981, sole group 981, protected state 0700, nologin. Worker is 1002:1002, sole group 1002. |
| Filesystem access restrictions tested during installation | PASS for tested paths | The authenticated operator driver recorded B passed. It tested the service's inability to traverse the worker home, read permit.key, modify the release or reach the protected project state, and the worker's inability to traverse staging state and trust. Current top-level modes match. The administrator step checks stage denials again without opening secret files. |
| Installed image and disposable database | PASS | Prior operator receipt records that the installed image opened and reopened its disposable database. No repeat enrollment. |
| Backend execute and reconcile flags | PASS | Both false in hash-verified installed settings. The active window and both pending/revoked window names inspected were absent. |
| Named execution permission | PASS, absent | No active or retired execution rule at the reviewed paths. The sudo journal has no install-execute or live ceremony command since the attempt began. |
| Temporary history revocation | **FAIL** | /etc/sudoers.d/jarvis-phase1b-history still exists, root:root 0440, regular, one link, 164 bytes. Its retired counterpart is absent. The journal has zero disable-history commands. |
| Current effective stage command set | UNVERIFIED | The original host receipt passed syntax and positive exact history lookup. Today's sudo-rs refuses other-user listing without interactive authentication. The protected file bytes and inherited/alternate grants require the administrator step. |
| Inherited environment and command denials | UNVERIFIED on actual worker | Reviewed Wire uses fixed PATH and LC_ALL, cwd /, pipes, new process session and suppressed stderr. Sudo journal records policy inquiries for missing/extra arguments, root run-as and alternate script. No successful final denial receipt or actual worker environment was captured. |
| Actual UID/GID transition and backend history diagnostic | UNVERIFIED | Existing account identity only. No worker invocation appears in the available sudo command events. No qualifying exit or backend Session receipt exists. |
| Worker processes at observation | PASS | No process owned by UID 999 or 1002. No original owner-unarmed.sh process. This is a point-in-time check. |
| Live provider use by this attempt | PASS on available host evidence | Zero observed worker commands and zero live authorization/activation events in the sudo journal since 19:53:27 local time. No live window, no execution rule, no running worker. This recovery used no provider and accessed no account credentials. No provider-side billing or account query was performed. |
| Production observations | PASS | The repeated service, container, socket and JARVIS data-metadata digest exactly matches the operator's before-install digest b92549b9bf15b9844424259578319adfbed69869a75f4001e376cf680c9615f8. Database contents were not read. |
| Host ready for Phase 1B.4 | **FAIL** | Current grant still needs retirement. Actual transition, sudo scope and worker privacy lack final host evidence. No live turn is authorized. |

The public inspection is timestamped in observed.json. The two release and identity milestones in the supplied receipt are historical. The SHA-256 of that receipt is 7d0df6ef951319ea4629b5e7ff2bf12299a523e700464c8c713b6d7aebe14035.

## Recording and process checks

| Scope | Assessment | Evidence |
|---|---|---|
| Command metadata audit | PASS, present | The journal contains sudo policy lookups with TTY, working directory, run-as and COMMAND fields. The installed sudo-rs 0.2.13 manual describes successful/unsuccessful attempt logging to syslog. No raw transcript was exported. |
| PAM session stack, visible configuration | PASS for recognized recording modules absent | Recursively resolved sudo and sshd PAM includes. All active module lines were classified. No pam_tty_audit, pam_exec or tlog module appeared. Full module list is in observed.json. |
| Sudo I/O capture | UNVERIFIED | /etc/sudo.conf has zero active plugin configuration lines. The active sudoers sources require elevated access. The terminal script parses them with the system converter, checks the exact stage listing with sudo-rs and reports ambiguous recording directives as UNVERIFIED. A successful parse alone cannot prove pipe privacy. |
| Local journal and syslog forwarding | PASS for observed local route | Merged journald configuration has ForwardToSyslog=yes. rsyslogd runs with its default configuration. Its sole config include expands to three inspected files. Auth events route to /var/log/auth.log. No remote forwarding action appeared in those rules. The emergency omusrmsg route targets local users. |
| Conventional recorder and uploader services | PASS for inspected inventory | rsyslog is active. auditd is not loaded, and searches for named tlog, journal-upload, sudo_logsrvd and SSSD units found no active service. No recognized recorder process was found in the visible process sample. |
| Operator TTY, SSH session and external collectors | UNVERIFIED end to end | One SSH include is root-readable. The terminal driver probes the operator's process ancestry and the effective SSH ForceCommand for its numeric peer tuple if available. A client, forced command on an individual authorized key, infrastructure recorder or external collector cannot be excluded by these guest checks. |
| Actual private worker stdin/stdout | UNVERIFIED | The diagnostic must prove non-TTY pipe endpoints under 1002. The unarmed code produces only identity/TTY metadata and returns before worker credential discovery or app-server launch. A successful diagnostic cannot by itself certify external capture policy. |

## Test accounting

Fresh checks verified 306 installed files and 36 directories; the original production digest reproduced. Ten policy-output test cases covered exact entries, modified options, extra authority, missing authority and operational failures. Seven synthetic recovery-control tests passed, including interruption, drift, an already retired grant, failed revocation with no retry and absence of interactive privileges. The protected branch has not been executed by this session. The previous release regression suites were not repeated.
