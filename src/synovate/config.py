import ast
import json
import os
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path

from dotenv import dotenv_values

MAX_UPLOAD = 8 * 1024 * 1024
MAX_MODEL_BYTES = 12 * 1024 * 1024
MAX_TEXT = 32_000
MAX_PAGES = 3
VERSION = "3"
WORKFLOW_REVISION = sha256(b"\0".join(
    Path(__file__).with_name(name).read_bytes()
    for name in (
        "assessment.py", "domain.py", "evidence.py", "gateway.py", "intake.py", "models.py",
        "guidance.py", "planning.py", "reader.py", "research.py", "rubric.json", "storage.py", "transport.py",
        "workflow.py",
    )
)).hexdigest()


def policy_digest(paths):
    """Cache identity for executable policy; comments, formatting and docstrings do not count."""
    class WithoutDocstrings(ast.NodeTransformer):
        def generic_visit(self, node):
            node = super().generic_visit(node)
            body = getattr(node, "body", None)
            if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(
                body[0].value, ast.Constant
            ) and isinstance(body[0].value.value, str):
                node.body = body[1:]
            return node
    records = []
    for path in paths:
        raw = path.read_text(encoding="utf-8")
        records.append(ast.dump(WithoutDocstrings().visit(ast.parse(raw))) if path.suffix == ".py"
                       else json.dumps(json.loads(raw), sort_keys=True))
    return sha256("\0".join(records).encode()).hexdigest()


ASSESSMENT_POLICY = policy_digest([Path(__file__).with_name(name) for name in (
    "assessment.py", "domain.py", "evidence.py", "intake.py", "models.py", "planning.py",
    "reader.py", "rubric.json", "workflow.py",
)])


class Blocked(Exception):
    def __init__(self, message: str, status: str = "failed", retry_at: float = 0, *, code=""):
        super().__init__(message)
        self.status = status
        self.retry_at = retry_at
        self.code = code


@dataclass(frozen=True)
class Settings:
    root: Path
    values: dict[str, str] = field(repr=False)

    @classmethod
    def load(cls):
        local = dotenv_values(Path.cwd() / ".env", interpolate=False)
        local_policy = dotenv_values(Path.cwd() / ".env.local", interpolate=False)
        override = {
            key: local_policy[key] for key in ("SYNOVATE_GEMINI_FREE_CONFIRMED",)
            if key in local_policy
        }
        values = {**local, **override, **os.environ}
        return cls(Path(values.get("SYNOVATE_DATA_DIR", "data")).resolve(), values)

    def get(self, name, default=""):
        return (self.values.get(name) or default).strip()

    @property
    def paid_fallback_enabled(self):
        return self.get("SYNOVATE_PAID_FALLBACK_ENABLED", "true").lower() != "false"

    @property
    def worker_concurrency(self):
        try:
            value = int(self.get("SYNOVATE_WORKER_CONCURRENCY", "2"))
        except ValueError:
            value = 2
        return max(1, min(4, value))

    @property
    def gemini(self):
        return self.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

    @property
    def router(self):
        return self.get("OPENROUTER_MODEL", "deepseek/deepseek-v4.1-flash-1017")

    @property
    def provider(self):
        return self.get("SYNOVATE_OPENROUTER_PROVIDER", "deepinfra/fp8")

    @property
    def routing(self):
        # A preferred provider is a preference, not a single point of failure.
        return {"order": [self.provider], "allow_fallbacks": True,
                "require_parameters": True, "zdr": True}

    def credentials(self, service):
        names = {
            "gemini": [
                "GEMINI_API_KEY",
                "GEMINI_BACKUP_API_KEY",
                "GEMINI_BACKUP_API_KEY_1",
                "GEMINI_BACKUP_API_KEY_2",
            ],
            "openalex": ["OPENALEX_API_KEY_1", "OPENALEX_API_KEY_2", "OPENALEX_API_KEY_3"],
        }[service]
        if (
            service == "gemini"
            and self.get("GEMINI_CREDENTIAL_FAILOVER_ENABLED", "true").lower() != "true"
        ):
            names = names[:1]
        seen = set()
        credentials = []
        for name in names:
            secret = self.get(name)
            if secret and secret not in seen:
                seen.add(secret)
                credentials.append((name, secret))
        return credentials

    def snapshot(self):
        return dict(
            version=VERSION,
            workflow_sha256=WORKFLOW_REVISION,
            assessment_policy_sha256=ASSESSMENT_POLICY,
            gemini=self.gemini,
            router=self.router,
            provider=self.provider,
            routing=self.routing,
            paid_fallback=self.paid_fallback_enabled,
            gemini_free_confirmed=self.get("SYNOVATE_GEMINI_FREE_CONFIRMED").lower() == "true",
            rubric="2",
            research_mode=self.get("SYNOVATE_RESEARCH_MODE", "hybrid"),
        )
