"""Narrow, single-flight RPC relay inside the worker namespace."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edge import Requests, id_ok
from worker import apply_limits
from policy import AccountState, Stop, provider_error, require_reserve, rpc_error

MAX_FRAME = 1024 * 1024


def need(ok):
    if not ok:
        raise ValueError("worker_protocol_refused")


def decode(line):
    def unique(pairs):
        result = dict(pairs)
        need(len(result) == len(pairs))
        return result
    def invalid(_):
        raise ValueError("invalid_number")
    frame = json.loads(line, object_pairs_hook=unique, parse_constant=invalid)
    need(type(frame) is dict)
    return frame


class Boundary:
    def __init__(self, window, history):
        self.window = window
        self.history = history
        self.requests = Requests(history)
        self.account = AccountState()
        self.account_seen = self.quota_seen = False
        self.thread = self.turn = None
        self.pending = None

    def request(self, frame):
        need(self.pending is None)
        self.requests.validate(frame)
        method = frame["method"]
        params = frame["params"]
        if self.history:
            need(method in ("initialize", "initialized", "thread/read"))
            need(time.time() < self.window["history_until"])
        if method == "account/read":
            self.account_seen = self.quota_seen = False
        elif method == "account/rateLimits/read":
            self.quota_seen = False
            need(self.account_seen)
        if method in ("thread/start", "turn/start"):
            self.account.check_problem()
            need(self.account_seen and self.quota_seen and time.time() < self.window["execute_until"])
            tag = hmac.new(bytes.fromhex(self.window["comparison_key"]),
                           json.dumps([self.account.owner, self.account.workspace],
                                      separators=(",", ":")).encode(), hashlib.sha256).hexdigest()
            need(hmac.compare_digest(tag, self.window["account_tag"]))
            self.account_seen = self.quota_seen = False
        if method == "turn/start":
            need(self.thread and self.thread == params["threadId"])
            need(hashlib.sha256(params["input"][0]["text"].encode()).hexdigest() == self.window["digest"])
        if method == "turn/interrupt":
            need(self.turn and self.turn == params["turnId"])
        if method == "thread/read":
            need(self.history or self.thread and self.thread == params["threadId"])
        if "id" in frame:
            self.pending = (frame["id"], method)

    def response(self, frame):
        if "method" in frame:
            need("id" not in frame)
            params = frame.get("params", {})
            if frame["method"] == "error":
                detail = params.get("error")
                self.account.problem = (Stop("ambiguous","provider_retry_announced") if params.get("willRetry") else
                                        provider_error(detail.get("codexErrorInfo") if isinstance(detail,dict) else None))
                self.account_seen = self.quota_seen = False
            elif frame["method"] == "account/updated":
                self.account.updated(params)
                self.account_seen = self.quota_seen = False
            elif frame["method"] == "account/rateLimits/updated":
                self.account.limits_updated(params)
                try:
                    require_reserve({"rateLimits":params["rateLimits"]}, self.window["reserve_percent"])
                except Stop as exc:
                    if exc.reason != "personal_reserve_unknown":
                        raise
                    # A sparse event invalidates cached admission. A fresh explicit
                    # read is required before another effect. It proves no terminal state.
                    self.quota_seen = False
            return
        need(self.pending and type(frame.get("id")) is int and self.pending[0] == frame["id"])
        method = self.pending[1]
        self.pending = None
        need(("result" in frame) != ("error" in frame))
        if "error" in frame:
            self.account.problem = rpc_error(frame["error"])
            self.account_seen = self.quota_seen = False
            return
        value = frame["result"]
        if method == "account/read":
            self.account_seen = self.account.observe_account(value)
        elif method == "account/rateLimits/read":
            _, self.quota_seen = self.account.observe_quota(value)
            require_reserve(value, self.window["reserve_percent"])
        elif method == "thread/start":
            need(value.get("modelProvider") == "jarvis-subscription" and id_ok(value["thread"]["id"]))
            self.thread = value["thread"]["id"]
        elif method == "turn/start":
            need(id_ok(value["turn"]["id"]))
            self.turn = value["turn"]["id"]


def relay(child, boundary):
    # One reader per stream. Terminal notifications and replies can share one read.
    buffers = [bytearray(), bytearray()]
    sinks = [child.stdin, sys.stdout.buffer]
    size = frames = 0
    end = time.monotonic() + 120
    with selectors.DefaultSelector() as poll:
        poll.register(sys.stdin.buffer, selectors.EVENT_READ, 0)
        poll.register(child.stdout, selectors.EVENT_READ, 1)
        while time.monotonic() < end:
            for key, _ in poll.select(max(0, end - time.monotonic())):
                index = key.data
                data = os.read(key.fd, 65536)
                if not data:
                    need(not buffers[index])
                    return
                size += len(data)
                need(size <= 18 * MAX_FRAME)
                buf = buffers[index]
                buf.extend(data)
                limit = MAX_FRAME if index else 131072
                while (i := buf.find(b"\n")) >= 0:
                    frames += 1
                    need(i <= limit and frames <= 8500)
                    frame = decode(bytes(buf[:i]))
                    del buf[:i+1]
                    if index:
                        try:
                            boundary.response(frame)
                        except Stop as exc:
                            # Deliver a typed denial to the authority so its durable pause takes effect.
                            boundary.account.problem = exc
                            info = {"denied": "usageLimitExceeded", "authentication": "unauthorized"}.get(exc.category)
                            error = {"message": "worker_policy", "codexErrorInfo": info}
                            if "id" in frame:
                                frame = {"id": frame["id"], "error": {"code": -32000, "message": "worker_policy",
                                                                     "data": {"codexErrorInfo": info}}}
                            else:
                                frame = {"method": "error", "params": {"willRetry": False, "error": error}}
                    else:
                        boundary.request(frame)
                    sinks[index].write(json.dumps(frame, allow_nan=False).encode() + b"\n")
                    sinks[index].flush()
                need(len(buf) <= limit)


def main():
    history = sys.argv[1:] == ["--history-only"]
    need(history or len(sys.argv) == 1)
    need(os.environ.get("RUST_LOG") == "off" and os.getcwd() == "/fixture")
    need(os.getuid() == os.getgid() == 65534)
    if not history:
        sys.path.insert(0, "/worker/containment")
        import private_proxy  # starts the namespace-local bridge
    need(Path("/transport/gate").exists() != history)
    apply_limits()
    boundary = Boundary(json.loads(Path("/policy/window.json").read_bytes()), history)
    child = subprocess.Popen(["/bin/codex", "app-server", "--listen", "stdio://"], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        relay(child, boundary)
    finally:
        try:
            child.stdin.close()
        except BrokenPipeError:
            pass
        try:
            child.wait(timeout=1)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=2)
        child.stdout.close()
        need(child.returncode == 0)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(78)
