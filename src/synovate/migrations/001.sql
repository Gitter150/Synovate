CREATE TABLE IF NOT EXISTS evaluations (
 id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, filename TEXT NOT NULL,
 sha256 TEXT NOT NULL, extension TEXT NOT NULL, constraints TEXT NOT NULL,
 config TEXT NOT NULL, created REAL NOT NULL, position REAL NOT NULL,
 updated REAL NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
 stage TEXT, error TEXT, retry_at REAL NOT NULL DEFAULT 0,
 deferred INTEGER NOT NULL DEFAULT 0, active_seconds REAL NOT NULL DEFAULT 0,
 demo INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS queue_order ON evaluations(status, position);
CREATE TABLE IF NOT EXISTS queue_slot (
 id INTEGER PRIMARY KEY CHECK(id=1), owner TEXT REFERENCES evaluations(id)
);
INSERT OR IGNORE INTO queue_slot(id) VALUES(1);
CREATE TABLE IF NOT EXISTS actions (
 id INTEGER PRIMARY KEY, evaluation TEXT NOT NULL REFERENCES evaluations(id),
 action TEXT NOT NULL, applied INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS stages (
 evaluation TEXT REFERENCES evaluations(id), name TEXT NOT NULL, started REAL NOT NULL,
 completed REAL, PRIMARY KEY(evaluation,name)
);
CREATE TABLE IF NOT EXISTS operations (
 evaluation TEXT REFERENCES evaluations(id), name TEXT NOT NULL, output TEXT NOT NULL,
 PRIMARY KEY(evaluation,name)
);
CREATE TABLE IF NOT EXISTS attempts (
 id INTEGER PRIMARY KEY, evaluation TEXT NOT NULL REFERENCES evaluations(id),
 operation TEXT NOT NULL, route TEXT NOT NULL, kind TEXT NOT NULL, credential TEXT NOT NULL,
 day TEXT NOT NULL, started REAL NOT NULL, tokens INTEGER NOT NULL,
 charge INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'uncertain',
 smoke INTEGER NOT NULL DEFAULT 0, repair INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS attempt_scope ON attempts(evaluation,operation);
CREATE TABLE IF NOT EXISTS cooldowns (route TEXT PRIMARY KEY, until REAL NOT NULL);
CREATE TABLE IF NOT EXISTS artifacts (
 evaluation TEXT REFERENCES evaluations(id), format TEXT NOT NULL, sha256 TEXT NOT NULL,
 size INTEGER NOT NULL, PRIMARY KEY(evaluation,format)
);
CREATE TABLE IF NOT EXISTS verification (
 name TEXT PRIMARY KEY, value TEXT NOT NULL
);
PRAGMA user_version = 1;
