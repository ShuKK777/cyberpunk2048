"""模型接口。任何有 complete(request) -> str 方法的对象都可以当模型用。

request 是一个 dict，格式与 OpenAI 兼容的 chat completions 请求相同：
{"model": "...", "messages": [{"role": "system", "content": "..."}, ...], "temperature": 0, ...}
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Mapping, Protocol


class ModelError(RuntimeError):
    """模型调用失败，且不值得原样重试。"""


class Overloaded(ModelError):
    """模型端过载（HTTP 429 / 503）。这次请求没被处理，可以稍后重发。"""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class ChatModel(Protocol):
    def complete(self, request: Mapping[str, Any]) -> str: ...


class OpenAICompatibleModel:
    """调用任何兼容 OpenAI chat completions 的服务。只用标准库。"""

    def __init__(self, base_url: str, api_key: str = "", model: str = "", timeout: float = 120.0,
                 overload_statuses: tuple[int, ...] = (429, 503)):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.api_key, self.model, self.timeout = api_key, model, timeout
        self.overload_statuses = overload_statuses

    def complete(self, request: Mapping[str, Any]) -> str:
        body = dict(request)
        body.setdefault("model", self.model)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(self.url, data=json.dumps(body).encode("utf-8"),
                                     headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", "replace")[:300]
            if err.code in self.overload_statuses:
                retry = err.headers.get("Retry-After")
                raise Overloaded(f"HTTP {err.code}: {detail}",
                                 float(retry) if retry and retry.replace(".", "", 1).isdigit() else None) from err
            raise ModelError(f"HTTP {err.code}: {detail}") from err
        except (urllib.error.URLError, TimeoutError) as err:
            raise ModelError(f"连接失败：{err}") from err
        try:
            return payload["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as err:
            raise ModelError(f"返回格式无法识别：{str(payload)[:300]}") from err
