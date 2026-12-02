# JARVIS Aurora HUD 1.1.0-rc.2 for Windows x64

Use a supported Windows 11 x64 PC, the signed-in operator's standard account, 64-bit Windows PowerShell 5.1 or later, and the Windows OpenSSH **Client** (ssh.exe and scp.exe in System32\OpenSSH, with support for -F none). Allow roughly 150 MiB for the ZIP and 400 MiB for extraction. The portable development distribution contains Electron 42.11.18, ws 8.23.0 and the JARVIS application. Node, Python, Ollama, microphone access, inbound firewall rules and an SSH server on Windows are unnecessary. The app bundle is a local development artifact without a JARVIS publisher signature.

## Trust and install on Windows

1. Obtain the ZIP, Install-Jarvis.ps1 and their SHA-256 values from the trusted Nexus development build. Use the checksums delivered through your trusted channel. In an existing trusted Nexus console, the public host fingerprint can be read with `ssh-keygen -E sha256 -lf /etc/ssh/ssh_host_ed25519_key.pub`. Compare it with the first SSH prompt; stop on any mismatch or unexpected key change.
2. The Nexus account must allow SSH key login and local TCP forwarding to 127.0.0.1:18080. Use an existing approved key accessible to Windows OpenSSH or its user agent. If none is enrolled, arrange enrollment of **only the Windows public key** with the Nexus operator. No script modifies keys, sshd or agent services. The launcher uses strict known-host verification and batch authentication. Interactive enrollment/login uses the console.

```powershell
$UserOnNexus = 'nexus'    # replace if your authorized account differs
ssh.exe -F none -o HostKeyAlgorithms=ssh-ed25519 -o StrictHostKeyChecking=ask -l $UserOnNexus 192.168.0.101 exit
ssh.exe -F none -o BatchMode=yes -o HostKeyAlgorithms=ssh-ed25519 -o StrictHostKeyChecking=yes -l $UserOnNexus 192.168.0.101 exit
```

Retrieve the build in an empty download directory after verifying SSH trust:

```powershell
$remote = '/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS-v2-local-application/frontend/electron/dist/aurora-1.1.0-rc.2'
foreach ($file in 'JARVIS-Aurora-1.1.0-rc.2-x64.zip','Install-Jarvis.ps1','SHA256SUMS') {
    scp.exe -F none -o HostKeyAlgorithms=ssh-ed25519 -o StrictHostKeyChecking=yes "${UserOnNexus}@192.168.0.101:${remote}/$file" .
    if ($LASTEXITCODE -ne 0) { throw 'Artifact transfer failed.' }
}
```

Use an account authorized for the development artifacts. A successful foreign key scan alone does not establish trust. Run the install script under your organization's normal script policy after checking its hash. If the installed policy requires signed scripts, use the approved local signing process.

```powershell
Get-FileHash .\Install-Jarvis.ps1 -Algorithm SHA256
.\Install-Jarvis.ps1 -Archive .\JARVIS-Aurora-1.1.0-rc.2-x64.zip -Sha256 '<trusted ZIP SHA-256>'
```

Installation extracts into a fresh per-user build directory and opens the actual preflight window. It must print a PASS. The preflight checks the visible HUD, the matching Windows renderer PID's OS sandbox flag and restricted integrity, context isolation, absence of Node in the page, the four named preload methods and denied microphone permission. It uses no backend token. Stop on failure. Keep package and profile directories writable only by the intended account and trusted system administrators. Windows uses inherited NTFS ACLs for file privacy.

## Using the dashboard

Open Conversation to chat. Ctrl+Enter sends, Enter adds a newline and Stop cancels the active turn. Restore latest turn retrieves the latest durable completed answer and interruption status. The session and its profile are shared with the previous build when using the same SSH local port. Close one desktop before opening the other. Settings offers reduced motion and larger text. Diagnostics shows the latest measured turn’s interval counters and the model identity when Ollama reports it.

