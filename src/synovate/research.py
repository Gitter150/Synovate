import base64
import re
import time
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

import httpx
from defusedxml.ElementTree import fromstring

from .config import Blocked
from .gateway import Gateway, ProviderError
from .reader import REPOSITORY_MANIFESTS
from .storage import digest

SEMANTIC_FILTERS = frozenset(
    """
author.id authorships.author.id institution.id authorships.institutions.id
authorships.institutions.lineage institutions.lineage primary_location.source.id funders.id
publication_year type language is_oa open_access.is_oa primary_location.license
has_abstract has_fulltext is_retracted
""".split()
)
PAGE_SIZE = 20
OH_SEARCH = 1000
OH_PDF = 10_000
DOI = re.compile(r"10\.\d{4,9}/[^\s]+", re.I)
ARXIV = re.compile(r"(\d{4}\.\d{4,5})(?:v\d+)?")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
REPO_LINK = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.I)


def public_citation_queries(text):
    arxiv = list(dict.fromkeys(re.findall(
        r"(?:https://(?:www\.)?arxiv\.org/(?:abs|html|pdf)/|\barxiv:\s*)"
        r"(\d{4}\.\d{4,5})(?:v\d+)?", text, re.I
    )))[:3]
    dois = re.findall(r"https://doi\.org/(10\.\d{4,9}/[A-Za-z0-9._/-]+)", text, re.I)
    queries = [{"source": "arxiv-id", "terms": ",".join(arxiv)}] if arxiv else []
    if dois:
        queries.append({"source": "crossref-id", "terms": dois[0].rstrip(".")})
    return queries
OPENALEX_PDF = re.compile(r"https://content\.openalex\.org/works/W\d+\.pdf")
ACL_ID = r"(?:[A-Z]\d{2}-\d{3,5}|\d{4}\.[a-z0-9-]+\.\d+)"
ACL_PDF = re.compile(rf"https://aclanthology\.org/{ACL_ID}(?:v\d+)?\.pdf")
ACL_ATTACHMENT = re.compile(
    rf"https://aclanthology\.org/(?:attachments/|(?:anthology-files/){{1,2}}attachments/[a-z0-9-]+/)"
    rf"({ACL_ID})\.[A-Za-z0-9_.-]+\.pdf"
)


class SupplementLinks(HTMLParser):
    def __init__(self, landing, paper_id):
        super().__init__()
        self.landing, self.paper_id = landing, paper_id
        self.links = []

    def handle_starttag(self, tag, attributes):
        href = dict(attributes).get("href")
        if tag == "a" and href:
            url = urljoin(self.landing, href)
            match = ACL_ATTACHMENT.fullmatch(url)
            if match and match[1] == self.paper_id and url not in self.links:
                self.links.append(url)


def public_paper_pdf(url):
    url = https(url)
    parts = urlsplit(url)
    path = parts.path
    if parts.hostname == "arxiv.org":
        match = re.fullmatch(r"/(?:abs|pdf)/(\d{4}\.\d{4,5}(?:v\d+)?)(?:\.pdf)?", path)
        if match:
            return f"https://arxiv.org/pdf/{match[1]}"
    if parts.hostname in ("aclanthology.org", "www.aclanthology.org"):
        match = re.fullmatch(rf"/({ACL_ID}(?:v\d+)?)(?:\.pdf|/)?", path)
        if match:
            return f"https://aclanthology.org/{match[1]}.pdf"
    if parts.hostname == "doi.org":
        match = re.fullmatch(rf"/10\.18653/v1/({ACL_ID})", path)
        if match:
            return f"https://aclanthology.org/{match[1]}.pdf"
    if path.lower().endswith(".pdf"):
        return url
    return ""


def https(value):
    if not isinstance(value, str) or not value.startswith("https://"):
        return ""
    try:
        url = urlsplit(value)
        if not url.username and not url.password and url.hostname and url.port in (None, 443):
            return value
    except ValueError:
        pass
    return ""


