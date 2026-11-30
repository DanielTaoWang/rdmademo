"""Per-lane cache controls that keep the GPU from answering for the cache under test.

reset_prefix_cache: before every question, clear the endpoint's GPU and CPU cache layers
so the cached lane has to load from its storage tier (e.g. SSD).
lmcache_url: with reset_prefix_cache, also clear that LMCache server's L1 (CPU RAM), so the
lane loads from LMCache's L2 (remote SSD or RAM) every time.
random_cache_salt: a fresh cache_salt on every request so the lane always computes from scratch.
"""

import time

from conftest import chat_requests


def resets(mock_app):
    return [params for _, kind, params in mock_app.state.log if kind == "reset"]


def clears(mock_app):
    return [kind for _, kind, _ in mock_app.state.log if kind in ("reset", "clear")]


def first_chat_time(mock_app, after):
    """When the first chat request arrived after `after` (skipping startup warmup)."""
    return min(t for t, kind, _ in mock_app.state.log if kind == "chat" and t > after)


def test_lane_with_reset_clears_gpu_and_cpu_cache_before_each_question(make_stack):
    with make_stack(lane_extra={"cached": {"reset_prefix_cache": True}}) as stack:
        stack.chat(question="One")
        stack.chat(question="Two")

        assert resets(stack.cached) == [{"reset_external": "true"}] * 2
        assert resets(stack.uncached) == []


def test_lane_keeping_its_cpu_cache_clears_only_the_gpu(make_stack):
    # For an endpoint whose cache under test is CPU RAM: reset_external would wipe it.
    with make_stack(lane_extra={"cached": {"reset_prefix_cache": True, "keep_cpu_cache": True}}) as stack:
        stack.chat(question="One")

        assert resets(stack.cached) == [{"reset_external": "false"}]


def test_lane_with_lmcache_clears_its_l1_after_the_gpu_before_each_question(make_stack):
    with make_stack(lane_extra={"cached": {"reset_prefix_cache": True, "lmcache_url": "self"}}) as stack:
        stack.chat(question="One")
        stack.chat(question="Two")

        assert clears(stack.cached) == ["reset", "clear", "reset", "clear"]
        assert clears(stack.uncached) == []


def test_lane_keeping_its_cpu_cache_leaves_lmcache_l1_alone(make_stack):
    with make_stack(
        lane_extra={"cached": {"reset_prefix_cache": True, "keep_cpu_cache": True, "lmcache_url": "self"}}
    ) as stack:
        stack.chat(question="One")

        assert clears(stack.cached) == ["reset"]


def test_an_l1_clear_that_fails_fails_only_that_lane(make_stack):
    with make_stack(
        cached={"clear_status": 503},
        lane_extra={"cached": {"reset_prefix_cache": True, "lmcache_url": "self"}},
    ) as stack:
        _, events = stack.chat(question="One")

        error = next(e for e in events if e["type"] == "error")
        assert (error["lane"], error["code"]) == ("cached", "cache_reset_failed")
        assert "503" in error["message"]
        assert chat_requests(stack.cached) == []
        assert any(e["lane"] == "uncached" and e["type"] == "done" for e in events)


def test_every_reset_finishes_before_any_lane_starts_asking(make_stack):
    # On a shared endpoint, a reset fails while another lane's request is running.
    with make_stack(
        cached={"reset_delay": 0.3},
        lane_extra={"cached": {"reset_prefix_cache": True}},
    ) as stack:
        asked = time.perf_counter()
        stack.chat(question="One")

        reset_done = max(t for t, kind, _ in stack.cached.state.log if kind == "reset")
        assert reset_done < first_chat_time(stack.uncached, after=asked)
        assert reset_done < first_chat_time(stack.cached, after=asked)


def test_ttft_is_measured_from_after_the_reset(make_stack):
    with make_stack(
        cached={"reset_delay": 0.5, "ttft": 0.05},
        lane_extra={"cached": {"reset_prefix_cache": True}},
    ) as stack:
        _, events = stack.chat(question="One")

        ttft = next(e["seconds"] for e in events if e["lane"] == "cached" and e["type"] == "ttft")
        assert ttft < 0.4


def test_a_busy_endpoint_is_retried_until_the_reset_succeeds(make_stack):
    with make_stack(
        cached={"reset_busy": 2},
        lane_extra={"cached": {"reset_prefix_cache": True}},
    ) as stack:
        _, events = stack.chat(question="One")

        assert len(resets(stack.cached)) == 3
        assert any(e["lane"] == "cached" and e["type"] == "done" for e in events)
        assert not any(e["type"] == "error" for e in events)


def test_a_reset_that_never_succeeds_fails_only_that_lane(make_stack):
    with make_stack(
        cached={"reset_busy": 10_000},
        lane_extra={"cached": {"reset_prefix_cache": True}},
        config_extra={"cache_reset_timeout": 0.3},
    ) as stack:
        _, events = stack.chat(question="One")

        errors = [e for e in events if e["type"] == "error"]
        assert [(e["lane"], e["code"]) for e in errors] == [("cached", "cache_reset_failed")]
        assert chat_requests(stack.cached) == []
        assert any(e["lane"] == "uncached" and e["type"] == "done" for e in events)


def test_an_endpoint_without_the_reset_route_fails_that_lane_at_once(make_stack):
    # vLLM only serves /reset_prefix_cache with VLLM_SERVER_DEV_MODE=1.
    with make_stack(
        cached={"reset_status": 404},
        lane_extra={"cached": {"reset_prefix_cache": True}},
    ) as stack:
        _, events = stack.chat(question="One")

        error = next(e for e in events if e["type"] == "error")
        assert (error["lane"], error["code"]) == ("cached", "cache_reset_failed")
        assert "404" in error["message"]
        assert len(resets(stack.cached)) == 1


def test_lane_with_random_cache_salt_sends_a_new_salt_every_request(make_stack):
    with make_stack(lane_extra={"uncached": {"random_cache_salt": True}}) as stack:
        stack.chat(question="One")
        stack.chat(question="Two")

        salts = [r.get("cache_salt") for r in chat_requests(stack.uncached)]
        assert len(salts) == 2 and all(salts) and salts[0] != salts[1]
        assert all("cache_salt" not in r for r in chat_requests(stack.cached))
