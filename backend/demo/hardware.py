import asyncio
import logging

import httpx

from demo.config import Config, Hardware, Lane

log = logging.getLogger(__name__)

KB_PER_GIB = 1024 * 1024


async def poll_hardware(client: httpx.AsyncClient, config: Config, readings: dict[str, dict]):
    """Keep readings[lane id] up to date from each lane machine's client-rust monitor.

    Polled here rather than per page view, so any number of open pages costs the monitors
    one round of requests per hardware_interval.
    """
    lanes = [lane for lane in config.lanes if lane.hardware]
    if not lanes:
        return
    while True:
        results = await asyncio.gather(*(read_lane(client, lane, config.hardware_interval) for lane in lanes))
        readings.update(zip([lane.id for lane in lanes], results))
        await asyncio.sleep(config.hardware_interval)


async def read_lane(client: httpx.AsyncClient, lane: Lane, timeout: float) -> dict:
    hardware = lane.hardware
    assert hardware
    try:
        cpu, memory, memory_total, storage = await asyncio.gather(
            *(fetch(client, hardware, path, timeout) for path in ("cpu/dynamic", "mem/dynamic", "mem", "storage"))
        )
    except (httpx.HTTPError, ValueError) as error:
        log.debug("hardware monitor of lane %s unreachable: %s", lane.id, error)
        return {"lane": lane.id, "online": False, "gpu": hardware.gpu}
    return {
        "lane": lane.id,
        "online": True,
        "gpu": hardware.gpu,
        "cpu_usage": number(cpu["Usage"]),
        "memory": {
            "used_gib": round(memory["memUsed"] / KB_PER_GIB, 2),
            "total_gib": round(memory_total["Cap"] / KB_PER_GIB, 2),
            "usage": number(memory["Usage"]),
        },
        "ssd": ssd_usage(storage, hardware.ssd_mount),
    }


async def fetch(client: httpx.AsyncClient, hardware: Hardware, path: str, timeout: float):
    r = await client.get(f"{hardware.monitor_url.rstrip('/')}/api/{path}", timeout=timeout)
    r.raise_for_status()
    return r.json()


def ssd_usage(storage: list[dict], mount: str) -> dict | None:
    """Usage of the filesystem mounted at `mount`, from client-rust's /api/storage."""
    for disk in storage:
        par = disk["Par"]
        # A disk formatted whole (like the NVMe-oF disk) reports usage on Par itself.
        for fs in [par, *par["ParInfo"]]:
            if fs.get("MountAt") == mount and fs.get("Used") is not None:
                return {
                    "mount": mount,
                    "used_gib": fs["Used"],
                    "total_gib": round(fs["Used"] + fs["Free"], 3),
                    "usage": fs["Usage"],
                }
    return None


def number(value) -> float | None:
    # client-rust reports a value it cannot read as the string "_null_".
    return value if isinstance(value, (int, float)) else None