def openalex_params(*, search=None, exact=None, semantic=None, filters=None, size=10):
    pairs = {
        k: v
        for k, v in {"search": search, "search.exact": exact, "search.semantic": semantic}.items()
        if v is not None
    }
    if len(pairs) != 1 or not 1 <= size <= (50 if semantic is not None else 100):
        raise ValueError("OpenAlex requires one search method and a supported page size.")
    if not next(iter(pairs.values())).strip() or len(next(iter(pairs.values()))) > 2000:
        raise ValueError("OpenAlex search terms must be 1–2000 characters.")
    if filters:
        if semantic is not None and filters.keys() - SEMANTIC_FILTERS:
            raise ValueError("Unsupported OpenAlex semantic filter.")
        if any("," in value for value in filters.values()):
            raise ValueError("Unexpected OpenAlex filter delimiter.")
        pairs["filter"] = ",".join(f"{key}:{value}" for key, value in filters.items())
    return {**pairs, "per_page": size}


def abstract(index):
    return " ".join(
        word
        for _, word in sorted(
            (position, word) for word, positions in (index or {}).items() for position in positions
        )
    )


def identity(doi, identifier, url, title):
    d = DOI.search(doi or "")
    a = ARXIV.search(url or "") if "arxiv.org/" in (url or "") else None
    if d and d[0].lower().startswith("10.48550/arxiv."):
        a = ARXIV.search(d[0])
    keys = ([f"doi:{d[0].lower()}"] if d else []) + ([f"arxiv:{a[1]}"] if a else [])
    return keys or [identifier or "title:" + " ".join(re.findall(r"\w+", title.lower()))]


def paper(
    title,
    *,
    url="",
    doi="",
    identifier="",
    text="",
    year=None,
    pdf="",
    scholar="",
    version="",
    archive="",
    versions=(),
):
    title = " ".join((title or "").split())[:400]
    if not title:
        return None
    record = dict(
        title=title,
        url=https(url),
        keys=identity(doi, identifier, url, title),
        doi=doi or "",
        text=" ".join((text or "").split())[:14000],
        year=year,
        pdf=https(pdf),
        archive=https(archive),
        scholar=scholar,
        version=version,
        kind="paper",
    )
    if versions:
        record["versions"] = list(versions)
    return record


def normalize(source, payload):
    works = []
    if source in ("semantic", "openalex"):
        for row in payload.get("results", []):
            loc = row.get("primary_location") or {}
            oa = row.get("best_oa_location") or {}
            oa_page = public_paper_pdf((row.get("open_access") or {}).get("oa_url") or "")
            raw_locations = [
                (oa.get("pdf_url"), oa.get("landing_page_url"), oa.get("version")),
                (loc.get("pdf_url"), loc.get("landing_page_url"), loc.get("version")),
                *((item.get("pdf_url"), item.get("landing_page_url"), item.get("version"))
                  for item in (row.get("locations") or []) if item),
                (oa_page, (row.get("open_access") or {}).get("oa_url"), oa.get("version") or loc.get("version")),
            ]
            by_pdf = {}
            for raw_pdf, landing, ver in raw_locations:
                pdf_url = https(raw_pdf) if raw_pdf else ""
                if not pdf_url:
                    continue
                landing_url = https(landing) if landing else ""
                if pdf_url not in by_pdf:
                    by_pdf[pdf_url] = {
                        "url": landing_url or pdf_url,
                        "pdf": pdf_url,
                        "version": ver or "",
                        "text": "",
                    }
                else:
                    if not by_pdf[pdf_url]["version"] and ver:
                        by_pdf[pdf_url]["version"] = ver
                    if by_pdf[pdf_url]["url"] == pdf_url and landing_url:
                        by_pdf[pdf_url]["url"] = landing_url
            pdf_candidates = list(by_pdf.values())
            primary_meta = pdf_candidates[0] if pdf_candidates else {}
            primary_pdf = primary_meta.get("pdf", "")
            alt_versions = pdf_candidates[1:]
            works.append(
                paper(
                    row.get("title"),
                    url=row.get("doi") or loc.get("landing_page_url") or row.get("id"),
                    doi=row.get("doi"),
                    identifier=row.get("id"),
                    year=row.get("publication_year"),
                    text=abstract(row.get("abstract_inverted_index")),
                    pdf=primary_pdf,
                    version=primary_meta.get("version", ""),
                    archive=(row.get("content_urls") or {}).get("pdf"),
                    versions=alt_versions,
                )
            )
    elif source in ("scholar", "related"):
        for row in payload.get("data", payload.get("recommendedPapers", [])):
            ids = row.get("externalIds") or {}
            url = f"https://arxiv.org/abs/{ids['ArXiv']}" if ids.get("ArXiv") else row.get("url")
            works.append(
                paper(
                    row.get("title"),
                    url=url,
                    doi=ids.get("DOI"),
                    identifier=row.get("paperId"),
                    text=row.get("abstract"),
                    year=row.get("year"),
                    pdf=(row.get("openAccessPdf") or {}).get("url"),
                    scholar=row.get("paperId"),
                )
            )
    elif source == "crossref":
        for row in payload.get("message", {}).get("items", []):
            works.append(
                paper(
                    (row.get("title") or [""])[0],
                    url=row.get("URL"),
                    doi=row.get("DOI"),
                    text=re.sub("<[^>]*>", " ", row.get("abstract") or ""),
                )
            )
    elif source == "arxiv":
        ns = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
        for row in fromstring(payload).findall("a:entry", ns):
            url = (row.findtext("a:id", "", ns)).replace("http://", "https://", 1)
            arxiv_id = url.rsplit("/", 1)[-1]
            works.append(
                paper(
                    row.findtext("a:title", "", ns),
                    url=url,
                    identifier=arxiv_id,
                    doi=row.findtext("x:doi", "", ns),
                    text=row.findtext("a:summary", "", ns),
                    year=row.findtext("a:published", "", ns)[:4],
                    version=arxiv_id,
                    pdf=f"https://arxiv.org/pdf/{arxiv_id}" if ARXIV.fullmatch(arxiv_id) else "",
                )
            )
    elif source == "github":
        for row in payload.get("items", []):
            name = row.get("full_name") or ""
            if REPO.fullmatch(name) and not row.get("private") and row.get("visibility", "public") == "public":
                works.append(
                    dict(
                        title=name,
                        keys=[f"github:{name.lower()}"],
                        url=f"https://github.com/{name}",
                        kind="repo",
                        text=(row.get("description") or "")[:1500],
                        year=None,
                        doi="",
                        scholar="",
                        pdf="",
                        version="",
                        branch=row.get("default_branch"),
                    )
                )
    return [item for item in works if item]


