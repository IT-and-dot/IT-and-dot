import base64
import json
import os
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class ClickHouseUnavailable(OSError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ClickHouse:
    def __init__(self) -> None:
        self.url = os.getenv("CLICKHOUSE_URL", "").rstrip("/")
        credentials = f"{os.getenv('CLICKHOUSE_USER', 'analytics')}:{os.getenv('CLICKHOUSE_PASSWORD', '')}"
        self.authorization = "Basic " + base64.b64encode(credentials.encode()).decode()

    def request(self, query: str, *, data: bytes = b"", **parameters: str | int) -> bytes:
        if not self.url:
            raise ClickHouseUnavailable("ClickHouse is not configured")
        options = urlencode({
            "database": "analytics", "query": query, "wait_end_of_query": "1", **parameters,
        })
        request = Request(
            f"{self.url}/?{options}", data=data,
            headers={"Authorization": self.authorization, "Content-Type": "application/octet-stream"},
        )
        with build_opener(NoRedirect()).open(request, timeout=3) as response:
            return response.read()

    def insert_events(self, events: list[dict]) -> None:
        body = "\n".join(json.dumps(event, ensure_ascii=False) for event in events)
        self.request("INSERT INTO analytics_events FORMAT JSONEachRow", data=body.encode())
