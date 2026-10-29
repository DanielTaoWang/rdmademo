import socket

from conftest import lane_text

CONTEXT_MESSAGE = (
    "This model's maximum context length is 32768 tokens. However, you requested 40000 tokens. "
    "Please reduce the length of the messages or completion."
)


def lane_events(events, lane):
    return [e for e in events if e["lane"] == lane]


def test_endpoint_error_only_affects_its_lane(make_stack):
    with make_stack(uncached={"fail_status": 500}) as stack:
        r, events = stack.chat(question="Q")

    assert r.status_code == 200
    [error] = [e for e in lane_events(events, "uncached") if e["type"] == "error"]
    assert error["code"] == "endpoint_error"
    assert "mock failure" in error["message"]
    assert "done" not in [e["type"] for e in lane_events(events, "uncached")]
    assert lane_text(events, "cached")
    assert lane_events(events, "cached")[-1]["type"] == "done"


def test_unreachable_endpoint_only_affects_its_lane(make_stack):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    closed_port = sock.getsockname()[1]
    sock.close()
    with make_stack(uncached_url=f"http://127.0.0.1:{closed_port}") as stack:
        _, events = stack.chat(question="Q")

    [error] = [e for e in lane_events(events, "uncached") if e["type"] == "error"]
    assert error["code"] == "unreachable"
    assert lane_events(events, "cached")[-1]["type"] == "done"


def test_context_overflow_is_reported_as_its_own_code(make_stack):
    with make_stack(uncached={"fail_status": 400, "fail_message": CONTEXT_MESSAGE}) as stack:
        _, events = stack.chat(question="Q")

    [error] = [e for e in lane_events(events, "uncached") if e["type"] == "error"]
    assert error["code"] == "context_length"


def test_error_chunk_mid_stream_is_reported_as_an_error(make_stack):
    with make_stack(uncached={"error_chunk": "upstream exploded"}) as stack:
        _, events = stack.chat(question="Q")

    types = [e["type"] for e in lane_events(events, "uncached")]
    assert "done" not in types
    [error] = [e for e in lane_events(events, "uncached") if e["type"] == "error"]
    assert "upstream exploded" in error["message"]


def test_malformed_chunk_is_reported_as_an_error(make_stack):
    with make_stack(uncached={"garbage_chunk": True}) as stack:
        _, events = stack.chat(question="Q")

    [error] = [e for e in lane_events(events, "uncached") if e["type"] == "error"]
    assert error["code"] == "endpoint_error"
    assert lane_events(events, "cached")[-1]["type"] == "done"