class Research:
    def __init__(self, store, transport):
        self.store = store
        self.settings = store.settings
        self.transport = transport
        self.gateway = Gateway(store)

    def search(self, run, source, terms, purpose="discovery"):
        terms = " ".join(terms.split())
        key = "search:" + digest(f"{purpose}:{source}:{terms.casefold()}".encode())[:20]
        cached = self.store.result(run, key)
        if cached is not None and (cached.get("status") == "success" or not self.store.retry_cycle(run)):
            return cached
        try:
            found = self._search(run, key, source, terms, purpose != "discovery")
            record = {
                **found,
                "id": key,
                "source": source,
                "terms": terms,
                "purpose": purpose,
                "status": "success",
                "at": time.time(),
            }
        except (Blocked, ValueError) as error:
            if isinstance(error, Blocked) and error.status == "cancelled":
                raise
            record = dict(
                id=key,
                source=source,
                terms=terms,
                purpose=purpose,
                status="failed",
                error=str(error),
                works=[],
                truncated=False,
                at=time.time(),
            )
            if (isinstance(error, Blocked) and purpose == "discovery"
                    and error.status == "waiting_retry" and error.retry_at and error.retry_at > time.time()):
                return {**record, "retry_at": error.retry_at}
        self.store.save(run, key, record)
        return record

    def _search(self, run, key, source, terms, counter):
        route, kind, spacing, charge = source, "source", 0, 0
        credentials = [("public", "")]
        params = {}
        mode = "json"
        fields = "paperId,title,abstract,url,year,externalIds,openAccessPdf"
        email = self.settings.get("RESEARCH_CONTACT_EMAIL")
        if source in ("semantic", "openalex"):
            url = "https://api.openalex.org/works"
            params = openalex_params(
                semantic=terms if source == "semantic" else None,
                search=terms if source == "openalex" else None,
                size=PAGE_SIZE,
            )
            route, kind, spacing, charge = "openalex", "allowance", 1, OH_SEARCH
            credentials = self.settings.credentials(route) or credentials
        elif source in ("scholar", "related"):
            if not self.settings.get("SEMANTIC_SCHOLAR_API_KEY"):
                raise Blocked("Semantic Scholar credential is missing.")
            route, spacing = "scholar", 1
            credentials = [("SEMANTIC_SCHOLAR_API_KEY", self.settings.get("SEMANTIC_SCHOLAR_API_KEY"))]
            if source == "related":
                if not re.fullmatch(r"[0-9a-f]{40}", terms):
                    raise ValueError("Invalid Semantic Scholar seed.")
                url = f"https://api.semanticscholar.org/recommendations/v1/papers/forpaper/{terms}"
                params = {"from": "all-cs", "limit": 25, "fields": fields}
            else:
                url = "https://api.semanticscholar.org/graph/v1/paper/search"
                params = {"query": terms[:300], "limit": PAGE_SIZE, "fields": fields}
        elif source == "arxiv-id":
            ids = terms.split(",")
            if not 1 <= len(ids) <= 3 or not all(ARXIV.fullmatch(item) for item in ids):
                raise ValueError("Invalid arXiv citation identity.")
            url, spacing, mode, route = "https://export.arxiv.org/api/query", 3, "bytes", "arxiv"
            params = {"id_list": terms, "max_results": len(ids)}
        elif source == "arxiv":
            url, spacing, mode = "https://export.arxiv.org/api/query", 3, "bytes"
            keywords = re.findall(r"[A-Za-z0-9-]+", terms)[:4]
            if not keywords:
                raise ValueError("arXiv needs searchable terms.")
            params = {
                "search_query": " AND ".join(f"(ti:{word} OR abs:{word})" for word in keywords),
                "max_results": PAGE_SIZE,
            }
        elif source == "github":
            url, spacing = "https://api.github.com/search/repositories", 2
            credentials = [("GITHUB_TOKEN", self.settings.get("GITHUB_TOKEN"))]
            clean = " ".join(re.findall(r"[\w.-]+", terms)[:8])
            if not clean:
                raise ValueError("GitHub needs searchable terms.")
            params = {"q": f"{clean} in:name,description,readme", "per_page": PAGE_SIZE}
        elif source == "github-id":
            if not REPO.fullmatch(terms) or any(part in (".", "..") for part in terms.split("/")):
                raise ValueError("Invalid GitHub repository identity.")
            url, spacing, route = f"https://api.github.com/repos/{terms}", 2, "github"
            credentials = [("GITHUB_TOKEN", self.settings.get("GITHUB_TOKEN"))]
        elif source == "crossref-id":
            if not re.fullmatch(r"10\.\d{4,9}/[A-Za-z0-9._/-]+", terms):
                raise ValueError("Invalid DOI citation identity.")
            url, spacing, route = f"https://api.crossref.org/works/{quote(terms, safe='')}", 1, "crossref"
        elif source == "crossref":
            url, spacing = "https://api.crossref.org/works", 1
            params = {"query.bibliographic": terms[:300], "rows": PAGE_SIZE}
            if email:
                params["mailto"] = email
        else:
            raise ValueError("Unknown research connector.")

        def send(secret, repair):
            request_params = dict(params)
            headers = {"User-Agent": "Synovate/0.1"}
            if route == "scholar":
                headers["x-api-key"] = secret
            elif route == "github" and secret:
                headers["Authorization"] = f"Bearer {secret}"
            elif route == "openalex" and secret:
                headers["Authorization"] = f"Bearer {secret}"
            if len(str(httpx.URL(url, params=request_params)).encode()) > 8000:
                raise ProviderError("query_size")
            payload = self.transport.call("GET", url, mode=mode, params=request_params, headers=headers)
            try:
                if source in ("arxiv", "arxiv-id"):
                    if fromstring(payload).tag != "{http://www.w3.org/2005/Atom}feed":
                        raise ValueError("Invalid arXiv search envelope.")
                elif source not in ("github-id", "crossref-id"):
                    rows = (
                        payload.get("message", {}).get("items") if source == "crossref" else
                        payload.get("recommendedPapers", payload.get("data")) if source == "related" else
                        payload.get({"semantic": "results", "openalex": "results", "scholar": "data",
                                     "github": "items"}[source])
                    )
                    if not isinstance(rows, list):
                        raise ValueError("Invalid search result envelope.")
                works = (
                    normalize("github", {"items": [payload]})
                    if source == "github-id"
                    else normalize("crossref", {"message": {"items": [payload["message"]]}})
                    if source == "crossref-id"
                    else normalize("arxiv", payload)
                    if source == "arxiv-id"
                    else normalize(source, payload)
                )
            except (TypeError, ValueError, SyntaxError, AttributeError, KeyError):
                raise ProviderError("invalid_source_payload", retry=True) from None
            limit = 25 if source == "related" else PAGE_SIZE
            incomplete = len(works) >= limit or (
                isinstance(payload, dict)
                and bool(payload.get("incomplete_results") or payload.get("next"))
            )
            submitted = {name: value for name, value in params.items() if name != "mailto"}
            return dict(works=works[:limit], truncated=incomplete, submitted=submitted), None

        return self.gateway.run(
            run,
            key + ":response",
            route=route,
            kind=kind,
            credentials=credentials,
            send=send,
            spacing=spacing,
            charge=charge,
            counter=counter,
        )

    def readme(self, run, work, counter=False):
        name = work["title"]
        if not REPO.fullmatch(name) or any(part in (".", "..") for part in name.split("/")):
            return work
        key = f"repo:{name.lower()}"
        try:

            def send(secret, repair):
                headers = {"Authorization": f"Bearer {secret}"} if secret else {}
                api = f"https://api.github.com/repos/{name}"
                branch = work.get("branch") or "HEAD"
                commit = self.transport.call(
                    "GET", f"{api}/commits/{quote(branch, safe='')}", headers=headers
                )
                revision = commit.get("sha", "")
                if not re.fullmatch("[a-f0-9]{40}", revision):
                    raise ProviderError("unresolved_commit")
                return revision, None

            credentials = [("GITHUB_TOKEN", self.settings.get("GITHUB_TOKEN"))]
            revision = self.gateway.run(
                run,
                key + ":commit",
                route="github",
                kind="source",
                credentials=credentials,
                send=send,
                spacing=2,
                counter=counter,
            )

            def read(secret, repair):
                headers = {"Authorization": f"Bearer {secret}"} if secret else {}
                data = self.transport.call(
                    "GET",
                    f"https://api.github.com/repos/{name}/readme",
                    headers=headers,
                    params={"ref": revision},
                    limit=150_000,
                )
                try:
                    text = base64.b64decode(data.get("content", "")).decode("utf-8", "replace")
                except ValueError:
                    raise ProviderError("invalid_readme") from None
                path = data.get("path", "")
                if not text.strip() or not re.fullmatch(r"[\w./ -]{1,160}", path):
                    raise ProviderError("invalid_readme")
                return dict(text=text, path=path), None

            result = self.gateway.run(
                run,
                key + ":readme",
                route="github",
                kind="source",
                credentials=credentials,
                send=read,
                spacing=2,
                counter=counter,
            )
            # Use a bounded excerpt and disclose unread lines.
            lines = result["text"].splitlines()
            excerpt = "\n".join(lines[:120])[:9500]
            return {
                **work,
                "readme": excerpt,
                "version": revision,
                "path": result["path"],
                "readme_lines": excerpt.count("\n") + 1,
                "total_lines": len(lines),
                "evidence_url": f"https://github.com/{name}/blob/{revision}/{quote(result['path'])}",
            }
        except Blocked as error:
            if error.status == "cancelled":
                raise
            return {**work, "acquisition_error": str(error)}

    def inspect_repository(self, run, work, terms):
        name, revision = work["title"], work.get("version", "")
        if not REPO.fullmatch(name) or not re.fullmatch(r"[a-f0-9]{40}", revision):
            return work
        base = f"https://api.github.com/repos/{name}/git"
        credentials = [("GITHUB_TOKEN", self.settings.get("GITHUB_TOKEN"))]
        key = f"repo:{name.lower()}:{revision}"

        def headers(secret):
            return {"Authorization": f"Bearer {secret}"} if secret else {}

        def tree(secret, repair):
            result = self.transport.call(
                "GET",
                f"{base}/trees/{revision}",
                headers=headers(secret),
                params={"recursive": 1},
                limit=380_000,
            )
            tree = [
                item
                for item in result.get("tree", [])
                if item.get("type") == "blob"
                and 0 < item.get("size", 0) <= 36_000
                and re.fullmatch(r"[a-f0-9]{40}", item.get("sha", ""))
                and re.fullmatch(r"[\w./ -]{1,180}", item.get("path", ""))
            ]
            return {"entries": tree, "truncated": bool(result.get("truncated"))}, None

        try:
            manifest = self.gateway.run(
                run,
                key + ":tree",
                route="github",
                kind="source",
                credentials=credentials,
                send=tree,
                spacing=2,
            )
        except Blocked as error:
            if error.status == "cancelled":
                raise
            return {**work, "file_inspection_error": str(error)}
        keywords = {
            token for token in re.findall(r"[a-z0-9]+", " ".join(terms).lower()) if len(token) > 3
        }
        extensions = {".py", ".js", ".ts", ".rs", ".java", ".go", ".c", ".cpp", ".rb", ".sql"}
        docs = []
        source = []
        for item in manifest["entries"]:
            path = item["path"].lower()
            filename = path.rsplit("/", 1)[-1]
            if filename in REPOSITORY_MANIFESTS:
                docs.append(item)
            suffix = "." + filename.rsplit(".", 1)[-1]
            if suffix in extensions and not set(path.split("/")) & {"vendor", "dist", "node_modules"}:
                source.append(item)
        source.sort(
            key=lambda item: (
                -len(keywords.intersection(re.findall(r"[a-z0-9]+", item["path"].lower()))),
                item["path"].count("/"),
                item["path"],
            )
        )
        files = []
        for item in docs[:1] + source[:1]:
            sha = item["sha"]

            def blob(secret, repair):
                result = self.transport.call(
                    "GET", f"{base}/blobs/{sha}", headers=headers(secret), limit=60_000
                )
                content = result.get("content", "")
                try:
                    body = base64.b64decode(content).decode("utf-8")
                except (TypeError, ValueError):
                    raise ProviderError("unsupported_repository_blob") from None
                if "\0" in body or result.get("sha") != sha:
                    raise ProviderError("unsupported_repository_blob")
                return body[:2200], None

            try:
                excerpt = self.gateway.run(
                    run,
                    key + ":" + sha,
                    route="github",
                    kind="source",
                    credentials=credentials,
                    send=blob,
                    spacing=2,
                )
            except Blocked as error:
                if error.status == "cancelled":
                    raise
                continue
            files.append(
                dict(
                    path=item["path"],
                    sha=sha,
                    excerpt=excerpt,
                    locator=f"lines 1–{excerpt.count(chr(10)) + 1}",
                    url=f"https://github.com/{name}/blob/{revision}/{quote(item['path'])}",
                )
            )
        return {**work, "files": files, "tree_truncated": manifest["truncated"]}

    def resolve_pdf(self, run, work):
        links = [work.get("pdf"), work["url"], work.get("doi")]
        for version in work.get("versions", []):
            links.extend((version.get("pdf"), version.get("url")))
        public = list(dict.fromkeys(filter(None, map(public_paper_pdf, links))))
        if (
            not public
            and self.settings.get("RESEARCH_CONTACT_EMAIL")
            and DOI.fullmatch(work.get("doi", "").removeprefix("https://doi.org/"))
        ):
            doi = work["doi"].removeprefix("https://doi.org/")
            key = "unpaywall:" + digest(doi.encode())[:20]

            def lookup(secret, repair):
                found = self.transport.call(
                    "GET",
                    f"https://api.unpaywall.org/v2/{quote(doi, safe='/')}",
                    params={"email": self.settings.get("RESEARCH_CONTACT_EMAIL")},
                )
                return https((found.get("best_oa_location") or {}).get("url_for_pdf")), None

            try:
                link = self.gateway.run(
                    run,
                    key,
                    route="unpaywall",
                    kind="source",
                    credentials=[("public", "")],
                    send=lookup,
                    spacing=1,
                )
                if match := public_paper_pdf(link):
                    public.append(match)
            except Blocked as error:
                if error.status == "cancelled":
                    raise
        archive = work.get("archive", "")
        if OPENALEX_PDF.fullmatch(archive):
            public.append(archive)
        return public[:5]

    def find_supplement(self, run, url):
        match = re.fullmatch(rf"https://aclanthology\.org/({ACL_ID})(?:v\d+)?\.pdf", url)
        if not match:
            return ""
        paper_id = match[1]
        landing = f"https://aclanthology.org/{paper_id}/"

        def inspect(secret, repair):
            page = self.transport.call("GET", landing, mode="bytes", limit=450_000)
            parser = SupplementLinks(landing, paper_id)
            parser.feed(page.decode("utf-8", errors="replace"))
            return next(iter(parser.links), ""), None

        return self.gateway.run(
            run,
            f"acl-supplement:v2:{paper_id}",
            route="acl-content",
            kind="source",
            credentials=[("public", "")],
            send=inspect,
            spacing=1,
        )

    def fetch_pdf(self, run, url, file):
        from .storage import atomic

        archive = bool(OPENALEX_PDF.fullmatch(url))
        anthology = bool(ACL_PDF.fullmatch(url) or ACL_ATTACHMENT.fullmatch(url))
        if not (archive or anthology or public_paper_pdf(url)):
            raise Blocked("The source did not provide a supported HTTPS PDF location.")
        key = "pdf:" + digest(url.encode())[:20]

        def send(secret, repair):
            headers = {}
            if archive:
                headers = {"Authorization": f"Bearer {secret}"}
            payload = self.transport.call(
                "GET", url, mode="bytes", limit=16 * 1024 * 1024, headers=headers, public_pdf=True
            )
            if not payload.startswith(b"%PDF-"):
                raise ProviderError("unexpected_paper_format")
            atomic(file, payload)
            return digest(payload), None

        checksum = self.gateway.run(
            run,
            key,
            route="openalex" if archive else "acl-content" if anthology else "arxiv-content",
            kind="allowance" if archive else "source",
            credentials=self.settings.credentials("openalex") if archive else [("public", "")],
            send=send,
            spacing=3,
            charge=OH_PDF if archive else 0,
        )
        if not file.exists() or digest(file.read_bytes()) != checksum:
            raise Blocked("The saved paper failed its integrity check.")
        return checksum


