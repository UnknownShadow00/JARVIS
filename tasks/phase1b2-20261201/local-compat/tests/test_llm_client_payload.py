from __future__ import annotations

from app.brain.llm_client import LLMClient


def test_no_think_payload_defaults() -> None:
    client = LLMClient()

    payload = client._build_payload("qwen3-nothink", [{"role": "user", "content": "hello"}], False)

    assert payload["think"] is False
    assert payload["options"]["num_predict"] == 150


def test_deep_payload_can_enable_thinking() -> None:
    client = LLMClient()

    payload = client._build_payload(
        "qwen3:14b",
        [{"role": "user", "content": "debug this"}],
        False,
        think=True,
        num_predict=700,
    )

    assert payload["think"] is True
    assert payload["options"]["num_predict"] == 700


def test_missing_model_error_is_actionable(monkeypatch):
    import asyncio
    import httpx
    import pytest
    from app.brain.llm_client import OllamaConnectionError

    factory = httpx.AsyncClient
    def missing(request):
        return httpx.Response(404, json={"error": "private upstream details"})
    monkeypatch.setattr(httpx, "AsyncClient", lambda **opts: factory(transport=httpx.MockTransport(missing), **opts))
    with pytest.raises(OllamaConnectionError, match="Model 'offline-test' is unavailable") as error:
        asyncio.run(LLMClient().chat([], model="offline-test"))
    assert "private" not in str(error.value)


def test_stream_read_timeout_after_first_chunk_is_not_retried(monkeypatch):
    import asyncio
    import httpx
    import pytest
    from app.brain.llm_client import OllamaConnectionError

    class Partial(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            yield b'{"message":{"content":"first"}}\n'
            raise httpx.ReadTimeout("synthetic interruption")

        async def aclose(self):
            self.closed = True

    partial = Partial()
    requests = []
    def respond(request):
        requests.append(request)
        return httpx.Response(200, stream=partial)
    factory = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **opts: factory(transport=httpx.MockTransport(respond), **opts))
    async def exercise():
        stream = await LLMClient().chat([], model="offline-test", stream=True)
        assert await anext(stream) == "first"
        with pytest.raises(OllamaConnectionError):
            await anext(stream)
    asyncio.run(exercise())
    assert len(requests) == 1 and partial.closed


def test_connection_retry_recovers(monkeypatch):
    import asyncio
    import httpx
    attempts = []
    def respond(request):
        attempts.append(request)
        if len(attempts) == 1:
            raise httpx.ConnectTimeout("synthetic connect timeout")
        return httpx.Response(200, json={"message": {"content": "recovered"}})
    factory = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **opts: factory(transport=httpx.MockTransport(respond), **opts))
    monkeypatch.setattr("app.brain.llm_client.speak_error", lambda phrase: None)
    monkeypatch.setattr(LLMClient, "_RETRY_DELAYS", (0,))
    assert asyncio.run(LLMClient().chat([], model="offline-test")) == "recovered"
    assert len(attempts) == 2


def test_stream_cancellation_drops_unread_chunks_and_closes(monkeypatch):
    import asyncio
    import httpx
    from app.brain.cancel_token import current_token
    factory = httpx.AsyncClient
    response = httpx.Response(200, content=b'{"message":{"content":"one"}}\n{"message":{"content":"two"}}\n')
    monkeypatch.setattr(httpx, "AsyncClient", lambda **opts: factory(
        transport=httpx.MockTransport(lambda request: response), **opts))

    async def exercise():
        stream = await LLMClient().chat([], stream=True)
        current_token.reset()
        try:
            assert await anext(stream) == "one"
            current_token.cancel()
            assert [chunk async for chunk in stream] == []
        finally:
            current_token.reset()

    asyncio.run(exercise())
    assert response.is_closed


def test_stream_truncation_protocol_errors_and_size_limits(monkeypatch):
    import asyncio
    import httpx
    import pytest
    from app.brain.llm_client import OllamaConnectionError
    responses = [b'{"message":{"content":"partial"}}\n', b'{"error":"secret upstream detail"}\n',
                 b'not JSON\n', b"x" * 65537, b'{"message":{"content":"' + b"x" * 32769 + b'"},"done":true}\n']
    factory = httpx.AsyncClient
    for body in responses:
        response = httpx.Response(200, content=body)
        monkeypatch.setattr(httpx, "AsyncClient", lambda **options: factory(
            transport=httpx.MockTransport(lambda _: response), **options))
        async def read():
            stream = await LLMClient().chat([], stream=True)
            return [chunk async for chunk in stream]
        with pytest.raises(OllamaConnectionError) as error:
            asyncio.run(read())
        assert "secret" not in str(error.value) and response.is_closed


def test_provider_redirect_oversize_and_invalid_text_are_safe_errors(monkeypatch):
    import asyncio
    import httpx
    import pytest
    from app.brain.llm_client import OllamaConnectionError
    factory = httpx.AsyncClient
    for response in (httpx.Response(307, headers={"location": "http://private.invalid/secret"}),
                     httpx.Response(200, content=b"x" * (512 * 1024 + 1)),
                     httpx.Response(200, content=br'{"message":{"content":"\ud800"}}')):
        calls = []
        def respond(request):
            calls.append(request)
            return response
        monkeypatch.setattr(httpx, "AsyncClient", lambda **options: factory(
            transport=httpx.MockTransport(respond), **options))
        with pytest.raises(OllamaConnectionError) as failure:
            asyncio.run(LLMClient().chat([], model="test"))
        assert "private" not in str(failure.value) and len(calls) == 1 and response.is_closed


