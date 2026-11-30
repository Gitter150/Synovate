"""One retry policy and an observational usage journal for external operations."""
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from pydantic import ValidationError

from .config import MAX_MODEL_BYTES, Blocked
from .storage import digest

ATTEMPTS = 3
AVAILABILITY_ERRORS = {"temporary_service", "transport_timeout", "transport_failure"}
FALLBACK_ERRORS = AVAILABILITY_ERRORS | {"quota", "invalid_credential", "http_403", "missing_credential", "invalid_output"}
FORMAT_FAILURES = {
    "output_limit": "The model reached its output limit before finishing the response.",
    "empty_response": "The model returned an empty response.",
    "json_invalid": "The model returned malformed JSON.",
    "intake_locator": "The interpretation used an invalid page or line reference. Use only original locators.",
    "repair_anchor": "A provisional concern requires both an exact synopsis anchor and its anchor_type.",
    "comparison_proof": (
        "For each resolved relationship (overlap, partial_overlap, supported_difference), "
        "fill shared_feature or documented_contrast as a non-null object with both evidence IDs and exact quotations "
        "(or a confirmed visual evidence ID with an empty quote on that visual side). Never set both to null; "
        "set relationship to unknown when evidence is unavailable."
    ),
}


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
    model: str = ""
    provider: str = ""


