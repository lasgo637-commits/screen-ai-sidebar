"""Unified multi-provider multimodal streaming client (Gemini, OpenAI-compat, Anthropic)."""

from __future__ import annotations

import json
import threading
from typing import Any, Dict, List, Optional

import httpx

from config import PROVIDERS
from gemini_client import (
    StreamCallbacks,
    build_client,
    stream_interaction,
    test_connection as test_gemini_connection,
)

__all__ = [
    "StreamCallbacks",
    "format_provider_error",
    "fetch_provider_models",
    "stream_openai_compatible",
    "stream_anthropic",
    "stream_provider_response",
    "test_provider_connection",
]


def format_provider_error(provider_label: str, exc: Exception) -> str:
    """Map provider HTTP/network exceptions into clear, actionable Chinese hints."""
    msg = str(exc or "").strip()
    lower = msg.lower()

    if any(
        k in lower
        for k in ("401", "403", "invalid_api_key", "api_key", "api key", "authentication", "unauthorized", "permission")
    ):
        return (
            f"{provider_label} API Key 无效、已过期或权限不足（401/403）。\n"
            "请在 ⚙ 设置中核对当前厂商的 API Key 是否正确。"
        )
    if any(k in lower for k in ("429", "rate limit", "quota", "insufficient", "balance", "resource_exhausted")):
        return (
            f"{provider_label} 触发速率限制或账户余额不足（429）。\n"
            "请稍等片刻后重试，或切换为其他可用模型/厂商。"
        )
    if any(k in lower for k in ("404", "not found", "does not exist", "model_not_found")):
        return (
            f"{provider_label} 返回 404：模型名称或 Base URL 不正确。\n"
            f"请检查模型名是否支持视觉输入（看图）。\n详情: {msg}"
        )
    if "11434" in lower or ("ollama" in provider_label.lower() and any(k in lower for k in ("connect", "refused"))):
        return (
            "无法连接到本地 Ollama 服务（127.0.0.1:11434）。\n"
            "请先启动 Ollama，并确认已拉取视觉模型（例如 `ollama run qwen2.5vl`）。"
        )
    if any(
        k in lower
        for k in ("ssl", "connect", "timeout", "timed out", "proxy", "network", "dns", "eof", "connection", "unreachable")
    ):
        return (
            f"网络连接 {provider_label} 失败或超时。\n"
            "如果该服务需要网络代理，请在 ⚙ 设置中填写代理地址（例如 `http://127.0.0.1:7890`）。\n"
            f"详情: {msg}"
        )
    return f"调用 {provider_label} 失败：{msg or exc.__class__.__name__}"


def _build_httpx_client(proxy: str = "", timeout_sec: float = 90.0) -> httpx.Client:
    clean_proxy = (proxy or "").strip()
    kwargs: Dict[str, Any] = {"timeout": httpx.Timeout(timeout_sec, connect=15.0)}
    if clean_proxy:
        kwargs["proxy"] = clean_proxy
    return httpx.Client(**kwargs)


def _extract_http_error(resp: httpx.Response) -> str:
    try:
        raw = resp.read().decode("utf-8", errors="replace").strip()
    except Exception:
        raw = ""
    if not raw:
        return f"HTTP {resp.status_code}"
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict) and err.get("message"):
                return f"HTTP {resp.status_code}: {err['message']}"
            if data.get("message"):
                return f"HTTP {resp.status_code}: {data['message']}"
    except Exception:
        pass
    return f"HTTP {resp.status_code}: {raw[:260]}"


