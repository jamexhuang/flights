"""Helpers for building Google Flights pages from trimmed, real payloads."""
import copy
import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def payload(name: str) -> list:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def html_for(data) -> str:
    body = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return (
        "<html><head><title>Google Flights</title></head><body>"
        "<script class=\"ds:1\" nonce=\"x\">AF_initDataCallback({key: 'ds:1', hash: '9', "
        f"data:{body}, sideChannel: {{}}}});</script></body></html>"
    )


def page(name: str) -> str:
    return html_for(payload(name))


def empty_payload(name: str = "rt_eco") -> list:
    data = copy.deepcopy(payload(name))
    data[2] = None
    data[3] = None
    data[25] = None
    return data


def error_page(code: int) -> str:
    """How the page reports a typed error, for example 3 for a date too far ahead."""
    return (
        "<html><head><title>Google Flights</title></head><body><script class=\"ds:1\">"
        "AF_initDataCallback({key: 'ds:1',  data:[" + str(code) + ',null,[["type.googleapis.com/'
        'travel.frontend.flights.ErrorResponse",[[null,[[1,2,3],null,null,null,null,[[0]]],0,"SESSION",'
        '"TOKEN"],2]]]],errorHasStatus: true,});</script></body></html>'
    )


class PageServer:
    """An Integration that serves fixed pages and records what was asked for."""

    def __init__(self, *pages):
        self.pages = list(pages)
        self.params: list[dict] = []
        self.queries: list = []

    def fetch_html(self, q, /) -> str:
        self.queries.append(q)
        self.params.append(q.params() if not isinstance(q, str) else {"q": q})
        item = self.pages.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item
