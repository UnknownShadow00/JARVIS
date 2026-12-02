"""Ephemeral counters for one authenticated desktop turn. Never persist request content."""
from contextvars import ContextVar
import re
from time import monotonic_ns


def now_ms() -> float:
    return monotonic_ns() / 1_000_000


class TurnTiming:
    def __init__(self):
        self.start = now_ms()
        self.dispatch = None
        self.last_delta = None
        self.values = {"router_calls": 0}
        self.model = None

    def dispatched(self, messages):
        self.dispatch = now_ms()
        self.values["dispatch_ms"] = round(self.dispatch - self.start)
        self.values["prompt_chars"] = sum(len(m["content"]) for m in messages if isinstance(m.get("content"), str))

    def frame(self, frame):
        if self.dispatch is not None and "frame_ms" not in self.values:
            self.values["frame_ms"] = round(now_ms() - self.dispatch)
        if (self.dispatch is not None and "content_ms" not in self.values and
                isinstance(frame.get("message"), dict) and frame["message"].get("content")):
            self.values["content_ms"] = round(now_ms() - self.dispatch)
        if frame.get("done") is not True:
            return
        model = frame.get("model")
        if isinstance(model, str) and re.fullmatch(r"[\w./:-]{1,128}", model, re.ASCII):
            self.model = model
        for key, label, scale in (
            ("load_duration", "load_ms", 1_000_000), ("prompt_eval_duration", "prefill_ms", 1_000_000),
            ("eval_duration", "decode_ms", 1_000_000), ("prompt_eval_count", "prompt_tokens", 1),
            ("eval_count", "output_tokens", 1),
        ):
            value = frame.get(key)
            if type(value) is int and 0 <= value <= 10**15:
                self.values[label] = round(value / scale)

    def delta(self):
        now = now_ms()
        if self.last_delta is None:
            self.values["ws_first_ms"] = round(now - self.start)
        else:
            gap = round(now - self.last_delta)
            self.values["ws_gap_ms"] = max(gap, self.values.get("ws_gap_ms", 0))
        self.last_delta = now


current: ContextVar[TurnTiming | None] = ContextVar("desktop_turn_timing", default=None)