def _build_openai_messages(
    prompt_text: str,
    image_b64: Optional[str],
    image_mime: str,
    system_instruction: Optional[str],
    conversation_history: Optional[List[Dict[str, str]]],
) -> List[Dict[str, Any]]:
    messages: List[Dict[str, Any]] = []
    if system_instruction:
        messages.append({"role": "system", "content": system_instruction})

    attached_initial_image = False
    if conversation_history:
        for turn in conversation_history:
            role = turn.get("role", "")
            text = (turn.get("text") or "").strip()
            if role not in ("user", "assistant") or not text:
                continue
            if role == "user" and image_b64 and not attached_initial_image:
                attached_initial_image = True
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": text},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:{image_mime};base64,{image_b64}"},
                            },
                        ],
                    }
                )
            else:
                messages.append({"role": role, "content": text})

    if image_b64 and not attached_initial_image:
        messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt_text},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{image_mime};base64,{image_b64}"},
                    },
                ],
            }
        )
    else:
        messages.append({"role": "user", "content": prompt_text})

    return messages


def stream_openai_compatible(
    base_url: str,
    api_key: str,
    model: str,
    prompt_text: str,
    image_b64: Optional[str] = None,
    image_mime: str = "image/jpeg",
    system_instruction: Optional[str] = None,
    conversation_history: Optional[List[Dict[str, str]]] = None,
    proxy: str = "",
    provider_label: str = "OpenAI 兼容接口",
    cancel_event: Optional[threading.Event] = None,
    callbacks: Optional[StreamCallbacks] = None,
    http_client: Optional[httpx.Client] = None,
) -> Optional[str]:
    """Stream chat completions over standard OpenAI-compatible SSE endpoint."""
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers: Dict[str, str] = {"Content-Type": "application/json"}
    if (api_key or "").strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    payload: Dict[str, Any] = {
        "model": model,
        "stream": True,
        "messages": _build_openai_messages(
            prompt_text=prompt_text,
            image_b64=image_b64,
            image_mime=image_mime,
            system_instruction=system_instruction,
            conversation_history=conversation_history,
        ),
    }

    owns_client = http_client is None
    client = http_client or _build_httpx_client(proxy=proxy)
    total_tokens: Optional[int] = None

    try:
        with client.stream("POST", url, headers=headers, json=payload) as resp:
            if resp.status_code >= 400:
                err_detail = _extract_http_error(resp)
                if callbacks:
                    callbacks.on_error(format_provider_error(provider_label, RuntimeError(err_detail)))
                return None

            for raw_line in resp.iter_lines():
                if cancel_event and cancel_event.is_set():
                    return None
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    event = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                if isinstance(event, dict) and event.get("error"):
                    err_obj = event["error"]
                    msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)
                    if callbacks:
                        callbacks.on_error(format_provider_error(provider_label, RuntimeError(msg)))
                    return None

                usage = event.get("usage") if isinstance(event, dict) else None
                if isinstance(usage, dict) and usage.get("total_tokens") is not None:
                    total_tokens = int(usage["total_tokens"])

                choices = event.get("choices") if isinstance(event, dict) else None
                if isinstance(choices, list) and choices:
                    delta = choices[0].get("delta") or {}
                    reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                    if isinstance(reasoning, str) and reasoning and callbacks and callbacks.on_thought:
                        callbacks.on_thought(reasoning)
                    content = delta.get("content")
                    if isinstance(content, str) and content and callbacks:
                        callbacks.on_delta(content)

        if not cancel_event or not cancel_event.is_set():
            if callbacks:
                callbacks.on_complete(None, total_tokens)
        return None
    except Exception as exc:
        if cancel_event and cancel_event.is_set():
            return None
        if callbacks:
            callbacks.on_error(format_provider_error(provider_label, exc))
        return None
    finally:
        if owns_client:
            client.close()


