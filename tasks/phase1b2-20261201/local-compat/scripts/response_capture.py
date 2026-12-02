"""Observe fixed synthetic turns inside desktop_probe's disposable namespace only."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from time import monotonic

import httpx


@contextmanager
def capture(provider):
    if not Path("/fixture.py").is_file() or provider != "http://127.0.0.1:11539":
        raise RuntimeError("Response capture requires the disposable provider")
    turns = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path not in ("/api/tags", "/api/version", "/api/ps"):
                self.send_error(404)
                return
            with httpx.Client(trust_env=False) as client:
                r = client.get(provider + self.path)
            self.send_response(r.status_code)
            self.end_headers()
            self.wfile.write(r.content)

        def do_POST(self):
            size = int(self.headers.get("Content-Length", "0"))
            if self.path != "/api/chat" or not 0 < size <= 65536 or len(turns) >= 8:
                self.send_error(400)
                return
            body = json.loads(self.rfile.read(size))
            started = monotonic()
            entry = {"payload": body, "frames": []}
            turns.append(entry)
            with httpx.Client(trust_env=False, timeout=60) as client, client.stream("POST", provider+self.path, json=body) as r:
                self.send_response(r.status_code)
                self.end_headers()
                for line in r.iter_lines():
                    if not line:
                        continue
                    obj = json.loads(line)
                    content = obj.get("message", {}).get("content", "")
                    if content:
                        if len(entry["frames"]) >= 1024 or len(content.encode()) > 32768:
                            raise ValueError("Disposable capture limit exceeded")
                        entry.setdefault("first_ms", round((monotonic()-started)*1000))
                        entry["frames"].append(content)
                    if obj.get("done"):
                        entry["total_ms"] = round((monotonic()-started)*1000)
                        entry["metrics"] = {k: obj.get(k) for k in ("model","prompt_eval_count","prompt_eval_duration",
                            "eval_count","eval_duration","load_duration","done_reason")}
                    try:
                        self.wfile.write(line.encode()+b"\n")
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", turns
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def direct_trials(provider, model, question):
    """All requests use the fixed public benchmark. Durations share one monotonic clock."""
    from app.brain.local_model import SYSTEM
    if provider != "http://127.0.0.1:11539" or not Path("/fixture.py").exists():
        raise ValueError("Disposable provider required")
    trials = []
    with httpx.Client(base_url=provider, trust_env=False, timeout=60) as client:
        def run(text, options):
            start = monotonic()
            chunks = []
            first = None
            with client.stream("POST", "/api/chat", json={"model":model, "think":False, "stream":True,
                "messages":[{"role":"system","content":SYSTEM},{"role":"user","content":text}],
                "options":options}) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    frame = json.loads(line)
                    content = frame["message"]["content"]
                    if content:
                        if first is None:
                            first = monotonic()
                        chunks.append(content)
            assert frame.get("done") is True and first is not None
            trials.append({"question":text, "options":options, "text":"".join(chunks),
                "first_ms": round(1000*(first-start)), "total_ms":round(1000*(monotonic()-start)),
                **{k:frame[k] for k in ("prompt_eval_count","prompt_eval_duration","eval_count","eval_duration","done_reason")}})
        for threads in (None,2,6,2):
            opts = {"num_ctx":4096,"num_predict":8,"temperature":0,"seed":42}
            if threads is not None:
                opts["num_thread"] = threads
            run(question, opts)
        for text in (question, "What is the capital of France?", "What is seven plus five?", "Why does ice melt when warmed?"):
            run(text, {"num_thread":2,"num_ctx":2048,"num_predict":96,"temperature":0})
    return trials
