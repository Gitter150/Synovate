import re
import unicodedata

from .config import Blocked

MAX_DISCOVERY_QUERIES = 12
QUERY_LENGTH = 250
PRIVATE = re.compile(
    r"https?://\S+|www\.\S+|\b[\w.+-]+@[\w.-]+\b|\b[A-Z]:\\\S+|"
    r"\b(?:gh[pousr]_|github_pat_|sk-)[\w-]{12,}\b|"
    r"\b(?:\+?\d[ .()-]*){8,}\b|"
    r"\b(?:student(?:\s+(?:name|id))?|enrollment|roll(?:\s+(?:no\.?|number))?|"
    r"author|supervisor|advisor|contact|api[_ -]?key)\s*[:=#]\s*[^\r\n;]+",
    re.I,
)
WORDS = re.compile(r"[^\W_][\w+#.-]*", re.UNICODE)
STOP = set(
    "a an and are as at be by for from has have how in into is it of on or our the their this to use "
    "using was we will with project proposed proposal student system implementation overview".split()
)
FAMILY = {"semantic": "openalex", "openalex": "openalex", "scholar": "scholar",
          "crossref": "crossref", "arxiv": "arxiv"}


def redacted(text):
    return " ".join(PRIVATE.sub(" ", unicodedata.normalize("NFKC", text)).split())


def planning_context(proposal):
    content = proposal["content"]
    fields = {"title": redacted(content["title"]), "summary": redacted(content["summary"])}
    claims = []
    for claim in proposal["evidence"]:
        text = redacted(claim["text"])
        if claim["access"] == "visual_observation":
            details = claim.get("details", {})
            text = " ".join(filter(None, [text, *(redacted(value) for value in
                            details.get("labels", []) + details.get("edges", []))]))
        if text:
            claims.append({**{key: claim.get(key) for key in ("id", "access", "origin", "kind", "locator")},
                           "text": text})
    return {**fields, "claims": claims, "unknowns": [redacted(item) for item in content["unknowns"]]}


def keywords(text, count):
    return list(dict.fromkeys(
        word.strip("-.").casefold() for word in WORDS.findall(text)
        if word.strip("-.").casefold() not in STOP and any(char.isalpha() for char in word)
    ))[:count]


def normalize_query(text, source):
    normalized = unicodedata.normalize("NFKC", text)
    if PRIVATE.search(normalized) or any(char in normalized for char in ("@", "\\", "/")):
        return ""
    terms = " ".join(normalized.replace(":", " ").split())
    if not 1 <= len(terms) <= QUERY_LENGTH or not keywords(terms, 1):
        return ""
    if source in ("arxiv", "github"):
        return " ".join(keywords(terms, 5 if source == "arxiv" else 8))
    return terms


def compile_plan(context, generated, citations, available, repositories=()):
    # Exact identifiers come from intake, and use a different connector contract than keywords.
    chosen = list(citations[:2])
    anchors = {item["id"]: item for item in context["claims"]}
    ranked = sorted(context["claims"], key=lambda item: (
        item["access"] != "verified_passage", item["kind"] not in ("method", "contribution", "diagram"),
    ))
    title = context["title"]
    overview = " ".join(filter(None, [title, context["summary"]]))
    candidates = []
    for query in generated:
        evidence = query.get("evidence")
        source = query["source"]
        if source not in available or (evidence != "overview" and evidence not in anchors):
            continue
        if terms := normalize_query(query["terms"], source):
            candidates.append({"source": source, "terms": terms})

    fallback_parts = [
        " ".join(keywords(title, 3) + keywords(claim["text"], 6)) for claim in ranked[:3]
    ] + [" ".join(keywords(overview, 8))]
    fallback_parts = list(dict.fromkeys(part for part in fallback_parts if part))
    fallback_terms = (fallback_parts or [next((query["terms"] for query in candidates), "")])[0]
    if not candidates and not fallback_terms:
        if chosen:
            return chosen
        if repositories:
            return [{"source": "github-id", "terms": repo} for repo in repositories[:2]]
        raise Blocked("Discovery planning could not identify searchable technical terms.", "needs_input")

    paper = []
    for query in candidates:
        if query["source"] in FAMILY and all(FAMILY[row["source"]] != FAMILY[query["source"]] for row in paper):
            paper.append(query)
    for source in ("crossref", "arxiv"):
        if len(paper) >= 2:
            break
        terms = normalize_query(fallback_parts[min(len(paper), len(fallback_parts) - 1)]
                                if fallback_parts else fallback_terms, source)
        if terms and all(FAMILY[row["source"]] != FAMILY[source] for row in paper):
            paper.append({"source": source, "terms": terms})
    if "scholar" in available and all(FAMILY[row["source"]] != "scholar" for row in paper):
        terms = normalize_query(fallback_parts[0] if fallback_parts else fallback_terms, "scholar")
        if terms:
            paper.append({"source": "scholar", "terms": terms})
    github = next((query for query in candidates if query["source"] == "github"), None)
    if not github and (terms := normalize_query(fallback_terms, "github")):
        github = {"source": "github", "terms": terms}

    # Reserve GitHub alongside distinct paper families before filling the remaining slots.
    ordered = [*paper[:2], *([github] if github else []), *paper[2:], *candidates]
    seen = {(item["source"], item["terms"].casefold()) for item in chosen}
    for query in ordered:
        identity = (query["source"], query["terms"].casefold())
        if identity not in seen:
            seen.add(identity)
            chosen.append(query)
        if len(chosen) == MAX_DISCOVERY_QUERIES:
            break
    return chosen
