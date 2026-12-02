"""Measured settings for the disposable Nexus CPU development runtime."""
import re

from app.config import settings

MODEL = "smollm2:135m-instruct-q3_K_S"
SYSTEM = "Give a short, factual answer. Do not repeat the question."
TURN_SECONDS = 45


def enabled(model):
    return settings.models.nexus_cpu_profile and model == MODEL


def options(model, original):
    if not enabled(model):
        return original
    return {**original, "num_thread": 2, "num_ctx": 2048, "temperature": 0,
            "num_predict": min(96, original["num_predict"])}


def repeats_question(question, output):
    """Detect a repeated four-word question fragment in a generated answer."""
    words = re.findall(r"\w+", question.rsplit("\nCurrent question: ", 1)[-1].casefold())
    answer = re.findall(r"\w+", output.casefold())
    if len(answer) < 12:
        return False
    phrases = set(zip(words, words[1:], words[2:], words[3:]))
    counts = {}
    for phrase in zip(answer, answer[1:], answer[2:], answer[3:]):
        if phrase in phrases:
            counts[phrase] = counts.get(phrase, 0) + 1
            if counts[phrase] >= 3:
                return True
    return False
