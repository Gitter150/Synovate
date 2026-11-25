import json

import httpx
import pytest

from synovate.config import MAX_MODEL_BYTES, Blocked, Settings
from synovate.domain import Probe, RubricVerification
from synovate.gateway import Gateway, ProviderError
from synovate.models import Models
from synovate.research import Research, openalex_params
from synovate.storage import Store
from synovate.transport import Transport


@pytest.fixture
def store(tmp_path):
    return Store(Settings(tmp_path, {}))


def run_id(store, suffix="a"):
    run = store.submit(suffix, "fixture.txt", b"Public fixture", "txt", "")
    with store.db(True) as db:
        db.execute("UPDATE evaluations SET status='running' WHERE id=?", (run,))
    return run


def dispatch(gateway, run, send, **kwargs):
    return gateway.run(
        run,
        kwargs.pop("operation", "test"),
        route=kwargs.pop("route", "router"),
        kind=kwargs.pop("kind", "paid"),
        credentials=kwargs.pop("credentials", [("key", "fixture")]),
        send=send,
        charge=kwargs.pop("charge", 50_000),
        **kwargs,
    )


def test_perpetual_429(store, monkeypatch):
    now = 1730000000
    monkeypatch.setattr("synovate.gateway.time.time", lambda: now)
    attempts = []

    def send(*args):
        attempts.append(args)
        raise ProviderError("quota", delay=2)

    run = run_id(store)
    for _ in range(4):
        with pytest.raises(Blocked):
            dispatch(Gateway(store), run, send, credentials=[("key", "fixture"), ("backup", "standby")])
        now += 3
    assert len(attempts) == 3
    assert all(args[0] == "fixture" for args in attempts)


def test_schema_repair_and_failover_share_attempts(store):
    used = []

    def send(secret, repair):
        used.append((secret, bool(repair)))
        if secret == "first":
            raise ProviderError("invalid_credential", retry=True, switch=True, cost=0)
        return "invalid JSON", 500

    with pytest.raises(Blocked):
        dispatch(
            Gateway(store),
            run_id(store),
            send,
            schema=Probe,
            credentials=[("a", "first"), ("b", "second"), ("c", "third")],
        )
    assert used == [("first", False), ("second", False), ("second", True)]


def test_format_retry_survives_worker_restart(store, monkeypatch):
    run = run_id(store)
    gateway = Gateway(store)
    calls = []

    def send(_, repair):
        calls.append(repair)
        if repair:
            return '{"label":"recovered"}', 100
        return '{"label":', 100

    def interrupt(*_):
        if calls:
            raise SystemExit

    monkeypatch.setattr(gateway, "pace", interrupt)
    with pytest.raises(SystemExit):
        dispatch(gateway, run, send, schema=Probe)
    assert dispatch(Gateway(store), run, send, schema=Probe) == {"label": "recovered"}
    assert calls == [None, "The model returned malformed JSON."]


def test_missing_rubric_criterion_triggers_bounded_schema_repair(store):
    sound = {"status": "sound", "reason": "The design is supported.", "synopsis_evidence": ["run:T1"]}
    panel = dict(problem=sound, contribution=sound, technical=sound, feasibility=sound, evaluation=sound)
    responses = []

    def send(_, repair):
        responses.append(repair)
        result = panel if repair else {key: value for key, value in panel.items() if key != "feasibility"}
        return json.dumps(result), 100

    result = dispatch(Gateway(store), run_id(store), send, schema=RubricVerification)
    assert result["feasibility"]["status"] == "sound"
    assert len(responses) == 2 and responses[0] is None and responses[1]


def test_repeating_operation_reuses_output(store):
    run = run_id(store)
    calls = []

    def send(*_):
        calls.append(True)
        return '{"label":"stored"}', 100

    gateway = Gateway(store)
    for _ in range(10):
        assert dispatch(gateway, run, send, schema=Probe) == {"label": "stored"}
    assert calls == [True]


def test_uncertain_reservation_survives(store):
    run = run_id(store)
    identifier = Gateway(store).reserve(run, "pending", "router", "paid", "key", 1000, 90_000)
    restarted = Store(Settings(store.root, {}))
    with restarted.db() as db:
        assert tuple(
            db.execute("SELECT state,charge FROM attempts WHERE id=?", (identifier,)).fetchone()
        ) == ("uncertain", 90_000)


