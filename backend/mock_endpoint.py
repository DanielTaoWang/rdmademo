"""A fake OpenAI-compatible streaming chat endpoint for developing without a GPU.

    uv run python mock_endpoint.py --port 18001 --ttft 0.4
    uv run python mock_endpoint.py --port 18002 --ttft 6 --reasoning
"""

import argparse
import asyncio
import json
import time

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

REASONING = "Let me look through the document for the relevant part before answering."
# client-rust monitor responses, shaped like 10.204.16.114's (see client-rust docs/api.md).
MONITOR = {
    "cpu/dynamic": {"Freq": 889, "Usage": 12.5, "FanRPM": "_null_", "Temp": 38.0,
                    "Unit": {"Freq": "MHz", "Usage": "%", "FanRPM": "RPM", "Temp": "°C"}},
    "mem/dynamic": {"temp": "_null_", "memUsed": 33786044, "Usage": 25.66,
                    "Unit": {"temp": "°C", "memUsed": "KB", "Usage": "%"}},
    "mem": {"Cap": 131655764, "Unit": {"Cap": "KB"}, "Slot": {}},
    "storage": [
        {"Index": 0, "Model": "M.2 (P80) 4TG2-P", "SN": "Y0022406050010001", "FWVer": "E23919",
         "Par": {"TotalCap": 894.253, "NumofPar": 3, "Unit": {"TotalCap": "GiB"}, "ParInfo": [
             {"MountAt": "/boot/efi", "Capacity": 1.05, "Used": 0.006, "Free": 1.042, "Usage": 0.572},
             {"MountAt": "/", "Capacity": 893.201, "Used": 193.308, "Free": 640.124, "Usage": 23.194},
             {"MountAt": "_null_", "Capacity": 0.5, "Used": None, "Free": None, "Usage": None}]}},
        # Formatted whole, without a partition table, like the NVMe-oF remote disk.
        {"Index": 1, "Model": "M.2 (P80) 4TG2-P", "SN": "BCA12212130070001", "FWVer": "E23919",
         "Par": {"TotalCap": 894.253, "NumofPar": 0, "ParInfo": [], "MountAt": "/mnt/remote-bca",
                 "Used": 20.5, "Free": 849.5, "Usage": 2.356,
                 "Unit": {"TotalCap": "GiB", "Used": "GiB", "Free": "GiB", "Usage": "%"}}},
    ],
}

ANSWER = (
    "This is a **mock answer**. The document covers several points:\n\n"
    "- the first point, explained briefly\n"
    "- the second point, with some detail\n"
    "- a closing remark\n\n"
    "That is the short version."
)


def create_mock_app(
    ttft: float = 0.4,
    tokens_per_s: float = 50,
    reasoning: bool = False,
    reasoning_field: str = "reasoning_content",
    fail_status: int | None = None,
    fail_message: str = "mock failure",
    fail_first: int = 0,
    hang_marker: str | None = None,
    error_chunk: str | None = None,
    garbage_chunk: bool = False,
    reset_status: int = 200,
    reset_busy: int = 0,
    reset_delay: float = 0,
    clear_status: int = 200,
) -> FastAPI:
    app = FastAPI()
    app.state.requests = []
    app.state.cancelled = 0
    app.state.monitor_requests = []
    # (perf_counter time, "reset" | "clear" | "chat", query params) for ordering checks.
    app.state.log = []

    # The machine's hardware monitor (client-rust), on the same port for simplicity.
    @app.get("/api/{path:path}")
    async def monitor(path: str):
        app.state.monitor_requests.append(path)
        if path not in MONITOR:
            return JSONResponse({}, status_code=404)
        return MONITOR[path]

    @app.post("/reset_prefix_cache")
    async def reset_prefix_cache(request: Request):
        # Like vLLM's dev-mode route: {"success": false} while blocks are still busy.
        await asyncio.sleep(reset_delay)
        app.state.log.append((time.perf_counter(), "reset", dict(request.query_params)))
        if reset_status != 200:
            return JSONResponse({"detail": "Not Found"}, status_code=reset_status)
        resets = sum(1 for _, kind, _ in app.state.log if kind == "reset")
        return {"success": resets > reset_busy}

    # Like an LMCache MP server's HTTP API: force-clears its L1 (CPU RAM), keeps L2.
    @app.post("/cache/clear")
    async def clear_cache():
        app.state.log.append((time.perf_counter(), "clear", {}))
        if clear_status != 200:
            return JSONResponse({"detail": "unavailable"}, status_code=clear_status)
        return {"status": "ok", "cleared": {"tier": "l1"}}

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        body = await request.json()
        app.state.requests.append(body)
        app.state.log.append((time.perf_counter(), "chat", {}))
        if fail_status:
            return JSONResponse({"error": {"message": fail_message}}, status_code=fail_status)
        # Like an endpoint still loading its model: the first requests fail.
        if len(app.state.requests) <= fail_first:
            return JSONResponse({"error": {"message": "still loading"}}, status_code=503)
        hang = hang_marker is not None and any(hang_marker in str(m.get("content")) for m in body["messages"])
        max_tokens = body.get("max_tokens")
        return StreamingResponse(_stream(app, body["model"], hang, max_tokens), media_type="text/event-stream")

    async def _stream(app, model, hang, max_tokens):
        completed = False
        try:
            await asyncio.sleep(ttft)
            if hang:
                await asyncio.Event().wait()
            if error_chunk:
                yield f"data: {json.dumps({'error': {'message': error_chunk}})}\n\n"
                completed = True
                return
            if garbage_chunk:
                yield "data: not json\n\n"
                completed = True
                return
            pieces = [(reasoning_field, w) for w in _words(REASONING)] if reasoning else []
            pieces += [("content", w) for w in _words(ANSWER)]
            if max_tokens is not None:
                pieces = pieces[:max_tokens]
            for i, (field, text) in enumerate(pieces):
                if i:
                    await asyncio.sleep(1 / tokens_per_s)
                yield _chunk(model, {field: text})
            yield _chunk(model, {}, finish_reason="stop")
            yield "data: [DONE]\n\n"
            completed = True
        finally:
            if not completed:
                app.state.cancelled += 1

    return app


def _words(text):
    parts = text.split(" ")
    return [p if i == len(parts) - 1 else p + " " for i, p in enumerate(parts)]


def _chunk(model, delta, finish_reason=None):
    payload = {
        "id": "mock",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }
    return f"data: {json.dumps(payload)}\n\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18001)
    parser.add_argument("--ttft", type=float, default=0.4, help="seconds before the first token")
    parser.add_argument("--tokens-per-s", type=float, default=50)
    parser.add_argument("--reasoning", action="store_true", help="emit reasoning before the answer")
    parser.add_argument("--fail-status", type=int, help="answer every request with this HTTP status")
    parser.add_argument("--fail-message", default="mock failure")
    parser.add_argument("--hang-marker", help="never answer requests whose messages contain this text")
    args = parser.parse_args()
    app = create_mock_app(
        ttft=args.ttft,
        tokens_per_s=args.tokens_per_s,
        reasoning=args.reasoning,
        fail_status=args.fail_status,
        fail_message=args.fail_message,
        hang_marker=args.hang_marker,
    )
    uvicorn.run(app, host=args.host, port=args.port)
