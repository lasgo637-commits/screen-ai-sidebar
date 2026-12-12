"""Unit tests for core non-GUI logic of Screen Gemini Sidebar."""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PIL import Image  # noqa: E402

from ai_client import (  # noqa: E402
    fetch_provider_models,
    format_provider_error,
    stream_anthropic,
    stream_openai_compatible,
)
from capture import encode_image_for_gemini  # noqa: E402
from config import APP_AUTHOR, ConfigManager, HistoryStore  # noqa: E402
from gemini_client import StreamCallbacks, format_gemini_error, stream_interaction  # noqa: E402
from glass_widgets import PALETTES, render_aurora_banner, render_liquid_glass_texture  # noqa: E402
from icon_gen import generate_app_icon, render_app_icon_image  # noqa: E402
from markdown_view import parse_markdown_blocks, prettify_math  # noqa: E402
from win_utils import (  # noqa: E402
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    dpapi_decrypt_str,
    dpapi_encrypt_str,
    parse_hotkey,
)


class TestConfigManager(unittest.TestCase):
    def test_defaults_save_reload_and_clamping(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            mgr = ConfigManager(cfg_path)
            self.assertTrue(cfg_path.exists())
            self.assertEqual(mgr.config.model, "gemini-4-hydrogen")

            mgr.config.api_key = "  my-test-key  "
            mgr.config.sidebar_width = 9999  # should clamp to 720
            mgr.config.opacity = 0.1  # should clamp to 0.75
            mgr.config.capture_mode_instant = "invalid_mode"
            mgr.save()

            mgr2 = ConfigManager(cfg_path)
            self.assertEqual(mgr2.config.api_key, "my-test-key")
            self.assertEqual(mgr2.config.sidebar_width, 720)
            self.assertEqual(mgr2.config.opacity, 0.75)
            self.assertEqual(mgr2.config.capture_mode_instant, "active_window")

    def test_env_var_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            mgr = ConfigManager(cfg_path)
            old_env = os.environ.get("GEMINI_API_KEY")
            try:
                os.environ["GEMINI_API_KEY"] = "env-secret-key"
                self.assertEqual(mgr.get_effective_api_key(), "env-secret-key")
                mgr.config.api_key = "explicit-key"
                self.assertEqual(mgr.get_effective_api_key(), "explicit-key")
            finally:
                if old_env is None:
                    os.environ.pop("GEMINI_API_KEY", None)
                else:
                    os.environ["GEMINI_API_KEY"] = old_env

    def test_legacy_migration_and_multi_provider_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            cfg_path.write_text(
                json.dumps({"api_key": "legacy-gem-key", "model": "gemini-4-neon"}),
                encoding="utf-8",
            )
            mgr = ConfigManager(cfg_path)
            self.assertEqual(mgr.config.provider, "gemini")
            self.assertEqual(mgr.get_effective_api_key("gemini"), "legacy-gem-key")
            self.assertEqual(mgr.get_provider_settings("gemini")["model"], "gemini-4-neon")

            mgr.set_provider_settings("openai", "sk-openai-1", "https://api.openai.com/v1", "gpt-4o")
            mgr.set_provider_settings("anthropic", "sk-ant-1", "https://api.anthropic.com", "claude-sonnet-4-20250514")
            mgr.config.provider = "openai"
            mgr.save()

            mgr2 = ConfigManager(cfg_path)
            self.assertEqual(mgr2.config.provider, "openai")
            self.assertEqual(mgr2.get_effective_api_key("openai"), "sk-openai-1")
            self.assertEqual(mgr2.get_effective_api_key("anthropic"), "sk-ant-1")
            self.assertEqual(mgr2.get_effective_api_key("gemini"), "legacy-gem-key")
            self.assertTrue(mgr2.is_provider_ready("ollama"))
            self.assertFalse(mgr2.is_provider_ready("zhipu"))


class TestParseHotkey(unittest.TestCase):
    def test_valid_hotkeys(self) -> None:
        mods, vk = parse_hotkey("Alt+Q")
        self.assertEqual(mods, MOD_ALT | MOD_NOREPEAT)
        self.assertEqual(vk, ord("Q"))

        mods2, vk2 = parse_hotkey("Ctrl+Shift+S")
        self.assertEqual(mods2, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT)
        self.assertEqual(vk2, ord("S"))

        mods3, vk3 = parse_hotkey("Alt+F1")
        self.assertEqual(mods3, MOD_ALT | MOD_NOREPEAT)
        self.assertEqual(vk3, 0x70)

    def test_invalid_hotkeys(self) -> None:
        for bad in ("", "Q", "Alt+", "Alt+Q+W", "Alt+UnknownKey"):
            with self.assertRaises(ValueError):
                parse_hotkey(bad)


class TestImageEncoding(unittest.TestCase):
    def test_resizes_large_image_and_encodes_jpeg(self) -> None:
        big = Image.new("RGBA", (3000, 2000), (30, 144, 255, 255))
        b64, mime, (w, h) = encode_image_for_gemini(big, max_side=1920)
        self.assertEqual(mime, "image/jpeg")
        self.assertEqual((w, h), (1920, 1280))
        raw = base64.b64decode(b64)
        decoded = Image.open(io.BytesIO(raw))
        self.assertEqual(decoded.format, "JPEG")
        self.assertEqual(decoded.size, (1920, 1280))


class TestMarkdownParser(unittest.TestCase):
    def test_parses_blocks_and_unclosed_stream_fence(self) -> None:
        md = (
            "# Title\n"
            "> Quote line\n"
            "- Bullet one\n"
            "1. Numbered\n\n"
            "```python\nx = 1\n```\n"
            "```bash\necho streaming"
        )
        blocks = parse_markdown_blocks(md)
        types = [b["type"] for b in blocks]
        self.assertEqual(
            types, ["heading", "quote", "bullet", "bullet", "code", "code"]
        )
        self.assertTrue(blocks[4]["closed"])
        self.assertEqual(blocks[4]["lang"], "python")
        self.assertFalse(blocks[5]["closed"])
        self.assertEqual(blocks[5]["code"], "echo streaming")


class _FakeInteractions:
    def __init__(self, events_fn):
        self._events_fn = events_fn
        self.last_kwargs = None

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        return self._events_fn(kwargs)


class _FakeClient:
    def __init__(self, events_fn):
        self.interactions = _FakeInteractions(events_fn)


class TestGeminiClient(unittest.TestCase):
    def test_stream_interaction_events_and_followup(self) -> None:
        def make_events(_kwargs):
            yield SimpleNamespace(
                event_type="interaction.created",
                interaction=SimpleNamespace(id="int_123"),
            )
            yield SimpleNamespace(
                event_type="step.delta",
                delta=SimpleNamespace(type="thought_summary", text="thinking"),
            )
            yield SimpleNamespace(
                event_type="step.delta",
                delta=SimpleNamespace(type="text", text="你好，"),
            )
            yield SimpleNamespace(
                event_type="step.delta",
                delta=SimpleNamespace(type="text", text="世界！"),
            )
            yield SimpleNamespace(
                event_type="interaction.completed",
                interaction=SimpleNamespace(
                    id="int_123",
                    usage=SimpleNamespace(total_tokens=42),
                ),
            )

        client = _FakeClient(make_events)
        chunks: list[str] = []
        statuses: list[str] = []
        done: list[tuple] = []
        errors: list[str] = []

        cb = StreamCallbacks(
            on_delta=chunks.append,
            on_status=statuses.append,
            on_complete=lambda iid, tok: done.append((iid, tok)),
            on_error=errors.append,
        )
        ret_id = stream_interaction(
            client=client,
            model="gemini-4-hydrogen",
            prompt_text="分析截图",
            image_b64="YWJj",
            image_mime="image/jpeg",
            system_instruction="sys",
            previous_interaction_id="prev_99",
            callbacks=cb,
        )

        self.assertEqual(ret_id, "int_123")
        self.assertEqual("".join(chunks), "你好，世界！")
        self.assertEqual(statuses, ["正在深度分析屏幕内容..."])
        self.assertEqual(done, [("int_123", 42)])
        self.assertEqual(errors, [])
        self.assertEqual(client.interactions.last_kwargs["previous_interaction_id"], "prev_99")
        self.assertEqual(client.interactions.last_kwargs["system_instruction"], "sys")
        self.assertEqual(client.interactions.last_kwargs["input"][1]["type"], "image")

    def test_stream_cancel_and_error_event(self) -> None:
        cancel_ev = threading.Event()

        def make_events(_kwargs):
            yield SimpleNamespace(
                event_type="step.delta",
                delta=SimpleNamespace(type="text", text="first"),
            )
            cancel_ev.set()
            yield SimpleNamespace(
                event_type="step.delta",
                delta=SimpleNamespace(type="text", text="second"),
            )

        chunks: list[str] = []
        done: list[tuple] = []
        client = _FakeClient(make_events)
        cb = StreamCallbacks(
            on_delta=chunks.append,
            on_status=lambda _s: None,
            on_complete=lambda iid, tok: done.append((iid, tok)),
            on_error=lambda _e: None,
        )
        stream_interaction(
            client=client,
            model="gemini-4-hydrogen",
            prompt_text="hi",
            cancel_event=cancel_ev,
            callbacks=cb,
        )
        self.assertEqual(chunks, ["first"])
        self.assertEqual(done, [])

        # Error event test
        def err_events(_kwargs):
            yield SimpleNamespace(
                event_type="error",
                error=SimpleNamespace(message="429 RESOURCE_EXHAUSTED"),
            )

        err_client = _FakeClient(err_events)
        errors: list[str] = []
        cb2 = StreamCallbacks(
            on_delta=lambda _d: None,
            on_status=lambda _s: None,
            on_complete=lambda _i, _t: None,
            on_error=errors.append,
        )
        stream_interaction(
            client=err_client,
            model="gemini-4-hydrogen",
            prompt_text="hi",
            callbacks=cb2,
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("429", errors[0])

    def test_error_mapping(self) -> None:
        self.assertIn("API Key", format_gemini_error(RuntimeError("401 UNAUTHENTICATED")))
        self.assertIn("代理", format_gemini_error(RuntimeError("SSLEOFError timed out")))


class TestGlassWidgets(unittest.TestCase):
    def test_aurora_banner_dimensions(self) -> None:
        banner = render_aurora_banner(430, 56)
        self.assertEqual(banner.mode, "RGB")
        self.assertEqual(banner.size, (430, 56))

    def test_liquid_glass_palettes_and_states(self) -> None:
        for palette_name in PALETTES:
            for state in ("normal", "hover", "pressed", "active"):
                tex = render_liquid_glass_texture(120, 82, 20, palette_name, state=state)
                self.assertEqual(tex.mode, "RGB")
                self.assertEqual(tex.size, (120, 82))

        normal_bytes = render_liquid_glass_texture(120, 82, 20, "blinding", "normal").tobytes()
        hover_bytes = render_liquid_glass_texture(120, 82, 20, "blinding", "hover").tobytes()
        self.assertNotEqual(normal_bytes, hover_bytes)


class TestPackaging(unittest.TestCase):
    def test_author_constant(self) -> None:
        self.assertEqual(APP_AUTHOR, "tianx")

    def test_icon_generation(self) -> None:
        img = render_app_icon_image(128)
        self.assertEqual(img.mode, "RGBA")
        self.assertEqual(img.size, (128, 128))
        with tempfile.TemporaryDirectory() as tmpdir:
            ico_path = generate_app_icon(Path(tmpdir) / "app_icon.ico")
            self.assertTrue(ico_path.exists())
            self.assertGreater(ico_path.stat().st_size, 1000)
            with Image.open(ico_path) as loaded:
                self.assertEqual(loaded.format, "ICO")


class _MockSSEResponse:
    def __init__(self, lines: list[str], status_code: int = 200) -> None:
        self._lines = lines
        self.status_code = status_code

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def iter_lines(self):
        for ln in self._lines:
            yield ln

    def read(self) -> bytes:
        return "\n".join(self._lines).encode("utf-8")


class _MockHttpxClient:
    def __init__(self, lines: list[str], status_code: int = 200) -> None:
        self._lines = lines
        self._status_code = status_code
        self.last_request: dict = {}

    def stream(self, method: str, url: str, headers=None, json=None):
        self.last_request = {"method": method, "url": url, "headers": headers, "json": json}
        return _MockSSEResponse(self._lines, status_code=self._status_code)


class TestMultiProviderClient(unittest.TestCase):
    def test_openai_compatible_sse_and_history(self) -> None:
        sse_lines = [
            'data: {"choices":[{"delta":{"content":"你好，"}}]}',
            'data: {"choices":[{"delta":{"content":"GPT！"}}],"usage":{"total_tokens":88}}',
            "data: [DONE]",
        ]
        mock_http = _MockHttpxClient(sse_lines)
        chunks: list[str] = []
        done: list[tuple] = []
        errors: list[str] = []
        cb = StreamCallbacks(
            on_delta=chunks.append,
            on_status=lambda _s: None,
            on_complete=lambda iid, tok: done.append((iid, tok)),
            on_error=errors.append,
        )
        stream_openai_compatible(
            base_url="https://api.openai.com/v1",
            api_key="sk-test",
            model="gpt-4o-mini",
            prompt_text="继续解释",
            image_b64="YWJj",
            image_mime="image/jpeg",
            system_instruction="sys",
            conversation_history=[
                {"role": "user", "text": "初始识屏"},
                {"role": "assistant", "text": "第一轮回答"},
            ],
            callbacks=cb,
            http_client=mock_http,  # type: ignore[arg-type]
        )
        self.assertEqual("".join(chunks), "你好，GPT！")
        self.assertEqual(done, [(None, 88)])
        self.assertEqual(errors, [])
        self.assertEqual(mock_http.last_request["url"], "https://api.openai.com/v1/chat/completions")
        self.assertEqual(mock_http.last_request["headers"]["Authorization"], "Bearer sk-test")
        msgs = mock_http.last_request["json"]["messages"]
        self.assertEqual(msgs[0]["role"], "system")
        self.assertEqual(msgs[1]["content"][1]["type"], "image_url")
        self.assertEqual(msgs[3]["content"], "继续解释")

    def test_anthropic_sse_and_image_block(self) -> None:
        sse_lines = [
            'data: {"type":"message_start","message":{"usage":{"input_tokens":30}}}',
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Claude "}}',
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"OK"}}',
            'data: {"type":"message_delta","usage":{"output_tokens":12}}',
        ]
        mock_http = _MockHttpxClient(sse_lines)
        chunks: list[str] = []
        done: list[tuple] = []
        errors: list[str] = []
        cb = StreamCallbacks(
            on_delta=chunks.append,
            on_status=lambda _s: None,
            on_complete=lambda iid, tok: done.append((iid, tok)),
            on_error=errors.append,
        )
        stream_anthropic(
            base_url="https://api.anthropic.com",
            api_key="sk-ant-test",
            model="claude-sonnet-4-20250514",
            prompt_text="识别图片",
            image_b64="YWJj",
            image_mime="image/jpeg",
            system_instruction="sys",
            callbacks=cb,
            http_client=mock_http,  # type: ignore[arg-type]
        )
        self.assertEqual("".join(chunks), "Claude OK")
        self.assertEqual(done, [(None, 42)])
        self.assertEqual(errors, [])
        self.assertEqual(mock_http.last_request["url"], "https://api.anthropic.com/v1/messages")
        self.assertEqual(mock_http.last_request["headers"]["x-api-key"], "sk-ant-test")
        user_content = mock_http.last_request["json"]["messages"][0]["content"]
        self.assertEqual(user_content[0]["type"], "image")
        self.assertEqual(user_content[0]["source"]["data"], "YWJj")

    def test_provider_error_mapping(self) -> None:
        self.assertIn("401/403", format_provider_error("OpenAI", RuntimeError("HTTP 401 unauthorized")))
        self.assertIn("429", format_provider_error("智谱", RuntimeError("HTTP 429 rate limit")))
        self.assertIn("404", format_provider_error("自定义", RuntimeError("HTTP 404 model_not_found")))
        self.assertIn("Ollama", format_provider_error("本地 Ollama", RuntimeError("Connection refused 127.0.0.1:11434")))
        self.assertIn("代理", format_provider_error("Claude", RuntimeError("SSLEOFError timed out")))

    def test_reasoning_and_fetch_models(self) -> None:
        class _JsonResp:
            def __init__(self, status_code: int, payload: dict) -> None:
                self.status_code = status_code
                self._payload = payload

            def json(self) -> dict:
                return self._payload

            def read(self) -> bytes:
                return json.dumps(self._payload).encode("utf-8")

        class _ReasoningHttp:
            def __init__(self) -> None:
                self.last_get = ""

            def stream(self, method: str, url: str, headers=None, json=None):
                lines = [
                    'data: {"choices":[{"delta":{"reasoning_content":"先分析"}}]}',
                    'data: {"choices":[{"delta":{"content":"结论 OK"}}]}',
                    'data: [DONE]',
                ]
                return _MockSSEResponse(lines, status_code=200)

            def get(self, url: str, headers=None):
                self.last_get = url
                return _JsonResp(200, {"data": [{"id": "gpt-4o"}, {"id": "gpt-4o-mini"}]})

        http = _ReasoningHttp()
        thoughts: list[str] = []
        chunks: list[str] = []
        stream_openai_compatible(
            base_url="https://api.example.com/v1",
            api_key="sk-test",
            model="reasoning-vl",
            prompt_text="hi",
            callbacks=StreamCallbacks(
                on_delta=chunks.append,
                on_status=lambda _s: None,
                on_complete=lambda _i, _t: None,
                on_error=lambda _e: None,
                on_thought=thoughts.append,
            ),
            http_client=http,  # type: ignore[arg-type]
        )
        self.assertEqual("".join(thoughts), "先分析")
        self.assertEqual("".join(chunks), "结论 OK")

        ok, models, _msg = fetch_provider_models(
            "openai",
            api_key="sk-test",
            base_url="https://api.openai.com/v1",
            http_client=http,  # type: ignore[arg-type]
        )
        self.assertTrue(ok)
        self.assertEqual(models, ["gpt-4o", "gpt-4o-mini"])
        self.assertEqual(http.last_get, "https://api.openai.com/v1/models")