def test_spending_opt_out_keeps_usage_and_operation_limits(tmp_path):
    store = Store(Settings(tmp_path, {"SYNOVATE_ENFORCE_SPENDING_LIMITS": "false"}))
    run = run_id(store)
    gateway = Gateway(store)
    for index in range(4):
        assert dispatch(gateway, run, lambda *_: ("ok", 700_000), charge=600_000,
                        operation=f"paid:{index}") == "ok"
    with store.db() as db:
        assert db.execute("SELECT SUM(charge) FROM attempts WHERE kind='paid'").fetchone()[0] == 2_800_000

    def unavailable(*_):
        raise ProviderError("temporary_service", cost=0)

    for _ in range(3):
        with pytest.raises(Blocked, match="temporary_service"):
            dispatch(gateway, run, unavailable, operation="limited")
    with pytest.raises(Blocked):
        dispatch(gateway, run, lambda *_: pytest.fail("Operation retry limit was bypassed."), operation="limited")


def test_paid_attempt_twenty_one_allowed_within_spending_limits(store):
    run = run_id(store)
    gateway = Gateway(store)
    for idx in range(21):
        assert dispatch(gateway, run, lambda *_: ("ok", 100), charge=100,
                        operation=f"model:verify:stage:{idx}") == "ok"
    with store.db() as db:
        assert db.execute("SELECT COUNT(*),SUM(charge) FROM attempts WHERE kind='paid'").fetchone()[:] == (21, 2100)


def test_reading_and_assessment_are_not_blocked_by_estimated_tokens(store):
    run = run_id(store)
    gateway = Gateway(store)
    for idx in range(5):
        gateway.reserve(run, f"reading:{idx}", "gemini", "model", "key", 200_000, 0)
    gateway.reserve(run, "model:compare:0", "router", "model", "key", 200_000, 0)
    gateway.reserve(run, "model:verify:rubric", "router", "model", "key", 200_000, 0)


def test_finite_operations_can_exceed_old_cumulative_call_limit(store):
    run = run_id(store)
    gateway = Gateway(store)
    for idx in range(65):
        gateway.reserve(run, f"reading:{idx}", "gemini", "model", "key", 10, 0)


@pytest.mark.parametrize("choices", [b"[]", b"[null]", b'[{"delta":"invalid"}]'])
def test_incomplete_router_stream_reserves_once_and_reports_generation_id(store, choices):
    from synovate.models import Models

    settings = Settings(store.root, {"OPENROUTER_API_KEY": "synthetic"})
    store = Store(settings)
    run = run_id(store)
    generation_calls = 0

    def respond(request):
        nonlocal generation_calls
        if request.url.path.endswith("/key"):
            return httpx.Response(
                200, json={"data": {"limit": 1, "limit_remaining": 1, "limit_reset": None}}
            )
        generation_calls += 1
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=(
                b': OPENROUTER PROCESSING\r\n\r\ndata: {"id":"gen-synthetic","choices":'
                + choices + b"}\r\n\r\n"
            ),
        )

    models = Models(store, Transport(httpx.Client(transport=httpx.MockTransport(respond))))
    with pytest.raises(Blocked, match="gen-synthetic"):
        models.reason(run, "probe", Probe, "Synthetic", {}, smoke=True)
    assert generation_calls == 1
    with store.db() as db:
        attempt = db.execute("SELECT state, charge FROM attempts WHERE kind='paid'").fetchone()
    assert attempt["state"] == "uncertain" and attempt["charge"] > 0


def test_usage_survives_across_evaluations_without_blocking(store, monkeypatch):
    for i in range(4):
        dispatch(Gateway(store), run_id(store, str(i)), lambda *_: ("ok", 2_000_001), charge=1)
    with store.db() as db:
        assert db.execute("SELECT SUM(charge) FROM attempts").fetchone()[0] == 8_000_004


def test_request_estimate_is_not_an_admission_gate(store):
    run = run_id(store)
    assert dispatch(Gateway(store), run, lambda *_: ("ok", 200_000), charge=100_001) == "ok"


