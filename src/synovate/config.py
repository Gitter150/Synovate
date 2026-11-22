import os
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path

from dotenv import dotenv_values

CEILINGS = dict(EVALUATION=500_000, DAY=1_000_000, PILOT_TOTAL=2_000_000, REQUEST=100_000)
MAX_UPLOAD = 8 * 1024 * 1024
MAX_MODEL_BYTES = 12 * 1024 * 1024
MAX_TEXT = 32_000
MAX_PAGES = 3
VERSION = "2"
WORKFLOW_REVISION = sha256(b"\0".join(
    Path(__file__).with_name(name).read_bytes()
    for name in (
        "assessment.py", "domain.py", "evidence.py", "gateway.py", "intake.py", "models.py",
        "reader.py", "research.py", "rubric.json", "storage.py", "transport.py", "workflow.py",
    )
)).hexdigest()


class Blocked(Exception):
    def __init__(self, message: str, status: str = "failed", retry_at: float = 0):
        super().__init__(message)
        self.status = status
        self.retry_at = retry_at


@dataclass(frozen=True)
class Settings:
    root: Path
    values: dict[str, str] = field(repr=False)
    limits: dict[str, int] = field(default_factory=lambda: CEILINGS.copy())
    conflicts: tuple[str, ...] = ()

    @classmethod
    def load(cls):
        local = dotenv_values(Path.cwd() / ".env", interpolate=False)
        values = {**local, **os.environ}
        limits = CEILINGS.copy()
        conflicts = []
        for name, ceiling in CEILINGS.items():
            variable = f"SYNOVATE_MAX_COST_USD_PER_{name}"
            for source in (local, os.environ):
                if variable not in source:
                    continue
                try:
                    amount = Decimal(source[variable])
                    if not amount.is_finite() or not 0 <= amount <= Decimal(ceiling) / 1_000_000:
                        raise ValueError
                    limits[name] = min(limits[name], int(amount * 1_000_000))
                except (TypeError, ValueError, InvalidOperation):
                    if variable not in conflicts:
                        conflicts.append(variable)
        return cls(
            Path(values.get("SYNOVATE_DATA_DIR", "data")).resolve(), values, limits, tuple(conflicts)
        )

    def get(self, name, default=""):
        return (self.values.get(name) or default).strip()

    @property
    def gemini(self):
        return self.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

    @property
    def router(self):
        return self.get("OPENROUTER_MODEL", "deepseek/deepseek-v4.1-flash-1017")

    @property
    def provider(self):
        return self.get("SYNOVATE_OPENROUTER_PROVIDER", "deepinfra/fp8")

    def credentials(self, service):
        names = {
            "gemini": ["GEMINI_API_KEY", "GEMINI_BACKUP_API_KEY_1", "GEMINI_BACKUP_API_KEY_2"],
            "openalex": ["OPENALEX_API_KEY_1", "OPENALEX_API_KEY_2", "OPENALEX_API_KEY_3"],
        }[service]
        if (
            service == "gemini"
            and self.get("GEMINI_CREDENTIAL_FAILOVER_ENABLED", "true").lower() != "true"
        ):
            names = names[:1]
        return [(name, self.get(name)) for name in names if self.get(name)]

    def snapshot(self):
        return dict(
            version=VERSION,
            workflow_sha256=WORKFLOW_REVISION,
            gemini=self.gemini,
            router=self.router,
            provider=self.provider,
            limits=self.limits,
            rubric="1",
            research_mode=self.get("SYNOVATE_RESEARCH_MODE", "hybrid"),
        )
