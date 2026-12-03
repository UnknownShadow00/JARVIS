from pathlib import Path
import csv,hashlib,io,pwd,grp,os,stat,shutil,subprocess,datetime,zipfile
t=Path(__file__).resolve().parent
packet=t/'packet'
project=t.parents[1]
zpath=next((t.parent/'phase1b2-20261201').glob('*.zip'))
def sha(data): return hashlib.sha256(data).hexdigest()
def write(name,body):
    (packet/name).write_text(body.strip()+'\n')
def cmd(*args):
    return subprocess.check_output(args,text=True).strip()
def absent(path):
    try: os.lstat(path)
    except FileNotFoundError: return True
    return False
observed=datetime.datetime.now().astimezone().isoformat(timespec='seconds')
assert not list(t.glob('operator-receipt-*')), 'Operator has started; reconcile current state before creating this pre-install checkpoint.'
assert all(absent(p) for p in ['/opt/jarvis-provider','/etc/jarvis-phase1b2-window','/etc/jarvis-phase1b2','/run/jarvis-phase1b2-review','/var/lib/jarvis-phase1b2'])
assert not list(Path('/etc/sudoers.d').glob('*jarvis-phase1b*'))
try: pwd.getpwnam('jarvis-backend-stage')
except KeyError: pass
else: raise ValueError('Staging principal now exists')
sh=sha((packet/'owner-unarmed.sh').read_bytes())
assert sh=='a9556b21b91e5923ad86ecec4b1d323228f2cb56c614b9bc0ca1a7b810fc3b6c'
verify=f"""cd '{packet}' &&
printf '%s  %s\\n' {sh} owner-unarmed.sh | /usr/bin/sha256sum --strict -c - &&
/usr/bin/env -i HOME=/home/nexus USER=nexus PATH=/usr/sbin:/usr/bin:/bin TERM="${{TERM:-xterm}}" /usr/bin/bash ./owner-unarmed.sh"""
with zipfile.ZipFile(zpath) as z: rows=list(csv.DictReader(io.StringIO(z.read('INSTALL_INVENTORY.csv').decode())))
with (packet/'INSTALLED_FILE_VERIFICATION.csv').open('w',newline='') as f:
    w=csv.writer(f);w.writerow(['absolute_path','release_sha256','release_owner','release_group','release_mode','phase_scope','observed_status','actual_sha256','actual_owner','actual_group','actual_mode'])
    for r in rows:
        p=r['absolute_path']
        assert absent(p)
        scope='PROHIBITED' if p.endswith('sudoers.d/jarvis-phase1b-execute') else 'TEMPORARY' if p.startswith('/etc/') else 'INSTALL'
        w.writerow([p,r['sha256'],r['owner'],r['group'],r['mode'],scope,'ABSENT','','','',''])
