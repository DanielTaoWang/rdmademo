import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from typing import Literal

from pydantic import BaseModel

from demo.chat import Turn, build_messages, stream_lanes
from demo.config import Config
from demo.documents import load_documents
from demo.hardware import poll_hardware
from demo.warmup import warm_documents


class HistoryTurn(BaseModel):
    question: str
    language: Literal["zh", "en"]
    answer: str


class ChatRequest(BaseModel):
    document_id: str
    language: Literal["zh", "en"]
    question: str
    # Per lane: that lane's own past turns.
    history: dict[str, list[HistoryTurn]] = {}


def create_app(config: Config, static_dir: Path | None = None) -> FastAPI:
    documents = load_documents(config.documents_dir)
    if config.default_document in documents:
        documents = {config.default_document: documents[config.default_document], **documents}
    status = {doc_id: "warming" for doc_id in documents}
    # Per document, each cached lane's warmup: "warming", "ready", "unreachable" or "failed".
    lane_status = {
        doc_id: {lane.id: "warming" for lane in config.lanes if lane.role == "cached"} for doc_id in documents
    }
    hardware: dict[str, dict] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=5)) as client:
            app.state.client = client
            warmup = asyncio.create_task(warm_documents(client, config, documents, status, lane_status))
            monitor = asyncio.create_task(poll_hardware(client, config, hardware))
            yield
            warmup.cancel()
            monitor.cancel()

    app = FastAPI(lifespan=lifespan)

    @app.get("/api/lanes")
    def lanes():
        return [{"id": lane.id, "role": lane.role, "title": lane.title} for lane in config.lanes]

    @app.get("/api/documents")
    def list_documents():
        return [
            {
                "id": d.id,
                "title": d.title,
                "questions": d.questions,
                "status": status[d.id],
                "lanes": lane_status[d.id],
            }
            for d in documents.values()
        ]

    @app.get("/api/hardware")
    def hardware_readings():
        # Latest reading per lane with hardware settings; a lane appears after its first poll.
        return [hardware[lane.id] for lane in config.lanes if lane.id in hardware]

    @app.post("/api/chat")
    async def chat(request: ChatRequest):
        document = documents.get(request.document_id)
        if document is None:
            raise HTTPException(404, "unknown document")
        if status[document.id] != "ready":
            raise HTTPException(409, "document is not ready")
        messages = {
            lane.id: build_messages(
                document,
                [Turn(**t.model_dump()) for t in request.history.get(lane.id, [])],
                request.question,
                request.language,
            )
            for lane in config.lanes
        }

        # A cached lane that has not warmed this document is down or still loading: skip it.
        unavailable = {
            lane_id: "unreachable" if lane_state == "unreachable" else "not_warmed"
            for lane_id, lane_state in lane_status[document.id].items()
            if lane_state != "ready"
        }

        async def events():
            async for event in stream_lanes(app.state.client, config, messages, unavailable):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream")

    if static_dir is not None:
        # Mounted last so the /api routes take precedence.
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")

    return app
