"""伴奏琴登记 · 谱调 · 乐团分谱借阅口令解释。

A rehearsal may register several fixed-tuning accompaniment instruments, such
as a piano tuned to A4 440 Hz and an organ tuned to A4 442 Hz. The session then
pins exactly one of them, so every music stand's tuning sign names the same
instrument and the same concert pitch.
"""
from math import isfinite

from domain.contract import require_bool, require_int, require_number, require_text
from domain import rehearsals as rehearsals_module
from runtime.errors import BusinessError

LIBRARY_A4_HZ = 440.0
# A4 within a twentieth of a hertz of the library pitch needs no retuning.
ALIGNED_TOLERANCE = 0.05


def derive(conn, rehearsal_key, kind, a4_hz, fixed_tuning, rehearsals):
    if not kind:
        raise BusinessError("An accompaniment needs an instrument kind", code="domain_rejection")
    if not isfinite(a4_hz) or not 400.0 <= a4_hz <= 480.0:
        raise BusinessError("Accompaniment A4 is outside the supported range", code="domain_rejection")
    if rehearsals["ref"] != rehearsal_key:
        raise BusinessError("Accompaniment rehearsal key does not match", code="domain_rejection")
    aligned = abs(a4_hz - LIBRARY_A4_HZ) <= ALIGNED_TOLERANCE
    score = 60 + (15 if fixed_tuning else 0) + (15 if aligned else 0)
    return {"rank": 1 if aligned else 2, "score": score}


def current(conn, reference):
    return conn.execute(
        "SELECT * FROM accompaniments_current WHERE ref=?",
        (reference,),
    ).fetchone()


def read_live(conn, reference):
    row = current(conn, reference)
    if row is None or row["withdrawn"]:
        return None
    rehearsals = rehearsals_module.read_live(conn, row["rehearsals_ref"])
    if rehearsals is None or rehearsals["revision"] != row["rehearsals_revision"]:
        return None
    return dict(row)


def apply(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    expect = require_int(body, "expected_revision", 0, 1000000000, default=0)
    source = require_text(body, "source", limit=80, default=role)
    old = current(conn, reference)
    observed = old["revision"] if old else 0
    if expect != observed:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")
    if old and old["withdrawn"]:
        raise BusinessError("Withdrawn references are closed", code="withdrawn")
    rehearsal_key = require_text(body, "rehearsal_key", limit=80)
    kind = require_text(body, "kind", limit=80)
    a4_hz = require_number(body, "a4_hz", 400.0, 480.0)
    fixed_tuning = require_bool(body, "fixed_tuning", default=True)
    rehearsals = rehearsals_module.read_live(conn, require_text(body, "rehearsals", limit=80))
    if rehearsals is None:
        raise BusinessError("Unavailable rehearsals reference", code="stale_reference")
    outcome = derive(conn, rehearsal_key, kind, a4_hz, fixed_tuning, rehearsals)
    record = {
        "rehearsal_key": rehearsal_key,
        "kind": kind,
        "a4_hz": a4_hz,
        "fixed_tuning": fixed_tuning,
        "rehearsals_ref": rehearsals["ref"],
        "rehearsals_revision": rehearsals["revision"],
        **outcome,
    }
    save(conn, reference, observed + 1, 0, source, observed or None, record)
    return dict(current(conn, reference))


def save(conn, reference, revision, withdrawn, source, prior, record):
    conn.execute(
        "INSERT INTO accompaniments_revisions (ref, revision, withdrawn, source, prior, rehearsal_key, kind, a4_hz, fixed_tuning, rank, score, rehearsals_ref, rehearsals_revision) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (reference, revision, withdrawn, source, prior, *(record[k] for k in (
            "rehearsal_key",
            "kind",
            "a4_hz",
            "fixed_tuning",
            "rank",
            "score",
            "rehearsals_ref",
            "rehearsals_revision",
        ))),
    )


