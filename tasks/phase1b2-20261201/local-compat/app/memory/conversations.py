"""Optional single-owner conversation history for the authenticated REST client."""
from __future__ import annotations

from contextlib import closing, contextmanager
import fcntl
import json
import os
from pathlib import Path
import sqlite3

from app.agent.authority import Authority
from app.agent.ledger import private_directory, sync_directory


class ConversationError(Exception):
    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status = status


class ConversationStore:
    MAX_SESSIONS = 128
    MAX_TURNS = 64

    @classmethod
    def initialize(cls, directory: Path) -> None:
        """Create only in a new private directory during explicit provisioning."""
        directory.mkdir(mode=0o700)
        private_directory(directory)
        path = directory / "turns.sqlite"
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600))
        with closing(sqlite3.connect(path)) as db:
            db.execute("""CREATE TABLE turns (
                sequence INTEGER PRIMARY KEY, session TEXT NOT NULL, request TEXT UNIQUE NOT NULL,
                message TEXT NOT NULL, state TEXT NOT NULL, response TEXT,
                CHECK (state IN ('pending','completed','interrupted'))
            )""")
            db.execute("CREATE INDEX session_turns ON turns(session, sequence)")
            db.execute("PRAGMA user_version=1")
        sync_directory(directory)

    def __init__(self, directory: Path):
        self.path = private_directory(directory) / "turns.sqlite"
        # Own this history independently so two misconfigured servers cannot
        # interrupt each other's pending turns during startup recovery.
        self.fd = os.open(self.path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            Authority._check_file(self.fd)
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.transaction() as db:
                if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                    raise ConversationError(503, "conversation_schema_unsupported")
                db.execute("UPDATE turns SET state='interrupted' WHERE state='pending'")
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    @contextmanager
    def transaction(self, *, write=True):
        if self.fd is None or not os.path.samestat(os.fstat(self.fd), self.path.stat(follow_symlinks=False)):
            raise ConversationError(503, "conversation_store_replaced")
        try:
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=1)) as db, db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        except sqlite3.Error as exc:
            raise ConversationError(503, "conversation_store_unavailable") from exc

    def begin(self, session: str, request: str, message: str):
        with self.transaction() as db:
            previous = db.execute("SELECT session,message,state,response FROM turns WHERE request=?", (request,)).fetchone()
            if previous:
                if previous[:2] != (session, message):
                    raise ConversationError(409, "conversation_request_conflict")
                if previous[2] != "completed":
                    raise ConversationError(409, "conversation_turn_" + previous[2])
                return json.loads(previous[3]), []
            count, pending = db.execute("SELECT COUNT(*), SUM(state='pending') FROM turns WHERE session=?", (session,)).fetchone()
            if pending:
                raise ConversationError(409, "conversation_turn_pending")
            if count >= self.MAX_TURNS or (not count and db.execute(
                    "SELECT COUNT(DISTINCT session) FROM turns").fetchone()[0] >= self.MAX_SESSIONS):
                raise ConversationError(429, "conversation_capacity_reached")
            rows = db.execute("SELECT message,response FROM turns WHERE session=? AND state='completed' "
                              "ORDER BY sequence DESC LIMIT 4", (session,)).fetchall()
            history = [{"question": question[:1024], "reply": json.loads(response)["reply"][:1024]}
                       for question, response in reversed(rows)]
            db.execute("INSERT INTO turns(session,request,message,state) VALUES(?,?,?,'pending')", (session, request, message))
            return None, history

    def finish(self, request: str, response: dict | None):
        serialized = json.dumps(response, ensure_ascii=False) if response is not None else None
        oversized = serialized is not None and len(serialized.encode()) > 32768
        if oversized:
            serialized = None
        with self.transaction() as db:
            changed = db.execute("UPDATE turns SET state=?,response=? WHERE request=? AND state='pending'",
                                 ("completed" if serialized is not None else "interrupted", serialized, request))
            if changed.rowcount != 1:
                raise ConversationError(409, "conversation_turn_conflict")
        if oversized:
            raise ConversationError(503, "conversation_response_too_large")

    def latest(self, session: str):
        """Read the newest state and last committed answer in one SQLite snapshot."""
        with self.transaction(write=False) as db:
            last = db.execute("SELECT request,state FROM turns WHERE session=? ORDER BY sequence DESC LIMIT 1",
                              (session,)).fetchone()
            if last is None:
                raise ConversationError(404, "conversation_not_found")
            answer = db.execute("SELECT request,response FROM turns WHERE session=? AND state='completed' "
                                "ORDER BY sequence DESC LIMIT 1", (session,)).fetchone()
        completed = None
        if answer is not None:
            try:
                reply = json.loads(answer[1])["reply"]
                if not isinstance(reply, str):
                    raise ValueError()
            except (ValueError, TypeError, KeyError, RecursionError):
                raise ConversationError(503, "conversation_store_unavailable") from None
            completed = {"request_id": answer[0], "reply": reply}
        return {"request_id": last[0], "state": last[1], "completed": completed}

    def history(self, session: str):
        with self.transaction(write=False) as db:
            rows = db.execute("SELECT request,message,state,response FROM turns WHERE session=? ORDER BY sequence", (session,))
            turns = [dict(request_id=request, message=message, state=state,
                          response=json.loads(response) if response else None) for request, message, state, response in rows]
        if not turns:
            raise ConversationError(404, "conversation_not_found")
        return turns
