import json
import re
import time
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import MAX_UPLOAD, Settings
from .demo import DEMO_TEXT
from .guidance import assessment_interruption, report_guidance
from .intake import validate_upload
from .reporting import read_artifact
from .storage import Store, digest
from .workflow import (
    STAGES,
    compute_funnel,
    compute_refinement_summary,
    resolve_screening_meta,
)

STATIC = Path(__file__).with_name("static")
REPORT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
BODY_LIMIT = MAX_UPLOAD + 32_768


def request_token(value):
    try:
        return UUID(value).hex
    except (ValueError, AttributeError):
        raise HTTPException(422, "A valid submission identifier is required.") from None


def status(store, run):
    try:
        row = store.get(run)
    except KeyError:
        raise HTTPException(404, "Evaluation not found.") from None
    with store.db() as db:
        stages = {
            r["name"]: dict(r) for r in db.execute("SELECT * FROM stages WHERE evaluation=?", (run,))
        }
        coverage = db.execute(
            """SELECT name,output FROM operations WHERE evaluation=?
                                 AND (name LIKE 'search:%' OR name LIKE 'works:%'
                                      OR name='counter_works' OR name='counter_attempts'
                                      OR name LIKE 'screening:%' OR name LIKE 'screening_meta:%'
                                      OR name LIKE 'screening_limit:%' OR name LIKE 'input:model:screen:v3:%'
                                      OR name LIKE 'analysis:%' OR name LIKE 'checked_analysis:%'
                                      OR name LIKE 'comparison_findings:%' OR name='verified'
                                      OR name LIKE 'refinement:%' OR name LIKE 'refinement_meta:%'
                                      OR name='stage_history')""",
            (run,),
        ).fetchall()
        usage = db.execute(
            """SELECT COUNT(*) AS model_attempts, COALESCE(SUM(tokens),0) AS reserved_tokens,
                             COALESCE(SUM(CASE WHEN kind='paid' THEN charge ELSE 0 END),0) AS cost_microus,
                             COALESCE(SUM(CASE WHEN kind='paid' AND state IN ('unreported','uncertain')
                                              THEN 1 ELSE 0 END),0) AS unreported_cost_attempts
                             FROM attempts WHERE evaluation=? AND kind IN ('paid','model')""",
            (run,),
        ).fetchone()
        formats = [
            item[0] for item in db.execute("SELECT format FROM artifacts WHERE evaluation=?", (run,))
        ]
        action = db.execute(
            "SELECT action FROM actions WHERE evaluation=? AND applied=0 ORDER BY id DESC LIMIT 1",
            (run,),
        ).fetchone()
        owner = db.execute("SELECT owner FROM queue_slot").fetchone()[0]
    stage_history, refinements, ref_meta_rounds = [], {}, {}
    search_attempts, counter_attempts, works_rounds, screening_notes, counter_works = [], [], {}, [], []
    screening_meta_rounds, screening_input_rounds, screening_limit_rounds = {}, {}, {}
    raw_analyses, checked_analyses, finding_rounds = {}, {}, {}
    verified_op = None
    for record in coverage:
        result = json.loads(record["output"])
        name = record["name"]
        if name == "stage_history":
            stage_history = result
        elif name.startswith("refinement:") and isinstance(result, list):
            refinements[int(name.split(":")[1])] = result
        elif name.startswith("refinement_meta:") and isinstance(result, dict):
            ref_meta_rounds[int(name.split(":")[1])] = result
        elif name == "counter_works" and isinstance(result, list):
            counter_works = result
        elif name == "counter_attempts" and isinstance(result, list):
            counter_attempts = result
        elif name.startswith("screening:") and isinstance(result, list):
            screening_notes.extend(result)
        elif name.startswith("screening_meta:") and isinstance(result, dict):
            screening_meta_rounds[int(name.split(":")[1])] = result
        elif name.startswith("input:model:screen:v3:") and isinstance(result, dict):
            screening_input_rounds[int(name.split(":")[-1])] = result
        elif name.startswith("screening_limit:"):
            screening_limit_rounds[int(name.split(":")[1])] = result
        elif name.startswith("search:") and not name.endswith(":response") and isinstance(result, dict) and "works" in result:
            search_attempts.append(result)
        elif name.startswith("works:") and isinstance(result, dict) and "selected" in result:
            works_rounds[int(name.split(":")[1])] = result["selected"]
        elif name.startswith("checked_analysis:") and isinstance(result, dict):
            checked_analyses[int(name.split(":")[1])] = result
        elif name.startswith("analysis:") and isinstance(result, dict):
            raw_analyses[int(name.split(":")[1])] = result
        elif name.startswith("comparison_findings:") and isinstance(result, list):
            finding_rounds[int(name.split(":")[1])] = result
        elif name == "verified" and isinstance(result, dict):
            verified_op = result
    attempts = list({a["id"]: a for a in [*search_attempts, *counter_attempts] if a.get("id")}.values())
    latest_round = max(works_rounds, default=0)
    latest_selected = works_rounds.get(latest_round, [])
    screening_meta = resolve_screening_meta(screening_meta_rounds, screening_input_rounds, screening_limit_rounds)
    checked_source = (
        verified_op["analysis"]
        if verified_op is not None and verified_op.get("round") == latest_round
        else checked_analyses.get(latest_round)
    )
    comparisons_verified = checked_source is not None
    active_comparisons = (
        checked_source.get("comparisons", [])
        if checked_source is not None
        else (raw_analyses.get(latest_round) or {}).get("comparisons", [])
    )
    current_findings = finding_rounds.get(latest_round)
    refinement_summary = None
    if latest_round > 0 and (
        latest_round in ref_meta_rounds
        or (latest_round - 1) in raw_analyses
        or (latest_round - 1) in checked_analyses
    ):
        earlier_checked = checked_analyses.get(latest_round - 1)
        earlier_source = earlier_checked or raw_analyses.get(latest_round - 1) or {}
        refinement_summary = compute_refinement_summary(
            ref_meta_rounds.get(latest_round),
            active_comparisons,
            current_verified=comparisons_verified,
            current_findings=current_findings,
            earlier_comparisons=earlier_source.get("comparisons", []),
            earlier_verified=earlier_checked is not None,
            earlier_findings=finding_rounds.get(latest_round - 1),
        )
    funnel = compute_funnel(
        attempts, latest_selected, counter_works=counter_works,
        comparisons=active_comparisons, screening=screening_notes,
        screening_meta=screening_meta, comparisons_verified=comparisons_verified,
        comparison_findings=current_findings, refinement=refinement_summary,
    )
    sequence = list(STAGES)
    loop_stages = ("discover", "acquire", "compare")
    entries_by_stage = {key: [item for item in stage_history if item["stage"] == key] for key in STAGES}
    max_refinement = max(refinements, default=0)
    active_stage = row["stage"] if row["status"] in ("running", "waiting_retry", "needs_input", "failed") else None
    current_pass = max(
        [item["pass"] for item in stage_history if item["stage"] in loop_stages]
        + ([1 + max_refinement] if refinements else [1]),
    )
    active_loop_pass = (
        (entries_by_stage[active_stage][-1]["pass"] if entries_by_stage[active_stage] else max(1, 1 + max_refinement))
        if active_stage in loop_stages
        else 0
    )
    stage_rows = []
    for key, label in STAGES.items():
        started = stages.get(key, {}).get("started")
        completed = stages.get(key, {}).get("completed")
        entries = entries_by_stage[key]
        visits = len(entries) if entries else (1 if started else 0)
        latest_pass = entries[-1]["pass"] if entries else (
            1 + max_refinement if (key in loop_stages and max_refinement and (completed or row["stage"] == key))
            else (1 if started else 0)
        )
        completed_pass = max((item["pass"] for item in entries if item["completed"] is not None), default=(1 if completed else 0))
        queued_repass = bool(
            active_stage in loop_stages
            and key in loop_stages
            and sequence.index(key) > sequence.index(active_stage)
            and active_loop_pass > completed_pass
        )
        stage_rows.append(
            {
                "id": key,
                "label": label,
                "started": started,
                "completed": completed,
                "pass": latest_pass,
                "visits": visits,
                "completed_pass": completed_pass,
                "revisiting": latest_pass > 1,
                "queued_repass": queued_repass,
                "last_started": entries[-1]["started"] if entries else started,
                "last_completed": entries[-1]["completed"] if entries else completed,
            }
        )
    latest_ref = refinements[max_refinement] if refinements else None
    fields = (
        "id",
        "filename",
        "status",
        "stage",
        "error",
        "created",
        "updated",
        "retry_at",
        "deferred",
        "demo",
        "active_seconds",
    )
    return {
        **{name: row[name] for name in fields},
        "server_time": time.time(),
        "queue_blocked": bool(owner and owner != run),
        "pending_action": action[0] if action else None,
        "sources_found": funnel["found"],
        "sources_inspected": funnel["deeply_read"],
        "funnel": funnel,
        "usage": dict(usage),
        "formats": [fmt for fmt in formats if read_artifact(store, run, fmt) is not None],
        "has_report": store.result(run, "report") is not None or bool(row["error"]),
        "reading_progress": store.result(run, "reading_progress") if row["stage"] in ("acquire", "compare", "counter") else None,
        "current_pass": current_pass,
        "refinement": (
            {
                "pass": max_refinement + 1,
                "query_count": len(latest_ref),
                "queries": [{"source": item.get("source"), "terms": item.get("terms")} for item in latest_ref[:4]],
            }
            if latest_ref
            else None
        ),
        "stage_history": [
            {
                "id": item["stage"],
                "label": STAGES.get(item["stage"], item["stage"]),
                "pass": item["pass"],
                "started": item["started"],
                "completed": item["completed"],
            }
            for item in stage_history
        ],
        "stages": stage_rows,
    }


class RequestGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        if scope["method"] not in ("GET", "HEAD"):
            host = headers.get(b"host", b"")
            origin = headers.get(b"origin")
            if (
                origin is not None
                and origin != b"http://" + host
                or headers.get(b"sec-fetch-site") == b"cross-site"
            ):
                return await JSONResponse(
                    {"detail": "Cross-site requests are unavailable."}, status_code=403
                )(scope, receive, send)
        length = headers.get(b"content-length")
        if length and (not length.isdigit() or int(length) > BODY_LIMIT):
            return await JSONResponse({"detail": "The upload exceeds the 8 MB limit."}, status_code=413)(
                scope, receive, send
            )
        size = 0

        async def receive_bounded():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > BODY_LIMIT:
                raise HTTPException(413, "The upload exceeds the 8 MB limit.")
            return message

        async def send_protected(message):
            if message["type"] == "http.response.start":
                message["headers"].extend(
                    [
                        (b"x-content-type-options", b"nosniff"),
                        (b"referrer-policy", b"no-referrer"),
                        (b"cache-control", b"no-store"),
                        (
                            b"content-security-policy",
                            b"default-src 'self'; frame-ancestors 'none'; "
                            b"form-action 'self'; object-src 'none'; base-uri 'none'",
                        ),
                    ]
                )
            await send(message)

        return await self.app(scope, receive_bounded, send_protected)