class TestV21Enhancements(unittest.TestCase):
    def test_dpapi_roundtrip_and_encrypted_config(self) -> None:
        enc = dpapi_encrypt_str("my-secret-value")
        self.assertTrue(enc.startswith("dpapi:"))
        self.assertNotIn("my-secret-value", enc)
        self.assertEqual(dpapi_decrypt_str(enc), "my-secret-value")
        self.assertEqual(dpapi_decrypt_str("plain-legacy-key"), "plain-legacy-key")

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            mgr = ConfigManager(cfg_path)
            mgr.set_provider_settings("openai", "sk-hidden-secret", "https://api.openai.com/v1", "gpt-4o")
            mgr.save()
            disk_txt = cfg_path.read_text(encoding="utf-8")
            self.assertIn("dpapi:", disk_txt)
            self.assertNotIn("sk-hidden-secret", disk_txt)

            mgr2 = ConfigManager(cfg_path)
            self.assertEqual(mgr2.get_effective_api_key("openai"), "sk-hidden-secret")

    def test_custom_presets_and_history_store(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            hist_path = Path(tmpdir) / "history.json"
            mgr = ConfigManager(cfg_path)
            key = mgr.save_custom_preset("", "OCR 提纯", "📄", "仅输出图片中的所有文字。")
            self.assertIn(key, mgr.get_all_presets())
            mgr2 = ConfigManager(cfg_path)
            self.assertEqual(mgr2.get_all_presets()[key][0], "OCR 提纯")
            self.assertTrue(mgr2.delete_custom_preset(key))
            self.assertFalse(mgr2.delete_custom_preset("smart"))

            store = HistoryStore(hist_path)
            img = Image.new("RGB", (640, 400), "#102030")
            thumb_b64 = HistoryStore.encode_thumbnail(img)
            store.save_entries([{"timestamp": "12:00:00", "thumb_b64": thumb_b64, "messages": []}])
            loaded = store.load()
            self.assertEqual(len(loaded), 1)
            decoded = HistoryStore.decode_thumbnail(loaded[0]["thumb_b64"])
            self.assertIsNotNone(decoded)

    def test_markdown_table_and_math_prettify(self) -> None:
        md = (
            "结果：$\\frac{a+b}{2} \\ge \\sqrt{ab}$，且 `$raw_x$` 不变。\n\n"
            "| 厂商 | 状态 |\n"
            "| --- | --- |\n"
            "| Gemini | Ready |\n"
        )
        pretty = prettify_math(md)
        self.assertIn("(a+b)/(2)", pretty)
        self.assertIn("≥", pretty)
        self.assertIn("√(ab)", pretty)
        self.assertIn("`$raw_x$`", pretty)

        blocks = parse_markdown_blocks(md)
        types = [b["type"] for b in blocks]
        self.assertIn("table", types)
        tbl = [b for b in blocks if b["type"] == "table"][0]
        self.assertEqual(tbl["headers"], ["厂商", "状态"])
        self.assertEqual(tbl["rows"], [["Gemini", "Ready"]])


if __name__ == "__main__":
    unittest.main()
