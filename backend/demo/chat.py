import asyncio
import json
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
    language: str
    answer: str


def build_messages(document: Document, history: list[Turn], question: str, language: str) -> list[dict]:
    # The document must stay the first, byte-identical message, and past turns must be
    # re-sent exactly as before: the KV cache only reuses an identical prefix.
    messages = [{"role": "system", "content": document.text}]
    for turn in history:
        messages.append({"role": "user", "content": user_message(turn.question, turn.language)})
        messages.append({"role": "assistant", "content": turn.answer})
    messages.append({"role": "user", "content": user_message(question, language)})
    return messages


LANGUAGE_INSTRUCTIONS = {
    "zh": "請用繁體中文回答。",
    "en": "Please answer in English.",
}


def user_message(question: str, language: str) -> str:
    # The answer-language instruction lives after the document, never before it, so both
    # UI languages share the same cached prefix.
    return f"{question}\n\n{LANGUAGE_INSTRUCTIONS[language]}"


async def stream_lane(client: httpx.AsyncClient, config: Config, lane: Lane, messages: list[dict], emit: Emit):
    body = {
        "model": lane.model,
        "messages": messages,
        "stream": True,
        "temperature": config.temperature,
        **config.extra_body,
    }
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
    client: httpx.AsyncClient, config: Config, messages_by_lane: dict[str, list[dict]]
) -> AsyncIterator[dict]:
    """Run every lane concurrently and yield their events interleaved as they arrive."""
    queue: asyncio.Queue[dict | None] = asyncio.Queue()

    async def run(lane: Lane):
        async def emit(event: dict):
            await queue.put({"lane": lane.id, **event})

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