The native window uses device-independent units, remembers its normal bounds and maximized state, and repositions on a connected display at startup. On Windows check title-bar drag, maximize/minimize/restore, keyboard focus, scaling at 125% and 200%, high contrast and relaunch after disconnecting a monitor. The preflight verifies the Windows sandbox and the packaged layout at two target sizes. Both the release and previous build use their own hash-named installation folders.

## Start Nexus in foreground terminals

Run from the isolated development checkout. Use the qualified CPython 3.14.4 environment. Set JARVIS_PYTHON in the init and serve terminals if it lives outside the checkout .venv. On this Nexus the verified environment was /tmp/jarvis-desktop.jeDMxlEH/release-env/bin/python; if unavailable, use the hash-locked setup in docs/local-application.md.

```bash
cd '/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS-v2-local-application'
export JARVIS_PYTHON=/tmp/jarvis-desktop.jeDMxlEH/release-env/bin/python
scripts/windows_desktop_backend.sh init "$HOME/jarvis-windows-development"   # once, fresh path
scripts/windows_desktop_backend.sh serve "$HOME/jarvis-windows-development"
```

In the second Nexus terminal run `scripts/windows_desktop_backend.sh model` from the same checkout. Start the model before sending a turn. It mounts the verified runtime and model data read-only and listens on 127.0.0.1:11539. The backend listens on 127.0.0.1:18080. Choose a high-entropy disposable development bearer in your password manager and enter it at the hidden backend prompt and Windows launcher prompt. The persistent authority store, operator signing material, conversation history and model stay on Nexus. Ctrl-C stops each foreground process. Restart with the same state path and bearer; run init only once.

## Connect and qualify the desktop

In the per-user build directory printed by the installer:

```powershell
.\Start-Jarvis.ps1 -SshUser $UserOnNexus -LocalPort 18180 -BackendPort 18080
```

The launcher starts the built-in ssh.exe with an IPv4-loopback-only forward, verifies that this child owns the listening port and checks the public health endpoint with HTTP redirects and proxies disabled. Only the Electron child receives the prompted bearer. The main process removes it from its environment before window creation and owns the authenticated WebSockets and history requests. Closing the window or pressing Ctrl-C in the launcher stops the owned GUI and tunnel. If SSH dies, relaunch on the same local port. A temporary backend outage with SSH still connected triggers desktop reconnection. The port identifies the saved conversation within the private %LOCALAPPDATA%\JarvisV2\Desktop profile. Use a consistent port per Nexus development store.

1. Confirm the HUD shows Connected. Send “Explain how a bicycle brake slows the wheel in three sentences.” Observe at least two successive visible text updates and record the final reply.
2. Ask for a longer answer. Press Stop during generation. Click Restore latest turn. Verify the interruption status and the first completed answer.
3. Stop and restart the Nexus backend (same state and bearer) while the SSH tunnel stays open. Observe Disconnected and then Connected. Close and relaunch the Windows app. Verify the same answer and interruption status. A rejected bearer must yield Access refused; correct it by relaunching.
4. On Nexus perform the capacity operation below, restart the backend and verify the original receipt. Record the backend generation, request ID and Windows results. This step requires operator custody; the chat interface has no permit-signing method.

Run the following in the Nexus checkout with the same JARVIS_PYTHON and a private development state. The command creates one held task and signs one observation. After restart, run the second command in the same shell. It reads the saved receipt using GET only.

