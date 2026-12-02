from pathlib import Path
import ast
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import zipfile

base=Path(__file__).resolve().parent
src=base/"source"
out=base/"final-packet"
ev=base/"evidence"
q=src/"qualification/phase1b2"
start="92f3e81ed4a94012b3c3c02ffddbaced2d64d37f"
git=lambda *a: subprocess.check_output(["git","-C",str(src),*a])
end=git("rev-parse","HEAD").decode().strip()
assert not git("status","--porcelain")
digest=lambda data:hashlib.sha256(data).hexdigest()
sha=lambda p:digest(p.read_bytes())
def put(name,data):
    p=out/name;p.parent.mkdir(exist_ok=True,parents=True)
    p.write_bytes(data.encode() if isinstance(data,str) else data)
def report(name,data):put(name+".md",data.strip()+"\n")
def load(name):return json.loads((ev/name).read_bytes())
for f in ["release_admin.py","policy/jarvis-phase1b-execute","policy/jarvis-phase1b-history"]:
    put(f,(q/f).read_bytes())
pins=next(ast.literal_eval(n.value) for n in ast.parse((q/"release_admin.py").read_text()).body
          if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id=="PIN")
installed=[]
for name,h in pins.items():
    if name.startswith("worker/"):put(name,(src/"app/agent/codex"/name[7:]).read_bytes())
    assert sha(out/name)==h
    installed.append(("/opt/jarvis-provider/phase1b/"+name[7:] if name.startswith("worker/") else
                     "/etc/sudoers.d/"+name[7:],h,"root","root","0444" if name.startswith("worker/") else "0440"))
image=out/"stage.tgz"
if image.exists():image.unlink()
subprocess.run(["/usr/bin/python3.14","-IB",str(q/"build_stage_image.py"),str(image)],check=True)
with tarfile.open(image) as t:
    for m in t:
        assert m.isfile() and m.mode==0o444 and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts
        installed.append(("/opt/jarvis-provider/qualification-1b2/"+m.name,digest(t.extractfile(m).read()),"root","root","0444"))
with (out/"INSTALL_INVENTORY.csv").open("w",newline="") as f:
    w=csv.writer(f);w.writerow(["absolute_path","sha256","owner","group","mode"]);w.writerows(sorted(installed))
bundle=out/"PHASE1B2.bundle"
if bundle.exists():bundle.unlink()
git("bundle","create",str(bundle),"refs/heads/staging/phase1b2-20261201","^"+start)
git("bundle","verify",str(bundle))
assert git("bundle","list-heads",str(bundle)).decode().split()[0]==end
with (out/"FILES_CHANGED.csv").open("w",newline="") as f:
    w=csv.writer(f);w.writerow(["status","path","base_sha256","release_sha256"])
    for line in git("diff","--name-status",start,end).decode().splitlines():
        mode,path=line.split("\t")
        w.writerow([mode,path, digest(git("show",start+":"+path)) if mode!="A" else "",sha(src/path)])
put("checks/fixed_argv_check.py",(base/"fixed_argv_check.py").read_bytes())
files=["fixed-argv.json","handoff-integration.json","handoff-backend.json","sudo-parsers.json","native-baseline.json","1b1-fixed_launch_cage.json",
       "1b1-install_cage.json","1b1-control_cage.json"]
for name in files:put("evidence/"+name,(ev/name).read_bytes())
put("evidence/aurora-tests.txt","\n".join(x for x in (ev/"aurora.tap").read_text().splitlines() if x.startswith(("ok ","# tests ","# pass ","# fail ","# skipped ")))+"\n")
put("evidence/backend-tests.txt","\n".join(x.split(" ")[0] for x in (ev/"handoff-backend.log").read_text().splitlines() if x.startswith("test_") and x.endswith(" ... ok"))+"\n")
npm=load("npm.json")
put("evidence/dependency-audit.json",json.dumps(dict(python=load("pip.json"),electron_lock_counts=npm["metadata"]["vulnerabilities"],
    aurora_lock_counts=load("npm-aurora.json")["metadata"]["vulnerabilities"],
    electron_advisories={k:[dict(id=i["source"],title=i["title"],severity=i["severity"],url=i["url"]) for i in v["via"] if isinstance(i,dict)]
                         for k,v in npm["vulnerabilities"].items()}),indent=2)+"\n")
pkgdir=base/"baseline"
z=Path("/mnt/nexus-archive/shared/audits/JARVIS-Phase-1B1-FEqpYkIj/JARVIS-Phase-1B1-Worker-Launch-Review.zip")
receipt=dict(base=start,end=end,tree=git("rev-parse",end+"^{tree}").decode().strip(),
  phase1b1_sha256=sha(z),phase1b1_payload_entries=39,phase1b1_worker_entries=10,
  worker_pins=pins,stage_sha256=sha(image),admin_sha256=sha(out/"release_admin.py"),runtime=json.loads((src/"app/agent/codex/containment/binary-pins.json").read_bytes()),
  ca_sha256=(src/"app/agent/codex/ca.sha256").read_text().strip())
put("evidence/release.json",json.dumps(receipt,indent=2)+"\n")
canon=json.loads((base/"canonical-handoff/RESULT.json").read_bytes())
assert canon["status"]=="PASS" and canon["source_commit"]==end and canon["source_sha256"]==canon["source_after_sha256"]
integ=load("handoff-integration.json");back=load("handoff-backend.json");local=load("local-functional.json")
assert integ["status"]==back["status"]==local["status"]=="PASS" and integ["stage_sha256"]==sha(image)
assert not back["errors"] and not back["failures"] and not back["skipped"]
nlocal=local["counts"]["PASS"]
cc={key:canon[key] for key in ["source_commit","git_tree","content_tree_sha256","inventory_sha256","distinct_positive","repeat_executions","status","suites"]}
cc["controls"]={}
for name,length in [("gate22",22),("adversaries11",11),("negative14",14),("attacks12",12)]:
    path=base/"canonical-handoff"/name/"SUMMARY.json"
    cc["controls"][name]=dict(checks=length,sha256=sha(path))
