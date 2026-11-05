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


def test_a_failed_warmup_is_retried_until_the_endpoint_answers(make_stack):
    # vLLM takes minutes to load its model, so the app may come up first.
    with make_stack(cached={"fail_first": 2}, config_extra={"warmup_retry_interval": 0.1}, wait=False) as stack:
        assert stack.wait_ready("doc1") == "failed"
        assert stack.wait_ready("doc1", until=("ready",)) == "ready"

    assert len(warmup_requests(stack.cached)) == 3


def test_questions_are_rejected_until_the_document_is_ready(make_stack):
    with make_stack(cached={"hang_marker": "quick brown fox"}, wait=False) as stack:
        docs = httpx.get(f"{stack.base_url}/api/documents").json()
        r, _ = stack.chat(question="Q")

    assert docs[0]["status"] == "warming"
    assert r.status_code == 409


def test_a_hung_warmup_times_out_and_does_not_block_later_documents(make_stack, documents_dir):
    import shutil

    shutil.rmtree(documents_dir / "doc1")
    from conftest import write_document

    write_document(documents_dir, "a-hangs", text="HANG-FOREVER")
    write_document(documents_dir, "doc1")
    with make_stack(cached={"hang_marker": "HANG-FOREVER"}, config_extra={"warmup_timeout": 0.5}) as stack:
        assert stack.wait_ready("a-hangs") == "failed"
        assert stack.wait_ready("doc1") == "ready"
