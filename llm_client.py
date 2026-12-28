"""Клиент Disputa. Один вызов функции соответствует одной попытке."""
import json
import os
from urllib.request import Request, build_opener, HTTPRedirectHandler

BASE = "https://disputa.ru/api/llm/v1"
MODELS = ("amazon/nova-micro-v1", "amazon/nova-lite-v1", "openai/gpt-oss-20b")
LIMIT = 512
TIMEOUT = 45


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def complete(payload):
    request = Request(BASE + "/chat/completions",
                      data=json.dumps(payload, ensure_ascii=False).encode(),
                      headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"],
                               "Content-Type": "application/json"})
    with build_opener(NoRedirect).open(request, timeout=TIMEOUT) as response:
        return json.load(response)

