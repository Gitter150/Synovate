import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

from pydantic import ValidationError

from .config import MAX_MODEL_BYTES, Blocked

ATTEMPTS = 3
MODEL_LIMIT = 60
PAID_LIMIT = 20
TOKEN_LIMIT = 200_000
ACTIVE_LIMIT = 3600
SEARCH_LIMIT = 36
CIRCUIT_COOLDOWN = 600
CIRCUIT_ERRORS = ("temporary_service", "transport_timeout", "transport_failure")
FORMAT_FAILURES = {
    "output_limit": "The model reached its output limit before finishing the response.",
    "empty_response": "The model returned an empty response.",
    "json_invalid": "The model returned malformed JSON.",
}


class AssessmentReserve(Blocked):
    pass


def format_failure(codes):
    return FORMAT_FAILURES.get(codes[0], "The model returned JSON that did not match the expected fields.")


def utc_day(now=None):
    return datetime.fromtimestamp(time.time() if now is None else now, UTC).date().isoformat()


def retry_seconds(value):
    try:
        return max(0, int(value))
    except (ValueError, TypeError):
        try:
            return max(0, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            return 0


@dataclass
class ProviderError(Exception):
    code: str
    retry: bool = False
    switch: bool = False
    delay: float = 0
    cost: int | None = None
    detail: str = ""


@dataclass(frozen=True)
class MeteredResponse:
    result: str
    cost: int | None
    tokens: int | None
    finish_reason: str | None = None
    generation_id: str = ""
    output_tokens: int | None = None
    reasoning_tokens: int | None = None


class Gateway:
    """Owns reservations and retries for every external workflow operation."""

    def __init__(self, store):
        self.store = store

    def pace(self, route, spacing):
        while True:
            now = time.time()
            with self.store.db(True) as db:
                row = db.execute("SELECT until FROM cooldowns WHERE route=?", (route,)).fetchone()
                until = row[0] if row else now
                if until <= now:
                    db.execute("INSERT OR REPLACE INTO cooldowns VALUES(?,?)", (route, now + spacing))
                    return
            if until - now > 5:
                raise Blocked("Provider cooldown is active.", "waiting_retry", until)
            time.sleep(min(1, until - now))

    def cooldown(self, route, interval):
        with self.store.db(True) as db:
            db.execute(
                """INSERT INTO cooldowns VALUES(?,?) ON CONFLICT(route)
                          DO UPDATE SET until=MAX(until,excluded.until)""",
                (route, time.time() + interval),
            )

    def available(self, route, credentials):
        with self.store.db() as db:
            active = {
                row[0] for row in db.execute("SELECT route FROM cooldowns WHERE until>?", (time.time(),))
            }
        return [(label, secret) for label, secret in credentials if f"{route}:{label}" not in active]

    def reserve(
        self,
        evaluation,
        operation,
        route,
        kind,
        credential,
        tokens,
        charge,
        smoke=False,
        repair=False,
        counter=False,
    ):
        settings = self.store.settings
        day = utc_day()
        with self.store.db(True) as db:
            row = db.execute(
                "SELECT status,active_seconds FROM evaluations WHERE id=?", (evaluation,)
            ).fetchone()
            cancelled = db.execute(
                """SELECT 1 FROM actions WHERE evaluation=? AND action='cancel'
                                      AND applied=0""",
                (evaluation,),
            ).fetchone()
            if cancelled or row["status"] == "cancelled":
                raise Blocked("Cancellation requested.", "cancelled")
            if row["status"] != "running":
                raise Blocked("Evaluation has no active request slot.")
            if row["active_seconds"] >= ACTIVE_LIMIT:
                raise Blocked("The evaluation reached its active runtime limit.")
            count = db.execute(
                "SELECT COUNT(*) FROM attempts WHERE evaluation=? AND operation=?",
                (evaluation, operation),
            ).fetchone()[0]
            if count >= ATTEMPTS:
                raise Blocked("This operation reached its three-attempt limit.")
            if (
                repair
                and db.execute(
                    "SELECT 1 FROM attempts WHERE evaluation=? AND operation=? AND repair=1",
                    (evaluation, operation),
                ).fetchone()
            ):
                raise Blocked("The schema repair limit was reached.")
            recent = db.execute(
                """SELECT a.state,a.started FROM attempts a
                   LEFT JOIN operations o ON o.evaluation=a.evaluation AND o.name='diagnostic:attempt:'||a.id
                   WHERE a.route=? AND (a.kind='meter')=?
                     AND (a.state IN ('settled','unreported') OR json_extract(o.output,'$.provider_code') IN (?,?,?))
                   ORDER BY a.id DESC LIMIT 3""",
                (route, kind == "meter", *CIRCUIT_ERRORS),
            ).fetchall()
            if len(recent) == 3 and all(r["state"] in ("failed", "uncertain") for r in recent):
                retry_at = recent[0]["started"] + CIRCUIT_COOLDOWN
                if retry_at > time.time():
                    raise Blocked(
                        f"The {route} provider circuit is paused after three consecutive availability failures.",
                        "waiting_retry",
                        retry_at,
                    )
            if kind == "meter":
                requests = db.execute(
                    "SELECT COUNT(*) FROM attempts WHERE evaluation=? AND kind='meter'", (evaluation,)
                ).fetchone()[0]
                if requests >= MODEL_LIMIT:
                    raise Blocked("The evaluation reached its token-count request limit.")
            if kind in ("paid", "model"):
                quantity, token_sum, paid = db.execute(
                    """SELECT COUNT(*),COALESCE(SUM(tokens),0),
                       COALESCE(SUM(kind='paid'),0) FROM attempts WHERE evaluation=?
                       AND kind IN ('paid','model')""",
                    (evaluation,),
                ).fetchone()
                if quantity >= MODEL_LIMIT or token_sum + tokens > TOKEN_LIMIT:
                    raise Blocked("The evaluation reached its model usage limit.")
                if kind == "paid" and paid >= PAID_LIMIT:
                    raise Blocked("The evaluation reached its paid attempt limit.")
                optional = operation.startswith(("model:plan:", "model:compare:", "reading:"))
                reading = operation.startswith("reading:")
                if optional and (token_sum + tokens > (120_000 if reading else 148_000)
                                 or paid >= (12 if reading else 15)):
                    raise AssessmentReserve(
                        "The remaining model budget is reserved for assessment and verification."
                    )
                if route == "gemini":
                    direct_count = db.execute(
                        "SELECT COUNT(*) FROM attempts WHERE route='gemini' AND day=?", (day,)
                    ).fetchone()[0]
                    if direct_count >= 500:
                        tomorrow = datetime.fromisoformat(day).replace(tzinfo=UTC) + timedelta(days=1)
                        raise Blocked(
                            "Synovate's shared Gemini daily request budget is exhausted.",
                            "waiting_retry",
                            tomorrow.timestamp(),
                        )
            if kind in ("source", "allowance"):
                quantity = db.execute(
                    "SELECT COUNT(*) FROM attempts WHERE evaluation=? AND kind IN ('source','allowance')",
                    (evaluation,),
                ).fetchone()[0]
                if quantity >= (SEARCH_LIMIT if counter else 27):
                    raise Blocked("The research request budget is exhausted.")
            if kind == "paid":
                if settings.conflicts:
                    raise Blocked(
                        "Resolve spending ceiling configuration conflicts before paid execution."
                    )
                limits = settings.limits
                if not 0 < charge <= limits["REQUEST"]:
                    raise Blocked("The request cannot fit its spending limit.")
                scopes = [
                    ("evaluation=?", evaluation, limits["EVALUATION"]),
                    ("day=?", day, limits["DAY"]),
                    ("1=?", 1, limits["PILOT_TOTAL"]),
                ]
                if smoke:
                    scopes.append(("smoke=?", 1, 100_000))
                for condition, value, limit in scopes:
                    spent = db.execute(
                        f"SELECT COALESCE(SUM(charge),0) FROM attempts WHERE kind='paid' AND {condition}",
                        (value,),
                    ).fetchone()[0]
                    if spent + charge > limit:
                        raise Blocked("The persistent spending limit prevents this request.")
                if db.execute("SELECT 1 FROM attempts WHERE kind='paid' AND state='overrun'").fetchone():
                    raise Blocked("A prior paid request exceeded its reservation.")
            if kind == "allowance":
                used = db.execute(
                    "SELECT COALESCE(SUM(charge),0) FROM attempts WHERE kind=? AND day=?", (kind, day)
                ).fetchone()[0]
                if used + charge > 100_000:
                    raise Blocked("Synovate's daily OpenAlex allowance budget is exhausted.")
            cursor = db.execute(
                """INSERT INTO attempts(evaluation,operation,route,kind,credential,day,started,tokens,
                   charge,smoke,repair) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    evaluation,
                    operation,
                    route,
                    kind,
                    credential,
                    day,
                    time.time(),
                    tokens,
                    charge,
                    smoke,
                    repair,
                ),
            )
            return cursor.lastrowid

    def record_error(self, attempt, cost, uncertain=False, actual_tokens=None, diagnostic=None):
        with self.store.db(True) as db:
            row = db.execute("SELECT charge,evaluation FROM attempts WHERE id=?", (attempt,)).fetchone()
            reserved = row["charge"]
            overrun = cost is not None and cost > reserved
            db.execute(
                "UPDATE attempts SET state=?,charge=COALESCE(?,charge),tokens=COALESCE(?,tokens) WHERE id=?",
                (
                    "overrun" if overrun else "uncertain" if uncertain else "failed",
                    cost,
                    actual_tokens,
                    attempt,
                ),
            )
            if diagnostic is not None:
                db.execute(
                    "INSERT INTO operations VALUES(?,?,?)",
                    (row["evaluation"], f"diagnostic:attempt:{attempt}", json.dumps(diagnostic)),
                )
        if overrun:
            raise Blocked("The provider reported a charge above the reservation.")

    def run(
        self,
        evaluation,
        operation,
        *,
        route,
        kind,
        credentials,
        send,
        schema=None,
        payload_size=0,
        tokens=0,
        charge=0,
        smoke=False,
        spacing=0,
        counter=False,
        preflight=None,
    ):
        cached = self.store.result(evaluation, operation)
        if cached is not None:
            return cached
        if payload_size > MAX_MODEL_BYTES or tokens > 64_000:
            raise Blocked("The request exceeds its input size limit.")
        if not credentials:
            raise Blocked("The configured provider credential is missing.")
        credential_order = {label: index for index, (label, _) in enumerate(credentials)}
        credentials = self.available(route, credentials)
        if not credentials:
            raise Blocked("Provider credentials are temporarily unavailable.", "waiting_retry")
        with self.store.db() as db:
            history = db.execute(
                """SELECT a.credential,a.repair,o.output AS diagnostic FROM attempts a
                   LEFT JOIN operations o ON o.evaluation=a.evaluation AND o.name='diagnostic:attempt:'||a.id
                   WHERE a.evaluation=? AND a.operation=? ORDER BY a.id""",
                (evaluation, operation),
            ).fetchall()
        repaired = any(r["repair"] for r in history)
        previous = history[-1]["diagnostic"] if history else None
        previous = json.loads(previous) if previous else {}
        index = 0
        if history and history[-1]["credential"] in credential_order:
            last = credential_order[history[-1]["credential"]]
            start = last + bool(previous.get("standby_eligible"))
            index = next(
                (i for i, (label, _) in enumerate(credentials) if credential_order[label] >= start),
                len(credentials) - 1,
            )
        repair = format_failure(previous["codes"]) if "codes" in previous and not repaired else None
        schema_error = ""
        for _ in range(ATTEMPTS - len(history)):
            self.store.boundary(evaluation)
            self.pace(route, spacing)
            label, secret = credentials[index]
            attempt = self.reserve(
                evaluation, operation, route, kind, label, tokens, charge, smoke, bool(repair), counter
            )
            if preflight:
                try:
                    preflight()
                    self.store.boundary(evaluation)
                except Blocked:
                    self.record_error(attempt, 0)
                    raise
            try:
                response = send(secret, repair)
                actual_tokens = None
                if isinstance(response, MeteredResponse):
                    result, actual, actual_tokens = response.result, response.cost, response.tokens
                else:
                    result, actual = response
            except ProviderError as error:
                self.record_error(
                    attempt, error.cost, uncertain=error.code == "transport_timeout",
                    diagnostic={"provider_code": error.code, "standby_eligible": error.switch},
                )
                if kind == "paid" and error.code == "transport_timeout":
                    detail = error.detail or "The model response did not arrive before the timeout."
                    raise Blocked(
                        f"{detail} The request reservation was held because billing is uncertain."
                    ) from None
                if error.code == "invalid_credential":
                    self.cooldown(f"{route}:{label}", 600)
                if error.delay:
                    self.cooldown(route, error.delay)
                if error.code == "quota":
                    if not error.delay:
                        self.cooldown(route, 900)
                    raise Blocked(
                        "Provider quota or rate limit reached.",
                        "waiting_retry",
                        time.time() + error.delay
                        if error.delay and len(history) + _ + 1 < ATTEMPTS
                        else 0,
                    )
                if not error.retry:
                    raise Blocked(f"Provider operation failed ({error.code}).") from None
                if repair:
                    raise Blocked(f"The format retry failed ({error.code}).") from None
                if error.switch and index + 1 < len(credentials):
                    index += 1
                if error.delay > 5:
                    raise Blocked(
                        "Provider requested a retry delay.", "waiting_retry", time.time() + error.delay
                    )
                time.sleep(max(error.delay, min(2, 0.25 * 2**_)))
                continue
            if actual is not None and (actual < 0 or actual > charge):
                with self.store.db(True) as db:
                    db.execute(
                        "UPDATE attempts SET state='overrun',charge=? WHERE id=?",
                        (max(actual, charge), attempt),
                    )
                raise Blocked("The provider reported a charge above the reservation.")
            codes = []
            fields = []
            metered = response if isinstance(response, MeteredResponse) else None
            if schema:
                if metered and metered.finish_reason == "length":
                    codes = ["output_limit"]
                elif isinstance(result, (str, bytes)) and not result.strip():
                    codes = ["empty_response"]
                else:
                    try:
                        result = schema.model_validate_json(result).model_dump(mode="json")
                    except ValidationError as error:
                        issues = error.errors(include_input=False, include_context=False)[:3]
                        codes = [issue["type"] for issue in issues]
                        fields = [
                            ".".join(str(part) if isinstance(part, int) else "[field]" for part in issue["loc"])
                            if issue["type"] == "extra_forbidden"
                            else ".".join(map(str, issue["loc"]))
                            for issue in issues
                        ]
            if codes:
                self.record_error(
                    attempt,
                    actual,
                    actual_tokens=actual_tokens,
                    diagnostic={
                        "codes": codes,
                        **({"fields": fields} if fields else {}),
                        "finish_reason": metered.finish_reason if metered else None,
                        "generation_id": metered.generation_id if metered else "",
                        "output_tokens": metered.output_tokens if metered else None,
                        "reasoning_tokens": metered.reasoning_tokens if metered else None,
                    },
                )
                if not schema_error or "output_limit" in codes:
                    schema_error = format_failure(codes)
                if repair or repaired:
                    break
                repair = format_failure(codes)
                continue
            self.store.save(evaluation, operation, result, attempt, actual, actual_tokens)
            return result
        if schema_error:
            raise Blocked(schema_error)
        raise Blocked("The provider operation exhausted its bounded attempts.")
