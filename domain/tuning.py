"""校音签 · 谱调 · 乐团分谱借阅口令解释。

Issue a tuning sign to one music stand for a rehearsal. Every sign in the same
rehearsal names the same accompaniment instrument, and each sounding pitch is
annotated with the concert frequency to tune to alongside that instrument.
Signs are durable: after an interrupted issuance the remaining stands can
continue from the same rehearsal and see the same instrument.
"""
from datetime import date

from domain.contract import require_text
from domain import accompaniments, dictionaries, pitches, rehearsals, venues
from runtime.errors import BusinessError


def _slot(conn, hall, rehearsal_key, show_date, dictionary_key=None):
    slot = rehearsals.read_live(conn, rehearsal_key)
    if slot is None:
        return {'status': 'clarify', 'reason': 'inactive_rehearsal'}
    try:
        schedule = date.fromisoformat(slot['day'])
        requested = date.fromisoformat(show_date)
    except (TypeError, ValueError):
        return {'status': 'clarify', 'reason': 'invalid_rehearsal_date'}
    if schedule != requested:
        return {'status': 'clarify', 'reason': 'rehearsal_date_mismatch'}
    if dictionary_key is not None and slot['dictionaries_ref'] != dictionary_key:
        return {'status': 'clarify', 'reason': 'inactive_rehearsal'}
    return slot


def session_dictionary(conn, hall, rehearsal_key, show_date):
    """Look up the live dictionary and rehearsal slot for a session."""
    venue = venues.read_live(conn, hall)
    if venue is None:
        return {'status': 'unavailable', 'reason': 'hall_not_active', 'hall': hall}
    slot = _slot(conn, hall, rehearsal_key, show_date)
    if 'reason' in slot:
        return slot
    dictionary = dictionaries.read_live(conn, slot['dictionaries_ref'])
    if dictionary is None or dictionary['venues_ref'] != venue['ref']:
        return {'status': 'clarify', 'reason': 'inactive_rehearsal'}
    return {'slot': slot, 'dictionary': dictionary}


def read(conn, rehearsal_key, stand, reference_note=None):
    if reference_note is None:
        row = conn.execute(
            "SELECT * FROM tuning_signs WHERE rehearsal_key=? AND stand=? ORDER BY rowid DESC LIMIT 1",
            (rehearsal_key, stand),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM tuning_signs WHERE rehearsal_key=? AND stand=? AND reference_note=? ORDER BY rowid DESC LIMIT 1",
            (rehearsal_key, stand, reference_note),
        ).fetchone()
    if row is None:
        return None
    return {
        'rehearsal': row['rehearsal_key'],
        'stand': row['stand'],
        'dictionary': row['dictionary_ref'],
        'dictionary_version': row['dictionary_revision'],
        'reference_note': row['reference_note'],
        'sounding_note': row['sounding_note'],
        'tuning_hz': row['tuning_hz'],
        'retune_required': bool(row['retune_required']),
        'accompaniment': {
            'ref': row['accompaniment_ref'],
            'revision': row['accompaniment_revision'],
            'kind': row['kind'],
            'a4_hz': row['a4_hz'],
        },
        'status': 'issued',
    }


def sign_for(conn, rehearsal_key, stand, dictionary, pitch):
    """Return the durable sign for this stand and pitch, creating it once."""
    tuning = accompaniments.pin(conn, rehearsal_key)
    if tuning is None:
        raise BusinessError(
            "No accompaniment instrument is registered for this rehearsal",
            code='domain_rejection',
        )
    reference_note = pitch.note
    existing = read(conn, rehearsal_key, stand, reference_note)
    if existing is not None:
        return existing
    return _write(conn, rehearsal_key, stand, dictionary, pitch, tuning)


def _write(conn, rehearsal_key, stand, dictionary, pitch, tuning):
    sounding = pitches.shift(pitch, dictionary['transposition'])
    if sounding is None:
        raise BusinessError("Reference note is outside the sounding range", code='domain_rejection')
    hz = pitches.frequency_hz(sounding.midi, tuning['a4_hz'])
    retune = abs(tuning['a4_hz'] - pitches.LIBRARY_A4_HZ) > 0.05
    conn.execute(
        "INSERT INTO tuning_signs (rehearsal_key, stand, reference_note, dictionary_ref, "
        "dictionary_revision, sounding_note, tuning_hz, retune_required, accompaniment_ref, "
        "accompaniment_revision, kind, a4_hz) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            rehearsal_key,
            stand,
            pitch.note,
            dictionary['ref'],
            dictionary['revision'],
            sounding.note,
            hz,
            int(retune),
            tuning['ref'],
            tuning['revision'],
            tuning['kind'],
            tuning['a4_hz'],
        ),
    )
    return read(conn, rehearsal_key, stand, pitch.note)


def issue(conn, body, role):
    hall = require_text(body, 'hall', limit=80)
    rehearsal_key = require_text(body, 'rehearsal', limit=80)
    stand = require_text(body, 'stand', limit=80)
    note_text = require_text(body, 'reference_note', default='A4')
    show_date = require_text(body, 'date', limit=10)
    resolved = session_dictionary(conn, hall, rehearsal_key, show_date)
    if 'status' in resolved:
        return resolved
    pitch = pitches.parse_reference(note_text)
    if pitch is None:
        return {'status': 'clarify', 'reason': 'invalid_reference_note'}
    return sign_for(conn, rehearsal_key, stand, resolved['dictionary'], pitch)


def inspect(conn, body, role):
    rehearsal_key = require_text(body, 'rehearsal', limit=80)
    stand = require_text(body, 'stand', limit=80)
    reference = body.get('reference_note')
    reference = pitches.parse_reference(reference) if isinstance(reference, str) and reference.strip() else None
    sign = read(conn, rehearsal_key, stand, None if reference is None else reference.note)
    if sign is None:
        raise BusinessError("Reference does not exist", 404, code='not_found')
    return sign


def available(conn, body, role):
    rehearsal_key = require_text(body, 'rehearsal', limit=80)
    cursor = require_text(body, 'after', limit=80, default='', allow_empty=True)
    maximum = body.get('limit', 25)
    if type(maximum) is not int or not 1 <= maximum <= 100:
        raise BusinessError("limit expects an integer from 1 to 100", 400, code='invalid_field')
    rows = conn.execute(
        "SELECT DISTINCT stand FROM tuning_signs WHERE rehearsal_key=? AND stand>? ORDER BY stand LIMIT ?",
        (rehearsal_key, cursor, maximum),
    ).fetchall()
    entries = [read(conn, rehearsal_key, row['stand']) for row in rows]
    return {
        'entries': entries,
        'after': entries[-1]['stand'] if len(entries) == maximum else None,
    }
