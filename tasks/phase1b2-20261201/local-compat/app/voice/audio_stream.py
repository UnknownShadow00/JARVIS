"""End-to-end voice pipeline loop."""
from __future__ import annotations

import asyncio
import threading

from app.brain.llm_client import OllamaConnectionError
from app.config import settings
from app.logs.audit import audit
from app.observability.tracing import start_trace, trace_span
from app.voice.dictation import dictation
from app.voice.error_recovery import spoken_recovery
from app.voice.sounds import sounds
from app.voice.stt import stt
from app.voice.tts import tts
from app.voice.wake_word import wake_word

is_listening = False


async def _process(text: str):
    from app.server import _process as server_process

    return await server_process(text)


async def _process_stream(text: str):
    from app.server import _process_stream as server_process_stream

    return await server_process_stream(text)


class VoicePipeline:
    def __init__(self) -> None:
        self.session = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.listen_timeout_seconds = 3.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_thread, name="jarvis-voice-pipeline", daemon=True)
        self._thread.start()
        audit.log("voice_pipeline_started", {})

    def stop(self) -> None:
        self._stop_event.set()
        if self.session is not None:
            self.session.interrupt()
        tts.stop()
        audit.log("voice_pipeline_stopped", {})

    def _run_thread(self) -> None:
        asyncio.run(self.run())

    async def run(self) -> None:
        global is_listening

        while not self._stop_event.is_set():
            try:
                is_listening = True
                audit.log("voice_listening", {})
                if hasattr(wake_word, "last_trigger"):
                    wake_word.last_trigger = None
                session = self.session
                audio = await asyncio.to_thread(wake_word.listen, timeout=self.listen_timeout_seconds)
                is_listening = False
                if not audio or (session is not None and self._stop_event.is_set()):
                    continue

                with start_trace(origin="user_direct", component="app.voice.audio_stream", transport="voice"):
                    token = spoken_recovery.set(True)
                    try:
                        await self._handle_audio(audio, session)
                    finally:
                        spoken_recovery.reset(token)
            except asyncio.CancelledError:
                if self._stop_event.is_set():
                    break
                raise
            except OllamaConnectionError as exc:
                is_listening = False
                audit.log("voice_pipeline_error", {"error": type(exc).__name__})
                sounds.play("error")
                await tts.speak("Ollama is unreachable, sir. Standing by until the model is back.")
            except Exception as exc:
                is_listening = False
                audit.log("voice_pipeline_error", {"error": type(exc).__name__})
                sounds.play("error")
                await tts.speak("Afraid something went wrong, sir. Standing by.")

    async def _handle_audio(self, audio: bytes, session) -> None:
        with trace_span("stt", component="app.voice.stt", metadata={"model": settings.voice.stt_model}):
            text = await asyncio.to_thread(stt.transcribe, audio)
        if not text or (session is not None and self._stop_event.is_set()):
            return

        if getattr(wake_word, "last_trigger", None) == "dictation":
            await asyncio.to_thread(dictation.handle_transcript, text)
            wake_word.last_trigger = None
            return

        sounds.play("working")
        audit.log("voice_request", {"characters": len(text)})
        if session is not None:
            reply = await session.reply(text, self._stop_event)
            if not self._stop_event.is_set():
                with trace_span("tts", component="app.voice.tts"):
                    await tts.speak(reply)
            return

        stream_result = await _process_stream(text)
        if stream_result is not None:
            token_stream, intent = stream_result
            chunks: list[str] = []

            async def _tts_tokens():
                async for chunk in token_stream:
                    chunks.append(chunk)
                    yield chunk

            try:
                with trace_span("tts", component="app.voice.tts"):
                    await tts.speak_stream(_tts_tokens())
            finally:
                if hasattr(token_stream, "aclose"):
                    await token_stream.aclose()
            from app.brain.response_cleaner import clean
            with trace_span("response", component="app.voice.audio_stream"):
                reply = clean("".join(chunks))
        else:
            reply, intent = await _process(text)
            with trace_span("tts", component="app.voice.tts"):
                await tts.speak(reply)

        audit.log("voice_reply", {"intent": intent.intent, "characters": len(reply)})


voice_pipeline = VoicePipeline()
