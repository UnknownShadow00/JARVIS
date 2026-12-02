from __future__ import annotations

import os
from pathlib import Path
import stat
from threading import Lock

from app.config import settings
from app.logs.audit import audit


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SKILLS_PATH = PROJECT_ROOT / "skills.md"
MAX_PROMPT_ENTRIES = 12
MAX_NOTE_LENGTH = 1024
MAX_STORE_BYTES = 1024 * 1024


class SkillStoreError(Exception):
    def __init__(self, reason="skill_store_unavailable", status=503):
        super().__init__(reason)
        self.status = status


def valid_note(value: str) -> bool:
    return 0 < len(value) <= MAX_NOTE_LENGTH and value.isprintable() and bool(value.strip())


class ProceduralMemory:
    def __init__(self, path: str | Path = DEFAULT_SKILLS_PATH) -> None:
        self.path = Path(path)
        self._lock = Lock()

    def _open(self, *, append=False):
        # The configured parent is trusted. Refuse links and special files at
        # the leaf, including FIFOs, before reading or writing any data.
        flags = os.O_RDWR | os.O_CREAT | os.O_APPEND if append else os.O_RDONLY
        if self.path.is_symlink():
            raise SkillStoreError()
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(self.path, flags, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise SkillStoreError()
            return os.fdopen(fd, "r+b" if append else "rb", buffering=0)
        except BaseException:
            os.close(fd)
            raise

    @staticmethod
    def _read(handle) -> tuple[int, list[str]]:
        data = handle.read(MAX_STORE_BYTES + 1)
        if len(data) > MAX_STORE_BYTES:
            raise SkillStoreError("skill_store_full", 507)
        skills = []
        for line in data.decode("utf-8").split("\n"):
            # Markdown files created on Windows may have CRLF line endings.
            bullet = line.removesuffix("\r").lstrip(" ")
            if bullet.startswith("- "):
                value = bullet[2:].strip(" ")
                if valid_note(value):
                    skills.append(value)
        return len(data), skills

    def list_skills(self) -> list[str]:
        try:
            with self._lock, self._open() as handle:
                return self._read(handle)[1]
        except FileNotFoundError:
            return []
        except (OSError, UnicodeError) as exc:
            raise SkillStoreError() from exc

    def prompt_context(self, limit: int = MAX_PROMPT_ENTRIES) -> str:
        try:
            skills = self.list_skills()[:limit]
        except SkillStoreError as exc:
            audit.log("procedural_memory_read_error", {"reason": str(exc)})
            return ""
        if not skills:
            return ""
        return "Procedural memory:\n" + "\n".join(f"- {skill}" for skill in skills)

    def add_skill(self, skill: str) -> bool:
        if not valid_note(skill):
            raise ValueError("skill must be a bounded, single printable line")
        cleaned = " ".join(skill.split())
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock, self._open(append=True) as handle:
                length, existing = self._read(handle)
                if any(item.casefold() == cleaned.casefold() for item in existing):
                    return False
                prefix = "\n" if length else "# JARVIS Procedural Memory\n\n"
                record = f"{prefix}- {cleaned}\n".encode("utf-8")
                if length + len(record) > MAX_STORE_BYTES:
                    raise SkillStoreError("skill_store_full", 507)
                if handle.write(record) != len(record):
                    handle.truncate(length)
                    raise SkillStoreError()
                os.fsync(handle.fileno())
        except (OSError, UnicodeError) as exc:
            raise SkillStoreError() from exc
        audit.log("procedural_memory_added", {"length": len(cleaned)})
        return True


procedural_memory = ProceduralMemory(settings.paths.skills_file or DEFAULT_SKILLS_PATH)
