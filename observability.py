"""Необязательная трассировка синтетических обращений ЧП3."""
import os
import sys
from urllib.parse import urlsplit


def connect():
    from langfuse import Langfuse

    url = urlsplit(os.getenv("LANGFUSE_BASE_URL", ""))
    if url.scheme != "https" or not url.hostname or url.username:
        raise SystemExit("Проверьте HTTPS-адрес Langfuse")
    if not all(os.getenv(key) for key in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")):
        raise SystemExit("Не заданы ключи Langfuse")
    client = Langfuse(timeout=8)
    if not client.auth_check():
        raise SystemExit("Langfuse не подтвердил доступ")
    return client


def safe(obj, method, **kwargs):
    if obj is None:
        return None
    try:
        return getattr(obj, method)(**kwargs)
    except Exception as exc:
        print("Langfuse:", method, type(exc).__name__, file=sys.stderr)
        return None


def start(parent, name, kind="span", **kwargs):
    return safe(parent, "start_observation", name=name, as_type=kind, **kwargs)


def finish(span, **kwargs):
    safe(span, "update", **kwargs)
    safe(span, "end")


def generation(span, call, accepted):
    usage = {k: call[k + "_tokens"] for k in ("input", "output")
             if call[k + "_tokens"] is not None}
    cost = call["cost_usd"]
    finish(span, output=accepted, model=call.get("actual_model") or call["model"],
           usage_details=usage or None, cost_details={"total": cost} if cost is not None else None,
           level="DEFAULT" if call["status"] == "ok" else "ERROR",
           status_message=call["status"], metadata=call)