def fuse(attempts, run, limit=35):
    clusters = {}
    exact = {"arxiv-id", "crossref-id", "github-id"}
    cited_attempts = {attempt["id"] for attempt in attempts if attempt.get("source") in exact}

    def enrich(item, work):
        for field in ("doi", "pdf", "scholar", "url", "archive", "year", "branch"):
            if not item.get(field) and work.get(field):
                item[field] = work[field]
        if len(work["text"]) > len(item["text"]):
            item["text"] = work["text"]
            item["abstract_url"] = work.get("abstract_url") or work["url"]

    def add_version(item, candidate):
        version = {
            **{k: v for k, v in candidate.items() if k not in ("url", "version", "pdf", "text") and v},
            **{field: candidate.get(field, "") for field in ("url", "version", "pdf", "text")},
        }
        if not any(version.values()):
            return
        for existing in item["versions"]:
            if (existing.get("pdf") == version.get("pdf")
                    and existing.get("url") == version.get("url")
                    and existing.get("version") == version.get("version")
                    and existing.get("text") == version.get("text")):
                return
            if version.get("pdf") and existing.get("pdf") == version.get("pdf"):
                if not existing.get("version") and version.get("version"):
                    existing["version"] = version["version"]
                if not existing.get("text") and version.get("text"):
                    existing["text"] = version["text"]
                if existing.get("url") == existing.get("pdf") and version.get("url"):
                    existing["url"] = version["url"]
                return
        item["versions"].append(version)

    for attempt in attempts:
        for rank, work in enumerate(attempt["works"], 1):
            matches = [
                key for key, cluster in clusters.items() if set(work["keys"]) & set(cluster["keys"])
            ]
            target = matches[0] if matches else work["keys"][0]
            if target not in clusters:
                clusters[target] = {**work, "provenance": [], "versions": [], "rank_score": 0}
            item = clusters[target]
            for other in matches[1:]:
                merged = clusters.pop(other)
                item["keys"] = sorted(set(item["keys"] + merged["keys"]))
                item["provenance"].extend(merged["provenance"])
                for version in merged["versions"]:
                    add_version(item, version)
                enrich(item, merged)
            item["provenance"].append({"attempt": attempt["id"], "rank": rank})
            add_version(item, {field: work.get(field, "") for field in ("url", "version", "pdf", "text")})
            for extra in work.get("versions", []):
                add_version(item, extra)
            item["keys"] = sorted(set(item["keys"] + work["keys"]))
            enrich(item, work)
    ranks = {}
    for key, item in clusters.items():
        best = {}
        for row in item["provenance"]:
            attempt, rank = row["attempt"], row["rank"]
            best[attempt] = min(rank, best.get(attempt, rank))
        item["provenance"] = [{"attempt": attempt, "rank": rank} for attempt, rank in best.items()]
        ranks[key] = sum(1 / (60 + rank) for rank in best.values()) + bool(cited_attempts.intersection(best))
    selected = sorted(clusters, key=lambda key: (-ranks[key], key))
    works = [
        {
            **clusters[key],
            "id": f"{run}:W{digest(key.encode())[:10]}",
            "rank_score": round(ranks[key], 5),
        }
        for key in selected[:limit]
    ]
    return works, len(selected)
