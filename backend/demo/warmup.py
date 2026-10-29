import logging

import httpx

from demo.chat import build_messages
from demo.config import Config
from demo.documents import Document

log = logging.getLogger(__name__)

WARMUP_QUESTION = "Hi"


async def warm_documents(client: httpx.AsyncClient, config: Config, documents: dict[str, Document], status: dict[str, str]):
    """Compute every document once on the cached lanes so the first live question hits the cache."""
    cached_lanes = [lane for lane in config.lanes if lane.role == "cached"]
    for document in documents.values():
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
            log.warning("warmup failed for document %s: %s", document.id, error)
            status[document.id] = "failed"
        else:
            status[document.id] = "ready"
