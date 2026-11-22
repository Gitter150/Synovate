import argparse
import io
import json
import sys
from pathlib import Path
from uuid import uuid4

import portalocker
from PIL import Image, ImageDraw
from reportlab.pdfgen.canvas import Canvas

from .api import create_app, status
from .config import MAX_UPLOAD, Blocked, Settings
from .demo import DEMO_TEXT
from .domain import Probe
from .gateway import ProviderError, utc_day
from .intake import converter, validate_upload
from .models import Models
from .storage import Store
from .transport import Transport
from .workflow import worker


def doctor(store, live):
    settings = store.settings
    models = Models(store, None)
    with store.db() as db:
        pilot, today, smoke_total = db.execute(
            """SELECT COALESCE(SUM(charge),0),COALESCE(SUM(CASE WHEN day=? THEN charge ELSE 0 END),0),
               COALESCE(SUM(CASE WHEN smoke=1 THEN charge ELSE 0 END),0) FROM attempts WHERE kind='paid'""",
            (utc_day(),),
        ).fetchone()
    result = {
        "storage": "ready",
        "docx_intake_converter": bool(converter(settings)),
        "local_report_formats": ["docx", "pdf"],
        "gemini_configured": bool(settings.credentials("gemini")),
        "gemini_free_tier_confirmed": settings.get("SYNOVATE_GEMINI_FREE_CONFIRMED").lower() == "true",
        "openrouter_configured": bool(settings.get("OPENROUTER_API_KEY")),
        "openalex_configured": bool(settings.credentials("openalex")),
        "semantic_scholar_configured": bool(settings.get("SEMANTIC_SCHOLAR_API_KEY")),
        "github_configured": bool(settings.get("GITHUB_TOKEN")),
        "limits_micro_usd": settings.limits,
        "ceiling_conflicts": settings.conflicts,
        "gemini_smoke_verified": store.verified("gemini_probe") == models.signature("gemini"),
        "router_smoke_verified": store.verified("router_probe") == models.signature("router"),
        "paid_recorded_or_reserved_micro_usd": {
            "pilot": pilot,
            "today_utc": today,
            "smoke": smoke_total,
        },
    }
    if live:
        transport = Transport()
        try:
            result["read_only_provider_checks"] = Models(store, transport).metadata()
        finally:
            transport.client.close()
    return result


def probe_pdf():
    # A raster-only page exercises native PDF vision rather than embedded text extraction.
    from reportlab.lib.utils import ImageReader

    image = Image.new("RGB", (720, 260), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 40, 260, 200), outline="black", width=5)
    draw.rectangle((460, 40, 690, 200), outline="black", width=5)
    draw.line((260, 120, 460, 120), fill="black", width=6)
    draw.polygon([(458, 120), (420, 100), (420, 140)], fill="black")
    draw.text((75, 95), "INPUT", fill="black", font_size=34)
    draw.text((485, 95), "CEDAR", fill="black", font_size=34)
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    canvas.drawImage(ImageReader(image), 45, 470, width=510, height=184)
    canvas.drawString(45, 700, "Public synthetic diagram for a native document capability check.")
    canvas.save()
    png = io.BytesIO()
    image.save(png, format="PNG")
    return buffer.getvalue(), png.getvalue()


