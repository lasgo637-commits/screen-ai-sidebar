"""Google Gemini API (Interactions API) multimodal streaming client."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Callable, Optional

from google import genai
from google.genai import types


@dataclass
class StreamCallbacks:
    """Callbacks invoked during a streaming interaction."""

    on_delta: Callable[[str], None]
    on_status: Callable[[str], None]
    on_complete: Callable[[Optional[str], Optional[int]], None]
    on_error: Callable[[str], None]
    on_thought: Optional[Callable[[str], None]] = None


def build_client(api_key: str, proxy: str = "") -> genai.Client:
    """Create a Google GenAI client, optionally configured with an HTTP/SOCKS proxy."""
    clean_key = (api_key or "").strip()
    clean_proxy = (proxy or "").strip()
    if clean_proxy:
        http_opts = types.HttpOptions(client_args={"proxy": clean_proxy})
        return genai.Client(api_key=clean_key, http_options=http_opts)
    return genai.Client(api_key=clean_key)


def format_gemini_error(exc: Exception) -> str:
    """Map API/network exceptions into clear, actionable Chinese messages."""
    msg = str(exc or "").strip()
    lower = msg.lower()

    if any(k in lower for k in ("api_key", "api key", "401", "403", "permission_denied", "unauthenticated")):
        return (
            "API Key 无效或权限不足（401/403）。\n"
            "请检查设置中的 Gemini API Key 是否正确，或在 Google AI Studio 重新生成。"
        )
    if any(k in lower for k in ("429", "resource_exhausted", "quota", "rate limit")):
        return (
            "已触发 Gemini 免费额度速率限制（429）。\n"
            "请稍等几十秒后重试，或切换为 `gemini-3.5-flash-lite` 模型。"
        )
    if any(k in lower for k in ("404", "not found", "model")):
        return (
            f"请求的模型不可用或不存在。\n请在设置中切换为 `gemini-4-hydrogen` 或 `gemini-4-neon`。\n详情: {msg}"
        )
    if any(
        k in lower
        for k in (
            "ssl",
            "connect",
            "timeout",
            "timed out",
            "proxy",
            "network",
            "dns",
            "eof",
            "connection",
            "unreachable",
        )
    ):
        return (
            "网络连接 Gemini API 失败或超时。\n"
            "如果当前网络需要代理，请在设置中填写代理地址（例如 `http://127.0.0.1:7890`）。\n"
            f"详情: {msg}"
        )
    return f"调用 Gemini 失败：{msg or exc.__class__.__name__}"


def stream_interaction(
    client: Any,
    model: str,
    prompt_text: str,
    image_b64: Optional[str] = None,
    image_mime: str = "image/jpeg",
    system_instruction: Optional[str] = None,
    previous_interaction_id: Optional[str] = None,
    cancel_event: Optional[threading.Event] = None,
    callbacks: Optional[StreamCallbacks] = None,
) -> Optional[str]:
    """Stream a Gemini Interactions API response (multimodal or text follow-up)."""
    if image_b64:
        input_payload: Any = [
            {"type": "text", "text": prompt_text},
            {"type": "image", "data": image_b64, "mime_type": image_mime},
        ]
    else:
        input_payload = prompt_text

    kwargs: dict[str, Any] = {
        "model": model,
        "input": input_payload,
        "stream": True,
    }
    if system_instruction:
        kwargs["system_instruction"] = system_instruction
    if previous_interaction_id:
        kwargs["previous_interaction_id"] = previous_interaction_id

    interaction_id: Optional[str] = None
    total_tokens: Optional[int] = None
    had_error = False

    try:
        stream = client.interactions.create(**kwargs)
        for event in stream:
            if cancel_event and cancel_event.is_set():
                return interaction_id

            event_type = getattr(event, "event_type", "")
            if event_type == "interaction.created":
                interaction = getattr(event, "interaction", None)
                interaction_id = getattr(interaction, "id", interaction_id)
            elif event_type == "step.delta":
                delta = getattr(event, "delta", None)
                delta_type = getattr(delta, "type", "")
                if delta_type == "text":
                    text_chunk = getattr(delta, "text", "")
                    if text_chunk and callbacks:
                        callbacks.on_delta(text_chunk)
                elif delta_type == "thought":
                    thought_chunk = getattr(delta, "text", "") or getattr(delta, "thought", "")
                    if thought_chunk and callbacks and callbacks.on_thought:
                        callbacks.on_thought(thought_chunk)
                elif delta_type == "thought_summary":
                    if callbacks:
                        callbacks.on_status("正在深度分析屏幕内容...")
            elif event_type == "interaction.completed":
                interaction = getattr(event, "interaction", None)
                if interaction is not None:
                    interaction_id = getattr(interaction, "id", interaction_id)
                    usage = getattr(interaction, "usage", None)
                    if usage is not None:
                        total_tokens = getattr(usage, "total_tokens", None)
            elif event_type == "error":
                had_error = True
                err_obj = getattr(event, "error", None)
                err_msg = getattr(err_obj, "message", None) or str(err_obj or "未知流式错误")
                if callbacks:
                    callbacks.on_error(format_gemini_error(RuntimeError(err_msg)))
                break

        if not had_error and (not cancel_event or not cancel_event.is_set()):
            if callbacks:
                callbacks.on_complete(interaction_id, total_tokens)
        return interaction_id
    except Exception as exc:
        if cancel_event and cancel_event.is_set():
            return interaction_id
        if callbacks:
            callbacks.on_error(format_gemini_error(exc))
        return interaction_id


def test_connection(api_key: str, model: str, proxy: str = "") -> tuple[bool, str]:
    """Perform a quick non-streaming check against Gemini Interactions API."""
    if not (api_key or "").strip():
        return False, "请先填写 Gemini API Key。"
    try:
        client = build_client(api_key=api_key, proxy=proxy)
        interaction = client.interactions.create(
            model=model,
            input="Reply with OK only.",
            store=False,
        )
        reply = (getattr(interaction, "output_text", "") or "").strip()
        return True, f"连接成功！模型 {model} 响应正常（{reply or 'OK'}）。"
    except Exception as exc:
        return False, format_gemini_error(exc)
