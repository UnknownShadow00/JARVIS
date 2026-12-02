"""Bounded, single-flight, no-retry JSON-RPC transport for a child on stdio."""
from contextlib import nullcontext
import json
import os
import selectors
import signal
import subprocess
import time

from .policy import Stop, require, rpc_error

MAX_FRAME = 1024 * 1024


def reject_constant(_):
    raise ValueError("non-finite number")


def unique_pairs(items):
    result = {}
    for k, v in items:
        if k in result:
            raise ValueError("duplicate")
        result[k] = v
    return result


class Wire:
    def __init__(self, argv, notify):
        self.child = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, start_new_session=True, bufsize=0,
                                      cwd="/", env={"PATH":"/usr/bin:/bin","LC_ALL":"C"})
        self.notify = notify
        self.closed = False
        self.seq = 0
        self.buffer = bytearray()
        self.deadline = time.monotonic() + 130
        self.frames = 0
        self.bytes_read = 0
        for stream in (self.child.stdout, self.child.stdin):
            os.set_blocking(stream.fileno(), False)

    def wait(self, stream, flag, end):
        with selectors.DefaultSelector() as sel:
            sel.register(stream, flag)
            delay = min(end, self.deadline) - time.monotonic()
            require(delay > 0 and sel.select(delay), "unavailable", "provider_deadline")

    def send(self, msg, end):
        raw = memoryview(json.dumps(msg, allow_nan=False).encode() + b"\n")
        while raw:
            self.wait(self.child.stdin, selectors.EVENT_WRITE, end)
            try:
                size = os.write(self.child.stdin.fileno(), raw)
            except BlockingIOError:
                continue
            except OSError:
                raise Stop("unavailable", "app_server_closed") from None
            raw = raw[size:]

    def next(self, end):
        while b"\n" not in self.buffer:
            self.wait(self.child.stdout, selectors.EVENT_READ, end)
            try:
                chunk = os.read(self.child.stdout.fileno(), 65536)
            except BlockingIOError:
                continue
            require(chunk, "unavailable", "app_server_closed")
            self.bytes_read += len(chunk)
            require(self.bytes_read <= 16 * 1024 * 1024, "protocol", "session_byte_limit")
            self.buffer.extend(chunk)
            require(len(self.buffer) <= MAX_FRAME + 65536, "protocol", "oversize_frame")
        line, _, self.buffer = self.buffer.partition(b"\n")
        self.frames += 1
        require(len(line) <= MAX_FRAME and self.frames <= 8192, "protocol", "frame_limit")
        try:
            msg = json.loads(line, object_pairs_hook=unique_pairs,
                             parse_constant=reject_constant)
        except (ValueError, RecursionError):
            raise Stop("protocol", "malformed_rpc") from None
        require(isinstance(msg, dict), "protocol", "malformed_rpc")
        if "method" in msg:
            require("id" not in msg, "security", "server_request_refused")
            params = msg.get("params", {})
            # Defer even malformed account updates until an outstanding start's
            # acknowledgement has been journaled. The account schema validates them.
            if msg["method"] not in ("account/updated", "account/rateLimits/updated"):
                require(isinstance(params, dict), "protocol", "malformed_notification")
            self.notify(msg["method"], params)
        return msg

    def drain_notifications(self, end):
        """At an idle RPC boundary consume buffered or already-readable notifications."""
        with selectors.DefaultSelector() as sel:
            sel.register(self.child.stdout, selectors.EVENT_READ)
            while self.buffer or sel.select(0):
                require(time.monotonic() < min(end, self.deadline), "unavailable", "provider_deadline")
                # A partially available frame must finish within the same deadline.
                msg = self.next(end)
                require("method" in msg, "protocol", "unexpected_rpc_id")

    def rpc(self, method, params, end, write_guard=None, sent=None):
        require(time.monotonic() < min(end, self.deadline), "unavailable", "provider_deadline")
        with write_guard() if write_guard else nullcontext():
            self.seq += 1
            self.send({"id": self.seq, "method": method, "params": params}, end)
            if sent:
                sent()
        while time.monotonic() < end:
            msg = self.next(end)
            if "method" in msg:
                continue
            require(type(msg.get("id")) is int and msg["id"] == self.seq,
                    "protocol", "unexpected_rpc_id")
            require(("error" in msg) != ("result" in msg), "protocol", "malformed_rpc_result")
            if "error" in msg:
                error = msg["error"]
                require(isinstance(error, dict) and type(error.get("code")) is int
                        and isinstance(error.get("message"), str), "protocol", "malformed_rpc_result")
                raise rpc_error(error)
            result = msg.get("result")
            require(isinstance(result, dict), "protocol", "malformed_rpc_result")
            return result
        raise Stop("unavailable", "provider_deadline")

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.child.stdin.close()
        try:
            os.killpg(self.child.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            # Keep the leader waitable until the final group signal so the
            # kernel cannot recycle its PID while descendants still own pipes.
            end = time.monotonic() + 2
            while time.monotonic() < end and not os.waitid(os.P_PID, self.child.pid,
                                                           os.WEXITED | os.WNOHANG | os.WNOWAIT):
                time.sleep(.01)
            try:
                os.killpg(self.child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self.child.wait(timeout=2)
        finally:
            self.child.stdout.close()
