import logging

import httpx

from conftest import DOC_TEXT, chat_requests


def warmup_requests(mock_app):
    return [r for r in mock_app.state.requests if r.get("max_tokens") == 1]


def test_documents_become_ready_after_warmup_on_the_cached_lane_only(make_stack):
    with make_stack() as stack:
        assert stack.wait_ready("doc1") == "ready"

    [warmup] = warmup_requests(stack.cached)
    assert warmup["messages"][0] == {"role": "system", "content": DOC_TEXT}
    assert warmup_requests(stack.uncached) == []
    assert stack.uncached.state.requests == []


def test_warmup_uses_the_same_system_message_as_questions(make_stack):
    with make_stack() as stack:
        stack.chat(question="Q", language="zh")

    [warmup] = warmup_requests(stack.cached)
    [request] = chat_requests(stack.cached)
    assert warmup["messages"][0] == request["messages"][0]


def test_failed_warmup_marks_the_document_failed(make_stack, caplog):
    with caplog.at_level(logging.WARNING):
        with make_stack(cached={"fail_status": 500}) as stack:
            assert stack.wait_ready("doc1") == "failed"

    assert any("doc1" in r.getMessage() for r in caplog.records)


def test_questions_are_rejected_until_the_document_is_ready(make_stack):
    with make_stack(cached={"hang_marker": "quick brown fox"}, wait=False) as stack:
        docs = httpx.get(f"{stack.base_url}/api/documents").json()
        r, _ = stack.chat(question="Q")

    assert docs[0]["status"] == "warming"
    assert r.status_code == 409
