from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Hardware:
    # The machine's client-rust monitor, e.g. http://10.204.16.114:3899.
    monitor_url: str
    # Mount point of the filesystem that holds this lane's KV cache.
    ssd_mount: str
    # Shown as is: vLLM reserves its GPU memory at startup, so the figure does not move.
    gpu: dict[str, Any] | None = None


@dataclass(frozen=True)
class Lane:
    id: str
    role: str  # "cached" | "uncached"
    title: dict[str, str]
    base_url: str
    model: str
    api_key: str = ""
    # Clear the endpoint's GPU and CPU cache before every question, so a cached lane has
    # to load from its storage tier instead of answering from GPU memory.
    reset_prefix_cache: bool = False
    # With reset_prefix_cache, clear only the GPU, for an endpoint whose cache under test is CPU RAM.
    keep_cpu_cache: bool = False
    # With reset_prefix_cache, also clear this LMCache server's L1 (CPU RAM) after the GPU,
    # e.g. http://10.204.16.114:8080 (its --http-port), so answers load from LMCache's L2.
    lmcache_url: str = ""
    # Send a fresh cache_salt with every request, so the lane always computes from scratch.
    random_cache_salt: bool = False
    # The lane machine's CPU, memory and cache SSD, shown live on the page.
    hardware: Hardware | None = None


@dataclass(frozen=True)
class Config:
    documents_dir: Path
    lanes: list[Lane]
    temperature: float = 0
    # Passed through verbatim on every request, e.g. thinking controls the model accepts.
    extra_body: dict[str, Any] = field(default_factory=dict)
    # Seconds of endpoint silence before a document's warmup counts as failed.
    warmup_timeout: float = 300
    # Seconds between warmup attempts for a document that failed, e.g. while vLLM is still loading.
    warmup_retry_interval: float = 10
    # Seconds to keep retrying a cache reset the endpoint reports as busy.
    cache_reset_timeout: float = 10
    # Seconds between polls of each lane's hardware monitor.
    hardware_interval: float = 1
    # Document id listed (so selected on page load) and warmed first; others follow by id.
    default_document: str | None = None

    @classmethod
    def from_dict(cls, data: dict, base_dir: Path = Path(".")) -> "Config":
        return cls(
            documents_dir=base_dir / data["documents_dir"],
            lanes=[load_lane(lane) for lane in data["lanes"]],
            temperature=data.get("temperature", 0),
            extra_body=data.get("extra_body") or {},
            warmup_timeout=data.get("warmup_timeout", 300),
            warmup_retry_interval=data.get("warmup_retry_interval", 10),
            cache_reset_timeout=data.get("cache_reset_timeout", 10),
            hardware_interval=data.get("hardware_interval", 1),
            default_document=data.get("default_document"),
        )


def load_lane(data: dict) -> Lane:
    hardware = data.get("hardware")
    return Lane(**{**data, "hardware": Hardware(**hardware) if hardware else None})


def load_config(path: Path) -> Config:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Config.from_dict(data, base_dir=path.parent)