```bash
export JARVIS_CONFIG_PATH="$HOME/jarvis-windows-development/config.yaml"
read -rs -p 'Development bearer: ' JARVIS_API_TOKEN; echo
export JARVIS_API_TOKEN
"$JARVIS_PYTHON" -B - <<'PY'
from app.agent.local_dev import read_capacity
import os, httpx, uuid, json
from pathlib import Path
state = Path(os.environ["JARVIS_CONFIG_PATH"]).parent
task, request = str(uuid.uuid4()), str(uuid.uuid4())
with httpx.Client(base_url="http://127.0.0.1:18080", trust_env=False, headers={"Authorization":"Bearer "+os.environ["JARVIS_API_TOKEN"]}) as client:
    client.post("/tasks", json={"request_id":task, "goal":"read capacity"}).raise_for_status()
saved = read_capacity(state, 18080, task, request)
with (state / ("windows-" + request + ".json")).open("x") as f:
    json.dump({k:v for k,v in saved.items() if k != "replayed"}, f)
print(request)
PY
read -rp 'Original observation UUID: ' REQUEST_ID
REQUEST_ID="$REQUEST_ID" "$JARVIS_PYTHON" -B - <<'PY'
import os, json, httpx, uuid
from pathlib import Path
key = str(uuid.UUID(os.environ["REQUEST_ID"]))
saved = json.loads((Path(os.environ["JARVIS_CONFIG_PATH"]).parent / ("windows-" + key + ".json")).read_text())
with httpx.Client(base_url="http://127.0.0.1:18080", trust_env=False, headers={"Authorization":"Bearer "+os.environ["JARVIS_API_TOKEN"]}) as c:
    current = c.get("/ready").raise_for_status().json()
    assert current["ledger_integrity"]["verified"] and current["owner_generation"] > saved["owner_generation"]
    assert c.get("/requests/"+key).raise_for_status().json() == saved
print("Original receipt verified")
PY
unset JARVIS_API_TOKEN
```

## Audio boundary

This release uses text on Windows. The existing voice pipeline owns devices on Nexus. For future PC voice, add a user-initiated push-to-talk control with per-session consent and visible recording status, and an origin-checked, narrowly scoped audio capture bridge. Keep bearer custody and bounded, cancellable audio transport in the main process. Send validated audio only through the SSH-forwarded authenticated backend, return transcript and bounded speech audio for user-controlled playback, and discard transient audio after completion. Revoke permission and stop capture on disconnect or window close. The current permission handlers deny media.

## Rebuild

On Nexus use Python 3.11+ with the official electron-v42.11.18-win32-x64.zip from the Electron GitHub release and ws-8.23.0.tgz from the npm registry. The builder checks the runtime SHA-256 and lockfile SHA-512 and bundles only the runtime and named desktop inputs. It preserves the upstream executable and license files. Run from the development checkout:

```bash
python3 frontend/electron/windows/build.py /path/to/electron-v42.11.18-win32-x64.zip /path/to/ws-8.23.0.tgz /new/path/JARVIS-Aurora-1.1.0-rc.2-x64.zip
```

## Fixed Windows response measurement

Close the normal desktop and run `.\Start-Jarvis.ps1 -SshUser nexus -Diagnose` in this build. The standard SSH forward and hidden bearer prompt are used. The window submits the public friction question in a fresh diagnostic session and closes at completion or the deadline. The launcher prints a small JSON report and saves it under `%LOCALAPPDATA%\JarvisV2\Diagnostics\response-latest.json`. Normal conversations keep their original session. Each run adds one synthetic turn to the development backend.

Compare intervals within each clock. Ollama reports load, prefill and decode durations. Backend admission, first content and WebSocket emission use the backend monotonic clock. Desktop main and renderer counters use their process clocks. A larger maximum gap downstream points to that stage but maxima may belong to different frames. Chromium paint is present only when Element Timing observes text presentation. A missing metric means it was unavailable.

The Nexus foreground development backend must restart from this checkout to load the CPU profile. Existing enrollment and Ollama on port 11434 can be reused. The profile applies only to the exact qualified tag in local development and requests two CPU threads, 2048 context tokens, at most 96 generated tokens and deterministic sampling. The turn deadline is 45 seconds. Interrupted output is kept visible for the current window. Recovery returns the last completed answer.