def create_app(settings=None):
    store = Store(settings or Settings.load())
    app = FastAPI(title="Synovate", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(RequestGuard)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.mount("/assets", StaticFiles(directory=STATIC), name="assets")

    @app.get("/")
    @app.get("/extract")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/queue")
    def queue():
        with store.db() as db:
            rows = db.execute("""SELECT id,filename,status,stage,created,updated,deferred,demo FROM evaluations
                                 WHERE request_id NOT LIKE 'audit:%' AND request_id NOT LIKE 'smoke-%'
                                 ORDER BY created DESC LIMIT 40""").fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["stage_label"] = STAGES.get(item["stage"], item["stage"] or "") if item["stage"] else ""
            items.append(item)
        return items

    @app.post("/api/evaluations", status_code=201)
    def submit(
        file: Annotated[UploadFile, File()],
        request_id: Annotated[str, Form()],
        constraints: Annotated[str, Form()] = "",
        fresh: Annotated[bool, Form()] = False,
    ):
        if len(constraints) > 1500:
            raise HTTPException(422, "Keep constraints under 1,500 characters.")
        try:
            raw = file.file.read(MAX_UPLOAD + 1)
            filename, extension = validate_upload(file.filename or "", raw, file.content_type)
            run = store.submit(request_token(request_id), filename, raw, extension, constraints.strip(), reuse=not fresh)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        return {"id": run, "reused": store.get(run)["request_id"] != request_token(request_id)}

    @app.post("/api/demo", status_code=201)
    def demo(request_id: Annotated[str, Form()]):
        try:
            run = store.submit(
                request_token(request_id), "room-booking-demo.txt", DEMO_TEXT.encode(), "txt", "", True
            )
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        return {"id": run}

    @app.get("/api/evaluations/{run}")
    def get_status(run: str):
        return status(store, run)

    @app.post("/api/evaluations/{run}/actions/{action}", status_code=202)
    def operate(run: str, action: str):
        try:
            store.request(run, action)
        except KeyError:
            raise HTTPException(404, "Evaluation not found.") from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
        return {"queued": True}

    @app.get("/api/evaluations/{run}/report")
    def report(run: str):
        current = status(store, run)
        data = store.result(run, "report")
        if not data and current["error"]:
            data = store.result(run, "partial")
            if not data:
                data = {
                    "id": run,
                    "title": current["filename"],
                    "demo": bool(current["demo"]),
                    "assessment_status": "incomplete",
                    "issue": current["error"],
                    "limitations": [],
                }
        if not data:
            raise HTTPException(409, "The report is not ready.")
        return {**data, **assessment_interruption(data), "guidance": report_guidance(data)}

    @app.get("/api/evaluations/{run}/downloads/{extension}")
    def download(run: str, extension: str):
        if extension not in REPORT_TYPES:
            raise HTTPException(404, "Unknown report format.")
        status(store, run)
        content = read_artifact(store, run, extension)
        if content is None:
            raise HTTPException(409, "The requested report is missing or failed its integrity check.")
        filename = store.get(run)["filename"].rsplit(".", 1)[0]
        stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", filename).strip("-")[:65] or "evaluation"
        return Response(
            content,
            media_type=REPORT_TYPES[extension],
            headers={"Content-Disposition": f'attachment; filename="{stem}-{run[:8]}.{extension}"'},
        )

    @app.get("/api/evaluations/{run}/synopsis")
    def synopsis(run: str):
        current = status(store, run)
        parsed = store.result(run, "proposal")
        if parsed and parsed["manifest"] and "page" in parsed["manifest"][0]:
            path = store.directory(run).parent.parent / "synopsis.pdf"
            if path.is_file():
                raw = path.read_bytes()
                if digest(raw) == parsed["manifest"][0]["document_sha256"]:
                    return Response(
                        raw,
                        media_type="application/pdf",
                        headers={"Content-Disposition": 'attachment; filename="synopsis.pdf"'},
                    )
        if current["filename"].lower().endswith((".txt", ".md")):
            raw = store.input(store.get(run))
            return Response(
                raw,
                media_type="text/plain",
                headers={"Content-Disposition": 'attachment; filename="synopsis.txt"'},
            )
        raise HTTPException(409, "The prepared synopsis is unavailable.")

    return app
