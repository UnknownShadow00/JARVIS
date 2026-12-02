from __future__ import annotations

from collections.abc import AsyncGenerator
import asyncio
from contextlib import asynccontextmanager
import json as _json
from typing import Any

import httpx

from app.observability import turn_timing
from app.brain import local_model
from app.brain.cancel_token import current_token
from app.config import settings
from app.logs.audit import audit
from app.observability.tracing import trace_span
from app.voice.error_recovery import (
    OLLAMA_DOWN_PHRASE,
    TIMEOUT_PHRASE,
    UNKNOWN_ERROR_PHRASE,
    speak_error,
    spoken_recovery,
)

class OllamaConnectionError(Exception):
    """Raised when the Ollama service cannot be reached."""


class IncompleteGeneration(OllamaConnectionError):
    """The provider returned partial output which cannot complete a turn."""


class LLMClient:
    _RETRY_DELAYS = (1, 2, 4)

    def __init__(self, *, host: str | None = None) -> None:
        self._host = host or settings.models.ollama_base_url

    async def chat(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        stream: bool = False,
        think: bool = False,
        num_predict: int = 150,
    ) -> str | AsyncGenerator[str, None]:
        target_model = model or settings.models.main
        return await self._chat_with_model(
            target_model,
            messages,
            stream=stream,
            think=think,
            num_predict=num_predict,
        )

    async def deep_reasoning(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        stream: bool = False,
    ) -> str | AsyncGenerator[str, None]:
        target_model = model or settings.models.main
        if target_model == "qwen3-nothink":
            target_model = "qwen3:14b"
        return await self._chat_with_model(
            target_model,
            messages,
            stream=stream,
            think=True,
            num_predict=700,
        )

    async def code(
        self,
        messages: list[dict[str, Any]],
        stream: bool = False,
    ) -> str | AsyncGenerator[str, None]:
        return await self._chat_with_model(
            settings.models.coder,
            messages,
            stream=stream,
            think=False,
            num_predict=700,
        )

    async def vision(
        self,
        messages: list[dict[str, Any]],
        images: list[Any] | None = None,
    ) -> str:
        target_model = settings.models.vision
        payload = self._normalize_messages(messages, images=images)

        audit.log(
            "llm_call",
            {"model": target_model, "message_count": len(payload)},
        )

        try:
            with trace_span(
                "llm",
                component="app.brain.llm_client",
                metadata={"model": target_model, "message_count": len(payload)},
            ):
                response = await self._call_with_recovery(
                    self._call_chat,
                    model=target_model,
                    messages=payload,
                    stream=False,
                )
        except self._connection_exceptions() as exc:
            raise OllamaConnectionError(
                f"Unable to connect to Ollama at {self._host} for model '{target_model}'."
            ) from exc

        content = self._extract_message_content(response)
        audit.log(
            "llm_response",
            {"model": target_model, "response_length": len(content)},
        )
        return content

    def _suppress_thinking(
        self,
        messages: list[dict[str, Any]],
        model: str,
    ) -> list[dict[str, Any]]:
        if model == "qwen3-nothink":
            return messages
        if not model.startswith("qwen3"):
            return messages
        result = list(messages)
        for i in range(len(result) - 1, -1, -1):
            if result[i].get("role") == "user":
                msg = dict(result[i])
                content = str(msg.get("content", ""))
                if not content.startswith("/no_think"):
                    msg["content"] = f"/no_think\n{content}"
                result[i] = msg
                break
        return result

    async def _chat_with_model(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        stream: bool,
        think: bool = False,
        num_predict: int = 150,
    ) -> str | AsyncGenerator[str, None]:
        payload = self._normalize_messages(messages)
        if not think:
            payload = self._suppress_thinking(payload, model)
        audit.log("llm_call", {"model": model, "message_count": len(payload), "think": think})

        if stream:
            return self._stream_response(model, payload, think=think, num_predict=num_predict)

        try:
            with trace_span(
                "llm",
                component="app.brain.llm_client",
                metadata={"model": model, "message_count": len(payload), "streaming": False},
            ):
                response = await self._call_with_recovery(
                    self._call_chat,
                    model=model,
                    messages=payload,
                    stream=False,
                    think=think,
                    num_predict=num_predict,
                )
        except self._connection_exceptions() as exc:
            raise OllamaConnectionError(
                f"Unable to connect to Ollama at {self._host} for model '{model}'."
            ) from exc

        content = self._extract_message_content(response)
        audit.log("llm_response", {"model": model, "response_length": len(content)})
        return content

    def _build_payload(
        self,
        model: str,
        messages: list[dict[str, Any]],
        stream: bool,
        *,
        think: bool = False,
        num_predict: int = 150,
    ) -> dict[str, Any]:
        return {
            "model": model,
            "messages": messages,
            "stream": stream,
            "think": think,
            "options": local_model.options(model, {"num_predict": num_predict}),
        }

    async def _call_chat(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        stream: bool,
        think: bool = False,
        num_predict: int = 150,
    ) -> Any:
        payload = self._build_payload(model, messages, stream=False, think=think, num_predict=num_predict)
        url = f"{self._host}/api/chat"
        async with httpx.AsyncClient(timeout=httpx.Timeout(settings.models.ollama_read_timeout_seconds, connect=5.0), trust_env=False) as client:
            async with client.stream("POST", url, json=payload) as response:
                self._check_response(response, model)
                data = bytearray()
                async for block in response.aiter_bytes():
                    if len(data) + len(block) > 512 * 1024:
                        raise OllamaConnectionError("Model response exceeded the limit.")
                    data.extend(block)
            try:
                body = _json.loads(data)
            except (ValueError, RecursionError):
                raise OllamaConnectionError("Invalid model response.") from None
            if not isinstance(body, dict) or "error" in body or not isinstance(body.get("message"), dict):
                raise OllamaConnectionError("Invalid model response.")
            self._content_size(body["message"].get("content"))
            if local_model.enabled(model) and body.get("done_reason") == "length":
                raise IncompleteGeneration("model_output_limit")
            return body

    @staticmethod
    def _content_size(content):
        if not isinstance(content, str):
            raise OllamaConnectionError("Invalid model response text.")
        try:
            return len(content.encode("utf-8"))
        except UnicodeError:
            raise OllamaConnectionError("Invalid model response encoding.") from None

    async def _stream_response(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        think: bool = False,
        num_predict: int = 150,
    ) -> AsyncGenerator[str, None]:
        payload = self._build_payload(model, messages, stream=True, think=think, num_predict=num_predict)
        url = f"{self._host}/api/chat"
        size = 0
        compact = local_model.enabled(model)
        answer = ""
        question = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")

        with trace_span(
            "llm",
            component="app.brain.llm_client",
            metadata={"model": model, "message_count": len(messages), "streaming": True},
        ):
            try:
                timing = turn_timing.current.get()
                if timing is not None:
                    timing.dispatched(messages)
                async with self._stream_with_recovery(url, payload) as response:
                    async for frame in self._frames(response):
                        if timing is not None:
                            timing.frame(frame)
                        if current_token.is_cancelled():
                            return
                        message = frame.get("message", {})
                        content = message.get("content", "") if isinstance(message, dict) else None
                        size += self._content_size(content)
                        if size > 32768:
                            raise OllamaConnectionError("Model output exceeded the response limit.")
                        if content:
                            if compact:
                                answer += content
                                if local_model.repeats_question(question, answer):
                                    raise IncompleteGeneration("model_prompt_loop")
                            yield content
                            if current_token.is_cancelled():
                                return
                        if frame.get("done") is True:
                            if compact and frame.get("done_reason") == "length":
                                raise IncompleteGeneration("model_output_limit")
                            return
                    raise OllamaConnectionError("Model stream ended without completion.")
            except self._connection_exceptions() as exc:
                raise OllamaConnectionError(
                    f"Streaming response from Ollama at {self._host} failed for model '{model}'."
                ) from exc
            finally:
                audit.log(
                    "llm_response",
                    {"model": model, "response_length": size},
                )

    @staticmethod
    async def _frames(response):
        pending = bytearray()
        async for block in response.aiter_bytes():
            lines = block.split(b"\n")
            for index, fragment in enumerate(lines):
                if len(pending) + len(fragment) > 65536:
                    raise OllamaConnectionError("Model stream frame exceeded the limit.")
                pending.extend(fragment)
                if index == len(lines) - 1:
                    break
                if pending.strip():
                    yield LLMClient._decode_frame(pending)
                pending.clear()
        if pending.strip():
            yield LLMClient._decode_frame(pending)

    @staticmethod
    def _decode_frame(data):
        try:
            frame = _json.loads(data)
        except (ValueError, RecursionError):
            raise OllamaConnectionError("Invalid model stream.") from None
        if not isinstance(frame, dict) or "error" in frame:
            raise OllamaConnectionError("Model generation failed.")
        return frame

    @staticmethod
    def _check_response(response: httpx.Response, model: str) -> None:
        if response.status_code == 404:
            raise OllamaConnectionError(f"Model '{model}' is unavailable.")
        if not response.is_success:
            raise OllamaConnectionError(f"Model service returned HTTP {response.status_code}.")

    def _normalize_messages(
        self,
        messages: list[dict[str, Any]],
        *,
        images: list[Any] | None = None,
    ) -> list[dict[str, Any]]:
        payload: list[dict[str, Any]] = [dict(message) for message in messages]

        if images is not None and payload:
            payload[-1] = dict(payload[-1])
            payload[-1]["images"] = list(images)

        return payload

    def _extract_message_content(self, response: Any) -> str:
        if response is None:
            return ""

        if isinstance(response, dict):
            message = response.get("message")
            if isinstance(message, dict):
                return str(message.get("content", "") or "")
            return str(response.get("response", "") or "")

        message = getattr(response, "message", None)
        if message is not None:
            content = getattr(message, "content", "")
            if content is not None:
                return str(content)

        content = getattr(response, "response", "")
        return str(content or "")

    def _connection_exceptions(self) -> tuple[type[BaseException], ...]:
        return (
            httpx.ConnectError,
            httpx.TimeoutException,
            httpx.ReadError,
            httpx.RemoteProtocolError,
            ConnectionError,
            OSError,
        )

    async def _call_with_recovery(self, func: Any, /, *args: Any, **kwargs: Any) -> Any:
        first_exc: BaseException | None = None
        for attempt in range(len(self._RETRY_DELAYS) + 1):
            try:
                return await func(*args, **kwargs)
            except self._connection_exceptions() as exc:
                if first_exc is None:
                    first_exc = exc
                    if spoken_recovery.get():
                        speak_error(self._error_phrase_for(exc))
                if attempt == len(self._RETRY_DELAYS):
                    raise first_exc
                await asyncio.sleep(self._RETRY_DELAYS[attempt])

        raise RuntimeError("Unreachable retry state")

    @asynccontextmanager
    async def _stream_with_recovery(
        self,
        url: str,
        payload: dict[str, Any],
    ) -> AsyncGenerator[httpx.Response, None]:
        async with httpx.AsyncClient(timeout=httpx.Timeout(settings.models.ollama_read_timeout_seconds, connect=5.0), trust_env=False) as client:
            async def open_response():
                request = client.build_request("POST", url, json=payload)
                return await client.send(request, stream=True)

            # Retry establishing the stream. Once handed to a consumer, its
            # chunks may already have been displayed or spoken.
            response = await self._call_with_recovery(open_response)
            try:
                self._check_response(response, payload["model"])
                yield response
            finally:
                await response.aclose()

    def _error_phrase_for(self, exc: BaseException) -> str:
        if isinstance(exc, httpx.TimeoutException):
            return TIMEOUT_PHRASE
        if isinstance(exc, (httpx.ConnectError, ConnectionError, OSError)):
            return OLLAMA_DOWN_PHRASE
        if isinstance(exc, httpx.ReadError):
            return UNKNOWN_ERROR_PHRASE
        return UNKNOWN_ERROR_PHRASE


llm_client = LLMClient()
