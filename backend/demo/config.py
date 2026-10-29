from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Lane:
    id: str
    role: str  # "cached" | "uncached"
    title: dict[str, str]
    base_url: str
    model: str
    api_key: str = ""


@dataclass(frozen=True)
class Config:
    documents_dir: Path
    lanes: list[Lane]
    temperature: float = 0
    # Passed through verbatim on every request, e.g. thinking controls the model accepts.
    extra_body: dict[str, Any] = field(default_factory=dict)
    # Seconds of endpoint silence before a document's warmup counts as failed.
    warmup_timeout: float = 300

    @classmethod
    def from_dict(cls, data: dict, base_dir: Path = Path(".")) -> "Config":
        return cls(
            documents_dir=base_dir / data["documents_dir"],
            lanes=[Lane(**lane) for lane in data["lanes"]],
            temperature=data.get("temperature", 0),
            extra_body=data.get("extra_body") or {},
            warmup_timeout=data.get("warmup_timeout", 300),
        )


def load_config(path: Path) -> Config:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Config.from_dict(data, base_dir=path.parent)
