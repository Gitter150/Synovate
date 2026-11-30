import hashlib
import json
import logging
import os
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .config import Blocked

LOG = logging.getLogger(__name__)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprint(value):
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())


def atomic(path: Path, raw: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class Store:
    def __init__(self, settings):
        self.settings = settings
        self.root = settings.root
        self.root.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                migration = Path(__file__).with_name("migrations") / "001.sql"
                db.executescript("BEGIN IMMEDIATE;\n" + migration.read_text() + "\nCOMMIT;")
            db.execute("CREATE TABLE IF NOT EXISTS submission_aliases (request_id TEXT PRIMARY KEY, "
                       "evaluation TEXT NOT NULL REFERENCES evaluations(id))")

    @contextmanager
    def db(self, write=False):
        db = sqlite3.connect(self.root / "app.sqlite", timeout=8)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        finally:
            db.close()

    def submit(self, request_id, filename, raw, extension, constraints, demo=False, *, seed=None, prepared=None,
               reuse=False):
        with self.db(True) as db:
            prior = db.execute("SELECT * FROM evaluations WHERE request_id=?", (request_id,)).fetchone()
            if prior is None:
                prior = db.execute("SELECT e.* FROM evaluations e JOIN submission_aliases a ON a.evaluation=e.id "
                                   "WHERE a.request_id=?", (request_id,)).fetchone()
            if prior:
                if (prior["sha256"], prior["constraints"], prior["demo"]) != (
                    digest(raw),
                    constraints,
                    int(demo),
                ):
                    raise ValueError("This submission ID already belongs to a different upload.")
                return prior["id"]
            if reuse and not demo and seed is None:
                compatible = self.settings.snapshot()
                compatible.pop("workflow_sha256", None)
                for candidate in db.execute(
                    "SELECT id,config FROM evaluations WHERE sha256=? AND constraints=? AND demo=0 "
                    "AND extension=? AND status='completed' ORDER BY created DESC",
                    (digest(raw), constraints, extension),
                ):
                    previous = json.loads(candidate["config"])
                    previous.pop("workflow_sha256", None)
                    report = db.execute("SELECT output FROM operations WHERE evaluation=? AND name='report'",
                                        (candidate["id"],)).fetchone()
                    if previous == compatible and report and json.loads(report[0]).get("assessment_status") == "complete":
                        db.execute("INSERT INTO submission_aliases VALUES(?,?)", (request_id, candidate["id"]))
                        return candidate["id"]
            evaluation = uuid4().hex
            atomic(self.root / "submissions" / evaluation / f"input.{extension}", raw)
            now = time.time()
            db.execute(
                """INSERT INTO evaluations(id,request_id,filename,sha256,extension,constraints,
                   config,created,position,updated,demo) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    evaluation,
                    request_id,
                    filename,
                    digest(raw),
                    extension,
                    constraints,
                    json.dumps(self.settings.snapshot()),
                    now,
                    now,
                    now,
                    demo,
                ),
            )
            if seed:
                db.executemany(
                    "INSERT INTO operations VALUES(?,?,?)",
                    ((evaluation, key, json.dumps(value, ensure_ascii=False)) for key, value in seed(evaluation).items()),
                )
            if prepared is not None:
                atomic(self.root / "evaluations" / evaluation / "synopsis.pdf", prepared)
        return evaluation

    def get(self, evaluation):
        with self.db() as db:
            row = db.execute("SELECT * FROM evaluations WHERE id=?", (evaluation,)).fetchone()
        if row is None:
            raise KeyError(evaluation)
        return dict(row)

    def input(self, row):
        raw = (self.root / "submissions" / row["id"] / f"input.{row['extension']}").read_bytes()
        if digest(raw) != row["sha256"]:
            raise Blocked("The stored original failed its integrity check.", "needs_input")
        return raw

    def directory(self, evaluation):
        self.get(evaluation)
        return self.root / "evaluations" / evaluation / "report" / "v1"

    def result(self, evaluation, operation):
        with self.db() as db:
            row = db.execute(
                "SELECT output FROM operations WHERE evaluation=? AND name=?", (evaluation, operation)
            ).fetchone()
        return None if row is None else json.loads(row[0])

    def retry_cycle(self, evaluation):
        # A human Resume authorizes another bounded retry cycle. Worker restarts do not.
        with self.db() as db:
            return db.execute("SELECT COUNT(*) FROM actions WHERE evaluation=? AND action='resume' AND applied=1",
                              (evaluation,)).fetchone()[0]

    def revise_discovery(self, evaluation, operation, output):
        """Refresh a failed discovery snapshot on explicit Resume; retain its old revision."""
        cycle = self.retry_cycle(evaluation)
        previous = self.result(evaluation, operation)
        if previous is not None:
            self.save(evaluation, f"previous:{operation}:retry:{cycle}", previous)
        with self.db(True) as db:
            db.execute("INSERT OR REPLACE INTO operations VALUES(?,?,?)",
                       (evaluation, operation, json.dumps(output, ensure_ascii=False)))

    def bind_request(self, evaluation, operation, provenance):
        key = f"request:{operation}"
        with self.db(True) as db:
            row = db.execute(
                "SELECT output FROM operations WHERE evaluation=? AND name=?", (evaluation, key)
            ).fetchone()
            if row and json.loads(row[0]) == provenance:
                return
            if row or db.execute(
                """SELECT 1 FROM attempts WHERE evaluation=? AND operation=?
                   UNION ALL SELECT 1 FROM operations WHERE evaluation=? AND name=?""",
                (evaluation, operation, evaluation, operation),
            ).fetchone():
                raise Blocked(
                    "This request differs from its saved revision. Start a new evaluation to use it.",
                    "needs_input",
                )
            db.execute("INSERT INTO operations VALUES(?,?,?)", (evaluation, key, json.dumps(provenance)))

    def save(self, evaluation, operation, output, attempt=None, cost=None, actual_tokens=None):
        with self.db(True) as db:
            if operation.startswith("search:") and isinstance(output, dict) and output.get("status") == "success":
                db.execute("INSERT OR IGNORE INTO operations SELECT evaluation,'previous:'||name||':failed',output "
                           "FROM operations WHERE evaluation=? AND name=? AND json_extract(output,'$.status')='failed'",
                           (evaluation, operation))
                db.execute("UPDATE operations SET output=? WHERE evaluation=? AND name=? "
                           "AND json_extract(output,'$.status')='failed'",
                           (json.dumps(output, ensure_ascii=False), evaluation, operation))
            db.execute(
                "INSERT INTO operations VALUES(?,?,?) ON CONFLICT DO NOTHING",
                (evaluation, operation, json.dumps(output, ensure_ascii=False)),
            )
            if attempt is not None:
                db.execute(
                    """UPDATE attempts SET state=?,charge=COALESCE(?,charge),
                       tokens=COALESCE(?,tokens) WHERE id=?""",
                    ("unreported" if cost is None else "settled", cost, actual_tokens, attempt),
                )

    def save_partial(self, evaluation, output):
        with self.db(True) as db:
            db.execute(
                "INSERT OR REPLACE INTO operations VALUES(?,?,?)",
                (evaluation, "partial", json.dumps(output, ensure_ascii=False)),
            )

    def progress(self, evaluation, output):
        with self.db(True) as db:
            db.execute("INSERT OR REPLACE INTO operations VALUES(?,?,?)",
                       (evaluation, "reading_progress", json.dumps(output)))
            db.execute("UPDATE evaluations SET updated=? WHERE id=?", (time.time(), evaluation))

    def request(self, evaluation, action):
        self.get(evaluation)
        with self.db(True) as db:
            status, deferred = db.execute(
                "SELECT status,deferred FROM evaluations WHERE id=?", (evaluation,)
            ).fetchone()
            allowed = {
                "cancel": status not in ("completed", "cancelled"),
                "resume": status in ("failed", "needs_input", "waiting_retry") and not deferred,
                "defer": status in ("failed", "needs_input", "waiting_retry") and not deferred,
                "requeue": bool(deferred) and status != "cancelled",
                "rebuild_reports": status == "completed",
            }
            if not allowed.get(action):
                raise ValueError("That action is unavailable for this evaluation.")
            db.execute("INSERT INTO actions(evaluation,action) VALUES(?,?)", (evaluation, action))

    def apply_actions(self, db):
        for row in db.execute("SELECT * FROM actions WHERE applied=0 ORDER BY id").fetchall():
            evaluation, action = row["evaluation"], row["action"]
            status, deferred = db.execute(
                "SELECT status,deferred FROM evaluations WHERE id=?", (evaluation,)
            ).fetchone()
            now = time.time()
            blocked = status in ("failed", "needs_input", "waiting_retry")
            if action == "cancel" and status not in ("cancelled", "completed"):
                db.execute(
                    "UPDATE evaluations SET status='cancelled',updated=? WHERE id=?", (now, evaluation)
                )
                db.execute("UPDATE queue_slot SET owner=NULL WHERE owner=?", (evaluation,))
            if action == "defer" and blocked and not deferred:
                db.execute("UPDATE evaluations SET deferred=1,updated=? WHERE id=?", (now, evaluation))
                db.execute("UPDATE queue_slot SET owner=NULL WHERE owner=?", (evaluation,))
            if action == "requeue" and deferred and status != "cancelled":
                db.execute(
                    """UPDATE evaluations SET deferred=0,status='queued',position=?,updated=?
                              WHERE id=?""",
                    (now, now, evaluation),
                )
            if action == "resume" and blocked and not deferred:
                db.execute(
                    "UPDATE evaluations SET status='queued',error=NULL,retry_at=0,position=?,updated=? WHERE id=?",
                    (now, now, evaluation),
                )
            if action == "rebuild_reports" and status == "completed":
                db.execute(
                    "UPDATE evaluations SET status='queued',position=?,updated=? WHERE id=?",
                    (now, now, evaluation),
                )
            db.execute("UPDATE actions SET applied=1 WHERE id=?", (row["id"],))

    def recover_orphans(self):
        """Reconcile any leftover running rows when a fresh worker holds worker.lock."""
        now = time.time()
        with self.db(True) as db:
            owner_row = db.execute("SELECT owner FROM queue_slot WHERE id=1").fetchone()
            owner = owner_row[0] if owner_row else None
            rows = db.execute("SELECT id, request_id FROM evaluations WHERE status='running'").fetchall()
            for row in rows:
                if row["id"] == owner and not row["request_id"].startswith(("audit:", "smoke-")):
                    continue
                if row["request_id"].startswith(("audit:", "smoke-")):
                    db.execute("UPDATE evaluations SET status='cancelled', updated=? WHERE id=?", (now, row["id"]))
                else:
                    db.execute(
                        "UPDATE evaluations SET status='failed', error=?, updated=? WHERE id=?",
                        ("Worker stopped before completing. Resume to continue.", now, row["id"]),
                    )
            if owner:
                check = db.execute("SELECT status FROM evaluations WHERE id=?", (owner,)).fetchone()
                if not check or check[0] != "running":
                    db.execute("UPDATE queue_slot SET owner=NULL WHERE id=1")

    def claim(self, concurrent=False):
        now = time.time()
        with self.db(True) as db:
            self.apply_actions(db)
            owner = db.execute("SELECT owner FROM queue_slot WHERE id=1").fetchone()[0]
            if owner:
                owner_row = db.execute(
                    "SELECT request_id, status FROM evaluations WHERE id=?", (owner,)
                ).fetchone()
                if not owner_row or owner_row["status"] in ("failed", "needs_input", "completed", "cancelled", "waiting_retry"):
                    db.execute("UPDATE queue_slot SET owner=NULL WHERE id=1")
                    owner = None
                elif owner_row["request_id"].startswith(("audit:", "smoke-")):
                    # The worker owns the OS lock, so no maintenance command remains active.
                    db.execute(
                        "UPDATE evaluations SET status='cancelled',updated=? WHERE id=?", (now, owner)
                    )
                    db.execute("UPDATE queue_slot SET owner=NULL WHERE id=1")
                    owner = None
            if not owner:
                row = db.execute(
                    """SELECT id FROM evaluations WHERE deferred=0 AND
                       (status='queued' OR (status='waiting_retry' AND retry_at>0 AND retry_at<=?))
                       AND request_id NOT LIKE 'audit:%' AND request_id NOT LIKE 'smoke-%'
                       ORDER BY position,id LIMIT 1""", (now,)
                ).fetchone()
                if not row:
                    return None
                owner = row[0]
                db.execute("UPDATE queue_slot SET owner=? WHERE id=1", (owner,))
                db.execute(
                    "UPDATE evaluations SET status='running',error=NULL,updated=? WHERE id=?", (now, owner)
                )
                return owner
            if concurrent:
                row = db.execute(
                    """SELECT id FROM evaluations WHERE deferred=0 AND id<>? AND
                       (status='queued' OR (status='waiting_retry' AND retry_at>0 AND retry_at<=?))
                       AND request_id NOT LIKE 'audit:%' AND request_id NOT LIKE 'smoke-%'
                       ORDER BY position,id LIMIT 1""", (owner, now)
                ).fetchone()
                if not row:
                    return None
                chosen = row[0]
                db.execute(
                    "UPDATE evaluations SET status='running',error=NULL,updated=? WHERE id=?", (now, chosen)
                )
                return chosen
            row = db.execute("SELECT status,retry_at FROM evaluations WHERE id=?", (owner,)).fetchone()
            if row["status"] == "waiting_retry" and (not row["retry_at"] or row["retry_at"] > now):
                return None
            db.execute(
                "UPDATE evaluations SET status='running',error=NULL,updated=? WHERE id=?", (now, owner)
            )
            return owner

    def boundary(self, evaluation):
        with self.db(True) as db:
            self.apply_actions(db)
            status = db.execute("SELECT status FROM evaluations WHERE id=?", (evaluation,)).fetchone()[0]
        if status != "running":
            raise Blocked("Evaluation stopped at a safe boundary.", status)

    def stage(self, evaluation, name, complete=False):
        now = time.time()
        with self.db(True) as db:
            db.execute("UPDATE evaluations SET stage=?,updated=? WHERE id=?", (name, now, evaluation))
            db.execute(
                "INSERT OR IGNORE INTO stages(evaluation,name,started) VALUES(?,?,?)",
                (evaluation, name, now),
            )
            if complete:
                db.execute(
                    "UPDATE stages SET completed=COALESCE(completed,?) WHERE evaluation=? AND name=?",
                    (now, evaluation, name),
                )
            history_row = db.execute(
                "SELECT output FROM operations WHERE evaluation=? AND name='stage_history'",
                (evaluation,),
            ).fetchone()
            history = json.loads(history_row[0]) if history_row else []
            if complete:
                target = next(
                    (entry for entry in reversed(history) if entry["stage"] == name and entry["completed"] is None),
                    None,
                )
                if target is not None:
                    target["completed"] = now
                else:
                    visits = sum(1 for entry in history if entry["stage"] == name) + 1
                    history.append({"stage": name, "pass": visits, "started": now, "completed": now})
            elif not (history and history[-1]["stage"] == name and history[-1]["completed"] is None):
                visits = sum(1 for entry in history if entry["stage"] == name and entry["completed"] is not None) + 1
                history.append({"stage": name, "pass": visits, "started": now, "completed": None})
            db.execute(
                "INSERT OR REPLACE INTO operations VALUES(?,?,?)",
                (evaluation, "stage_history", json.dumps(history, ensure_ascii=False)),
            )

    def finish(self, evaluation, status, message=None, retry_at=0):
        with self.db(True) as db:
            self.apply_actions(db)
            db.execute(
                """UPDATE evaluations SET status=?,error=?,retry_at=?,updated=?
                          WHERE id=? AND status<>'cancelled'""",
                (status, message, retry_at, time.time(), evaluation),
            )
            if status in ("completed", "cancelled", "failed", "needs_input", "waiting_retry"):
                db.execute("UPDATE queue_slot SET owner=NULL WHERE owner=?", (evaluation,))

    def verified(self, name, value=None):
        with self.db(value is not None) as db:
            if value is not None:
                db.execute("INSERT OR REPLACE INTO verification VALUES(?,?)", (name, json.dumps(value)))
            row = db.execute("SELECT value FROM verification WHERE name=?", (name,)).fetchone()
        return json.loads(row[0]) if row else None
