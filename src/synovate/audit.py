"""Bounded public-source contract check, independent of evaluation quality."""

import portalocker

from .config import Blocked
from .gateway import Gateway, ProviderError, utc_day
from .research import Research
from .storage import digest
from .transport import Transport

DOI = "10.1145/3534678.3539339"
ARXIV = "2206.13167"
TERMS = "local evaluation time series anomaly detection affiliation metrics"
REPOSITORIES = ("DanielCuevas1208/tiny-anomaly-lab", "ahstat/affiliation-metrics-py", "numenta/NAB")


def source_check(store):
    try:
        with portalocker.Lock(store.root / "worker.lock", timeout=0, fail_when_locked=True):
            return run_check(store)
    except portalocker.exceptions.LockException:
        raise Blocked("Stop the worker before running the one-off source check.") from None


def read_operation(gateway, run, name, callback, route, spacing=1, credentials=None):
    return gateway.run(
        run,
        f"audit:{name}",
        route=route,
        kind="source",
        credentials=credentials or [("public", "")],
        spacing=spacing,
        send=callback,
    )


def run_check(store):
    with store.db() as db:
        if db.execute("SELECT owner FROM queue_slot WHERE id=1").fetchone()[0]:
            raise Blocked("Resolve the active evaluation before running the source check.")
    run = store.submit(
        f"audit:sources:{utc_day()}",
        "source-connectivity-check.txt",
        b"Public scholarly source connectivity check.",
        "txt",
        "",
    )
    with store.db(True) as db:
        db.execute("UPDATE evaluations SET status='running' WHERE id=?", (run,))
        db.execute("UPDATE queue_slot SET owner=? WHERE id=1", (run,))
    result = {}
    transport = Transport()
    research = Research(store, transport)
    gateway = Gateway(store)
    settings = store.settings

    def check(name, task):
        try:
            result[name] = task()
        except (Blocked, ProviderError, KeyError, TypeError) as error:
            result[name] = {
                "status": "unverified",
                "reason": type(error).__name__,
                "detail": str(error)
                if isinstance(error, Blocked)
                else error.code
                if isinstance(error, ProviderError)
                else "Unexpected response shape",
            }

    def lookup_openalex(secret, repair):
        headers = {"Authorization": f"Bearer {secret}"} if secret else {}
        row = transport.call(
            "GET", f"https://api.openalex.org/works/https://doi.org/{DOI}", headers=headers
        )
        return {"status": "success", "identified": row.get("doi", "").lower().endswith(DOI)}, None

    def lookup_scholar(secret, repair):
        row = transport.call(
            "GET",
            f"https://api.semanticscholar.org/graph/v1/paper/ARXIV:{ARXIV}",
            headers={"x-api-key": secret},
            params={"fields": "externalIds"},
        )
        return {
            "status": "success",
            "identified": row.get("externalIds", {}).get("ArXiv") == ARXIV,
        }, None

    def lookup_crossref(secret, repair):
        row = transport.call("GET", f"https://api.crossref.org/works/{DOI}")
        return {"status": "success", "identified": row["message"].get("DOI", "").lower() == DOI}, None

    def lookup_unpaywall(secret, repair):
        email = settings.get("RESEARCH_CONTACT_EMAIL")
        if not email:
            raise ProviderError("contact_email_missing")
        row = transport.call("GET", f"https://api.unpaywall.org/v2/{DOI}", params={"email": email})
        return {
            "status": "success",
            "identified": row.get("doi", "").lower() == DOI,
            "has_access_location": bool(row.get("best_oa_location")),
        }, None

    def search(source, terms):
        attempt = research.search(run, source, terms)
        return {
            **{key: val for key, val in attempt.items() if key != "works"},
            "result_count": len(attempt["works"]),
            "reference_in_page": any(
                DOI in item["doi"].lower() or ARXIV in item["url"] or REPOSITORIES[0] == item["title"]
                for item in attempt["works"]
            ),
        }

    def repo(name):
        work = {"title": name}
        value = research.readme(run, work)
        if value.get("readme"):
            result = {"status": "success", "commit": value["version"], "readme_path": value["path"]}
            if name == REPOSITORIES[0]:
                inspected = research.inspect_repository(run, value, ["chronological scoring"])
                result["files"] = [
                    {"path": item["path"], "blob": item["sha"], "locator": item["locator"]}
                    for item in inspected.get("files", [])
                ]
                if inspected.get("file_inspection_error"):
                    result["file_inspection_error"] = inspected["file_inspection_error"]
            return result
        return {"status": "unverified", "detail": value.get("acquisition_error")}

    def anthology():
        (paper,) = research.resolve_pdf(run, {"url": "https://doi.org/10.18653/v1/2021.naacl-main.58"})
        supplement = research.find_supplement(run, paper)
        result = {"status": "success", "paper": paper, "supplement": supplement}
        if not supplement:
            raise Blocked("The expected public supplementary PDF link was missing.")
        for name, url in (("paper", paper), ("supplement", supplement)):
            file = store.root / "evaluations" / run / "papers" / (digest(url.encode())[:20] + ".pdf")
            result[f"{name}_sha256"] = research.fetch_pdf(run, url, file)
        return result

    try:
        check(
            "openalex_doi",
            lambda: read_operation(
                gateway,
                run,
                "openalex-id",
                lookup_openalex,
                "openalex",
                credentials=settings.credentials("openalex"),
            ),
        )
        if settings.get("SEMANTIC_SCHOLAR_API_KEY"):
            check(
                "semantic_scholar_id",
                lambda: read_operation(
                    gateway,
                    run,
                    "scholar-id",
                    lookup_scholar,
                    "scholar",
                    credentials=[("SEMANTIC_SCHOLAR_API_KEY", settings.get("SEMANTIC_SCHOLAR_API_KEY"))],
                ),
            )
        check(
            "crossref_doi",
            lambda: read_operation(gateway, run, "crossref-id", lookup_crossref, "crossref"),
        )
        check(
            "unpaywall_doi",
            lambda: read_operation(gateway, run, "unpaywall-id", lookup_unpaywall, "unpaywall"),
        )
        for source in ("openalex", "semantic", "scholar", "arxiv", "github"):
            terms = "tiny anomaly lab" if source == "github" else TERMS
            check(f"{source}_discovery", lambda source=source, terms=terms: search(source, terms))
        for name in REPOSITORIES:
            check(name, lambda name=name: repo(name))
        check("acl_anthology", anthology)
    finally:
        store.finish(run, "cancelled")
        transport.client.close()
    return result
