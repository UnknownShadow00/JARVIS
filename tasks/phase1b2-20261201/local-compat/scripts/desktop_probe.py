"""Exercise the desktop transport or Electron window across two real JARVIS lifetimes."""
import argparse
import asyncio
from contextlib import contextmanager, ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import os
from pathlib import Path
import secrets
import re
import selectors
import subprocess
import sys
import sysconfig
import time
import threading
import tempfile
import socket
from uuid import uuid4


def namespace(args, scratch):
    root = Path(__file__).resolve().parents[1]
    desktop = root / "frontend/electron"
    inputs = [(desktop, "/desktop")]
    if not args.gui_preflight:
        inputs += [(args.deps, "/deps"), (root / "app", "/source/app"),
                   (root / "config.yaml.example", "/source/config.yaml.example"),
                   (root / "config.yaml.example", "/source/config.yaml"),
                   (root / "tests/test_local_application.py", "/fixture.py"), (Path(__file__), "/probe.py")]
    options = []
    if args.model:
        inputs += [(args.ollama_bin, "/ollama/bin/ollama"), (args.models / "blobs", "/models/blobs"),
                   (args.models / "manifests", "/models/manifests")]
        if args.ollama_lib:
            inputs.append((args.ollama_lib, "/ollama/lib/ollama"))
        options += ["--model", args.model]
    if args.response_study:
        inputs.append((root / "scripts/response_capture.py", "/response_capture.py"))
        inputs.extend((Path(p), p) for p in ("/sys/devices/system/cpu", "/sys/devices/system/node"))
        options.append("--response-study")
    if args.expected_digest:
        options += ["--expected-digest", args.expected_digest, "--expected-version", args.expected_version]
    if args.gui or args.gui_preflight:
        inputs.append((Path("/etc/fonts"), "/etc/fonts"))
        options.append("--gui")
    cmd = ["/usr/bin/bwrap", "--unshare-all", "--new-session", "--die-with-parent", "--cap-drop", "ALL",
           "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
           "--symlink", "usr/bin", "/bin", "--dir", "/etc/alternatives",
           "--symlink", "/usr/bin/mawk", "/etc/alternatives/awk"]
    if args.ssh_forward:
        # NSS for the unprivileged fixture sshd. Never mount the real account database.
        passwd, group = scratch / "passwd", scratch / "group"
        passwd.write_text(f"tester:*:{os.getuid()}:{os.getgid()}:Tester:/scratch/ssh:/bin/sh\n"
                          "sshd:*:12345:12345:sshd:/run/sshd:/usr/sbin/nologin\n")
        group.write_text(f"tester:x:{os.getgid()}:\nsshd:x:12345:\n")
        inputs.extend([(passwd, "/etc/passwd"), (group, "/etc/group")])
        cmd += ["--dir", "/run/sshd"]
        options.append("--ssh-forward")
    for src, dst in inputs:
        if not src.exists() or src.is_symlink():
            raise SystemExit("Missing or linked probe input: " + str(src))
        cmd += ["--ro-bind", str(src.resolve()), dst]
    cmd += ["--size", "268435456", "--tmpfs", "/scratch", "--tmpfs", "/tmp", "--dev", "/dev", "--proc", "/proc",
            "--dir", "/scratch/home", "--dir", "/scratch/profile", "--chdir", "/scratch", "--clearenv",
            "--setenv", "HOME", "/scratch/home", "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "TMPDIR", "/tmp", "--setenv", "OPENBLAS_NUM_THREADS", "1",
            "--setenv", "PYTHONPATH", "/deps:/source:/"]
    if args.gui_preflight:
        result = subprocess.run(cmd + gui_command() + ["--window-check"], env={"PATH": "/usr/bin:/bin"},
                                stdout=subprocess.PIPE, timeout=45)
        if result.returncode:
            return result.returncode
        if b'{"phase":"sandboxed_window"}' not in result.stdout.splitlines():
            raise SystemExit("Electron exited without a verified renderer")
        print('{"phase":"sandboxed_window"}')
        return 0
    # Debian runner images may install the pinned CPython under /usr/local.
    python = next((p for p in ("/usr/bin/python3.14", "/usr/local/bin/python3.14")
                   if Path(p).is_file()), None)
    if python is None:
        raise SystemExit("The qualification runner requires CPython 3.14.4 under /usr or /usr/local")
    return subprocess.run(cmd + [python, "-B", "/probe.py", *options],
                          env={"PATH": "/usr/bin:/bin"}, timeout=600).returncode


