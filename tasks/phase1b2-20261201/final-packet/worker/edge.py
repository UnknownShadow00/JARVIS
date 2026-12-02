"""Worker-side validation before any frame reaches Codex. No approval or login RPCs."""
import json
import os
import re
import subprocess
import sys

INIT = {"clientInfo": {"name": "jarvis", "version": "1"}, "capabilities": {}}
THREAD = {"cwd": "/fixture", "model": "gpt-6.2-sol", "ephemeral": False,
          "sandbox": "read-only", "approvalPolicy": "never"}


def id_ok(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", value)


def ensure(ok):
    if not ok:
        raise ValueError("worker_frame_refused")


class Requests:
    def __init__(self, history_only):
        self.history_only = history_only
        self.seq = 0
        self.ready = self.started = self.sent = self.interrupted = False
        self.thread = None

    def validate(self, frame):
        ensure(type(frame) is dict)
        method, params = frame.get("method"), frame.get("params")
        ensure(type(params) is dict)
        if method == "initialized":
            ensure(set(frame) == {"method", "params"} and not params and self.seq == 1 and not self.ready)
            self.ready = True
            return
        self.seq += 1
        ensure(set(frame) == {"id", "method", "params"} and type(frame["id"]) is int
               and frame["id"] == self.seq and self.seq <= 128)
        if self.seq == 1:
            ensure(method == "initialize" and params == INIT)
            return
        ensure(self.ready)
        if method == "account/read":
            ensure(set(params) == {"refreshToken"} and params["refreshToken"] is False)
        elif method == "account/rateLimits/read":
            ensure(set(params) == {"excludeResetCreditDetails"} and params["excludeResetCreditDetails"] is True)
        elif method == "thread/read":
            ensure(set(params) == {"threadId", "includeTurns"} and params["includeTurns"] is True
                   and id_ok(params["threadId"]) and self.thread in (None, params["threadId"]))
            self.thread = params["threadId"]
        elif method == "thread/start":
            ensure(not self.history_only and not self.started and params == THREAD and params["ephemeral"] is False)
            self.started = True
        elif method == "turn/start":
            ensure(not self.history_only and self.started and not self.sent and set(params) == {"threadId","input"}
                   and id_ok(params["threadId"]) and type(params["input"]) is list and len(params["input"]) == 1)
            item = params["input"][0]
            ensure(type(item) is dict and set(item) == {"type","text","text_elements"} and item["type"] == "text"
                   and item["text_elements"] == [] and type(item["text"]) is str and 0 < len(item["text"]) <= 8192)
            self.thread = params["threadId"]
            self.sent = True
        elif method == "turn/interrupt":
            ensure(not self.history_only and self.sent and not self.interrupted and set(params) == {"threadId","turnId"}
                   and params["threadId"] == self.thread and id_ok(params["turnId"]))
            self.interrupted = True
        else:
            raise ValueError("worker_method_refused")


def serve(argv, history_only):
    """Provider stdout goes directly to the single backend reader. Filter only trusted request shapes."""
    policy = Requests(history_only)
    child = subprocess.Popen(argv, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    os.close(1)  # EOF reaches the backend immediately if the provider dies.
    try:
        while True:
            data = sys.stdin.buffer.readline(131073)
            if not data:
                return 0
            ensure(len(data) <= 131072 and data.endswith(b"\n"))
            frame = json.loads(data)
            policy.validate(frame)
            # Reserializing ensures the peer sees exactly the validated object.
            child.stdin.write(json.dumps(frame, allow_nan=False).encode() + b"\n")
            child.stdin.flush()
    finally:
        try:
            child.stdin.close()
        finally:
            try:
                child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=2)
