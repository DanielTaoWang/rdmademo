import asyncio
import json
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass

import httpx

from demo.config import Config, Lane
from demo.documents import Document

Emit = Callable[[dict], Awaitable[None]]


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str


def build_messages(document: Document, history: list[Turn], question: str) -> list[dict]:
    # The document must stay the first, byte-identical message, and past turns must be
    # re-sent exactly as before: the KV cache only reuses an identical prefix.
    messages = [{"role": "system", "content": document.text}]
    for turn in history:
        messages.append({"role": "user", "content": user_message(document, turn.question)})
        messages.append({"role": "assistant", "content": turn.answer})
    messages.append({"role": "user", "content": user_message(document, question)})
    return messages


# The UI language switch only changes the page; the answer follows the question's own language.
LANGUAGE_INSTRUCTION = "Answer in the same language as the question. If it is in Chinese, use Traditional Chinese."


def user_message(document: Document, question: str) -> str:
    # Instructions live after the document, never before it, so the document stays the
    # cached prefix, and changing a document's answer style needs no new warmup.
    instructions = [LANGUAGE_INSTRUCTION, document.answer_style]
    return f"{question}\n\n" + "\n".join(filter(None, instructions))


class CacheResetError(Exception):
    pass


def endpoint_root(lane: Lane) -> str:
    """The server root of a lane's OpenAI-compatible base URL (".../v1" -> "...")."""
    base = lane.base_url.rstrip("/")
    return base.removesuffix("/v1")


async def reset_prefix_cache(client: httpx.AsyncClient, config: Config, lane: Lane):
    """Clear the endpoint's GPU prefix cache and its connector's CPU tier, keeping storage tiers.

    With lane.keep_cpu_cache, clear only the GPU, so the answer comes from CPU RAM.
    With lane.lmcache_url, then clear that LMCache server's L1 too (see clear_lmcache_l1).

    vLLM serves this only with VLLM_SERVER_DEV_MODE=1, and answers {"success": false}
    while blocks are still held (running requests, in-flight offload writes); retry then.
    """
    headers = {"Authorization": f"Bearer {lane.api_key}"} if lane.api_key else {}
    deadline = time.monotonic() + config.cache_reset_timeout
    while True:
        try:
            r = await client.post(
                f"{endpoint_root(lane)}/reset_prefix_cache",
                params={"reset_external": "false" if lane.keep_cpu_cache else "true"},
                headers=headers,
            )
        except httpx.HTTPError as error:
            raise CacheResetError(f"reset_prefix_cache failed: {error or type(error).__name__}") from error
        if r.status_code != 200:
            raise CacheResetError(f"reset_prefix_cache returned HTTP {r.status_code}")
        if r.json().get("success"):
            break
        if time.monotonic() >= deadline:
            raise CacheResetError(f"reset_prefix_cache still busy after {config.cache_reset_timeout:g} s")
        await asyncio.sleep(0.1)
    if lane.lmcache_url and not lane.keep_cpu_cache:
        await clear_lmcache_l1(client, lane)


async def clear_lmcache_l1(client: httpx.AsyncClient, lane: Lane):
    """Clear the LMCache MP server's L1 (CPU RAM), keeping its L2 (remote SSD or RAM).

    Without this, nothing shows that vLLM's reset reaches LMCache's L1, and a question could be
    served from the LLM server's own RAM. The clear is forced: call it only while no request is running.
    """
    try:
        r = await client.post(f"{lane.lmcache_url.rstrip('/')}/cache/clear")
    except httpx.HTTPError as error:
        raise CacheResetError(f"LMCache L1 clear failed: {error or type(error).__name__}") from error
    if r.status_code != 200:
        raise CacheResetError(f"LMCache L1 clear returned HTTP {r.status_code}")


