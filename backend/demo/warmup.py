import asyncio
import logging

import httpx

from demo.chat import build_messages
from demo.config import Config, Lane
from demo.documents import Document

log = logging.getLogger(__name__)

WARMUP_QUESTION = "Hi"


async def warm_documents(
    client: httpx.AsyncClient,
    config: Config,
    documents: dict[str, Document],
    status: dict[str, str],
    lane_status: dict[str, dict[str, str]],
):
    """Compute every document once on each cached lane so the first live question hits the cache.

    A document is ready once any cached lane has warmed it, so one machine being down does not
    stop the demo. Each failed (document, lane) is retried every warmup_retry_interval seconds
    until it succeeds, so the app can also start before vLLM has finished loading its model.
    """
    cached_lanes = [lane for lane in config.lanes if lane.role == "cached"]
    pending = {doc_id: list(cached_lanes) for doc_id in documents}
    while True:
        for document in documents.values():
            lanes = pending[document.id]
            if not lanes:
                continue
            outcomes = await asyncio.gather(*(warm_lane(client, config, lane, document) for lane in lanes))
            lane_status[document.id].update(zip([lane.id for lane in lanes], outcomes))
            pending[document.id] = [lane for lane, outcome in zip(lanes, outcomes) if outcome != "ready"]
            status[document.id] = document_status(lane_status[document.id].values())
        if not any(pending.values()):
            return
        await asyncio.sleep(config.warmup_retry_interval)


def document_status(lane_statuses) -> str:
    statuses = set(lane_statuses)
    if not statuses or "ready" in statuses:
        return "ready"
    if "warming" in statuses:
        return "warming"
    return "failed"


async def warm_lane(client: httpx.AsyncClient, config: Config, lane: Lane, document: Document) -> str:
    """"ready", "unreachable" (no connection) or "failed" (any other error)."""
    headers = {"Authorization": f"Bearer {lane.api_key}"} if lane.api_key else {}
    body = {
        "model": lane.model,
        "messages": build_messages(document, [], WARMUP_QUESTION, "en"),
        "max_tokens": 1,
        "temperature": config.temperature,
        **config.extra_body,
    }
    try:
        r = await client.post(
            f"{lane.base_url.rstrip('/')}/chat/completions",
            json=body,
            headers=headers,
            timeout=config.warmup_timeout,
        )
        r.raise_for_status()
    except httpx.HTTPError as error:
        log.warning(
            "warmup failed for document %s on lane %s, retrying in %g s: %s",
            document.id,
            lane.id,
            config.warmup_retry_interval,
            error,
        )
        return "unreachable" if isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout)) else "failed"
    return "ready"