def inspect(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    row = current(conn, reference)
    if row is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    active = read_live(conn, reference)
    if active is None and role == "viewer":
        return {"ref": reference, "revision": row["revision"], "status": "unavailable"}
    return {**dict(row), "status": "current" if active is not None else "unavailable"}


def history(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    prior_to = require_int(body, "before_revision", 1, 1000000001, default=1000000001)
    maximum = require_int(body, "limit", 1, 100, default=25)
    rows = conn.execute(
        "SELECT * FROM accompaniments_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?",
        (reference, prior_to, maximum),
    ).fetchall()
    if not rows and current(conn, reference) is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    return {"ref": reference, "revisions": [dict(row) for row in rows]}


def withdraw(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    expect = require_int(body, "expected_revision", 1, 1000000000)
    reason = require_text(body, "reason", limit=80)
    old = current(conn, reference)
    if old is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    if old["revision"] != expect:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")
    if old["withdrawn"]:
        return {"ref": reference, "revision": expect, "status": "withdrawn"}
    save(conn, reference, expect + 1, 1, reason, expect, old)
    return {"ref": reference, "revision": expect + 1, "status": "withdrawn"}


def available(conn, body, role):
    cursor = require_text(body, "after", limit=80, default="", allow_empty=True)
    maximum = require_int(body, "limit", 1, 100, default=25)
    candidates = conn.execute(
        "SELECT ref FROM accompaniments_current WHERE ref>? AND withdrawn=0 ORDER BY ref",
        (cursor,),
    )
    entries = []
    for candidate in candidates:
        row = read_live(conn, candidate["ref"])
        if row is not None:
            entries.append(row)
            if len(entries) >= maximum:
                break
    return {"entries": entries, "after": entries[-1]["ref"] if len(entries) == maximum else None}


def candidates(conn, rehearsal_key):
    """Live accompaniment instruments registered for one rehearsal."""
    found = []
    for row in conn.execute(
        "SELECT ref FROM accompaniments_current WHERE rehearsal_key=? AND withdrawn=0 ORDER BY ref",
        (rehearsal_key,),
    ):
        entry = read_live(conn, row["ref"])
        if entry is not None and entry["rehearsal_key"] == rehearsal_key:
            found.append(entry)
    return found


def select(conn, rehearsal_key):
    """Deterministically choose the one accompaniment used for the session."""
    pool = candidates(conn, rehearsal_key)
    if not pool:
        return None
    pool.sort(key=lambda entry: (-entry["score"], -entry["revision"], entry["ref"]))
    return pool[0]


def _chosen(row):
    """A canonical instrument description from a pinned or candidate row."""
    if row is None:
        return None
    return {
        "ref": row.get("accompaniment_ref", row.get("ref")),
        "revision": row.get("accompaniment_revision", row.get("revision")),
        "kind": row["kind"],
        "a4_hz": row["a4_hz"],
    }


def pinned(conn, rehearsal_key):
    row = conn.execute(
        "SELECT * FROM rehearsal_tunings WHERE rehearsal_key=?",
        (rehearsal_key,),
    ).fetchone()
    return None if row is None else dict(row)


def resolve(conn, rehearsal_key):
    """The session's instrument: already pinned, else the deterministic pick.

    This never writes, so a read-only command can report the same instrument
    that a later issuance will pin.
    """
    return _chosen(pinned(conn, rehearsal_key) or select(conn, rehearsal_key))


def pin(conn, rehearsal_key):
    """Return the session's pinned accompaniment, creating it once if needed.

    Concurrency is resolved by the surrounding ``BEGIN IMMEDIATE`` transaction
    plus the primary key on ``rehearsal_tunings``: whichever clerk commits first
    fixes the instrument, and every later reader sees the same row.
    """
    existing = pinned(conn, rehearsal_key)
    if existing is not None:
        return _chosen(existing)
    chosen = select(conn, rehearsal_key)
    if chosen is None:
        return None
    conn.execute(
        "INSERT OR IGNORE INTO rehearsal_tunings (rehearsal_key, accompaniment_ref, accompaniment_revision, kind, a4_hz) "
        "VALUES (?, ?, ?, ?, ?)",
        (rehearsal_key, chosen["ref"], chosen["revision"], chosen["kind"], chosen["a4_hz"]),
    )
    return _chosen(pinned(conn, rehearsal_key))
