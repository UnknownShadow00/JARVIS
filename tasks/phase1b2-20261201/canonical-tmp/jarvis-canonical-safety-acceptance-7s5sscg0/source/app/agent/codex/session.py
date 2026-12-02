"""Single-owner, bounded stdio protocol for the pinned Codex app-server."""
import hashlib
import hmac
import json
import re
import selectors
import time

from .edge import INIT, THREAD
from .policy import AccountState, Stop, provider_error, require
from .wire import Wire

MODEL = "gpt-6.2-sol"
LAUNCH = ("/usr/bin/sudo", "-n", "-u", "codex-jarvis", "--", "/usr/bin/python3.14",
          "-IB", "/opt/jarvis-provider/phase1b/worker.py")
STATES = {"interrupted": "CANCELLED", "completed": "COMPLETED", "failed": "FAILED"}
ITEMS = {"agentMessage", "userMessage", "reasoning"}
PROGRESS = {"turn/started", "turn/completed", "item/started", "item/completed",
            "item/agentMessage/delta", "thread/tokenUsage/updated"}


# Known credential formats cannot safely be included in durable application text.
CREDENTIAL = re.compile(
    r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{8,}|\bsk-[A-Za-z0-9_-]{16,}|"
    r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?-i:\b[A-Z0-9]{4}-[A-Z0-9]{4}\b)|"
    r"""["']?(?:access[_-]?token|refresh[_-]?token|id[_-]?token|api[_-]?key|openai_api_key|device[_-]?(?:user[_-]?)?code|user[_-]?code)["']?\s*[:=]"""
)



def provider_id(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", value),
            "protocol", "invalid_provider_id")
    return value


def account_tag(key, owner, workspace):
    return hmac.new(key, json.dumps([owner, workspace], separators=(",", ":")).encode(),
                    hashlib.sha256).hexdigest()


