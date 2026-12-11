CREATE TABLE tuning_signs (
    rehearsal_key TEXT NOT NULL CHECK(length(rehearsal_key) BETWEEN 1 AND 80),
    stand TEXT NOT NULL CHECK(length(stand) BETWEEN 1 AND 80),
    reference_note TEXT NOT NULL CHECK(length(reference_note) BETWEEN 1 AND 16),
    dictionary_ref TEXT NOT NULL,
    dictionary_revision INTEGER NOT NULL,
    sounding_note TEXT NOT NULL CHECK(length(sounding_note) BETWEEN 1 AND 16),
    tuning_hz REAL NOT NULL CHECK (tuning_hz > 0),
    retune_required INTEGER NOT NULL DEFAULT 0 CHECK (retune_required IN (0,1)),
    accompaniment_ref TEXT NOT NULL,
    accompaniment_revision INTEGER NOT NULL,
    kind TEXT NOT NULL,
    a4_hz REAL NOT NULL CHECK (a4_hz BETWEEN 400.0 AND 480.0),
    issued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (rehearsal_key, stand, reference_note)
);
CREATE INDEX tuning_signs_by_stand ON tuning_signs (rehearsal_key, stand, issued_at);
CREATE VIEW tuning_signs_current AS
    SELECT s.* FROM tuning_signs AS s
    WHERE s.issued_at = (
        SELECT MAX(t.issued_at) FROM tuning_signs AS t
        WHERE t.rehearsal_key=s.rehearsal_key AND t.stand=s.stand
          AND t.reference_note=s.reference_note
    );