def _build_anthropic_messages(
    prompt_text: str,
    image_b64: Optional[str],
    image_mime: str,
    conversation_history: Optional[List[Dict[str, str]]],
) -> List[Dict[str, Any]]:
    messages: List[Dict[str, Any]] = []
    attached_initial_image = False

    if conversation_history:
        for turn in conversation_history:
            role = turn.get("role", "")
            text = (turn.get("text") or "").strip()
            if role not in ("user", "assistant") or not text:
                continue
            if role == "user" and image_b64 and not attached_initial_image:
                attached_initial_image = True
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": image_mime,
                                    "data": image_b64,
                                },
                            },
                            {"type": "text", "text": text},
                        ],
                    }
                )
            else:
                messages.append({"role": role, "content": text})

    if image_b64 and not attached_initial_image:
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": image_mime,
                            "data": image_b64,
                        },
                    },
                    {"type": "text", "text": prompt_text},
                ],
            }
        )
    else:
        messages.append({"role": "user", "content": prompt_text})

    return messages


def stream_anthropic(
    base_url: str,
    api_key: str,
    model: str,
    prompt_text: str,
    image_b64: Optional[str] = None,
    image_mime: str = "image/jpeg",
    system_instruction: Optional[str] = None,
    conversation_history: Optional[List[Dict[str, str]]] = None,
    proxy: str = "",
    provider_label: str = "Anthropic (Claude)",
    cancel_event: Optional[threading.Event] = None,
    callbacks: Optional[StreamCallbacks] = None,
    http_client: Optional[httpx.Client] = None,
) -> Optional[str]:
    """Stream Anthropic Messages API responses over SSE."""
    clean_base = base_url.rstrip("/")
    url = clean_base if clean_base.endswith("/v1/messages") else (
        f"{clean_base}/messages" if clean_base.endswith("/v1") else f"{clean_base}/v1/messages"
    )
    headers = {
        "x-api-key": api_key.strip(),
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    payload: Dict[str, Any] = {
        "model": model,
        "max_tokens": 4096,
        "stream": True,
        "messages": _build_anthropic_messages(
            prompt_text=prompt_text,
            image_b64=image_b64,
            image_mime=image_mime,
            conversation_history=conversation_history,
        ),
    }
    if system_instruction:
        payload["system"] = system_instruction

    owns_client = http_client is None
    client = http_client or _build_httpx_client(proxy=proxy)
    input_tokens = 0
    output_tokens = 0

    try:
        with client.stream("POST", url, headers=headers, json=payload) as resp:
            if resp.status_code >= 400:
                err_detail = _extract_http_error(resp)
                if callbacks:
                    callbacks.on_error(format_provider_error(provider_label, RuntimeError(err_detail)))
                return None

            for raw_line in resp.iter_lines():
                if cancel_event and cancel_event.is_set():
                    return None
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    event = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                if not isinstance(event, dict):
                    continue
                etype = event.get("type", "")
                if etype == "message_start":
                    msg_obj = event.get("message") or {}
                    usage = msg_obj.get("usage") or {}
                    input_tokens = int(usage.get("input_tokens", 0) or 0)
                elif etype == "content_block_delta":
                    delta = event.get("delta") or {}
                    dtype = delta.get("type")
                    if dtype == "thinking_delta":
                        thinking = delta.get("thinking", "")
                        if thinking and callbacks and callbacks.on_thought:
                            callbacks.on_thought(thinking)
                    elif dtype == "text_delta":
                        chunk = delta.get("text", "")
                        if chunk and callbacks:
                            callbacks.on_delta(chunk)
                elif etype == "message_delta":
                    usage = event.get("usage") or {}
                    if usage.get("output_tokens") is not None:
                        output_tokens = int(usage["output_tokens"])
                elif etype == "error":
                    err_obj = event.get("error") or {}
                    msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)
                    if callbacks:
                        callbacks.on_error(format_provider_error(provider_label, RuntimeError(msg)))
                    return None

        total_tokens = (input_tokens + output_tokens) or None
        if not cancel_event or not cancel_event.is_set():
            if callbacks:
                callbacks.on_complete(None, total_tokens)
        return None
    except Exception as exc:
        if cancel_event and cancel_event.is_set():
            return None
        if callbacks:
            callbacks.on_error(format_provider_error(provider_label, exc))
        return None
    finally:
        if owns_client:
            client.close()


