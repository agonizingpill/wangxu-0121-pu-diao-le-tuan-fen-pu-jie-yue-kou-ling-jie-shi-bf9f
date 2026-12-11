CREATE TABLE accompaniments_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    rehearsal_key TEXT NOT NULL CHECK(length(rehearsal_key) BETWEEN 1 AND 80),
    kind TEXT NOT NULL CHECK(length(kind) BETWEEN 1 AND 80),
    a4_hz REAL NOT NULL CHECK (a4_hz BETWEEN 400.0 AND 480.0),
    fixed_tuning INTEGER NOT NULL DEFAULT 1 CHECK (fixed_tuning IN (0,1)),
    rank INTEGER NOT NULL,
    score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
    rehearsals_ref TEXT NOT NULL,
    rehearsals_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES accompaniments_revisions (ref, revision),
    FOREIGN KEY (rehearsals_ref, rehearsals_revision) REFERENCES rehearsals_revisions (ref, revision)
);
CREATE INDEX accompaniments_unwithdrawn_reference ON accompaniments_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX accompaniments_by_timestamp ON accompaniments_revisions (recorded_at, ref, revision);
CREATE VIEW accompaniments_current AS
    SELECT r.* FROM accompaniments_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM accompaniments_revisions AS v WHERE v.ref=r.ref
    );
CREATE TABLE rehearsal_tunings (
    rehearsal_key TEXT PRIMARY KEY CHECK(length(rehearsal_key) BETWEEN 1 AND 80),
    accompaniment_ref TEXT NOT NULL,
    accompaniment_revision INTEGER NOT NULL,
    kind TEXT NOT NULL,
    a4_hz REAL NOT NULL CHECK (a4_hz BETWEEN 400.0 AND 480.0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (accompaniment_ref, accompaniment_revision)
        REFERENCES accompaniments_revisions (ref, revision)
);
