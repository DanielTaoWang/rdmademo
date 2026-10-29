import json
import time

import httpx

from conftest import DOC_TEXT, chat_requests


def test_each_lane_sends_its_own_history_after_the_document(make_stack):
    history = {
        "cached": [{"question": "Q1", "language": "en", "answer": "cached answer 1"}],
        "uncached": [{"question": "Q1", "language": "en", "answer": "uncached answer 1"}],
    }
    with make_stack() as stack:
        stack.chat(question="Q2", history=history)

    for mock, answer in ((stack.cached, "cached answer 1"), (stack.uncached, "uncached answer 1")):
        [request] = chat_requests(mock)
        roles = [m["role"] for m in request["messages"]]
        assert roles == ["system", "user", "assistant", "user"]
        assert request["messages"][0]["content"] == DOC_TEXT
        assert request["messages"][1]["content"].startswith("Q1")
        assert request["messages"][2]["content"] == answer
        assert request["messages"][3]["content"].startswith("Q2")


def test_closing_the_stream_cancels_upstream_requests(make_stack):
    with make_stack(cached={"ttft": 0.05, "tokens_per_s": 5}, uncached={"ttft": 5}) as stack:
        body = {"document_id": "doc1", "language": "en", "question": "Q", "history": {}}
        with httpx.stream("POST", f"{stack.base_url}/api/chat", json=body, timeout=30) as r:
            for line in r.iter_lines():
                if line.startswith("data:") and json.loads(line[5:])["type"] == "content":
                    break

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and (stack.cached.state.cancelled < 1 or stack.uncached.state.cancelled < 1):
            time.sleep(0.05)

    assert stack.cached.state.cancelled == 1
    assert stack.uncached.state.cancelled == 1