class Session:
    def __init__(self, argv, identity_key, expected_identity, timeout):
        self.history_only = tuple(argv)[-1:] == ("--history-only",)
        self.windows = {}
        self.turn_written = False
        self.on_turn_notice = None
        self.effect_guard = None
        self.account = AccountState()
        self.identity_key = identity_key
        self.expected_identity = expected_identity
        self.thread = self.turn = self.observed = None
        self.progress = {}
        self.usage = {}
        self.end = time.monotonic() + timeout
        self.wire = Wire(argv, self.notice)

    def _turn_written(self):
        self.turn_written = True

    def rpc(self, method, params):
        return self.wire.rpc(method, params, min(self.end, time.monotonic() + 10),
                             self.effect_guard if method in ("thread/start", "turn/start") else None,
                             self._turn_written if method == "turn/start" else None)

    def notice(self, method, params):
        require(isinstance(method, str), "protocol", "invalid_method")
        if method == "account/updated":
            self.account.updated(params)
        elif method == "account/rateLimits/updated":
            self.account.limits_updated(params)
        elif method == "error":
            if params.get("willRetry"):
                raise Stop("ambiguous", "provider_retry_announced")
            error = params.get("error")
            raise provider_error(error.get("codexErrorInfo") if isinstance(error, dict) else None)
        elif method in PROGRESS:
            if method in ("item/started", "item/completed"):
                item = params.get("item")
                require(isinstance(item, dict) and item.get("type") in ITEMS, "security", "unapproved_item")
            require(self.thread is not None and params.get("threadId") == self.thread,
                    "protocol", "unexpected_thread")
            turn = params.get("turn")
            uid = provider_id(turn.get("id") if isinstance(turn, dict) else params.get("turnId"))
            require(self.turn in (None, uid) and (self.turn or self.turn_written), "protocol", "unexpected_turn")
            if self.turn is None and self.on_turn_notice:
                self.on_turn_notice(uid)
            self.turn = uid
            self.progress[method] = self.progress.get(method, 0) + 1
            if method == "turn/completed":
                status = turn.get("status")
                require(status in STATES and self.observed in (None, status), "ambiguous", "terminal_disagreement")
                require(status != "completed" or turn.get("error") is None, "ambiguous", "terminal_disagreement")
                self.observed = status
            elif method == "thread/tokenUsage/updated":
                last = params.get("tokenUsage", {}).get("last", {})
                self.usage = {k: last[k] for k in ("totalTokens", "inputTokens", "outputTokens",
                              "cachedInputTokens", "reasoningOutputTokens")
                              if type(last.get(k)) is int and 0 <= last[k] < 2**63}

    def check(self, force=False):
        self.wire.drain_notifications(self.end)
        state = self.account
        state.check_problem()
        if self.history_only:
            return
        if not force and state.verified_generation == state.generation:
            return
        while True:
            generation = state.generation
            if generation and generation != state.verified_generation:
                state.repeat()
            owner = state.observe_account(self.rpc("account/read", {"refreshToken": False}))
            self.windows, workspace = state.observe_quota(self.rpc("account/rateLimits/read", {"excludeResetCreditDetails": True}))
            self.wire.drain_notifications(self.end)
            state.check_problem()
            if generation == state.generation:
                require(owner and workspace and hmac.compare_digest(self.expected_identity,
                        account_tag(self.identity_key, state.owner, state.workspace)),
                        "authentication", "account_identity_mismatch")
                state.verified_generation = generation
                return

    def open(self):
        self.rpc("initialize", INIT)
        self.wire.send({"method": "initialized", "params": {}}, self.end)
        self.check(True)

    def start_thread(self):
        self.check()
        reply = self.rpc("thread/start", THREAD)
        require(reply.get("model") == MODEL and reply.get("modelProvider") in ("openai", "jarvis-subscription")
                and reply.get("cwd") == "/fixture" and reply.get("approvalPolicy") == "never"
                and reply.get("sandbox", {}).get("type") == "readOnly", "security", "thread_policy")
        self.thread = provider_id(reply["thread"]["id"])
        return self.thread

    def start_turn(self, prompt, before_send):
        self.wire.wait(self.wire.child.stdin, selectors.EVENT_WRITE, self.end)
        self.check(True)
        before_send()
        reply = self.rpc("turn/start", {"threadId": self.thread, "input": [
            {"type": "text", "text": prompt, "text_elements": []}]})
        uid = provider_id(reply["turn"]["id"])
        require(self.turn in (None, uid), "protocol", "unexpected_turn")
        self.turn = uid
        return uid

    def poll(self):
        try:
            frame = self.wire.next(min(self.end, time.monotonic() + .15))
            require("method" in frame, "protocol", "unexpected_rpc_id")
        except Stop as exc:
            if exc.reason != "provider_deadline" or time.monotonic() >= self.end:
                raise
        self.check()

    def interrupt(self):
        self.check()
        try:
            self.rpc("turn/interrupt", {"threadId": self.thread, "turnId": self.turn})
            return True
        except Stop as exc:
            if exc.reason != "provider_rpc_error":
                raise
            return False

    def history(self, observed):
        self.check()
        t = self.rpc("thread/read", {"threadId": self.thread, "includeTurns": True}).get("thread")
        self.check()
        require(isinstance(t, dict) and t.get("id") == self.thread, "ambiguous", "thread_mismatch")
        turns = t.get("turns")
        require(isinstance(turns, list) and len(turns) == 1 and isinstance(turns[0], dict)
                and turns[0].get("id") == self.turn, "ambiguous", "turn_history_mismatch")
        turn = turns[0]
        state = turn.get("status")
        require(state in STATES and all(s in (None, state) for s in (observed, self.observed)),
                "ambiguous", "terminal_unverified")
        items = turn.get("items")
        require(turn.get("itemsView", "full") == "full" and isinstance(items, list)
                and all(isinstance(i, dict) and i.get("type") in ITEMS for i in items),
                "security", "unsafe_history")
        fields = {"state": STATES[state], "observed": state, "evidence": "provider_history",
                  "result": None, "reason": None}
        if state == "completed":
            finals = [i.get("text") for i in items if i["type"] == "agentMessage" and i.get("phase") != "commentary"]
            require(turn.get("error") is None and len(finals) == 1 and isinstance(finals[0], str)
                    and 0 < len(finals[0].encode()) <= 16384, "ambiguous", "missing_or_invalid_result")
            if CREDENTIAL.search(finals[0]):
                fields.update(result_withheld=True, reason="sensitive_output_withheld")
            else:
                fields["result"] = finals[0]
        elif state == "failed":
            err = turn.get("error")
            problem = provider_error(err.get("codexErrorInfo") if isinstance(err, dict) else None)
            fields.update(reason=problem.reason, category=problem.category)
        return fields