async def stream_lane(client: httpx.AsyncClient, config: Config, lane: Lane, messages: list[dict], emit: Emit):
    body = {
        "model": lane.model,
        "messages": messages,
        "stream": True,
        "temperature": config.temperature,
        **config.extra_body,
    }
    if lane.random_cache_salt:
        body["cache_salt"] = secrets.token_urlsafe(32)
    headers = {"Authorization": f"Bearer {lane.api_key}"} if lane.api_key else {}
    started = time.perf_counter()
    first_token = True
    async with client.stream("POST", f"{lane.base_url.rstrip('/')}/chat/completions", json=body, headers=headers) as r:
        if r.status_code != 200:
            message = error_message(await r.aread())
            code = "context_length" if "context length" in message.lower() else "endpoint_error"
            await emit({"type": "error", "code": code, "message": message})
            return
        async for line in r.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            chunk = json.loads(data)
            if "error" in chunk:
                await emit({"type": "error", "code": "endpoint_error", "message": error_message(data.encode())})
                return
            choices = chunk.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta", {})
            # vLLM's reasoning parser names the field reasoning_content or reasoning, by version.
            pieces = [
                ("reasoning", delta.get("reasoning_content") or delta.get("reasoning")),
                ("content", delta.get("content")),
            ]
            for kind, text in pieces:
                if not text:
                    continue
                if first_token:
                    first_token = False
                    await emit({"type": "ttft", "seconds": time.perf_counter() - started})
                await emit({"type": kind, "text": text})
    await emit({"type": "done"})


def error_message(body: bytes) -> str:
    """The message of an OpenAI-style error body, or the raw body."""
    try:
        error = json.loads(body)
        error = error.get("error", error)
        return str(error.get("message") or error) if isinstance(error, dict) else str(error)
    except ValueError:
        return body.decode(errors="replace")


async def stream_lanes(
    client: httpx.AsyncClient,
    config: Config,
    messages_by_lane: dict[str, list[dict]],
    unavailable: dict[str, str] | None = None,
) -> AsyncIterator[dict]:
    """Run every lane concurrently and yield their events interleaved as they arrive.

    Lanes in `unavailable` (lane id -> error code) are not contacted and report that error at
    once: a machine that is down would otherwise hold every reset for its connect timeout.
    """
    unavailable = unavailable or {}
    queue: asyncio.Queue[dict | None] = asyncio.Queue()

    # Every reset finishes before any lane asks: on a shared endpoint, a reset cannot
    # succeed while another lane's request is running.
    to_reset = [lane for lane in config.lanes if lane.reset_prefix_cache and lane.id not in unavailable]
    outcomes = await asyncio.gather(
        *(reset_prefix_cache(client, config, lane) for lane in to_reset), return_exceptions=True
    )
    reset_errors = {lane.id: o for lane, o in zip(to_reset, outcomes) if isinstance(o, BaseException)}

    async def run(lane: Lane):
        async def emit(event: dict):
            await queue.put({"lane": lane.id, **event})

        if lane.id in unavailable:
            await emit({"type": "error", "code": unavailable[lane.id], "message": f"lane {unavailable[lane.id]}"})
            await queue.put(None)
            return
        if lane.id in reset_errors:
            error = reset_errors[lane.id]
            code = "unreachable" if isinstance(error.__cause__, (httpx.ConnectError, httpx.ConnectTimeout)) else "cache_reset_failed"
            await emit({"type": "error", "code": code, "message": str(error)})
            await queue.put(None)
            return
        try:
            await stream_lane(client, config, lane, messages_by_lane[lane.id], emit)
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            await emit({"type": "error", "code": "unreachable", "message": str(error) or "endpoint unreachable"})
        except Exception as error:  # e.g. HTTP or JSON errors: report them so the lane never hangs
            await emit({"type": "error", "code": "endpoint_error", "message": str(error) or type(error).__name__})
        finally:
            await queue.put(None)

    tasks = [asyncio.create_task(run(lane)) for lane in config.lanes]
    try:
        remaining = len(tasks)
        while remaining:
            event = await queue.get()
            if event is None:
                remaining -= 1
            else:
                yield event
    finally:
        for task in tasks:
            task.cancel()