def test_payload_budget_and_cancellation_before_network(store):
    run = run_id(store)

    def network(*_):
        pytest.fail("Request escaped a preflight barrier")

    with pytest.raises(Blocked, match="input size"):
        dispatch(Gateway(store), run, network, payload_size=MAX_MODEL_BYTES + 1)
    store.request(run, "cancel")
    with pytest.raises(Blocked, match="stopped"):
        dispatch(Gateway(store), run, network)


def test_env_names_and_ceiling(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "OPENALEX_API_KEY_1=one\nOPENALEX_API_KEY_2=two\nOPENALEX_API_KEY_3=three\n"
        "OPENALEX_API_KEY=unused\nSEMANTIC_SCHOLAR_API_KEY=configured\nIEEE_API_KEY=\nCORE_API_KEY=\n"
        "SYNOVATE_MAX_COST_USD_PER_REQUEST=1\n",
        encoding="utf-8",
    )
    settings = Settings.load()
    assert [name for name, _ in settings.credentials("openalex")] == [
        "OPENALEX_API_KEY_1",
        "OPENALEX_API_KEY_2",
        "OPENALEX_API_KEY_3",
    ]
    assert not settings.get("IEEE_API_KEY") and not settings.get("CORE_API_KEY")
    local = Store(settings)
    assert dispatch(Gateway(local), run_id(local), lambda *_: ("ok", 100_001)) == "ok"


def test_openalex_contract_and_ordered_failover(tmp_path, monkeypatch):
    assert openalex_params(semantic="機械学習", size=50)["search.semantic"] == "機械学習"
    for bad in [
        {"semantic": "x" * 2001},
        {"semantic": "x", "size": 51},
        {"semantic": "x", "search": "y"},
        {"semantic": "x", "filters": {"topics.id": "1"}},
    ]:
        with pytest.raises(ValueError):
            openalex_params(**bad)
    store = Store(
        Settings(
            tmp_path,
            {
                "OPENALEX_API_KEY_1": "first",
                "OPENALEX_API_KEY_2": "second",
                "SYNOVATE_OPENALEX_FREE_CONFIRMED": "true",
            },
        )
    )
    seen = []
    now = 1730000000

    def sleep(delay):
        nonlocal now
        now += delay

    monkeypatch.setattr("synovate.gateway.time.sleep", sleep)
    monkeypatch.setattr("synovate.gateway.time.time", lambda: now)

    def request(req):
        if req.url.path == "/rate-limit":
            return httpx.Response(
                200,
                json={
                    "rate_limit": {
                        "daily_remaining_usd": 1,
                        "prepaid_balance_usd": 0,
                        "endpoint_costs_usd": {"search": 0.001},
                    }
                },
            )
        seen.append(req.headers["Authorization"].removeprefix("Bearer "))
        if len(seen) == 1:
            return httpx.Response(401)
        if len(seen) == 2:
            return httpx.Response(200, json={"results": [], "meta": {"count": 0}})
        return httpx.Response(429)

    client = Transport(httpx.Client(transport=httpx.MockTransport(request)))
    service = Research(store, client)
    run = run_id(store)
    assert service.search(run, "semantic", "機械学習")["status"] == "success"
    assert service.search(run, "openalex", "thermal")["status"] == "failed"
    assert seen == ["first", "second", "second"]
    with store.db() as db:
        assert (
            db.execute("SELECT SUM(charge) FROM attempts WHERE kind='allowance'").fetchone()[0] == 2000
        )


def test_scholar_pacing_shared_with_retries(tmp_path, monkeypatch):
    store = Store(Settings(tmp_path, {"SEMANTIC_SCHOLAR_API_KEY": "synthetic"}))
    now = 1730000000
    starts = []

    def sleep(value):
        nonlocal now
        now += value

    monkeypatch.setattr("synovate.gateway.time.time", lambda: now)
    monkeypatch.setattr("synovate.gateway.time.sleep", sleep)

    def request(req):
        assert req.headers["x-api-key"] == "synthetic"
        starts.append(now)
        if len(starts) == 1:
            return httpx.Response(503, headers={"Retry-After": "2"})
        return httpx.Response(200, json={"data": []})

    service = Research(store, Transport(httpx.Client(transport=httpx.MockTransport(request))))
    run = run_id(store)
    assert service.search(run, "scholar", "campus scheduling")["status"] == "success"
    assert service.search(run, "related", "a" * 40)["status"] == "success"
    assert [b - a for a, b in zip(starts, starts[1:])] == [2, 1]


