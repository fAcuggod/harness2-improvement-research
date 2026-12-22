"""Representative payment handler expectations."""


def charge_handler(payload: dict) -> dict:
    return {"status": "ok", "amt": payload["amt"]}
