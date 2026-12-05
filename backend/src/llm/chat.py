import json
import os
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import BaseModel

YANDEX_AI_STUDIO_URL = "https://ai.api.cloud.yandex.net/v1"


class ModelConfigurationError(ValueError):
    pass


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

    def complete_json(
        self, system_prompt: str, text: str, *, timeout: float = 30, schema: type[BaseModel] | None = None,
    ) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text},
            ],
            "response_format": {"type": "json_object"},
        }
        if schema is not None and self.base_url == YANDEX_AI_STUDIO_URL:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__, "strict": True, "schema": schema.model_json_schema(),
                },
            }
        request = Request(self.base_url + "/chat/completions", json.dumps(payload).encode(), self.headers)
        with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
            reply = json.loads(response.read(256 * 1024 + 1))
        return reply["choices"][0]["message"]["content"]