def test_redirect_to_local_never_followed():
    urls = []

    def request(req):
        urls.append(str(req.url))
        return httpx.Response(302, headers={"Location": "https://127.0.0.1/private"})

    transport = Transport(httpx.Client(transport=httpx.MockTransport(request)))
    with pytest.raises(ProviderError, match="unexpected_redirect"):
        transport.call("GET", "https://arxiv.org/pdf/2109.05257", mode="bytes")
    assert urls == ["https://arxiv.org/pdf/2109.05257"]


def test_native_pdf_payload(store, monkeypatch):
    from synovate.cli import probe_pdf

    current = Store(
        Settings(store.root, {"GEMINI_API_KEY": "synthetic", "SYNOVATE_GEMINI_FREE_CONFIRMED": "true"})
    )
    raw, _ = probe_pdf()

    def request(req):
        import base64

        assert req.headers["x-goog-api-key"] == "synthetic"
        body = json.loads(req.content)
        data = body["contents"][0]["parts"][1]["inlineData"]
        assert data["mimeType"] == "application/pdf" and base64.b64decode(data["data"]) == raw
        return httpx.Response(
            200, json={"candidates": [{"content": {"parts": [{"text": '{"label":"CEDAR"}'}]}}]}
        )

    models = Models(current, Transport(httpx.Client(transport=httpx.MockTransport(request))))
    assert models.direct(run_id(current), "pdf", Probe, "Read diagram", "pdf", raw, smoke=True) == {
        "label": "CEDAR"
    }


def test_failed_operation_does_not_open_a_cross_evaluation_circuit(store):
    run = run_id(store)
    def fail(*_):
        raise ProviderError("temporary_service", retry=True)
    with pytest.raises(Blocked):
        dispatch(Gateway(store), run, fail)
    assert dispatch(Gateway(store), run, lambda *_: ("ok", 0), operation="next") == "ok"


@pytest.mark.parametrize("failure", ["temporary_service", "quota", "transport_timeout", "http_403"])
def test_gemini_tries_both_standbys_without_waiting(store, monkeypatch, failure):
    now = 1730000000
    monkeypatch.setattr("synovate.gateway.time.time", lambda: now)
    run = run_id(store)
    attempts = []
    keys = [("primary", "first"), ("standby1", "second"), ("standby2", "third")]
    gateway = Gateway(store)
    gateway.cooldown("gemini", 600)

    def send(secret, _):
        attempts.append(secret)
        if secret != "third":
            code = failure if secret == "first" else "invalid_credential"
            raise ProviderError(code, retry=True, switch=True, delay=10, cost=0)
        return "ok", 0

    assert dispatch(gateway, run, send, route="gemini", credentials=keys) == "ok"
    assert attempts == ["first", "second", "third"]


def test_gemini_third_failure_exhausts_operation_without_a_futile_wait(store):
    gateway = Gateway(store)
    run = run_id(store)
    used = []

    def unavailable(secret, _):
        used.append(secret)
        raise ProviderError("quota", delay=120, cost=0)

    credentials = [("primary", "one"), ("backup1", "two"), ("backup2", "three")]
    with pytest.raises(Blocked, match="Gemini request failed") as error:
        dispatch(gateway, run, unavailable, route="gemini", credentials=credentials)
    assert error.value.status == "failed"
    assert used == ["one", "two", "three"]
    with pytest.raises(Blocked, match="cooling down") as blocked:
        dispatch(gateway, run, unavailable, route="gemini", credentials=credentials, operation="next")
    assert blocked.value.status == "waiting_retry" and blocked.value.retry_at > 0