def smoke(store, route):
    import time

    lock = portalocker.Lock(store.root / "worker.lock", timeout=0, fail_when_locked=True)
    with lock:
        models = Models(store, Transport())
        if models.store.verified(f"{route}_probe") == models.signature(route):
            return "Capability smoke test already recorded for this configuration."
        if route == "router":
            models.check_key(15_000)
            meta = models.metadata()
            if store.settings.provider not in meta.get("router_eligible_endpoints", []):
                raise Blocked(
                    "The configured endpoint is missing verified catalog capabilities or falls outside reviewed pricing."
                )
        else:
            if not store.settings.credentials("gemini"):
                raise Blocked("Gemini credentials are missing.")
            _, key = store.settings.credentials("gemini")[0]
            from .models import model_url

            data = models.transport.call(
                "GET", model_url(store.settings.gemini), headers={"x-goog-api-key": key}
            )
            if "generateContent" not in data.get("supportedGenerationMethods", []):
                raise Blocked("Gemini does not list generation for the selected model.")
        signature = models.signature(route)
        evaluation = store.submit(
            f"smoke-{route}-{signature}",
            f"{route}-capability-check.txt",
            b"Public synthetic capability check",
            "txt",
            "",
        )
        with store.db(True) as db:
            if db.execute("SELECT owner FROM queue_slot").fetchone()[0]:
                db.execute(
                    "UPDATE evaluations SET status='cancelled' WHERE id=? AND status='queued'",
                    (evaluation,),
                )
                raise Blocked("Resolve the current evaluation before running a capability smoke test.")
            db.execute("UPDATE queue_slot SET owner=?", (evaluation,))
            db.execute(
                "UPDATE evaluations SET status='running',updated=? WHERE id=?", (time.time(), evaluation)
            )
        try:
            pdf, image = probe_pdf()
            task = (
                "Read the text inside the destination box in the supplied diagram. Return it as label."
            )
            if route == "gemini":
                result = models.direct(evaluation, "probe:v1", Probe, task, "pdf", pdf, smoke=True)
            else:
                result = models.reason(evaluation, "probe:v1", Probe, task, {}, image=image, smoke=True)
            if result["label"].strip().upper() != "CEDAR":
                raise Blocked("The endpoint did not correctly read the visual capability fixture.")
            store.verified(f"{route}_probe", signature)
        finally:
            store.finish(evaluation, "cancelled")
        return f"{route} returned structured output with the expected visual label."


def main(argv=None):
    parser = argparse.ArgumentParser(prog="synovate")
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("init")
    actions.add_parser("doctor").add_argument("--live", action="store_true")
    actions.add_parser("source-check")
    actions.add_parser("worker").add_argument("--once", action="store_true")
    actions.add_parser("serve").add_argument("--port", type=int, default=8765)
    actions.add_parser("smoke").add_argument("route", choices=["gemini", "router"])
    submit = actions.add_parser("submit")
    submit.add_argument("path", type=Path)
    submit.add_argument("--constraints", default="")
    actions.add_parser("demo")
    actions.add_parser("queue")
    actions.add_parser("reassess").add_argument("evaluation")
    for name in ("status", "cancel", "defer", "resume", "requeue"):
        actions.add_parser(name).add_argument("evaluation")
    args = parser.parse_args(argv)
    try:
        store = Store(Settings.load())
        result = None
        if args.command == "init":
            result = "Local storage initialized."
        elif args.command == "doctor":
            result = doctor(store, args.live)
        elif args.command == "source-check":
            from .audit import source_check

            result = source_check(store)
        elif args.command == "serve":
            import uvicorn

            uvicorn.run(create_app(store.settings), host="127.0.0.1", port=args.port, access_log=False)
        elif args.command == "worker":
            result = worker(store, once=args.once)
        elif args.command == "smoke":
            result = smoke(store, args.route)
        elif args.command == "queue":
            with store.db() as db:
                result = [
                    dict(r)
                    for r in db.execute(
                        "SELECT id,filename,status,deferred,demo FROM evaluations ORDER BY position DESC LIMIT 100"
                    )
                ]
        elif args.command == "submit":
            with args.path.open("rb") as handle:
                raw = handle.read(MAX_UPLOAD + 1)
            if len(args.constraints) > 1500:
                raise ValueError("Keep constraints under 1,500 characters.")
            name, extension = validate_upload(args.path.name, raw)
            result = store.submit(uuid4().hex, name, raw, extension, args.constraints)
        elif args.command == "demo":
            result = store.submit(
                uuid4().hex, "room-booking-demo.txt", DEMO_TEXT.encode(), "txt", "", True
            )
        elif args.command == "status":
            result = status(store, args.evaluation)
        elif args.command == "reassess":
            from .workflow import submit_frozen_assessment

            result = submit_frozen_assessment(store, args.evaluation, uuid4().hex)
        else:
            store.request(args.evaluation, args.command)
            result = "Operator action queued."
        if result is not None:
            print(
                json.dumps(result, indent=2, ensure_ascii=True)
                if not isinstance(result, str)
                else result
            )
    except portalocker.exceptions.AlreadyLocked:
        print("The worker is running. Stop it before the capability check.", file=sys.stderr)
        return 1
    except (Blocked, ProviderError, ValueError, KeyError, OSError) as error:
        message = (
            str(error)
            if isinstance(error, (Blocked, ValueError))
            else (
                error.code
                if isinstance(error, ProviderError)
                else "The local operation could not be completed."
            )
        )
        print(message, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