def test_text_model_retry_is_silent_and_voice_opt_in_is_scoped(monkeypatch):
    import asyncio
    import httpx
    from app.voice.error_recovery import spoken_recovery, TIMEOUT_PHRASE
    spoken = []
    monkeypatch.setattr("app.brain.llm_client.speak_error", spoken.append)
    monkeypatch.setattr(LLMClient, "_RETRY_DELAYS", (0,))
    async def trial():
        attempts = 0
        async def temporary_stall():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise httpx.ReadTimeout("fixture")
            return "ok"
        assert await LLMClient()._call_with_recovery(temporary_stall) == "ok"
    asyncio.run(trial())
    assert spoken == []
    with spoken_recovery.set(True):
        asyncio.run(trial())
    asyncio.run(trial())
    assert spoken == [TIMEOUT_PHRASE]


def test_development_profile_scopes_cpu_context_and_output(monkeypatch):
    from app.brain import local_model
    from app.config import settings
    client = LLMClient()
    def opts(tag):
        return client._build_payload(tag, [], True, num_predict=150)["options"]
    monkeypatch.setattr(settings.models, "nexus_cpu_profile", False)
    assert opts(local_model.MODEL) == {"num_predict": 150}
    monkeypatch.setattr(settings.models, "nexus_cpu_profile", True)
    assert opts(local_model.MODEL) == {"num_predict": 96, "num_ctx": 2048, "num_thread": 2, "temperature": 0}
    assert opts("other:tag") == {"num_predict": 150}


def test_compact_stream_repetition_and_provider_limit_leave_partial(monkeypatch):
    import asyncio
    import json
    import httpx
    import pytest
    from app.brain import local_model
    from app.brain.llm_client import IncompleteGeneration
    from app.config import settings
    monkeypatch.setattr(settings.models, "nexus_cpu_profile", True)
    question = "Explain what friction is in two short sentences."
    async def exercise(deltas, reason, expected):
        frames = [{"message": {"content": d}} for d in deltas] + [{"done": True, "done_reason": reason}]
        body = "\n".join(json.dumps(f) for f in frames)
        factory = httpx.AsyncClient
        with monkeypatch.context() as m:
            m.setattr(httpx, "AsyncClient", lambda **kw: factory(transport=httpx.MockTransport(
                lambda req: httpx.Response(200, content=body)), **kw))
            stream = await LLMClient().chat([{"role":"user","content":question}], model=local_model.MODEL, stream=True)
            seen = []
            if expected:
                with pytest.raises(IncompleteGeneration, match=expected):
                    async for chunk in stream:
                        seen.append(chunk)
            else:
                seen = [chunk async for chunk in stream]
            return seen
    phrase = " in two short sentences"
    assert asyncio.run(exercise([phrase]*3, "stop", "model_prompt_loop")) == [phrase]*2
    assert asyncio.run(exercise(["very", " very"], "length", "model_output_limit")) == ["very", " very"]
    assert asyncio.run(exercise(["go ", "go "], "stop", None)) == ["go ", "go "]


def test_compact_stream_preserves_history_trust_and_full_desktop_answer(monkeypatch):
    import asyncio
    from app import server
    from app.brain import prompts, local_model
    from app.config import settings
    from unittest.mock import AsyncMock

    monkeypatch.setattr(settings.models, "main", local_model.MODEL)
    monkeypatch.setattr(settings.models, "nexus_cpu_profile", True)
    monkeypatch.setattr(prompts.procedural_memory, "prompt_context", lambda: "untrusted note")
    captured = []
    async def model(messages, **options):
        captured.extend(messages)
        async def chunks():
            for part in ("First. ", "Second. ", "Third."):
                yield part
        return chunks()
    monkeypatch.setattr(server.llm_client, "chat", model)
    history = [{"question":"previous question","reply":"context "*200}]
    delta = AsyncMock()
    answer, _ = asyncio.run(server._process("Explain friction", history=history, on_chunk=delta))
    assert answer == "".join(c.args[0] for c in delta.await_args_list) == "First. Second. Third."
    assert [m["role"] for m in captured] == ["system","user"]
    assert "untrusted note" not in captured[0]["content"]
    assert "untrusted note" in captured[1]["content"] and captured[1]["content"].endswith("Explain friction")
    assert "previous question" in captured[1]["content"] and len(captured[1]["content"]) < 400


def test_compact_stream_omits_echoing_history_without_modifying_the_store(monkeypatch):
    from app.brain import prompts
    from app.brain.local_model import SYSTEM
    monkeypatch.setattr(prompts.procedural_memory, "prompt_context", lambda: "")
    q = "Explain what friction is in two short sentences."
    echoed = "Friction in two short sentences. " * 7
    history = [{"question": q, "reply": echoed}]
    assert prompts.build_prompt(q, history=history, compact=True) == [
        {"role":"system","content":SYSTEM}, {"role":"user","content":q}]
    assert history == [{"question":q, "reply":echoed}]