class Gateway:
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
                raise Blocked("Provider requested a cooldown.", "waiting_retry", until, code="quota")
            time.sleep(min(1, until - now))

    def cooldown(self, route, interval):
        with self.store.db(True) as db:
            db.execute("INSERT INTO cooldowns VALUES(?,?) ON CONFLICT(route) "
                       "DO UPDATE SET until=MAX(until,excluded.until)", (route, time.time() + interval))

    @staticmethod
    def credential_route(route, label, secret):
        return f"{route}:{label}:{digest(secret.encode())[:16]}"

    def available(self, route, credentials):
        with self.store.db() as db:
            active = {r[0] for r in db.execute("SELECT route FROM cooldowns WHERE until>?", (time.time(),))}
        return [(label, secret) for label, secret in credentials
                if self.credential_route(route, label, secret) not in active]

    def deadline(self, route, credentials):
        with self.store.db() as db:
            deadlines = {r[0]: r[1] for r in db.execute("SELECT route,until FROM cooldowns WHERE until>?",
                                                      (time.time(),))}
        keys = [self.credential_route(route, label, secret) for label, secret in credentials]
        return min((deadlines[key] for key in keys if key in deadlines),
                   default=0)

    def history(self, evaluation, operation):
        with self.store.db() as db:
            return db.execute(
                "SELECT a.*,o.output AS diagnostic FROM attempts a LEFT JOIN operations o "
                "ON o.evaluation=a.evaluation AND o.name='diagnostic:attempt:'||a.id "
                "WHERE a.evaluation=? AND (a.operation=? OR a.operation=?) ORDER BY a.id",
                (evaluation, operation, operation + ":openrouter"),
            ).fetchall()

    def reserve(self, evaluation, operation, route, kind, credential, tokens, charge,
                smoke=False, repair=False, counter=False):
        self.store.boundary(evaluation)
        group = operation.removesuffix(":openrouter")
        with self.store.db(True) as db:
            count = db.execute("SELECT COUNT(*) FROM attempts WHERE evaluation=? AND operation IN (?,?)",
                               (evaluation, group, group + ":openrouter")).fetchone()[0]
            if count >= ATTEMPTS:
                raise Blocked("This operation reached its three-attempt limit.", code="attempts_exhausted")
            cursor = db.execute(
                "INSERT INTO attempts(evaluation,operation,route,kind,credential,day,started,tokens,charge,smoke,repair) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (evaluation, operation, route, kind, credential, utc_day(), time.time(), tokens, charge, smoke, repair),
            )
            return cursor.lastrowid

    def record_error(self, attempt, cost, uncertain=False, actual_tokens=None, diagnostic=None):
        with self.store.db(True) as db:
            row = db.execute("SELECT evaluation,tokens FROM attempts WHERE id=?", (attempt,)).fetchone()
            db.execute("UPDATE attempts SET state=?,charge=COALESCE(?,charge),tokens=COALESCE(?,?) WHERE id=?",
                       ("uncertain" if uncertain else "failed", cost, actual_tokens,
                        row["tokens"] if uncertain else 0, attempt))
            if diagnostic is not None:
                db.execute("INSERT INTO operations VALUES(?,?,?)",
                           (row["evaluation"], f"diagnostic:attempt:{attempt}", json.dumps(diagnostic)))

    def run(self, evaluation, operation, *, route, kind, credentials, send, schema=None,
            validation_context=None, payload_size=0, tokens=0, charge=0, smoke=False,
            spacing=0, counter=False, preflight=None, max_attempts=ATTEMPTS):
        cached = self.store.result(evaluation, operation)
        if cached is not None:
            return cached
        if payload_size > MAX_MODEL_BYTES:
            raise Blocked("The request exceeds its input size limit.", code="payload_size")
        if not credentials:
            raise Blocked("The configured provider credential is missing.", code="missing_credential")
        group = operation.removesuffix(":openrouter")
        cycle = self.store.retry_cycle(evaluation)
        attempt_group = group + (f":retry:{cycle}" if cycle else "")
        attempt_operation = attempt_group + (":openrouter" if operation.endswith(":openrouter") else "")
        history = self.history(evaluation, attempt_group)
        if len(history) >= max_attempts:
            previous = json.loads(history[-1]["diagnostic"] or "{}")
            raise Blocked("The provider operation exhausted its bounded attempts.",
                          code=previous.get("provider_code", "attempts_exhausted"))
        available = self.available(route, credentials)
        if not available:
            raise Blocked("Provider credentials are cooling down.", "waiting_retry",
                          self.deadline(route, credentials), code="quota")
        repaired = any(r["repair"] for r in history)
        last = json.loads(history[-1]["diagnostic"] or "{}") if history else {}
        same_route = bool(history and history[-1]["route"] == route)
        if repaired and last.get("codes") and same_route:
            raise Blocked(format_failure(last["codes"]), code="invalid_output")
        repair = format_failure(last["codes"]) if last.get("codes") and not repaired and same_route else None
        tried = {r["credential"] for r in history if r["route"] == route}
        if route == "gemini":
            available.sort(key=lambda item: item[0] in tried)
        index = 0
        for slot in range(len(history), min(max_attempts, ATTEMPTS)):
            self.store.boundary(evaluation)
            pace_start = time.monotonic()
            self.pace("gemini:spacing" if route == "gemini" else route, spacing)
            wait_seconds = round(time.monotonic() - pace_start, 3)
            label, secret = available[index]
            attempt = self.reserve(evaluation, attempt_operation, route, kind, label, tokens, charge, smoke, bool(repair), counter)
            call_start = time.monotonic()
            try:
                if preflight:
                    preflight()
                response = send(secret, repair)
            except Blocked:
                self.record_error(attempt, 0)
                raise
            except ProviderError as error:
                elapsed_seconds = round(time.monotonic() - call_start, 3)
                self.record_error(attempt, error.cost, uncertain=error.code == "transport_timeout",
                                  diagnostic={"provider_code": error.code, "standby_eligible": error.switch,
                                              "detail": error.detail, "wait_seconds": wait_seconds,
                                              "elapsed_seconds": elapsed_seconds})
                remaining = slot + 1 < min(max_attempts, ATTEMPTS)
                if route == "gemini" and error.code in FALLBACK_ERRORS:
                    self.cooldown(self.credential_route(route, label, secret), error.delay or (600 if error.code in
                                  {"invalid_credential", "http_403"} else 30))
                    if remaining and index + 1 < len(available) and not repair:
                        index += 1
                        continue
                    raise Blocked(f"Gemini request failed ({error.code}).", code=error.code) from None
                if error.code == "transport_timeout" and kind == "paid":
                    raise Blocked(error.detail or "The provider response timed out; billing remains uncertain.",
                                  code=error.code) from None
                if error.code == "quota" or error.delay > 5:
                    delay = error.delay or 30
                    self.cooldown(route, delay)
                    raise Blocked("Provider requested a retry delay.", "waiting_retry", time.time() + delay,
                                  code=error.code) from None
                if error.code == "invalid_credential":
                    self.cooldown(self.credential_route(route, label, secret), 600)
                if not remaining or not error.retry or repair:
                    raise Blocked(f"Provider operation failed ({error.code}).", code=error.code) from None
                if error.switch and index + 1 < len(available):
                    index += 1
                time.sleep(max(error.delay, min(2, 0.25 * 2 ** (slot - len(history)))))
                continue
            elapsed_seconds = round(time.monotonic() - call_start, 3)
            metered = response if isinstance(response, MeteredResponse) else None
            result, actual = (response.result, response.cost) if metered else response
            actual_tokens = metered.tokens if metered else None
            self.store.save(evaluation, f"timing:attempt:{attempt}", {
                "route": route, "operation": operation,
                "wait_seconds": wait_seconds, "elapsed_seconds": elapsed_seconds,
            })
            if metered:
                self.store.save(evaluation, f"route:attempt:{attempt}", {
                    "model": metered.model, "provider": metered.provider,
                    "generation_id": metered.generation_id, "route": route,
                    "tokens_reported": actual_tokens is not None, "cost_reported": actual is not None,
                    "wait_seconds": wait_seconds, "elapsed_seconds": elapsed_seconds,
                })
            codes, fields = [], []
            if schema:
                if metered and metered.finish_reason == "length":
                    codes = ["output_limit"]
                elif isinstance(result, (str, bytes)) and not result.strip():
                    codes = ["empty_response"]
                else:
                    try:
                        result = schema.model_validate_json(result, context=validation_context).model_dump(mode="json")
                    except ValidationError as error:
                        issues = error.errors(include_input=False, include_context=False)[:3]
                        codes = [issue["type"] for issue in issues]
                        fields = [".".join(map(str, issue["loc"])) for issue in issues if issue["loc"]]
            if codes:
                self.store.save(evaluation, f"response:attempt:{attempt}", {
                    "output": metered.result if metered else result,
                    "finish_reason": metered.finish_reason if metered else None,
                })
                self.record_error(attempt, actual, actual_tokens=actual_tokens, diagnostic={
                    "codes": codes, **({"fields": fields} if fields else {}),
                    "finish_reason": metered.finish_reason if metered else None,
                    "generation_id": metered.generation_id if metered else "",
                    "output_tokens": metered.output_tokens if metered else None,
                    "reasoning_tokens": metered.reasoning_tokens if metered else None,
                })
                if repair or repaired:
                    raise Blocked(format_failure(codes), code="invalid_output")
                repair = format_failure(codes) + (" Fields: " + ", ".join(fields) if fields else "")
                continue
            self.store.save(evaluation, operation, result, attempt, actual, actual_tokens)
            return result
        raise Blocked(format_failure(codes) if codes else "The provider operation exhausted its bounded attempts.",
                      code="invalid_output" if codes else "attempts_exhausted")
