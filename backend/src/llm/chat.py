import json
import logging
import os
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from math import ceil
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import BaseModel

logger = logging.getLogger(__name__)

ORGANIZER_API_URL = "https://ai.itmai.ru/v1"
YANDEX_AI_STUDIO_URL = "https://ai.api.cloud.yandex.net/v1"
MODEL_RETRY_DELAY = 60
MAX_MODEL_RETRY_DELAY = 24 * 60 * 60


class ModelConfigurationError(ValueError):
    pass


class ModelOutputTruncated(ValueError):
    pass


class ModelTemporarilyUnavailable(OSError):
    def __init__(self, status: str, retry_after: int, *, pause_queue: bool = False) -> None:
        super().__init__(status)
        self.retry_after = retry_after
        self.pause_queue = pause_queue


def retry_delay(header: str | None) -> int:
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                date = parsedate_to_datetime(header)
                seconds = ceil((date - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                return MODEL_RETRY_DELAY
        return min(MAX_MODEL_RETRY_DELAY, max(1, seconds))
    return MODEL_RETRY_DELAY


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ChatCompletions:
    def __init__(self) -> None:
        self.base_url = os.getenv("LLM_BASE_URL", "").rstrip("/")
        self.model = os.getenv("LLM_MODEL", "")
        token = os.getenv("LLM_API_KEY", "")
        if bool(self.base_url) != bool(self.model):
            raise ModelConfigurationError("LLM_BASE_URL and LLM_MODEL must be configured together")
        self.headers = {"Content-Type": "application/json"}
        if self.base_url == YANDEX_AI_STUDIO_URL:
            model_uri = urlsplit(self.model)
            if model_uri.scheme != "gpt" or not model_uri.netloc or not model_uri.path.strip("/"):
                raise ModelConfigurationError("Yandex AI Studio requires LLM_MODEL=gpt://<folder_id>/<model>")
            if not token:
                raise ModelConfigurationError("Yandex AI Studio requires LLM_API_KEY")
            self.headers.update({
                "Authorization": f"Api-Key {token}",
                "OpenAI-Project": model_uri.netloc,
                "x-data-logging-enabled": "false",
            })
        elif token:
            self.headers["Authorization"] = f"Bearer {token}"

    @property
    def model_ref(self) -> str | None:
        return self.model or None

    @property
    def uses_organizer_deepseek(self) -> bool:
        return self.base_url == ORGANIZER_API_URL and self.model == "deepseek-v4.1-flash"

    def complete_json(
        self, system_prompt: str, text: str, *, timeout: float | None = None, schema: type[BaseModel] | None = None,
        max_tokens: int | None = None, reasoning_effort: str | None = None,
    ) -> str:
        if timeout is None:
            # Successful DeepSeek replies through this gateway can take more than 30 seconds.
            timeout = 120 if self.uses_organizer_deepseek else 30
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text},
            ],
            "response_format": {"type": "json_object"},
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if reasoning_effort is not None:
            payload["reasoning_effort"] = reasoning_effort
        if schema is not None and self.base_url == YANDEX_AI_STUDIO_URL:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__, "strict": True, "schema": schema.model_json_schema(),
                },
            }
        request = Request(self.base_url + "/chat/completions", json.dumps(payload).encode(), self.headers)
        try:
            with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
                reply = json.loads(response.read(256 * 1024 + 1))
        except HTTPError as error:
            if error.code not in (408, 429, 500, 502, 503, 504):
                raise
            headers = error.headers
            delay = retry_delay(headers.get("Retry-After") if headers else None)
            if error.code == 429:
                kind = headers.get("rate_limit_type", "").strip().lower() if headers else ""
                if kind not in {"max_parallel_requests", "max_requests_per_minute", "max_tokens_per_minute"}:
                    kind = "unrecognized" if kind else "unreported"
                logger.warning("Model API returned HTTP 429 (limit=%s, retry_after=%s seconds)", kind, delay)
            raise ModelTemporarilyUnavailable(str(error.code), delay, pause_queue=error.code == 429) from None
        except (TimeoutError, URLError) as error:
            raise ModelTemporarilyUnavailable(type(error).__name__, MODEL_RETRY_DELAY) from None
        choice = reply["choices"][0]
        if max_tokens is not None and choice.get("finish_reason") == "length":
            raise ModelOutputTruncated("The model reached the response token limit")
        return choice["message"]["content"]
