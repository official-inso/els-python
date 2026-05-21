"""Attach request context (user_agent, language, referrer) from HTTP headers.

``fields_from_headers`` works with Flask, Django and FastAPI/Starlette request
headers and a plain dict. It normalizes ``language`` to its first tag (≤ 20
chars) and clamps long ``user_agent``/``referrer`` to the ELS schema limits.
"""
from inso_els import ELSClient, fields_from_headers

client = ELSClient(api_key="els_live_demo", app_slug="web-api")


# --- Flask -----------------------------------------------------------------
def flask_handler(request):
    try:
        do_work()
    except Exception:
        client.capture_error(
            **fields_from_headers(request.headers, url=request.path)
        )


# --- FastAPI / Starlette ----------------------------------------------------
async def fastapi_handler(request):
    try:
        await do_work_async()
    except Exception:
        client.capture_error(
            **fields_from_headers(request.headers, url=str(request.url))
        )


# --- Plain dict (any framework) --------------------------------------------
def manual():
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8",  # → "ru-RU"
        "Referer": "https://example.com/checkout",
    }
    client.error("manual capture", **fields_from_headers(headers, url="/checkout"))


def do_work():  # pragma: no cover - illustrative
    raise RuntimeError("boom")


async def do_work_async():  # pragma: no cover - illustrative
    raise RuntimeError("boom")


if __name__ == "__main__":
    manual()
    client.close()
