import asyncio
import logging

import httpx

from demo.chat import build_messages
from demo.config import Config, Lane
from demo.documents import Document

log = logging.getLogger(__name__)

WARMUP_QUESTION = "Hi"


async def warm_documents(client: httpx.AsyncClient, config: Config, documents: dict[str, Document], status: dict[str, str]):
    """Compute every document once on the cached lanes so the first live question hits the cache.

    Failed documents are retried every warmup_retry_interval seconds until they succeed, so the
    app can start before vLLM has finished loading its model.
    """
    cached_lanes = [lane for lane in config.lanes if lane.role == "cached"]
    pending = list(documents.values())
    while True:
        pending = [d for d in pending if not await warm_document(client, config, cached_lanes, d, status)]
        if not pending:
            return
        await asyncio.sleep(config.warmup_retry_interval)


async def warm_document(
    client: httpx.AsyncClient, config: Config, cached_lanes: list[Lane], document: Document, status: dict[str, str]
) -> bool:
    try:
        for lane in cached_lanes:
            headers = {"Authorization": f"Bearer {lane.api_key}"} if lane.api_key else {}
            body = {
                "model": lane.model,
                "messages": build_messages(document, [], WARMUP_QUESTION, "en"),
                "max_tokens": 1,
                "temperature": config.temperature,
                **config.extra_body,
            }
            r = await client.post(
                f"{lane.base_url.rstrip('/')}/chat/completions",
                json=body,
                headers=headers,
                timeout=config.warmup_timeout,
            )
            r.raise_for_status()
    except httpx.HTTPError as error:
        log.warning("warmup failed for document %s, retrying in %g s: %s", document.id, config.warmup_retry_interval, error)
        status[document.id] = "failed"
        return False
    status[document.id] = "ready"
    return True