def stream_provider_response(
    provider_id: str,
    api_key: str,
    base_url: str,
    model: str,
    proxy: str,
    prompt_text: str,
    image_b64: Optional[str] = None,
    image_mime: str = "image/jpeg",
    system_instruction: Optional[str] = None,
    conversation_history: Optional[List[Dict[str, str]]] = None,
    previous_interaction_id: Optional[str] = None,
    cancel_event: Optional[threading.Event] = None,
    callbacks: Optional[StreamCallbacks] = None,
) -> Optional[str]:
    """Dispatch streaming request to Gemini, Anthropic, or OpenAI-compatible provider."""
    meta = PROVIDERS.get(provider_id, PROVIDERS["gemini"])
    protocol = meta["protocol"]
    label = meta["label"]

    if protocol == "gemini":
        try:
            client = build_client(api_key=api_key, proxy=proxy)
        except Exception as exc:
            if callbacks:
                callbacks.on_error(format_provider_error(label, exc))
            return None
        return stream_interaction(
            client=client,
            model=model,
            prompt_text=prompt_text,
            image_b64=image_b64,
            image_mime=image_mime,
            system_instruction=system_instruction,
            previous_interaction_id=previous_interaction_id,
            cancel_event=cancel_event,
            callbacks=callbacks,
        )

    if protocol == "anthropic":
        return stream_anthropic(
            base_url=base_url or meta["base_url"],
            api_key=api_key,
            model=model,
            prompt_text=prompt_text,
            image_b64=image_b64,
            image_mime=image_mime,
            system_instruction=system_instruction,
            conversation_history=conversation_history,
            proxy=proxy,
            provider_label=label,
            cancel_event=cancel_event,
            callbacks=callbacks,
        )

    return stream_openai_compatible(
        base_url=base_url or meta["base_url"],
        api_key=api_key,
        model=model,
        prompt_text=prompt_text,
        image_b64=image_b64,
        image_mime=image_mime,
        system_instruction=system_instruction,
        conversation_history=conversation_history,
        proxy=proxy,
        provider_label=label,
        cancel_event=cancel_event,
        callbacks=callbacks,
    )


def test_provider_connection(
    provider_id: str,
    api_key: str,
    base_url: str,
    model: str,
    proxy: str = "",
) -> tuple[bool, str]:
    """Test connectivity & credentials for any supported provider."""
    meta = PROVIDERS.get(provider_id, PROVIDERS["gemini"])
    protocol = meta["protocol"]
    label = meta["label"]

    if meta.get("requires_key", True) and not (api_key or "").strip():
        return False, f"请先填写 {label} 的 API Key。"
    if not (model or "").strip():
        return False, "请先填写模型名称。"

    if protocol == "gemini":
        return test_gemini_connection(api_key=api_key, model=model, proxy=proxy)

    eff_url = (base_url or meta["base_url"]).strip()
    if not eff_url:
        return False, "请先填写 Base URL。"

    try:
        with _build_httpx_client(proxy=proxy, timeout_sec=25.0) as client:
            if protocol == "anthropic":
                clean_base = eff_url.rstrip("/")
                url = clean_base if clean_base.endswith("/v1/messages") else (
                    f"{clean_base}/messages" if clean_base.endswith("/v1") else f"{clean_base}/v1/messages"
                )
                resp = client.post(
                    url,
                    headers={
                        "x-api-key": api_key.strip(),
                        "anthropic-version": "2023-06-01",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model.strip(),
                        "max_tokens": 16,
                        "messages": [{"role": "user", "content": "Reply with OK only."}],
                    },
                )
                if resp.status_code >= 400:
                    return False, format_provider_error(label, RuntimeError(_extract_http_error(resp)))
                return True, f"连接成功！{label} 模型 {model} 响应正常。"

            url = f"{eff_url.rstrip('/')}/chat/completions"
            headers = {"Content-Type": "application/json"}
            if (api_key or "").strip():
                headers["Authorization"] = f"Bearer {api_key.strip()}"
            resp = client.post(
                url,
                headers=headers,
                json={
                    "model": model.strip(),
                    "max_tokens": 8,
                    "messages": [{"role": "user", "content": "Reply with OK only."}],
                },
            )
            if resp.status_code >= 400:
                return False, format_provider_error(label, RuntimeError(_extract_http_error(resp)))
            return True, f"连接成功！{label} 模型 {model} 响应正常。"
    except Exception as exc:
        return False, format_provider_error(label, exc)


