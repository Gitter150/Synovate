import json
import re
from collections import Counter

from .storage import digest

WORDS = re.compile(r"[a-z][a-z0-9_-]{2,}")
COMMON = set("the and that this with from will using use can are was for has have into their how explain".split())


def terms(text):
    return set(WORDS.findall(text.casefold())) - COMMON


def payload_bytes(record):
    return len(json.dumps(record, ensure_ascii=False).encode())


def record_batches(records, max_bytes=96_000, *, max_records=None):
    """Batch complete records; every record appears exactly once, without a first-N cut."""
    batch, size = [], 0
    for row in records:
        length = payload_bytes(row)
        if batch and (size + length > max_bytes or max_records is not None and len(batch) >= max_records):
            yield batch
            batch, size = [], 0
        batch.append(row)
        size += length
    if batch:
        yield batch


def evidence_packet(records, queries, max_bytes, *, priority=(), max_records=None):
    """Select whole records and expose omissions separately from evidence."""
    vocab = [terms(q) for q in queries if q]
    important = set(priority)
    ranked = []
    weights = Counter(term for query in vocab for term in query)
    for item in records:
        words = terms(" ".join(str(item.get(key, "")) for key in ("passage", "text", "locator")))
        matches = [sum(weights[term] for term in query & words) for query in vocab]
        score = max(matches, default=0) + sum(bool(count) for count in matches)
        ranked.append((item, score))
    ranked.sort(key=lambda pair: (
        pair[0]["id"] not in important, pair[0].get("access") == "metadata_only", -pair[1], pair[0]["id"]
    ))
    selected = []
    omitted = []
    used = 0
    for item, _ in ranked:
        length = payload_bytes(item) + 2
        if used + length > max_bytes or (max_records is not None and len(selected) >= max_records):
            omitted.append(item["id"])
            continue
        selected.append(item)
        used += length
    return selected, {
        "available": len(records),
        "selected": [item["id"] for item in selected],
        "omitted": omitted,
        "complete": not omitted,
        "sha256": digest(json.dumps(selected, ensure_ascii=False, sort_keys=True).encode()),
    }
