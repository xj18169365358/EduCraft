import json
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from .net import NoRedirect


Provider = Literal["disabled", "ollama", "deepseek", "openai"]
MODEL_LISTS = {
    "ollama": "http://127.0.0.1:11434/api/tags",
    "deepseek": "https://api.deepseek.com/models",
    "openai": "https://api.openai.com/v1/models",
}


class ProviderError(Exception):
    pass


def check_connection(provider: Provider, model: str, key: str) -> None:
    if provider == "disabled" or not model:
        raise ProviderError("请选择服务商并填写模型名称。")
    if provider != "ollama" and (not key or not key.isascii() or not key.isprintable() or " " in key):
        raise ProviderError("请输入服务商提供的有效 API 密钥。")

    headers = {"Accept": "application/json"}
    if provider != "ollama":
        headers["Authorization"] = f"Bearer {key}"
    handlers = [NoRedirect()]
    if provider == "ollama":
        handlers.append(ProxyHandler({}))
    opener = build_opener(*handlers)
    request = Request(MODEL_LISTS[provider], headers=headers)
    try:
        with opener.open(request, timeout=5) as response:
            result = json.loads(response.read(2_000_000))
        if provider == "ollama":
            names = {entry["name"] for entry in result["models"]
                     if entry.get("size", 0) > 0 and not entry["name"].endswith(":cloud")
                     and not entry.get("remote_model") and not entry.get("remote_host")}
            found = model in names or f"{model}:latest" in names
        else:
            found = any(entry["id"] == model for entry in result["data"])
    except HTTPError as error:
        with error:
            if error.code in (401, 403):
                raise ProviderError("服务商拒绝了连接。请检查密钥和权限。") from None
            raise ProviderError(f"服务商返回错误（HTTP {error.code}）。") from None
    except (URLError, OSError, ValueError, TypeError, KeyError):
        raise ProviderError("暂时无法读取模型列表。请检查网络或本地 Ollama 是否在运行。") from None
    if not found:
        raise ProviderError("已连接服务商，但模型列表中没有找到这个名称。")
