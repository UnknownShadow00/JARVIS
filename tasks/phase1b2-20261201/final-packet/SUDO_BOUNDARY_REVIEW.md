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
