"""Representative downstream usage patterns for HeaderBag."""

from headers import HeaderBag


def build_webhook_headers(trace_id: str) -> str:
    bag = HeaderBag()
    bag.set("Content-Type", "application/json")
    bag.set("X-Trace-Id", trace_id)
    bag.add("Cache-Control", "no-store")
    return bag.serialize()
