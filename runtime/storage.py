"""Open the small SQLite store and apply local migrations atomically."""
from contextlib import contextmanager
from pathlib import Path
import atexit
import os
import sqlite3
import threading

from runtime.errors import BusinessError

BASE = Path(__file__).resolve().parents[1]
DOMAIN = BASE / "domain"

# One reused connection per database file keeps command latency far below a
# beat. Reopening a WAL file for every call is the expensive step because
# closing the last handle checkpoints the journal and fsyncs it.
_POOL = {}
_POOL_LOCK = threading.Lock()


class _Entry:
    __slots__ = ("conn", "lock", "depth")

    def __init__(self, conn):
        self.conn = conn
        self.lock = threading.RLock()
        self.depth = 0


def _close_pool():
    with _POOL_LOCK:
        for entry in _POOL.values():
            try:
                entry.conn.close()
            except sqlite3.Error:
                pass
        _POOL.clear()


atexit.register(_close_pool)


def location():
    return Path(os.environ.get("SERVICE_DATABASE", "./data/service.sqlite3"))


def statements(path):
    buffer = []
    for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
        buffer.append(line)
        value = "".join(buffer)
        if sqlite3.complete_statement(value):
            yield value.strip()
            buffer.clear()
    if any(line.strip() and not line.lstrip().startswith("--") for line in buffer):
        raise RuntimeError(f"Incomplete SQL in {path.name}")


def initialize(conn):
    schema = DOMAIN / "schema.sql"
    migrations = sorted((DOMAIN / "migrations").glob("*.sql"))
    known = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='service_metadata'"
    ).fetchone()
    if known and not migrations and conn.execute(
        "SELECT 1 FROM service_metadata WHERE name='schema:domain'"
    ).fetchone():
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        for sql in statements(BASE / "runtime" / "schema.sql"):
            conn.execute(sql)
        for key, path in [("schema:domain", schema), *((f"schema:{p.name}", p) for p in migrations)]:
            if not path.is_file() or conn.execute(
                "SELECT 1 FROM service_metadata WHERE name=?", (key,),
            ).fetchone():
                continue
            for sql in statements(path):
                conn.execute(sql)
            conn.execute("INSERT INTO service_metadata VALUES (?, 'applied')", (key,))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def connect(path=None, *, shared=False):
    path = Path(path) if path is not None else location()
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=8, check_same_thread=not shared)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=8000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        # WAL plus NORMAL keeps every commit durable against process failure.
        # Only an operating-system crash can lose the newest commit, which is
        # acceptable for a rehearsal sign and keeps reads well under a beat.
        conn.execute("PRAGMA synchronous=NORMAL")
        initialize(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def _entry(path):
    key = str(Path(path) if path is not None else location())
    with _POOL_LOCK:
        entry = _POOL.get(key)
        if entry is None:
            entry = _Entry(connect(path, shared=True))
            _POOL[key] = entry
        return entry


@contextmanager
def transaction(path=None, *, write=True):
    entry = _entry(path)
    with entry.lock:
        conn = entry.conn
        # A nested call shares the outer transaction. Savepoints keep the
        # inner call's failure local instead of discarding the outer work.
        savepoint = f"scope_{entry.depth}"
        if entry.depth == 0:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        else:
            conn.execute(f"SAVEPOINT {savepoint}")
        entry.depth += 1
        try:
            yield conn
        except sqlite3.IntegrityError as error:
            _undo(conn, entry, savepoint)
            raise BusinessError("This record conflicts with persistent constraints", code="constraint") from error
        except BaseException:
            _undo(conn, entry, savepoint)
            raise
        else:
            if entry.depth == 1:
                conn.commit()
            else:
                conn.execute(f"RELEASE {savepoint}")
        finally:
            entry.depth -= 1


def _undo(conn, entry, savepoint):
    try:
        if entry.depth == 1:
            conn.rollback()
        else:
            conn.execute(f"ROLLBACK TO {savepoint}")
            conn.execute(f"RELEASE {savepoint}")
    except sqlite3.Error:
        pass