write('EXECUTIVE_SUMMARY.md',f"""# VM161 unarmed qualification checkpoint
Observed on nexus-services at {observed} as nexus (UID 1000). Phase 1B.3 remains open. The authorized operator step requires interactive sudo authentication. No privileged installation command ran in this session.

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

Run the single terminal block in RELEASE_INSTALLATION_RESULT.md. Return the operator receipt path. A failure leaves a restart point for inspection. Check the live paths and effective policy at that time before accepting a later result.""")
write('RELEASE_INSTALLATION_RESULT.md',f"""# Installation pending interactive sudo
The verified input was {zpath}, 3,620,351 bytes, SHA-256 0a26d1b0dae276a015f9cef3b7e4aecd49bfae2a839c1afc33c5cdb4640978d8. Git verified the bundled ref fd652f2a7f99dfdda5684a36be852f6f3aa1d9bb against prerequisite 92f3e81ed4a94012b3c3c02ffddbaced2d64d37f. The working copy of the worker and qualification source matched the final commit.

All 54 ZIP CRCs, all 53 SHA256SUMS entries, worker-policy installer pins and all 308 distinct inventory digests matched their payloads. The 290 regular qualification tar members had canonical relative names and unique paths. The CSV distinguishes 16 worker files, 290 support files, one temporary grant and the disallowed execution grant. Installed-file hash and ownership columns are blank because each destination was absent at this checkpoint.

| Host input | Observed SHA-256 |
|---|---|
| codex | b76a027d6b210f9a8da7aaf321dd235c700f0ef7a794d4a5314b9af6c134f0f0 |
| codex-exec-server | da2b3636f0b050e4b97da5cf8ed6b3f85621d7611105f58ee9748d8c7e2266fe |
| codex-code-mode-host | f49bd4f0c0cc73cf1ec3a719009e07ce5b6e100520d023c760cc203fb37e5c6f |
| System CA bundle | 8bdca9389f256c65e5364eda272cca7ae7a57d9034a252a1fa6a5c20d861582d |

The native version probe printed codex-cli 0.171.0 in a disposable no-network namespace with an empty home. Native files were root:root 0555. Existing destination parents and Python interpreter ancestry were root-owned, had no symlinks and denied group/other write. The initial disk checks found 101,410,955,264 bytes available on /opt and 5,768,040,448 on /run. The staging state, review directory and both trust directories were absent. A check for the specific private campaign path and inspection of protected policy require the terminal step. No search of private credential storage was performed.

## One operator action on VM161

Run in a private interactive Bash terminal as nexus. Check each displayed policy and recording prerequisite before affirming it. The Bash driver uses the reviewed prepare/A/B/C commands and disable-history action. Additional commands collect evidence or run disposable staging checks. The driver starts without root privileges. Only individual reviewed installation operations and qualification probes use sudo.

```bash
{verify}
```

The driver creates a private operator-receipt file under {t}, records milestones and prints its exact path. Return that path even if a check fails. Preserve partial installation and retired policies. Do not rerun the full block over existing state. If the terminal or host disappears during the temporary grant, follow ROLLBACK_INSTRUCTIONS.md immediately on reconnect.""")
write('SERVICE_IDENTITY.md',"""# Identity and filesystem access
At observation, NSS returned no passwd or group entry for jarvis-backend-stage. The installed worker is codex-jarvis UID/GID 1002, with only group 1002. Its home directory itself was codex-jarvis:codex-jarvis 0700. Nothing inside it was opened. No process owned by UID 1002 appeared. The current administrative user was nexus, UID 1000.

The prepared block uses the reviewed system account with its own group, /usr/sbin/nologin and /var/lib/jarvis-phase1b2. It checks only metadata for worker-home traversal and signing-key readability, and tests both principals' write and traverse permissions. It tests effective service denial at the projects ancestor, JARVIS task state, protected Docker storage and Docker socket. Production compose maps ./data to /app/data. The custody check creates separate root signing and staging ledger/recovery material. No key values enter the receipt. All effective negative tests await account creation.""")
write('EFFECTIVE_SUDO_RESULTS.md',"""# Effective command policy
Host binary reported sudo-rs 0.2.13-0ubuntu1.2. The current sudoers.d listing contained neither JARVIS rule, nor a pending or disabled JARVIS rule. sudo -n -v returned status 1 with “interactive authentication is required.” There is no stage UID against which to evaluate inherited permissions today.

The operator step checks syntax, absence of pre-existing effective grants, the full host list and the exact allowed interpreter, arguments and run-as identity. Denial probes include execute without --history-only, extra arguments, another script, shell punctuation, a different interpreter spelling, a symlinked script, Python -c, caller environment, root run-as and an unrelated command. Most use sudo policy listing. The environment probe uses the credential-free history diagnostic and requires explicit environment refusal. A successful alternate spelling or an unexplained nonzero exit stops acceptance. Review before retiring the one-use rule. No permission assertion in this report relies on a successful stand-in test.""")
write('WORKER_UID_TRANSITION.md',"""# UID transition remains unobserved
The worker account lookup succeeded. The stage account and root-owned worker entry point did not exist. No actual host worker was launched.

After the host policy gates, the reviewed nested invocation starts the service with an empty environment and invokes /usr/bin/sudo -n -u codex-jarvis -- /usr/bin/python3.14 -IB /opt/jarvis-provider/phase1b/worker.py --history-only. The receipt requires a successful exit, worker-reported UID/GID 1002, group subset {1002}, and non-TTY input/output. Two additional installed backend Session launches exercise the backend's own command constructor and diagnostic rejection. A process query at the end covers both identities.""")
write('STDIO_AND_PAM_PRIVACY.md',"""# Worker stdio and host recording
Readable /etc/pam.d/sudo included pam_limits, pam_env with user_readenv=0, common-auth, common-account and common-session-noninteractive. The inspected noninteractive session stack included pam_permit, pam_deny, pam_umask and pam_unix. Inspection of these files found no direct pam_tty_audit entry in that stack. Access to the effective privileged sudo policy, the actual operator terminal and any external recording facilities remains pending. Host privacy is unverified.

In the reviewed unarmed history branch, worker.py checks its fixed arguments, immutable release, uid/gid and window absence, emits only diagnostic fields and exits before credential discovery, creating temporary runtime files, starting a child or entering provider logic. Wire constructs pipes, a clean fixed PATH and locale, cwd /, discarded child stderr and a separate process session. The unarmed worker does not report its full environment. Non-TTY pipes alone cannot establish recording policy.

The owner must inspect effective sudo includes/defaults, PAM, terminal/SSH capture, logging plug-ins and external recording for the actual session. Stop if the private channel cannot be established. Keep existing host auditing enabled. Receipt milestones omit raw terminal transcripts and diagnostic streams.""")
write('UNARMED_TEST_RESULTS.md',"""# Observed results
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

On the actual host the driver separately tests the installed image with disposable databases, repeats the history-only backend initialization, checks zero exits and final absence of processes. A malformed input receives only the same fixed unarmed diagnostic. The worker does not parse it or return a history result. The real backend must reject the diagnostic as unexpected_rpc_id. A real provider history lookup needs an authorized original thread/turn and is outside this checkpoint.""")
write('SECURITY_FAILURES_AND_BLOCKERS.md',"""# Open blockers
1. Actual administrator authentication requires the owner’s terminal. No protected file, staging account or sudo rule was created by this checkpoint.
2. Root-only preflight must inspect existing grants/includes and exclude a private campaign. The worker home and real authentication files were left private. Effective access, aliases, environment handling, recording and actual UID transition remain unverified.
3. The helper stops if a path collides, existing policy matches unexpectedly, the service possesses another grant, an alias is allowed, or a refusal is ambiguous. Failure while the grant is active triggers reviewed disable-history and a syntax check. Loss of the terminal or power requires manual post-checks.
4. Retiring the temporary history grant creates a one-use barrier. The release administrator refuses reinstallation while its retired policy exists. A new reviewed history grant/campaign is a prerequisite for live-canary reconciliation. Preserve the retired file.

No installed-release defect was established. The absence of a successful installation receipt leaves all actual host boundary gates open.""")
write('SUDO_REVOCATION_RECEIPT.md',f"""# Temporary permission state
At {observed} the host sudoers.d directory contained no jarvis-phase1b-history, jarvis-phase1b-execute or corresponding hidden retired/pending files. There was no active staging window or stage principal. No UID 1002 process appeared. The temporary grant was never installed, so no revocation event occurred.

A successful later receipt must establish the root-controlled disabled history file, absence of both active rule files, a clean visudo parse, no remaining service grants, denial of both exact commands, absence of an active window and no surviving stage/worker processes. An interrupted receipt requires live checks before acceptance.""")
write('PRODUCTION_UNCHANGED.md',"""# Production observations
This run issued read-only checks of host metadata and used the project task directory for artifacts. It did not write a production database, change runtime or service configuration, restart services, change the firewall or alter either account.

Systemd had no loaded service matching jarvis* or aurora*. Docker returned no container matching either name, including stopped containers at the final check. Port 18080 had no listener. Port 8000 had a listener at 172.17.0.1, with ownership unattributed here. The Docker service reported active/running, zero restarts and ActiveEnterTimestampMonotonic=8501469. Two metadata snapshots of the compose-mounted JARVIS data tree returned SHA-256 de728a7c1668544ceb767acfc61e1d3800b59bfaad1bf77494fac26295bb75c4. The snapshot uses names, inode numbers, sizes, modes and change times. Database contents were never read.

The owner driver compares service/container observations, listening sockets and this data-tree metadata before and after the privileged run. Upstream production state outside this observable scope remains unverified.""")
write('NEXT_LIVE_CANARY_APPROVAL.md',"""# Phase 1B.4 decision withheld
Phase 1B.3 host acceptance is pending. Live budget now authorized is zero. A future owner decision would cover at most one attended subscription turn, one active job, zero retries and no replacement request. The approved tuple would be b3e12b20-50f7-4af4-970d-f4737a47ac5b, gpt-6.2-sol, “Return exactly the integer 17.” Acceptance requires exact 17, durable dispatch intent, original thread/turn IDs, a streamed delta and matching terminal history.

In a separately approved private operator ceremony, independently identify the expected app-server userId and quota accountId/workspace and privately enter them into the reviewed issuer. Choose a reserve of 1–99% remaining in every reported window. Unknown allowance, explicit denial, identity drift or a reserve breach blocks spending. No reserve was inferred or selected for the owner. Protect against API-key fallback. Real auth-file mount/use, egress and a live window each remain outside Phase 1B.3.

The reviewed origin gate constrains CONNECT and TLS SNI to auth.openai.com:443 and chatgpt.com:443, verifies public IPv4 routing and relies on the pinned CA. These constraints were inspected in the release. No real route, TLS session, balance query or entitlement check was attempted here.

After a separate decision, the reviewed execution activation form is `admin install-execute < "$Z"` and its revocation is `admin disable-execute`, using the protected and hash-checked release_admin.py under /run/jarvis-phase1b2-review. The reviewed canary sequence revokes execute before stage lookup and stage history on the original IDs. Lookup reads the existing database; history must match the original cursor and return 17 without starting a turn. Once this phase retires history, the original installer refuses to regrant it. A separately reviewed history authorization path is required before the future one-turn campaign can meet its acceptance criteria. No activation command was run.""")
write('ROLLBACK_INSTRUCTIONS.md',"""# Revocation and recovery
At this checkpoint all planned installation destinations were absent. No rollback is due.

If the operator terminal is interrupted after a temporary history grant may have been installed, inspect the named active/retired policy and its hash. From a private Nexus terminal use the reviewed protected helper and the following history-only part of ROLLBACK_PLAN.md. A missing /run helper after a reboot requires the reviewed protected-copy and digest check first. Preserve collisions and drift for owner review. An unexpected execute grant requires immediate separate investigation.

```bash
set -euo pipefail
R=/run/jarvis-phase1b2-review
W=/opt/jarvis-provider/phase1b/worker.py
S=jarvis-backend-stage
printf '%s  %s\\n' 8cd60e8b02d9427c52aaae781043bd6a71f965b18fe12389108c75353b2d4549 "$R/release_admin.py" | sudo /usr/bin/sha256sum --strict -c -
admin() { sudo /usr/bin/python3.14 -IB "$R/release_admin.py" "$@"; }
if sudo /usr/bin/test -f /etc/sudoers.d/jarvis-phase1b-history; then admin disable-history; fi
sudo /usr/sbin/visudo -c
sudo /usr/bin/test ! -e /etc/sudoers.d/jarvis-phase1b-execute
sudo /usr/bin/test ! -e /etc/sudoers.d/jarvis-phase1b-history
sudo /usr/bin/test ! -e /etc/jarvis-phase1b2-window/active
if sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$W"; then exit 1; fi
if sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" --history-only; then exit 1; fi
```

Inspect the complete effective sudo list for the staging identity and confirm genuine policy denials. After a grant was installed and revoked, verify the exact retired policy digest, be180df388f1cd6f5ef353dd70e52b77d98ff435ca3b1aeac828f81d5ac92332. Check for surviving worker and staging processes with pgrep -u codex-jarvis and pgrep -u jarvis-backend-stage, allowing the reviewed bounded 130-second drain. Report any residual process or unverified denial. Keep the inert release, service account, state, custody and retired rule. Do not remove a retired rule, reset a window or retire the installed release as routine cleanup.""")
names=sorted(p.name for p in packet.iterdir() if p.name!='SHA256SUMS')
assert len(names)==14
write('SHA256SUMS','\n'.join(sha((packet/n).read_bytes())+'  '+n for n in names))
out=t/'JARVIS-Phase-1B3-Unarmed-Host-Checkpoint.zip'
with zipfile.ZipFile(out,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
    for n in [*names,'SHA256SUMS']: z.write(packet/n,n)
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))==15
    pairs=[l.split('  ',1) for l in z.read('SHA256SUMS').decode().splitlines()]
    assert len(pairs)==len(names) and {n for h,n in pairs}==set(z.namelist())-{'SHA256SUMS'}
    assert all(sha(z.read(n))==h for h,n in pairs)
print(out,out.stat().st_size,sha(out.read_bytes()))