def test_invalid_requests_do_not_trip_shared_gemini_circuit(store):
    run = run_id(store)

    def reject(*_):
        raise ProviderError("invalid_response_schema", cost=0)

    for i in range(3):
        with pytest.raises(Blocked, match="invalid_response_schema"):
            dispatch(Gateway(store), run, reject, route="gemini", operation=f"reading:{i}")
    assert dispatch(Gateway(store), run, lambda *_: ("ok", 0), route="gemini", operation="intake") == "ok"


def test_old_availability_failures_do_not_block_current_gemini_failover(store, monkeypatch):

    now = 1730000000
    monkeypatch.setattr("synovate.gateway.time.time", lambda: now)
    gateway = Gateway(store)
    run = run_id(store)

    def unavailable(*_):
        raise ProviderError("temporary_service", cost=0)

    for index in range(2):
        with pytest.raises(Blocked, match="Gemini request failed"):
            dispatch(gateway, run, unavailable, route="gemini", operation=f"old:{index}")
        now += 31
    now += 601
    with pytest.raises(Blocked, match="Gemini request failed"):
        dispatch(gateway, run, unavailable, route="gemini", operation="recent")
    now += 31
    assert dispatch(gateway, run, lambda *_: ("ok", 0), route="gemini", operation="recovery") == "ok"


def test_uncapped_key_can_generate_without_metadata_preflight(store):
    store = Store(Settings(store.root, {"OPENROUTER_API_KEY": "synthetic"}))
    methods = []
    def request(req):
        methods.append(req.method)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"label":"ok"}'}}],
                                        "usage": {"cost": 0.001}})
    model = Models(store, Transport(httpx.Client(transport=httpx.MockTransport(request))))
    assert model.reason(run_id(store), "smoke", Probe, "Synthetic", {}, smoke=True) == {"label": "ok"}
    assert methods == ["POST"]


def test_spending_opt_out_leaves_key_limit_enforcement_to_openrouter(tmp_path):
    store = Store(Settings(tmp_path, {
        "OPENROUTER_API_KEY": "synthetic", "SYNOVATE_ENFORCE_SPENDING_LIMITS": "false",
    }))

    def request(req):
        assert req.method == "POST"
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=(
            'data: {"id":"gen-fixture","choices":[{"delta":{"content":"{\\"label\\":\\"ok\\"}"},'
            '"finish_reason":"stop"}],"usage":{"cost":0.001}}\n\ndata: [DONE]\n\n'
        ).encode())

    with httpx.Client(transport=httpx.MockTransport(request)) as client:
        model = Models(store, Transport(client))
        assert model.reason(run_id(store), "smoke", Probe, "Synthetic", {}, smoke=True) == {"label": "ok"}


def test_smoke_usage_is_recorded_without_a_separate_spending_pool(store):
    for suffix in ("a", "b"):
        assert dispatch(Gateway(store), run_id(store, suffix), lambda *_: ("ok", 80_000),
                        charge=1, smoke=True) == "ok"
    with store.db() as db:
        assert db.execute("SELECT SUM(charge) FROM attempts WHERE smoke=1").fetchone()[0] == 160_000


def test_gemini_unknown_tier_is_metered_before_generation(store, monkeypatch):
    from synovate.domain import Probe

    settings = Settings(store.root, {"GEMINI_API_KEY": "synthetic-only"})
    store = Store(settings)
    run = run_id(store)
    methods = []
    monkeypatch.setattr("synovate.gateway.Gateway.pace", lambda *_: None)

    def response(request):
        methods.append(request.url.path.rsplit(":", 1)[-1])
        if request.url.path.endswith(":countTokens"):
            return httpx.Response(200, json={"totalTokens": 1000})
        with store.db() as db:
            row = db.execute("SELECT charge, smoke FROM attempts WHERE kind='paid'").fetchone()
        assert row and row["smoke"]
        return httpx.Response(
            200, json={"candidates": [{"content": {"parts": [{"text": '{"label":"CEDAR"}'}]}}]}
        )

    model = Models(store, Transport(httpx.Client(transport=httpx.MockTransport(response))))
    value = model.direct(run, "probe", Probe, "Synthetic prompt", "text", "Sample", smoke=True)
    assert value == {"label": "CEDAR"}
    assert methods == ["generateContent"]
    with store.db() as db:
        assert db.execute("SELECT state FROM attempts WHERE kind='paid'").fetchone()[0] == "unreported"
