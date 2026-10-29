from conftest import DOC_TEXT, chat_requests, lane_text


def test_question_streams_answers_from_both_lanes(make_stack):
    with make_stack() as stack:
        r, events = stack.chat(question="What is this about?")

    assert r.status_code == 200
    assert lane_text(events, "cached")
    assert lane_text(events, "uncached")
    assert [e["type"] for e in events if e["lane"] == "cached"][-1] == "done"
    assert [e["type"] for e in events if e["lane"] == "uncached"][-1] == "done"


def test_document_is_system_message_and_question_is_user_message(make_stack):
    with make_stack() as stack:
        stack.chat(question="What is this about?")

    for mock in (stack.cached, stack.uncached):
        [request] = chat_requests(mock)
        assert request["model"] == "mock-model"
        assert request["stream"] is True
        assert request["messages"][0] == {"role": "system", "content": DOC_TEXT}
        assert request["messages"][-1]["role"] == "user"
        assert request["messages"][-1]["content"].startswith("What is this about?")


def test_lanes_stream_independently(make_stack):
    with make_stack(cached={"ttft": 0.05}, uncached={"ttft": 1.0}) as stack:
        _, events = stack.chat(question="Q")

    order = [(e["lane"], e["type"]) for e in events]
    cached_done = order.index(("cached", "done"))
    uncached_first = next(i for i, (lane, t) in enumerate(order) if lane == "uncached" and t == "content")
    assert cached_done < uncached_first


def test_lane_info_does_not_leak_endpoint_or_key(make_stack):
    import httpx

    with make_stack() as stack:
        lanes = httpx.get(f"{stack.base_url}/api/lanes").json()

    assert [l["id"] for l in lanes] == ["cached", "uncached"]
    assert lanes[0]["role"] == "cached"
    assert lanes[0]["title"] == {"zh": "cached 欄", "en": "cached lane"}
    dumped = str(lanes)
    assert "secret-key" not in dumped
    assert "127.0.0.1" not in dumped


def test_ttft_is_measured_per_lane(make_stack):
    with make_stack(cached={"ttft": 0.1}, uncached={"ttft": 0.8}) as stack:
        _, events = stack.chat(question="Q")

    ttft = {e["lane"]: e["seconds"] for e in events if e["type"] == "ttft"}
    # asyncio.sleep can wake ~15 ms early on Windows.
    assert 0.05 <= ttft["cached"] < 0.5
    assert 0.75 <= ttft["uncached"] < 1.2
