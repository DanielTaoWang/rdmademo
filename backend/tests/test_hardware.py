import time

import httpx

from conftest import serve
from mock_endpoint import create_mock_app

GPU = {"name": "RTX 6000 Ada", "used_gib": 44.0, "total_gib": 48}


def hardware(stack, until=lambda readings: all(r["online"] for r in readings), timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        readings = httpx.get(f"{stack.base_url}/api/hardware").json()
        if until(readings):
            return {r["lane"]: r for r in readings}
        time.sleep(0.02)
    raise TimeoutError("hardware readings")


def test_each_lane_reports_its_machine_cpu_memory_and_cache_ssd(make_stack):
    with make_stack(
        config_extra={"hardware_interval": 0.05},
        lane_extra={
            "cached": {"hardware": {"monitor_url": "self", "ssd_mount": "/mnt/remote-bca", "gpu": GPU}},
            "uncached": {"hardware": {"monitor_url": "self", "ssd_mount": "/"}},
        },
    ) as stack:
        lanes = hardware(stack)

    remote = lanes["cached"]
    assert remote["gpu"] == GPU
    assert remote["cpu_usage"] == 12.5
    # 33,786,044 KB used of 131,655,764 KB.
    assert remote["memory"] == {"used_gib": 32.22, "total_gib": 125.56, "usage": 25.66}
    # The NVMe-oF disk is formatted whole, so its usage sits on the disk itself, not a partition.
    assert remote["ssd"] == {"mount": "/mnt/remote-bca", "used_gib": 20.5, "total_gib": 870.0, "usage": 2.356}

    local = lanes["uncached"]
    assert local["gpu"] is None
    assert local["ssd"] == {"mount": "/", "used_gib": 193.308, "total_gib": 833.432, "usage": 23.194}


def test_a_lane_without_hardware_settings_is_left_out(make_stack):
    with make_stack(
        config_extra={"hardware_interval": 0.05},
        lane_extra={"cached": {"hardware": {"monitor_url": "self", "ssd_mount": "/"}}},
    ) as stack:
        lanes = hardware(stack)
    assert list(lanes) == ["cached"]


def test_an_unreachable_monitor_shows_offline_and_keeps_the_gpu(make_stack):
    with make_stack(
        config_extra={"hardware_interval": 0.05},
        lane_extra={"cached": {"hardware": {"monitor_url": "http://127.0.0.1:9", "ssd_mount": "/", "gpu": GPU}}},
    ) as stack:
        lanes = hardware(stack, until=lambda readings: readings and not readings[0]["online"])
    assert lanes["cached"] == {"lane": "cached", "online": False, "gpu": GPU}


def test_a_mount_the_monitor_does_not_list_has_no_ssd_reading(make_stack):
    with make_stack(
        config_extra={"hardware_interval": 0.05},
        lane_extra={"cached": {"hardware": {"monitor_url": "self", "ssd_mount": "/not-mounted"}}},
    ) as stack:
        lanes = hardware(stack)
    assert lanes["cached"]["ssd"] is None
    assert lanes["cached"]["cpu_usage"] == 12.5


def test_the_monitor_is_polled_in_the_background_not_per_page_view(make_stack):
    with make_stack(
        config_extra={"hardware_interval": 1},
        lane_extra={"cached": {"hardware": {"monitor_url": "self", "ssd_mount": "/"}}},
    ) as stack:
        hardware(stack)
        before = len(stack.cached.state.monitor_requests)
        for _ in range(20):
            httpx.get(f"{stack.base_url}/api/hardware")
        # 20 page polls in well under one interval cost at most one more round of monitor calls.
        assert len(stack.cached.state.monitor_requests) - before <= 4


def test_mock_monitor_serves_the_client_rust_shapes():
    with serve(create_mock_app()) as url:
        assert httpx.get(f"{url}/api/mem/dynamic").json()["Unit"]["memUsed"] == "KB"
        assert isinstance(httpx.get(f"{url}/api/storage").json(), list)
