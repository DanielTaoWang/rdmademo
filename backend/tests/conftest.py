import json
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
import yaml

from demo.app import create_app
from demo.config import Config
from mock_endpoint import create_mock_app


@contextmanager
def serve(app):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=5)


DOC_TEXT = "The quick brown fox. " * 50


def write_document(root: Path, doc_id: str, text: str = DOC_TEXT, questions=None, **meta_extra):
    folder = root / doc_id
    folder.mkdir(parents=True)
    (folder / "document.md").write_text(text, encoding="utf-8")
    meta = {
        "title": {"zh": f"{doc_id} 中文標題", "en": f"{doc_id} English title"},
        "questions": questions
        or [{"zh": "這篇在講什麼?", "en": "What is this about?"}],
        **meta_extra,
    }
    (folder / "meta.yaml").write_text(yaml.safe_dump(meta, allow_unicode=True), encoding="utf-8")


class Stack:
    """A running backend wired to two running mock endpoints."""

    def __init__(self, base_url, cached, uncached):
        self.base_url = base_url
        self.cached = cached
        self.uncached = uncached

    def chat(self, **body):
        body.setdefault("document_id", "doc1")
        body.setdefault("history", {})
        with httpx.stream("POST", f"{self.base_url}/api/chat", json=body, timeout=30) as r:
            if r.status_code != 200:
                r.read()
                return r, []
            events = [json.loads(line[5:]) for line in r.iter_lines() if line.startswith("data:")]
        return r, events

    def wait_ready(self, doc_id="doc1", timeout=10, until=("ready", "failed")):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            docs = httpx.get(f"{self.base_url}/api/documents").json()
            status = {d["id"]: d["status"] for d in docs}
            if status.get(doc_id) in until:
                return status[doc_id]
            time.sleep(0.02)
        raise TimeoutError(doc_id)


def lane_config(lane_id, default_role, url, **extra):
    lane = {
        "id": lane_id,
        "role": default_role,
        "title": {"zh": f"{lane_id} 欄", "en": f"{lane_id} lane"},
        "base_url": url,
        "model": "mock-model",
        "api_key": "secret-key",
        **extra,
    }
    # monitor_url "self": the lane's own mock also plays the machine's hardware monitor.
    if lane.get("hardware", {}).get("monitor_url") == "self":
        lane["hardware"] = {**lane["hardware"], "monitor_url": url.removesuffix("/v1")}
    # lmcache_url "self": the lane's own mock also plays its LMCache server.
    if lane.get("lmcache_url") == "self":
        lane["lmcache_url"] = url.removesuffix("/v1")
    return lane


@pytest.fixture
def documents_dir(tmp_path):
    root = tmp_path / "documents"
    write_document(root, "doc1")
    return root


@pytest.fixture
def make_stack(documents_dir):
    """Start mocks + backend. Usage: with make_stack(cached={...}, uncached={...}) as stack."""

    @contextmanager
    def _make(
        cached=None, uncached=None, config_extra=None, cached_url=None, uncached_url=None, wait=True, lane_extra=None
    ):
        cached_app = create_mock_app(**{"ttft": 0.05, **(cached or {})})
        uncached_app = create_mock_app(**{"ttft": 0.3, **(uncached or {})})
        lane_extra = lane_extra or {}
        with serve(cached_app) as cu, serve(uncached_app) as uu:
            config = Config.from_dict(
                {
                    "documents_dir": str(documents_dir),
                    "lanes": [
                        lane_config("cached", "cached", (cached_url or cu) + "/v1", **lane_extra.get("cached", {})),
                        lane_config(
                            "uncached", "uncached", (uncached_url or uu) + "/v1", **lane_extra.get("uncached", {})
                        ),
                    ],
                    **(config_extra or {}),
                }
            )
            with serve(create_app(config)) as backend:
                stack = Stack(backend, cached_app, uncached_app)
                if wait:
                    stack.wait_ready()
                yield stack

    return _make


def lane_text(events, lane, kind="content"):
    return "".join(e["text"] for e in events if e["lane"] == lane and e["type"] == kind)


def chat_requests(mock_app):
    """Chat requests a mock received, excluding warmup (max_tokens == 1)."""
    return [r for r in mock_app.state.requests if r.get("max_tokens") != 1]