def fetch_provider_models(
    provider_id: str,
    api_key: str,
    base_url: str,
    proxy: str = "",
    http_client: Optional[httpx.Client] = None,
) -> tuple[bool, List[str], str]:
    """Fetch available model IDs from the provider endpoint for quick selection."""
    meta = PROVIDERS.get(provider_id, PROVIDERS["gemini"])
    protocol = meta["protocol"]
    label = meta["label"]

    if meta.get("requires_key", True) and not (api_key or "").strip():
        return False, [], f"请先填写 {label} 的 API Key 再获取模型列表。"

    if protocol == "gemini":
        try:
            client = build_client(api_key=api_key, proxy=proxy)
            models: List[str] = []
            for item in client.models.list():
                name = str(getattr(item, "name", "") or "")
                if name.startswith("models/"):
                    name = name[len("models/") :]
                if "gemini" in name.lower():
                    models.append(name)
            unique = sorted(set(models))
            if not unique:
                return False, list(meta["models"]), "未获取到新模型，已保留预设列表。"
            return True, unique, f"已获取 {len(unique)} 个 Gemini 模型"
        except Exception as exc:
            return False, [], format_provider_error(label, exc)

    eff_url = (base_url or meta["base_url"]).strip()
    if not eff_url:
        return False, [], "请先填写 Base URL 再获取模型列表。"

    owns_client = http_client is None
    client = http_client or _build_httpx_client(proxy=proxy, timeout_sec=15.0)
    try:
        clean_base = eff_url.rstrip("/")
        if protocol == "anthropic":
            url = (
                clean_base
                if clean_base.endswith("/v1/models")
                else (f"{clean_base}/models" if clean_base.endswith("/v1") else f"{clean_base}/v1/models")
            )
            headers = {
                "x-api-key": api_key.strip(),
                "anthropic-version": "2023-06-01",
            }
            resp = client.get(url, headers=headers)
        else:
            url = f"{clean_base}/models"
            headers = {}
            if (api_key or "").strip():
                headers["Authorization"] = f"Bearer {api_key.strip()}"
            resp = client.get(url, headers=headers)

            # Fallback to native Ollama /api/tags if /v1/models is unavailable
            if resp.status_code >= 400 and provider_id == "ollama":
                ollama_root = clean_base[:-3] if clean_base.endswith("/v1") else clean_base
                resp = client.get(f"{ollama_root}/api/tags")

        if resp.status_code >= 400:
            return False, [], format_provider_error(label, RuntimeError(_extract_http_error(resp)))

        data = resp.json()
        raw_items = data.get("data") if isinstance(data, dict) else None
        if raw_items is None and isinstance(data, dict):
            raw_items = data.get("models")
        models = []
        if isinstance(raw_items, list):
            for entry in raw_items:
                if isinstance(entry, dict):
                    mid = entry.get("id") or entry.get("name") or ""
                    if mid:
                        models.append(str(mid).strip())
                elif isinstance(entry, str) and entry.strip():
                    models.append(entry.strip())

        unique = sorted(set(models))
        if not unique:
            return False, [], f"{label} 返回的模型列表为空。"
        return True, unique, f"已获取 {len(unique)} 个可用模型"
    except Exception as exc:
        return False, [], format_provider_error(label, exc)
    finally:
        if owns_client:
            client.close()