put("evidence/canonical.json",json.dumps(cc,indent=2)+"\n")
put("evidence/aurora-backend.json",json.dumps({k:local[k] for k in ("status","counts","network","required_missing","unexpected_collected","executed","inventory_sha256","child_exit_code")},indent=2)+"\n")
covered=set()
for suite in canon["suites"]:
    j=json.loads((base/"canonical-handoff"/(suite["mode"]+".json")).read_bytes())
    covered.update(r["id"] for r in j["scenarios"])
overlap=len(covered & {r["id"] for r in local["scenarios"]})
nbackend=back["tests"];nbound=integ["controls"]["boundary_cases"]["passed"]
total=922+nbackend+nbound+19+nlocal
unique=total-overlap
filename="JARVIS-Phase-1B2-Staging-Acceptance.zip"
zip_path=str(base/filename)
report("EXECUTIVE_SUMMARY",f"""
# Phase 1B.2 staging decision

**Approve the release for an attended, unarmed host qualification. Live execution requires a separate decision.** On December 1 the staged Nexus backend admitted an owner-approved synthetic task, committed launch and provider intent, received native Codex progress, verified the expected text against the signed result digest, and reopened the original authority in another process. An independent loopback responder counted one request per scenario. Restart, duplicate submission and history together added zero.

The three final native outcomes were **COMPLETED**, **CANCELLED** and **UNKNOWN**. The same result and IDs survived restart. All four supervised workers and all four native children exited zero without a forced kill. No subscription turn, API-key call, credential export, production deployment, service restart or privileged host change occurred.

The test suites passed {total} cases across their primary runs ({unique} distinct identities), plus 415 qualifying repeat executions and 59 gate controls. See TEST_RESULTS.md for the accounting. The review groups 16 corrected behaviors, including defects caught while developing this candidate. An independent Astra High reviewer rechecked the five release findings and the native exit-status evidence on the final commit.

The launch transport uses a disposable stand-in for sudo and sibling namespaces. Actual host sudo, service UID, PAM/TTY privacy, credential-store compatibility and provider entitlement remain owner gates. The root installer can install the worker and support image without issuing a live permit. A separate history-only preflight returns kernel identity before opening the worker home.

Source starts at `{start}` and ends at `{end}`. The final tree is `{receipt["tree"]}`. The incremental Git bundle contains the staged commits. INSTALL_INVENTORY.csv enumerates every persistent release file. The owner can make five separate decisions in OWNER_APPROVALS.md.
""")
report("ARCHITECTURE_AND_RUNTIME",f"""
# Execution and custody

The existing authority owns request identity, generation, signed receipts, dispatch intent, budget, progress and terminal state. The backend uses the original SQLite ledger. The added fields in provider records are optional JSON fields. Earlier records remain readable without migration. A private worker campaign directory acts as a one-shot interlock and holds native session history. Its creation cannot schedule or replay work.

The admitted request follows the Phase 1B provider adapter → fixed sudo argv → root-owned Python launcher running as codex-jarvis → setpriv and bubblewrap → worker-side JSON-RPC relay → pinned app-server over stdio. The launcher creates a read-only fixture directory. The namespace has a private PID tree, no external route, no new privileges, zero capabilities and an inner UID/GID of 65534. Only the execution namespace receives a read-only bind of the approved authentication file and the Unix egress gate. Recovery receives campaign-local history and a shipped empty auth object. The backend owns the one reader on its side. The worker relay owns the native pipes. Aurora stays outside this chain.

A privileged admin installs protected bytes. The operator types independently confirmed account and workspace identifiers privately and selects a usage reserve. The root issuer retains the permit HMAC key. The backend authenticates exact bytes of a root-published envelope and uses the existing permit binding/expiry verifier. Root publishes the service envelope and worker window in one directory rename. Worker and service have different read groups. The worker receives only an independent account-comparison value, the approved prompt digest and policy bounds. Ledger and recovery secrets stay in service custody. The root directory mode permits traversal of fixed names but does not permit listing or mutation by either runtime identity.

## Source and host observations

The handoff digest was `{receipt["phase1b1_sha256"]}`. CRCs, exact member coverage, 39 payload hashes and 10 worker hashes passed before use. Compared the worker, edge, containment builder, origin gate and bridge, catalog/config, sudoers, root installer, issuer, canary, image builder, rehearsal sources and bounded receipts. Phase 1B.1's logging correction is in the staged launch chain. The default staged model remains the previously bound gpt-6.2-sol. The independent engineering reviewer ran Astra High.

The current JARVIS workspace head is `5dc7298d0` on a documentary branch. Its app tree has no changes from the shared November 21 base; Phase 1B added the provider on its separate staging branch. The Aurora local-application branch is separately pinned at `5db098ba2460c5228000294e73ddc70cc4617cf9`. Its qualified functional gate ran with this release's provider module present and dormant. These isolated branches were never merged into production.

On nexus-services, UID/GID/groups for codex-jarvis were 1002/1002/1002. The proposed service account and privileged release were absent. System/user unit and local port 18080 checks and targeted container checks found no attributable active staging backend. Generic HTTP processes did not establish a JARVIS service identity. The historical development account nexus belongs to sudo, docker and lxd. Reusing it would defeat service-to-worker isolation. The existing worker UID would join application custody and subscription custody. The proposed nologin identity is only for this isolated staging CLI. No persistent unit or listener is needed.

The three installed binaries matched the pinned 0.171.0 hashes and lengths in evidence/release.json. The Phase 1A.4 runtime packet traces those pins to the OpenAI release archive. This run verified the installed bytes and root-controlled path; it did not renew an upstream signature attestation. Only the main executable is mounted in the worker. [Pinned OpenAI release](https://github.com/openai/codex/releases/tag/rust-v0.171.0)

The Ubuntu CA package changed to 20261130ubuntu0.26.04.1. Its system bundle contains the same 112 distinct anchors as the installed Mozilla package tree; `dpkg -V ca-certificates` emitted no discrepancies. The release pins `{receipt["ca_sha256"]}`. Approving that change is an explicit trust decision.
""")
report("IMPLEMENTATION_CHANGES",f"""
# Staged source changes

| Component | Behavior in this release |
|---|---|
| backend.py and records.py | Commit launch intent before fork. Bind a validated turn notice, reverse mapping and acknowledgement state atomically, including cancellation state. Preserve confirmed IDs if the RPC reply disappears. Verify a signed expected-result digest for an attended run and check completed results during ledger integrity analysis. Repeated identical UNKNOWN recovery stops writing new checkpoints. |
| session.py and wire.py | Enforce single-flight response IDs, bounded frames/session duration, per-send guards, safe recovery-only reads, numeric quota-window telemetry, secret-pattern withholding and process-group shutdown. |
| worker.py and containment | Require a root-issued worker window, exact UID/group and protected files. Atomically reserve one isolated native store, check auth-file identity on later lookup and constrain runtime resources. Open the execution origin gate only on the execution path. |
| native.py | Validate requests and responses on both sides of stdio. Enforce account, quota, personal reserve, expiry, approved text, current thread/turn and terminal cleanup. The underlying model provider has explicit zero HTTP/stream retries. |
| issuer.py, canary.py, release_admin.py | Use a root-private issuer key and a single publication point. Recheck the full canary predicate after restart. Independently revoke fixed sudo grants. Prevent re-enabling a retired grant. Support an unarmed diagnostic through the existing history command. |
| Qualification | Real app-server plus independent loopback counting, simulated account/quota replies, three real backend restarts, owner publication failure, explicit denial/error, hard process death, malformed streams, duplicate admission, resource and exit assertions. Updated source digests preserve all existing canonical test identities. |

The Git bundle starts at `{start}` and ends at `{end}`. FILES_CHANGED.csv gives both source digests for modified files. INSTALL_INVENTORY.csv and evidence/release.json identify the shipping bytes separately from test-only fixtures. Aurora rendering, production deployment and dependency versions were outside this source change.
""")
report("WORKER_SECURITY_REVIEW","""
# Findings and independent review

Severity reflects consequences within the planned attended staging design. “Baseline” means the verified Phase 1B/1B.1 source. “Candidate” means a defect caught before this release. The controls below are repeatable using the bundled commit. Source names in the table refer to app/agent/codex or qualification/phase1b2. Each row is counted once, including one host trust-pin compatibility correction and the clean-checkout packaging defect.

| # | Origin / severity | Observed behavior and location | Fix and regression evidence |
|---|---|---|---|
| 1 | Baseline / high | staging/issuer.py gave the service read access to the owner permit HMAC. The verifier could mint matching envelopes. | Root-only signing key; InstalledPermit compares exact root-owned bytes. Boundary cases cover forged, missing, writable and linked envelopes. |
| 2 | Baseline / high | edge.Requests limited starts within one process. Starting a fresh authorized worker reset the limit, and its raw interface had no worker-side owner digest. | Worker checks an independently published grant and uses exclusive durable directory creation before touching the provider. Twenty concurrent claims admitted one. Wrong prompt, identity, thread and expired window are refused. |
| 3 | Baseline / high | containment/layout.py bound the prior subscription directory read/write, which included historical runtime state. | New isolated campaign plus a read-only bind of one selected credential during execution. Isolated native tests verify mounts, read-only fixture and absent host paths. |
| 4 | Baseline / high | Reconciliation opened the same network-enabled gate and called account/quota RPCs. | Local history has no gate, subscription credential or account RPC. The endpoint counter stayed unchanged after restart. Real host account compatibility remains pending. |
| 5 | Baseline and candidate / high | backend._work originally persisted the turn ID only after the RPC reply. The first fix left a hard-death interval with an acknowledged ID and a state that could not complete. | Commit ID, reverse binding, dispatch and RUNNING/CANCEL_REQUESTED in one transaction. Notice-only lost-reply and process-death-after-notice-commit tests recover the same turn. |
| 6 | Baseline / high for canary acceptance | A completed history item could contain the wrong answer while the authority recorded completion. | Bind the expected answer digest to the owner-approved input. A mismatch stays UNKNOWN for review. Corrupting a verified result blocks subsequent admission. |
| 7 | Baseline / medium | backend.recover wrote another checkpoint on every identical missing-ID reconciliation. | Unchanged UNKNOWN reads retain the same ledger head. See test_unknown_reconcile_idempotence. |
| 8 | Baseline / medium | wire.close escalated group shutdown only if the leader timed out. A surviving group member could retain resources after leader exit. | Keep leader PID waitable until final group termination. A synthetic descendant that ignores TERM no longer runs after close. |
| 9 | Baseline / medium | The durable-text filter missed device-code fields, common camelCase token labels and standalone formatted device codes. | Extended input/output filtering and verified a synthetic standalone code was withheld. The attended result accepts only its signed expected digest. |
| 10 | Baseline / high for revocation | release_admin.policy allowed reinstalling a disabled grant while its archived copy prevented the next normal disable. | Refuse installation when the retired path exists. Install, independent disable, rejected regrant and retirement passed in namespace root. |
| 11 | Host drift / availability | The release CA pin no longer matched the installed bundle. A real worker would stop at the pin check. | Verified current package contents, prepared the exact new digest and kept the fail-closed pin. Native layout validation checks it on every launch. |
| 12 | Candidate / high | A worker window and backend permit were originally published in two separate visible renames. A partial failure could expose one authorization. | Write both into a root-private pending directory and publish active by one rename. A simulated second-write failure leaves neither active path visible. |
| 13 | Candidate / high | An RPC error or retry notice did not always revoke prior successful worker-side account/quota evidence. | Invalidate at the beginning of each read and latch errors and retry notices. New tests reject dispatch on stale evidence and the backend's durable denial pause remains active. |
| 14 | Candidate / medium | Restart history could confirm an answer without the streaming evidence required for full canary acceptance. | All completion paths share canary.qualified. Missing delta, result commitment or verified history precludes qualification. |
| 15 | Candidate / medium | A qualification launcher accepted refusal exits, and a zero relay status alone did not establish native exit. | Assert exact zero worker exit, reap native children, capture their exit status and forced-kill flag separately. Four of each exited zero with no forced kills. |
| 16 | Release packaging / medium | The working tree had executable test launchers while the incremental bundle recorded mode 100644. A new checkout failed before dispatch. | Track both fixture shebang entrypoints at 100755. Clean bundle checkout, exact support-image rebuild and rerun of the joined demonstration passed. |

The separate Astra High reviewer identified the joint publication, stale admission, early-ID hard-death state, canary evidence and exit-accounting issues. The reviewer re-read the five security and acceptance fixes and the final receipts at commit 0544f5d1bcffb807dc40da387840b12f430f0b84 and reported all five findings and the native-exit caveat closed for offline staging. The reviewer also verified that final commit fd652f2a7f99dfdda5684a36be852f6f3aa1d9bb changed only those two fixture modes, with identical file contents. The offline disposition stands.

Task text never supplies an executable, environment, approver, MCP server or cwd. The native request body advertised zero tools in all three offline executions. The working directory is read-only. The private namespace has no shell executable, host project mount or external network route. CPU time, file size, open files, process count and core dumps have hard limits; the test child inspected those limits. Private tmpfs mounts have size bounds. The fixed runtime, Python interpreter, Git executable and root are trusted components. This qualification does not measure a universal memory bound or certify containment after arbitrary native-code compromise.
""")
report("SUDO_BOUNDARY_REVIEW","""
# Fixed service-to-worker grant

The release contains two individually removable command specifications. Both target the worker user and group on nexus-services. Installed files are root:root 0440 under /etc/sudoers.d. There are no globs or shell expansions.

```sudoers
jarvis-backend-stage nexus-services = (codex-jarvis:codex-jarvis) NOPASSWD: NOSETENV: /usr/bin/python3.14 -IB /opt/jarvis-provider/phase1b/worker.py
jarvis-backend-stage nexus-services = (codex-jarvis:codex-jarvis) NOPASSWD: NOSETENV: /usr/bin/python3.14 -IB /opt/jarvis-provider/phase1b/worker.py --history-only
```

The backend uses an argv vector with absolute sudo/interpreter/script paths, fixed run-as and noninteractive mode. Python's isolated mode ignores caller Python environment and user site imports. Worker subprocesses receive explicit environment mappings and fixed working directories. The immutable program validates its own absolute path, exact argument vector, UID, GID, groups and release ancestry. Worker files and their parents are root controlled. The real worker cannot substitute an executable under a writable ancestor. The installer accepts only named members from stdin, pins every byte, rejects non-regular, linked, writable or unexpected installed objects, and serializes its changes under a protected directory lock.

## Negative coverage

| Case requested | Evidence and boundary |
|---|---|
| Alternate executable, path substitution, extra arguments and shell punctuation | Both installed visudo parsers accepted exactly the two sources; the parsed sudo.ws specifications contained the two literal program/argument combinations. Release refuses unexpected worker argv. The command constructor, clean environment and empty shell path were checked in disposable processes. Effective sudo-rs matching for alternate path aliases is an owner test. |
| Symlink substitution and traversal | Tampered/symlinked release verification and root-held permit checks refused the fixtures. Installer derives destinations from its compiled allowlist; member names do not select filesystem paths. |
| Caller environment, PATH and cwd | Wire was launched with synthetic conflicting values and observed only its fixed PATH, no injected credential/logging variables and cwd /. Native observed RUST_LOG=off and /fixture in the actual namespace. |
| Unauthorized recovery | The history entry accepts only initialize, initialized and thread/read, and the inner filesystem has no transport gate or subscription credential. Provider account RPCs and start/config/tool operations were rejected. |
| Forged, expired or replayed permits | Signed binding, actor/scope, checkpoint, age, root publication, prompt digest and one-shot interlock were separately checked. Duplicate admissions replay their original receipt and produce no second start. |
| Cross-request identities | Inverse ledger mapping is unique and checked during reconciliation. Typed worker guards pin the original returned thread and turn for dispatch/cancel. Changed identity or corrupt mapping blocks work. |
| Work outside the sandbox | Namespace observations included no host project, Docker socket, normal shell or default route. /fixture refused a write. The native responder counted zero advertised tools. |

In the disposable namespace the exact-argv stand-in rejected eight unauthorized vectors and accepted both authorized positive controls. See evidence/fixed-argv.json. The standalone reproduction is checks/fixed_argv_check.py followed by the path to the qualified checkout.

The host implementation is sudo-rs 0.2.13-0ubuntu1.2. Its actual listing executable declined to operate under the disposable namespace's no-new-privileges bit. Its parser and the independent sudo.ws parser succeeded. A synthetic exact-argv transport exercised the real backend command with no host transition. No result in this packet certifies host-effective rule precedence, alternate-name matching, inherited service-unit restrictions, lack of session recording or the real sudo transition. EXACT_INSTALL_COMMANDS.md makes the positive and negative listing and an unarmed real identity probe prerequisites for a live decision.
""")
report("STDIO_AND_CREDENTIAL_REVIEW","""
# Stdio, journals and credentials

Each backend Session owns one subprocess and one Wire. There is one active RPC per connection. The relay checks monotonically increasing integer IDs, forbids server requests, and checks its pending reply before forwarding. One reader consumes each stream, including multiple frames arriving in a single read. Unknown IDs, duplicate JSON keys, nonfinite numbers, unsupported operations, malformed, truncated, oversize or timed-out frames close the path. After a possible send the authority records UNKNOWN unless matching independent terminal evidence is available.

The backend bounds individual frames at 1 MiB, total input at 16 MiB and frame count at 8,192. The worker relay limits requests to 128 KiB, aggregate bidirectional input to 18 MiB and 8,500 frames. The request filter caps RPC sequence length at 128. The relay has a 120-second deadline and the outer worker a 125-second timeout. Writes to an unresponsive peer can block inside a pipe; the external timeout bounds the worker lifetime. Shutdown closes input, terminates its process group and reaps children. The final receipt separately records native and worker exits.

The backend environment contains only a fixed PATH and locale. The private namespace rebuilds the environment and explicitly passes RUST_LOG=off to the native child. Stderr is discarded on normal worker launches. Receipts persist digests, IDs, state transitions, usage counters, optional selected quota windows, denial codes and approved result evidence. Raw progress text, provider error messages and identity RPC bodies are excluded. Native session history is required for reconciliation; it stays in the worker-private campaign. A synthetic delta containing a private marker and synthetic device-code/token outputs tested the storage boundary.

Only execution mounts the existing subscription auth file, read-only, into the isolated native runtime. The issue process takes independently confirmed IDs via a private TTY and stores comparison tags. The root permit signing key stays outside both the worker namespace and the staging service. The worker cannot see signing or database directories. Real account refresh behavior on a read-only bind is unqualified. The service still holds its own ledger/recovery keys as the trusted authority. The exact canary verifier withholds any unexpected result. Generic text-pattern filters do not constitute a general secret classifier.

Actual host sudo/PAM/TTY/session recording remains unverified. The unarmed preflight uses no credentials and requires non-TTY stdin/stdout at the worker. A clean preflight cannot by itself prove the absence of I/O logging. The owner must separately verify effective host audit and recording settings.
""")
report("OFFLINE_END_TO_END_RECEIPT","""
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
test "$(git rev-parse HEAD)" = RELEASE_COMMIT
/usr/bin/python3.14 -IB qualification/phase1b2/offline.py
/usr/bin/python3.14 -IB qualification/phase1b/rehearse.py
/usr/bin/python3.14 -IB qualification/phase1b/runtime_rehearsal.py
mkdir -m 0700 "$T/tmp"
TMPDIR="$T/tmp" /usr/bin/python3.14 -IB scripts/offline_acceptance.py --output-dir "$T/gates"
```
""".replace("RELEASE_COMMIT",end))
report("RECOVERY_AND_CANCELLATION_RESULTS","""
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
""")
report("SUBSCRIPTION_AND_QUOTA_REVIEW","""
# Subscription, reserve and runtime compatibility

The pinned app-server uses forced ChatGPT login, a fixed HTTPS Responses transport requiring OpenAI authentication, a read-only subscription credential and an allowlist of account/quota RPCs. No API key is passed into the namespace. There is no fallback to an environment-provided API key or a different provider. The native fixture replaced billing/account responses and the endpoint explicitly; only qualification code performs those substitutions.

Before each effect, identity and workspace must match the enrolled comparison tag. The pinned schema and adapter require affirmative ordinaryUsageAllowed and a recognized subscription plan. Explicit rate/spend denials close admission and place a durable pause. Missing eligibility, an unverified identity, sparse/invalid data or a changed workspace cannot authorize a new turn. Worker-local RPC errors and retry announcements invalidate prior checks. Explicit HTTP and stream retry counts are zero.

The attended service enforces one active task and one dispatch per UTC day. The worker also reserves a single campaign at the filesystem boundary. The task envelope expires 90 seconds after issuance. Worker history expires 145 seconds after that execution deadline. The independently sealed disposable trust reference has its own 235-second lifetime from enrollment. Both applicable checks must remain valid. Revocation closes new privileged launches; an already running worker still needs shutdown verification.

The root issuer asks the owner for a remaining-percent admission floor from 1 through 99. Every available primary, secondary and individual limit must remain above it, including any returned limit buckets. Missing required telemetry blocks dispatch. The 20-percent threshold in synthetic tests is fixture data. The actual threshold and available capacity are owner/account data. A preflight floor cannot promise an exact post-turn balance. No real quota or price is claimed. Status includes supported numerical windows, reset timestamps and token counters.

The current official reference documents stdio, initialize/initialized, correlated replies, and thread/read without resuming. Full includeTurns history is deprecated for paginated threads. A future compatible migration would use thread/turns/list with full items and verify the same ID and terminal evidence. The current docs do not establish availability of ordinaryUsageAllowed on this account. The bundled version-specific schemas and successful real-binary offline reads remain the 0.171.0 contract. No runtime upgrade was performed. [OpenAI app-server reference](https://learn.chatgpt.com/docs/app-server)
""")
report("TEST_RESULTS",f"""
# Qualification on {end}

| Final primary run | Passed | Failed | Skipped |
|---|---:|---:|---:|
| Enrolled JARVIS canonical identities | 922 | 0 | 0 |
| Phase 1B backend plus new lifecycle regressions | {nbackend} | 0 | 0 |
| Worker-boundary unittest cases | {nbound} | 0 | 0 |
| Aurora Electron security and dashboard suites | 19 | 0 | 0 |
| Local-application authenticated functionality with the staged provider module dormant | {nlocal} | 0 | 0 |
| **Primary suite executions** | **{total}** | **0** | **0** |

The two application inventories shared {overlap} test identities, giving {unique} distinct primary cases. The added regression count is {nbackend-58+nbound} ({nbackend-58} backend and {nbound} worker-boundary cases). The canonical runner also passed 415 repeat executions and all 59 controls: 22 gate contracts, 11 inventory checks, 14 negative controls and 12 audit controls. Controls, fixture assertions and the three native demonstrations are outside the primary-case total. No selected case was skipped. Effective host sudo listing was explicitly blocked and is outside the offline pass count.

The three unmodified Phase 1B.1 fixed-launch, install/retire and owner-control fixture programs passed with the prior hash-verified support image. Both policy parsers passed. The old worker-layout CA assumption is superseded by the tested new trust pin. The original isolated real-runtime rehearsal also passed. One final joined demonstration is the acceptance evidence. Its loopback POSTs are synthetic requests processed by a real app-server. All external provider-turn counts were zero.

The separately pinned local-application gate ran 60 cases including HTTP/WebSocket authentication, conversation persistence, stop/disconnect, missing model, capacity reads, permits, receipt replay and process restart in a no-route namespace with an Ollama-shaped loopback double. Electron's 19 tests exercised the actual JavaScript source using the project's test harness. Desktop Windows, real Ollama inference, host PAM and an installed production backend did not participate.

A development run caught a checkpoint race in the capacity test while the first job was publishing progress. Its setup now signs and submits under the same authority lock. A canonical control that internally reruns the coverage suite encountered an existing wall-clock wake-word backoff test under load. It passed on the frozen release. A separate in-progress snapshot was correctly rejected when source bytes changed during its run. A separate bundle replay exposed two missing fixture executable bits. The final clean bundle replay exercises the corrected Git modes. The final canonical artifact checks stable before/after hashes and all return codes.

Eight staged Python support dependencies returned no known advisories in the pip audit. The separately pinned Aurora lock returned zero npm findings. The older Electron lock at the Phase 1B source baseline returned two high-severity package findings (Electron and undici). Neither package is present in the worker/staging image. Existing desktop lock findings remain for the desktop release owner. See evidence/dependency-audit.json. No package installation occurred during this mission.
""")
report("OWNER_APPROVALS","""
# Five owner decisions

| Decision | Requested scope | Acceptance before proceeding |
|---|---|---|
| A. Install the reviewed release | Approve the exact worker files under /opt/jarvis-provider/phase1b and isolated support image under /opt/jarvis-provider/qualification-1b2. Approve the updated CA digest. Use the root-protected installer. No runtime binary is replaced. | INSTALL_INVENTORY.csv gives exact files, owners, modes and hashes. Verify the full ZIP, protected copies and installed inventory; refuse collisions. |
| B. Establish the staging principal | Approve one system account/private group named jarvis-backend-stage, no supplementary groups, nologin, no created home at useradd. The issuer creates /var/lib/jarvis-phase1b2 as its private state directory. Reuse worker UID/GID 1002 unchanged. | Verify the current principal, exact group and shell, protected database/trust isolation and service inability to traverse the worker home. The historical administrative identity is unsuitable. |
| C. Authorize the two narrow transitions | Approve history independently. Approve execute only for the separately attended canary window. Each rule grants one exact Python program as UID/GID 1002 with NOSETENV. | Verify effective sudoers, test positive and negative listings, inspect I/O/privacy settings, and run the unarmed history diagnostic as the proposed service. Remove any grant whose prerequisites fail. |
| D. Approve staging trust and egress | Approve root issuer custody, independently verified account and workspace, and an owner-selected personal usage floor. Approve worker-only read-only auth-file mount for execution. Approve DNS resolution and TLS port 443 only for auth.openai.com and chatgpt.com through the origin gate. | Inspect host route and security policy without exposing credentials. No firewall change, TLS interception, general worker LAN access or API-key billing is requested. Hold on any trust drift. |
| E. Authorize one subscription task | Fresh approval for request b3e12b20-50f7-4af4-970d-f4737a47ac5b, fixed prompt, model and expected answer in LIVE_CANARY_PLAN.md. Maximum one submitted turn, zero automatic retries or replacement requests. | Require A–D and a private attended operator session. A completed result requires matching IDs, durable progress, verified history, exact 17 and successful restart/history verification. Prior Phase 1A authorization contributes zero turns. |

A and B can be declined independently of the code review. No approval above authorizes production enablement, an additional worker account, retention changes, a backend service restart or a persistent network-rule change. Do not issue E to investigate a failed A–D preflight.
""")
report("EXACT_INSTALL_COMMANDS",f"""
# Owner-run commands on nexus-services

These blocks are prepared for the named approvals. Run each approved block in the same private Bash shell unless Terminal B is specified. Lines prefixed with sudo have **not** run on the host. If a command or negative check fails, stop activation and use ROLLBACK_PLAN.md. Preserve all partial directories for inspection.

## Prepare the verified payload

The out-of-band ZIP SHA-256 is in the delivery message. Compare it before running any code from the ZIP. The installer and qualification tar have independent embedded check values below.

```bash
set -euo pipefail
umask 077
Z='{zip_path}'
sha256sum -- "$Z"
unzip -tqq "$Z"
P=$(mktemp -d /tmp/jarvis-1b2-review-XXXXXXXX)
unzip -q "$Z" -d "$P"
(cd "$P" && sha256sum --strict -c SHA256SUMS >/dev/null)
test "$(hostname -s)" = nexus-services
test "$(id -u codex-jarvis)" = 1002
test "$(id -g codex-jarvis)" = 1002
test "$(id -G codex-jarvis)" = 1002
printf '%s  %s\\n' {receipt['runtime'][0][2]} /opt/codex-jarvis/0.171.0/bin/codex {receipt['ca_sha256']} /etc/ssl/certs/ca-certificates.crt | sha256sum --strict -c -
R=/run/jarvis-phase1b2-review
Q=/opt/jarvis-provider/qualification-1b2
W=/opt/jarvis-provider/phase1b/worker.py
S=jarvis-backend-stage
```

## A. Protected worker and support files

The /run directory is ephemeral. A reboot requires a fresh protected copy of the installer and the same hash check. install-release checks /opt ancestry, final layout and input hashes. The tar contains reviewed regular files only. The following inventory verification covers all installed worker and support files.

```bash
sudo /usr/bin/mkdir -m 0700 "$R"
for n in release_admin.py stage.tgz INSTALL_INVENTORY.csv; do
    sudo /usr/bin/tee "$R/$n" < "$P/$n" >/dev/null
    sudo /usr/bin/chmod 0400 "$R/$n"
done
printf '%s  %s\\n' {receipt['admin_sha256']} "$R/release_admin.py" {sha(image)} "$R/stage.tgz" {sha(out/'INSTALL_INVENTORY.csv')} "$R/INSTALL_INVENTORY.csv" | sudo /usr/bin/sha256sum --strict -c -
admin() {{ sudo /usr/bin/python3.14 -IB "$R/release_admin.py" "$@"; }}
admin install-release < "$Z"
admin verify-release
sudo /usr/bin/mkdir -m 0700 "$Q"
sudo /usr/bin/tar --no-same-owner -xzf "$R/stage.tgz" -C "$Q"
sudo /usr/bin/find "$Q" -type f -exec /usr/bin/chmod 0444 '{{}}' +
sudo /usr/bin/find "$Q" -type d -exec /usr/bin/chmod 0555 '{{}}' +
sudo /usr/bin/python3.14 -IB - "$R/INSTALL_INVENTORY.csv" <<'PYVERIFY'
import csv, hashlib, pathlib, stat, sys
roots = [pathlib.Path('/opt/jarvis-provider/phase1b'), pathlib.Path('/opt/jarvis-provider/qualification-1b2')]
with open(sys.argv[1]) as f:
    expected = {{pathlib.Path(r['absolute_path']):r for r in csv.DictReader(f) if r['absolute_path'].startswith('/opt/')}}
actual = set()
for root in roots:
    for p in [root, *root.rglob('*')]:
        st = p.lstat()
        assert st.st_uid == st.st_gid == 0
        if stat.S_ISDIR(st.st_mode):
            assert stat.S_IMODE(st.st_mode) == 0o555
        else:
            assert stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and stat.S_IMODE(st.st_mode) == 0o444
            assert hashlib.sha256(p.read_bytes()).hexdigest() == expected[p]['sha256']
            actual.add(p)
assert actual == set(expected)
PYVERIFY
```

## B. Service identity and protected state

```bash
if getent passwd "$S" || getent group "$S"; then exit 1; fi
sudo /usr/sbin/useradd --system --user-group --no-create-home --home-dir /var/lib/jarvis-phase1b2 --shell /usr/sbin/nologin "$S"
id "$S"
test "$(id -G "$S")" = "$(id -g "$S")"
stage() {{ sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin HOME=/var/lib/jarvis-phase1b2 /usr/bin/python3.14 -IB "$Q/staging/canary.py" "$@"; }}
owner() {{ sudo /usr/bin/python3.14 -IB "$Q/staging/issuer.py" "$@"; }}
stage settings
owner prepare-custody
sudo -u "$S" -- /usr/bin/test ! -x /home/codex-jarvis
sudo -u "$S" -- /usr/bin/test ! -r /etc/jarvis-phase1b2/permit.key
sudo -u "$S" -- /usr/bin/test ! -w /opt/jarvis-provider/phase1b
sudo -u codex-jarvis -- /usr/bin/test ! -x /var/lib/jarvis-phase1b2
sudo -u codex-jarvis -- /usr/bin/test ! -x /etc/jarvis-phase1b2
sudo -u codex-jarvis -- /usr/bin/test ! -w "$W"
```

## C. History rule and unarmed service-to-worker proof

```bash
cd /
allows() {{ sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" "$@"; }}
deny() {{ if "$@"; then echo "Unexpected permission" >&2; return 1; fi; }}
admin install-history < "$Z"
sudo /usr/sbin/visudo -c
sudo /usr/bin/sudo -ll -U "$S"
allows --history-only
deny allows
deny allows --history-only extra
deny allows ';'
deny sudo /usr/bin/sudo -n -l -U "$S" -u root -- /usr/bin/python3.14 -IB "$W" --history-only
deny sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -c pass
deny sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB /tmp/worker.py --history-only
sudo /usr/bin/test ! -e /etc/jarvis-phase1b2-window/active
sudo -u "$S" -- /usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/sudo -n -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" --history-only </dev/null | /usr/bin/python3.14 -IB -c 'import json,sys; d=json.load(sys.stdin); assert d["mode"]=="unarmed-history-preflight" and d["uid"]==d["gid"]==1002 and set(d["groups"])<={{1002}} and d["stdin_tty"] is d["stdout_tty"] is False; print("UID 1002 unarmed stdio verified")'
```

Review effective command/path aliases, inherited sudo grants, group memberships, sudo I/O logging, PAM/session recording and terminal capture as the actual operator. Alias matching can depend on the installed sudo implementation and inode canonicalization. A path alias to a different executable must never pass. The older host parser did not accept per-rule NOLOG_INPUT/NOLOG_OUTPUT tags. Keep host audit controls intact. Failure to establish private stdio blocks D/E. Disable history if the attended work will not proceed immediately; a retired policy requires a newly reviewed campaign before regrant.

## D. Bind trust, without a turn

Use the private operator TTY after the host recording review. The issuer prompts for independently verified app-server userId and quota accountId and the owner's minimum remaining reserve. Never inspect auth.json to obtain these values. If trusted values are unavailable, hold the canary pending a separately authorized identity ceremony.

```bash
owner bind-account
sudo /usr/bin/test ! -e /etc/jarvis-phase1b2-window/active
```

Execution-rule activation and the one terminal confirmation belong only to decision E in LIVE_CANARY_PLAN.md.
""")
report("LIVE_CANARY_PLAN","""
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
""")
report("ROLLBACK_PLAN",f"""
# Close the attended campaign

Revoke execution first. Revoking rules prevents future launches; an already running worker requires separate verification. Preserve native history, signed envelopes and SQLite state for the owner. None of these steps requires a production restart or ledger migration.

```bash
set -euo pipefail
R=/run/jarvis-phase1b2-review
W=/opt/jarvis-provider/phase1b/worker.py
S=jarvis-backend-stage
printf '%s  %s\\n' {receipt['admin_sha256']} "$R/release_admin.py" | sudo /usr/bin/sha256sum --strict -c -
admin() {{ sudo /usr/bin/python3.14 -IB "$R/release_admin.py" "$@"; }}
for g in execute history; do
    if sudo /usr/bin/test -f "/etc/sudoers.d/jarvis-phase1b-$g"; then admin "disable-$g"; fi
done
sudo /usr/sbin/visudo -c
if sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$W"; then exit 1; fi
if sudo /usr/bin/sudo -n -l -U "$S" -u codex-jarvis -- /usr/bin/python3.14 -IB "$W" --history-only; then exit 1; fi
T=/etc/jarvis-phase1b2-window
if sudo /usr/bin/test -d "$T/active"; then
    sudo /usr/bin/test ! -e "$T/.revoked"
    sudo /usr/bin/mv -T --no-clobber "$T/active" "$T/.revoked"
    sudo /usr/bin/test ! -e "$T/active"
fi
for i in $(seq 1 130); do
    if ! pgrep -u codex-jarvis >/dev/null && ! pgrep -u "$S" >/dev/null; then break; fi
    sleep 1
done
if pgrep -u codex-jarvis >/dev/null || pgrep -u "$S" >/dev/null; then exit 1; fi
admin retire-release
sudo /usr/bin/test ! -e /opt/jarvis-provider/phase1b
sudo /usr/bin/test -d /opt/jarvis-provider/.phase1b-retired-1b2
```

The retired active worker tree and dot-prefixed disabled rules stay under root control. The qualification image, service account, custody keys and databases remain inert pending an owner retention decision. The one-shot campaign directory is never reset by these commands. If the root installer was lost after reboot, repeat only its protected-copy/hash check in a fresh root-owned /run directory. If a disable command fails, a rule has drifted, the retired destination exists, another grant matches, or a worker survives its deadline, cease staging and resolve the specific host condition before claiming rollback.
""")
report("OPEN_ISSUES",f"""
# Outstanding acceptance boundaries

| Boundary | Decision or evidence still required |
|---|---|
| Effective host policy and actual worker identity transition | Approve A–C. Inspect effective rules, PAM/I/O recording and service ancestry; run the fixed unarmed preflight. The disposable implementation refuses privileged sudo listing under no-new-privileges. |
| Staging identity | No attributable running JARVIS service UID or existing safe staging principal was established. Approve creation of the dedicated staging identity or present an existing unprivileged identity with equivalent negative permission evidence. |
| Real account and available personal capacity | Supply independently verified account/workspace and reserve privately. Confirm the live runtime can read the approved auth mount without needing a write or unsupported refresh. Unknowns stop admission. |
| Trust and routing | Approve the updated CA pin and the two TLS origins. The origin gate filters CONNECT/SNI, public IPv4 destinations and default-route selection. Encrypted URL paths remain the pinned app-server's responsibility. No live route, TLS or external allowance call was qualified. |
| One real service-to-Codex turn | Fresh explicit owner decision after the unarmed gates. No host backend service was restarted or enabled. |
| Desktop rollout | Local app gate {nlocal}/0/0 and Electron gate 19/0/0 succeeded using fixtures. Windows renderer integrity on an actual machine, live Ollama, the optional worker on a combined production checkout and a running production service remain outside this acceptance. The old baseline Electron/undici advisories need a separate desktop dependency decision; the tested Aurora lock reported zero known advisories. |
| Protocol evolution | Full includeTurns is deprecated for paginated threads in current docs. Qualify version-specific pagination separately before any upgrade. A single supported text turn has bounded per-process resources; a production multi-user service would need its own aggregate resource and retention decisions. |

After backend qualification, the minimal Phase 2 desktop change is to show the backend request ID, progress counters, quota/denial reason and verified/UNKNOWN state. Wire stop and read-only lookup to the existing authenticated backend routes. The desktop needs no sudo grant, provider credential, permit signer or app-server handle.
""")
# Check changes to evidence accounting cannot silently alter a handoff.
assert [r["execute"]["state"] for r in integ["cases"]]==["COMPLETED","CANCELLED","UNKNOWN"]
assert all(r["native_requests"]==1 and r["tools"]==0 and all(x==0 for x in r["worker_exits"]) for r in integ["cases"])
assert all(e["native_exit"]==0 and not e["forced_kill"] for r in integ["cases"] for e in r["observations"] if "native_exit" in e)
print(end, nbackend, nbound, nlocal, total, unique, overlap, sha(image))
