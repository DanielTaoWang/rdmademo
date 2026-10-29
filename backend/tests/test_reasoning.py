import pytest

from conftest import chat_requests, lane_text


@pytest.mark.parametrize("field", ["reasoning_content", "reasoning"])
def test_reasoning_and_answer_arrive_as_separate_events(make_stack, field):
    with make_stack(cached={"reasoning": True, "reasoning_field": field}) as stack:
        _, events = stack.chat(question="Q")

    assert lane_text(events, "cached", "reasoning").startswith("Let me look")
    assert lane_text(events, "cached", "content").startswith("This is a **mock answer**")


def test_ttft_counts_the_first_reasoning_token(make_stack):
    with make_stack(cached={"reasoning": True}) as stack:
        _, events = stack.chat(question="Q")

    types = [e["type"] for e in events if e["lane"] == "cached"]
    assert types.index("ttft") < types.index("reasoning") < types.index("content")


def test_generation_params_are_passed_through(make_stack):
    extra = {"temperature": 0, "extra_body": {"reasoning_effort": "low", "chat_template_kwargs": {"x": 1}}}
    with make_stack(config_extra=extra) as stack:
        stack.chat(question="Q")

    for mock in (stack.cached, stack.uncached):
        [request] = chat_requests(mock)
        assert request["temperature"] == 0
        assert request["reasoning_effort"] == "low"
        assert request["chat_template_kwargs"] == {"x": 1}
        assert "max_tokens" not in request