def gui_command():
    return ["/usr/bin/xvfb-run", "-a", "/desktop/node_modules/electron/dist/electron",
            "--user-data-dir=/scratch/profile", "/desktop/gui-probe.cjs"]


@contextmanager
def owned(cmd, **kwargs):
    proc = subprocess.Popen(cmd, **kwargs)
    try:
        yield proc
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


@contextmanager
def provider(model, expected_digest=None, expected_version=None):
    import httpx
    if not model:
        from fixture import model_double
        pause = threading.Event()
        pause.set()
        with model_double(pause_stream=pause) as (url, calls):
            yield url, {"provider": "deterministic HTTP double"}, calls, pause, None
        return
    url = "http://127.0.0.1:11539"
    env = dict(HOME="/scratch/home", PATH="/usr/bin:/bin", TMPDIR="/tmp",
               OLLAMA_HOST="127.0.0.1:11539", OLLAMA_MODELS="/models",
               OLLAMA_NO_CLOUD="1", OLLAMA_NOPRUNE="1", OLLAMA_CONTEXT_LENGTH="2048",
               OLLAMA_NUM_PARALLEL="1", OLLAMA_KEEP_ALIVE="5m")
    with owned(["/ollama/bin/ollama", "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        with httpx.Client(base_url=url, trust_env=False, timeout=2) as client:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("Disposable Ollama failed to start")
                try:
                    tags = client.get("/api/tags").raise_for_status().json()["models"]
                    break
                except httpx.ConnectError:
                    time.sleep(.1)
            else:
                raise RuntimeError("Disposable Ollama startup timed out")
            found = next((m for m in tags if m["name"] == model), None)
            if not found:
                raise RuntimeError("Selected tag is absent in the mounted model store")
            version = client.get("/api/version").raise_for_status().json()["version"]
            if (found.get("remote_model") or found.get("remote_host")
                    or not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", str(found.get("digest", "")))
                    or not isinstance(version, str) or not version.strip()):
                raise RuntimeError("Selected model requires local identity and runtime evidence")
            if expected_digest and (found["digest"].removeprefix("sha256:") != expected_digest
                                    or version != expected_version):
                raise RuntimeError("Ollama version or model digest differs from the approved artifacts")
            report = {"provider": "real offline Ollama", "model": model, "digest": found["digest"], "version": version}
            yield url, report, None, None, proc.pid
    if proc.returncode != 0:
        raise RuntimeError(f"Disposable Ollama shutdown returned {proc.returncode}")
    report["ollama_shutdown_exit"] = proc.returncode


def resident_memory(pid):
    """Snapshot of only the owned Ollama server and its live descendants."""
    import psutil
    server = psutil.Process(pid)
    rss = server.memory_info().rss
    count = 1
    for child in server.children(recursive=True):
        try:
            rss += child.memory_info().rss
        except psutil.NoSuchProcess:
            continue
        count += 1
    return {"processes": count, "summed_rss_bytes_after_chat": rss}


class ProbeEvents:
    """Read bounded JSON lines from the client, including fragmented pipe writes."""
    def __init__(self, pipe):
        self.pipe = pipe
        self.buffer = bytearray()

    def expect(self, phase, timeout):
        deadline = time.monotonic() + timeout
        with selectors.DefaultSelector() as selector:
            selector.register(self.pipe, selectors.EVENT_READ)
            while time.monotonic() < deadline:
                newline = self.buffer.find(b"\n")
                if newline > 262144:
                    raise RuntimeError("Oversize desktop probe frame")
                if newline >= 0:
                    line = bytes(self.buffer[:newline])
                    del self.buffer[:newline + 1]
                    if line.startswith(b"{"):
                        result = json.loads(line)
                        if result.get("phase") == "failed":
                            raise RuntimeError("Desktop turn failed during " + phase)
                        if result.get("phase") == phase:
                            return result
                    continue
                if len(self.buffer) > 262144:
                    raise RuntimeError("Oversize desktop probe frame")
                if not selector.select(max(0, deadline - time.monotonic())):
                    break
                chunk = os.read(self.pipe.fileno(), 8192)
                if not chunk:
                    raise RuntimeError("Client exited before " + phase)
                self.buffer.extend(chunk)
        raise RuntimeError("Timed out waiting for " + phase)


async def check_missing_model(url):
    from app.brain.llm_client import LLMClient, OllamaConnectionError
    name = "jarvis-qualification-absent:" + uuid4().hex
    try:
        await LLMClient(host=url).chat([{"role": "user", "content": "test"}], model=name)
    except OllamaConnectionError as exc:
        if str(exc) != f"Model '{name}' is unavailable.":
            raise
    else:
        raise RuntimeError("Absent model unexpectedly generated a reply")


async def check_stalled_delivery(url, model):
    """Feed a real first provider frame through a deliberately stalled loopback connection."""
    import httpx
    from app.brain.llm_client import LLMClient, OllamaConnectionError
    from app.config import settings

    request = {"model": model, "messages": [{"role": "user", "content": "Count from one to forty."}],
               "stream": True, "think": False, "options": {"num_predict": 12, "num_thread": 2, "num_ctx": 2048}}
    async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=180) as upstream:
        async with upstream.stream("POST", "/api/chat", json=request) as response:
            response.raise_for_status()
            async for frame in LLMClient._frames(response):
                prefix = frame.get("message", {}).get("content", "")
                if prefix and not frame.get("done"):
                    break
            else:
                raise RuntimeError("Provider returned no incremental content for deadline check")

    release = threading.Event()
    class Stalled(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            length = int(self.headers["Content-Length"])
            if self.path != "/api/chat" or length > 65536:
                self.send_error(400)
                return
            self.rfile.read(length)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write(json.dumps(frame).encode() + b"\n")
            self.wfile.flush()
            release.wait(5)

    with ThreadingHTTPServer(("127.0.0.1", 0), Stalled) as relay:
        thread = threading.Thread(target=relay.serve_forever)
        thread.start()
        normal_timeout = settings.models.ollama_read_timeout_seconds
        try:
            settings.models.ollama_read_timeout_seconds = .25
            client = LLMClient(host=f"http://127.0.0.1:{relay.server_port}")
            stream = await client.chat(request["messages"], model=model, stream=True)
            try:
                assert await anext(stream) == prefix
                await anext(stream)
            except OllamaConnectionError as exc:
                if not isinstance(exc.__cause__, httpx.ReadTimeout):
                    raise
            else:
                raise RuntimeError("Missing read timeout after first frame")
            finally:
                await stream.aclose()
        finally:
            settings.models.ollama_read_timeout_seconds = normal_timeout
            release.set()
            relay.shutdown()
            thread.join()


@contextmanager
def ssh_forward(backend_port, desktop_port):
    """Real OpenSSH transport with throwaway keys and a loopback-only, unprivileged sshd."""
    directory = Path("/scratch/ssh")
    directory.mkdir(mode=0o700)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(directory)}
    for name in ("host", "client"):
        subprocess.run(["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(directory / name)],
                       env=env, check=True)
    port = 22229
    for name, key in (("known", "host"), ("wrong", "client")):
        public = (directory / (key + ".pub")).read_text().split()[:2]
        (directory / name).write_text(f"[127.0.0.1]:{port} " + " ".join(public) + "\n")
    config = directory / "sshd_config"
    config.write_text(f"Port {port}\nListenAddress 127.0.0.1\nHostKey {directory}/host\n"
                      f"PidFile {directory}/pid\nAuthorizedKeysFile {directory}/client.pub\nAllowUsers tester\n"
                      "PasswordAuthentication no\nKbdInteractiveAuthentication no\nUsePAM no\n"
                      f"AllowTcpForwarding local\nPermitOpen 127.0.0.1:{backend_port}\nMaxSessions 0\n")
    common = ["/usr/bin/ssh", "-F", "none", "-N", "-T", "-a", "-x", "-o", "StrictHostKeyChecking=yes",
              "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes", "-o", "IdentitiesOnly=yes",
              "-i", str(directory / "client"), "-p", str(port), "-L",
              f"127.0.0.1:{desktop_port}:127.0.0.1:{backend_port}"]
    with owned(["/usr/sbin/sshd", "-D", "-e", "-f", str(config)], env=env) as server:
        deadline = time.monotonic() + 5
        while server.poll() is None and time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.2):
                    break
            except OSError:
                time.sleep(.05)
        else:
            raise RuntimeError("Disposable sshd failed to start")
        def client(trust):
            return common + ["-o", "UserKnownHostsFile=" + str(directory / trust), "tester@127.0.0.1"]
        rejected = subprocess.run(client("wrong"), env=env, capture_output=True, timeout=5)
        if rejected.returncode != 255 or b"Host key verification failed" not in rejected.stderr:
            raise RuntimeError("Incorrect host key was not rejected")
        with owned(client("known"), env=env) as tunnel:
            yield
            if tunnel.poll() is not None:
                raise RuntimeError("Desktop SSH tunnel exited during qualification")


def exercise(args):
    import yaml
    from app.agent.local_dev import initialize, read_capacity
    from fixture import running
    state = Path("/scratch/state")
    os.umask(0o077)
    initialize(state)
    if args.model:
        path = state / "config.yaml"
        config = yaml.safe_load(path.read_bytes())
        config["models"].update(main=args.model, router=args.model, coder=args.model)
        path.write_text(yaml.safe_dump(config))
    port = 18280
    token = secrets.token_urlsafe(32)
    os.environ["JARVIS_API_TOKEN"] = token
    desktop_port = 18281 if args.ssh_forward else port
    prompt = ("Explain how friction slows a bicycle. Give three examples in separate sentences "
              "and describe where the energy goes in each example.")
    if args.model:
        prompt = "Explain what friction is in two short sentences."
    env = dict(os.environ, JARVIS_DESKTOP_PORT=str(desktop_port), JARVIS_PROBE_PROMPT=prompt)
    if args.response_study:
        env["JARVIS_FIXED_RESPONSE_PROBE"] = "1"
    cmd = ["/usr/bin/node", "/desktop/probe.cjs"]
    if args.gui:
        cmd = gui_command()
    with ExitStack() as processes:
        if args.ssh_forward:
            processes.enter_context(ssh_forward(port, desktop_port))
        proc = processes.enter_context(owned(cmd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE))
        events = ProbeEvents(proc.stdout)
        with provider(args.model, args.expected_digest, args.expected_version) as (url, report, calls, pause, model_pid):
            asyncio.run(check_missing_model(url))
            report["missing_model_rejected"] = True
            upstream = url
            if args.response_study:
                from response_capture import capture, direct_trials
                upstream, turns_seen = processes.enter_context(capture(url))
            with running(state, token, upstream, port=port) as client:
                first = events.expect("completed", 240)
                if args.ssh_forward:
                    import httpx
                    with httpx.Client(base_url=f"http://127.0.0.1:{desktop_port}", trust_env=False) as forwarded:
                        assert forwarded.get("/health").raise_for_status().json()["status"] == "ok"
                        assert forwarded.get("/ready").status_code == 401
                        assert forwarded.get("/ready", headers={"Authorization": "Bearer " + token}).is_success
                    report["transport"] = "OpenSSH local forward with verified ephemeral host and client keys"
                    report["wrong_ssh_host_key_rejected"] = True
                client.headers["Authorization"] = "Bearer " + token
                task, request = str(uuid4()), str(uuid4())
                client.post("/tasks", json={"request_id": task, "goal": "read capacity"}).raise_for_status()
                receipt = read_capacity(state, port, task, request)
                session = (Path("/scratch/profile") / f"conversation-{desktop_port}").read_text()
                history = client.get("/chat/sessions/" + session).raise_for_status().json()["turns"]
                assert len(history) == 1 and history[0]["state"] == "completed"
                reply = history[0]["response"]["reply"]
                if first["chunks"] < 2:
                    raise RuntimeError("The desktop did not observe incremental generation")
                if args.model:
                    import httpx
                    with httpx.Client(base_url=url, trust_env=False, timeout=3) as model_client:
                        loaded = model_client.get("/api/ps").raise_for_status().json()["models"]
                    resident = next((entry for entry in loaded if entry.get("name") == args.model
                                     and entry.get("digest") == report["digest"]), None)
                    if resident is None or not isinstance(resident.get("size"), int) or resident["size"] <= 0:
                        raise RuntimeError("Selected model residency was not confirmed after chat")
                    report["loaded_model"] = {key: resident.get(key) for key in ("name", "digest", "size",
                                                                                 "size_vram", "context_length")}
                    report["model_process_memory"] = resident_memory(model_pid)
                deltas = first["stream_deltas"]
                assert len(deltas) == first["chunks"] and all(isinstance(d, str) and d for d in deltas)
                raw = "".join(deltas)
                if args.response_study:
                    main_calls = [t for t in turns_seen if t["payload"].get("stream")]
                    assert len(main_calls) == 1
                    seen = main_calls[0]
                    assert seen["frames"] == first["wire_deltas"] == deltas == first["rendered_deltas"]
                    report["observed_request"] = {"request_id":first["request_id"],"model_calls":len(turns_seen),
                        "raw_model_frames":seen["frames"],"roles":[m["role"] for m in seen["payload"]["messages"]],
                        "options":seen["payload"]["options"],"provider_first_ms":seen["first_ms"],
                        "provider_total_ms":seen["total_ms"],**seen["metrics"]}
                assert history[0]["message"] == prompt
                first["prompt"] = prompt
                assert raw.strip() == reply
                assert first["answer_sha256"] == hashlib.sha256(reply.encode()).hexdigest()
                if calls is not None:
                    assert raw == "Offline model reply, sir." and first["chunks"] == 2
                first["stream_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
                first["observed_reply"] = reply
                if pause is not None:
                    pause.clear()
                try:
                    proc.stdin.write(b"cancel\n")
                    proc.stdin.close()
                    events.expect("cancelled", 240 if args.model else 15)
                    for _ in range(150):
                        last = client.get("/chat/sessions/" + session + "/latest").raise_for_status().json()
                        if last["state"] == "interrupted":
                            break
                        time.sleep(.02)
                    turns = client.get("/chat/sessions/"+session).raise_for_status().json()["turns"]
                    assert len(turns) == 2 and turns[-1]["state"] == "interrupted" and turns[-1]["response"] is None
                    assert last["completed"] == {"request_id": history[0]["request_id"], "reply": reply}
                    report["desktop_cancel_after_first_delta"] = True
                finally:
                    if pause is not None:
                        pause.set()
            asyncio.run(check_stalled_delivery(url, args.model or "fixture"))
            report["induced_read_timeout_after_provider_frame"] = True
            if args.response_study:
                report["direct_trials"] = direct_trials(url, args.model, prompt)
            count = len(calls) if calls is not None else None
        with running(state, token, url, port=port) as client:
            import httpx
            with httpx.Client(trust_env=False, timeout=1) as check:
                try:
                    check.get(url + "/api/tags")
                except httpx.ConnectError:
                    report["provider_offline_during_recovery"] = True
                else:
                    raise RuntimeError("Provider still reachable during replay")
            events.expect("recovered", 30)
            assert proc.wait(timeout=8) == 0
            with owned(cmd + ["--recover"], env=dict(env, JARVIS_PROBE_ANSWER_HASH=first["answer_sha256"]), stdout=subprocess.PIPE) as restarted:
                ProbeEvents(restarted.stdout).expect("recovered", 30)
                assert restarted.wait(timeout=8) == 0
            client.headers["Authorization"] = "Bearer " + token
            ready = client.get("/ready").raise_for_status().json()
            assert ready["ledger_integrity"]["verified"] and ready["owner_generation"] > receipt["owner_generation"]
            saved = client.get("/requests/" + request).raise_for_status().json()
            assert saved["result"] == receipt["result"]
            original = history[0]
            replay = client.post("/chat", json={"session_id": session, "request_id": original["request_id"],
                                                 "message": original["message"]}).raise_for_status().json()
            assert replay == original["response"] and (calls is None or len(calls) == count)
            assert client.get("/chat/sessions/" + session).raise_for_status().json()["turns"] == turns
            assert {k: v for k, v in receipt.items() if k != "replayed"} == saved
            print(json.dumps({**report, "client": "Electron window" if args.gui else "desktop Node transport",
                              "turn": first, "reconnected": True, "client_restart": True, "replayed": True,
                              "receipt": saved, "restart_generation": ready["owner_generation"]}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deps", type=Path, default=sysconfig.get_path("purelib"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--gui", action="store_true")
    mode.add_argument("--gui-preflight", action="store_true", help="verify the actual sandboxed window without a model or backend")
    parser.add_argument("--expected-digest", help="approved tag manifest SHA-256")
    parser.add_argument("--expected-version", help="approved Ollama API version")
    parser.add_argument("--ssh-forward", action="store_true", help="exercise a verified disposable OpenSSH local forward")
    parser.add_argument("--response-study", action="store_true", help="observe the fixed friction turn with real CPU topology")
    parser.add_argument("--model")
    parser.add_argument("--ollama-bin", type=Path)
    parser.add_argument("--ollama-lib", type=Path)
    parser.add_argument("--models", type=Path)
    args = parser.parse_args()
    if Path(__file__) == Path("/probe.py") and Path("/fixture.py").is_file():
        if sys.version_info[:3] != (3, 14, 4):
            parser.error("use the qualified CPython 3.14.4")
        exercise(args)
    else:
        if args.response_study and (not args.expected_digest or args.gui or args.gui_preflight):
            parser.error("response study requires the pinned real model and Node transport")
        if args.gui_preflight and any((args.ssh_forward, args.model, args.models, args.ollama_lib, args.ollama_bin)):
            parser.error("--gui-preflight checks the window only")
        if args.expected_digest is not None or args.expected_version is not None:
            if not args.model or not args.expected_version or not re.fullmatch(r"[0-9a-f]{64}", args.expected_digest or ""):
                parser.error("expected identity requires --model, a SHA-256 digest and a runtime version")
        if any((args.model, args.ollama_bin, args.models, args.ollama_lib)) and not all((args.model, args.ollama_bin, args.models)):
            parser.error("provide --model, --ollama-bin and --models together")
        with tempfile.TemporaryDirectory(prefix="jarvis-desktop-probe-") as scratch:
            sys.exit(namespace(args, Path(scratch)))
