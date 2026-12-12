"""Configuration management and prompt presets for Screen Gemini Sidebar."""

from __future__ import annotations

import base64
import io
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from win_utils import dpapi_decrypt_str, dpapi_encrypt_str

APP_DIR = Path(__file__).resolve().parent
APPDATA_CONFIG_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "ScreenGeminiSidebar"
DEFAULT_CONFIG_PATH = APPDATA_CONFIG_DIR / "config.json"
LEGACY_CONFIG_PATH = APP_DIR / "config.json"

APP_AUTHOR = "tianx"
APP_VERSION = "2.1"

PROVIDERS: Dict[str, Dict[str, Any]] = {
    "gemini": {
        "label": "Google Gemini",
        "short": "Gemini",
        "protocol": "gemini",
        "base_url": "",
        "default_model": "gemini-4-hydrogen",
        "models": (
            "gemini-4-hydrogen",
            "gemini-4-neon",
            "gemini-4-argon",
            "gemini-3.5-flash-lite",
        ),
        "requires_key": True,
        "env_var": "GEMINI_API_KEY",
        "key_url": "https://aistudio.google.com/api-keys",
    },
    "openai": {
        "label": "OpenAI (GPT)",
        "short": "OpenAI",
        "protocol": "openai_compat",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "models": ("gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1"),
        "requires_key": True,
        "env_var": "OPENAI_API_KEY",
        "key_url": "https://platform.openai.com/api-keys",
    },
    "anthropic": {
        "label": "Anthropic (Claude)",
        "short": "Claude",
        "protocol": "anthropic",
        "base_url": "https://api.anthropic.com",
        "default_model": "claude-sonnet-4-20250514",
        "models": (
            "claude-sonnet-4-20250514",
            "claude-3-7-sonnet-latest",
            "claude-3-5-haiku-latest",
        ),
        "requires_key": True,
        "env_var": "ANTHROPIC_API_KEY",
        "key_url": "https://console.anthropic.com/settings/keys",
    },
    "zhipu": {
        "label": "智谱清言 (GLM 视觉)",
        "short": "智谱",
        "protocol": "openai_compat",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "default_model": "glm-4v-flash",
        "models": ("glm-4v-flash", "glm-4v-plus", "glm-4.1v-thinking-flash"),
        "requires_key": True,
        "env_var": "ZHIPU_API_KEY",
        "key_url": "https://open.bigmodel.cn/usercenter/apikeys",
    },
    "qwen": {
        "label": "通义千问 (Qwen-VL)",
        "short": "通义",
        "protocol": "openai_compat",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-vl-plus",
        "models": ("qwen-vl-plus", "qwen-vl-max", "qwen2.5-vl-72b-instruct"),
        "requires_key": True,
        "env_var": "DASHSCOPE_API_KEY",
        "key_url": "https://bailian.console.aliyun.com/",
    },
    "siliconflow": {
        "label": "硅基流动 (SiliconFlow)",
        "short": "硅基",
        "protocol": "openai_compat",
        "base_url": "https://api.siliconflow.cn/v1",
        "default_model": "Qwen/Qwen2.5-VL-72B-Instruct",
        "models": (
            "Qwen/Qwen2.5-VL-72B-Instruct",
            "Qwen/Qwen2.5-VL-32B-Instruct",
            "Pro/Qwen/Qwen2.5-VL-7B-Instruct",
        ),
        "requires_key": True,
        "env_var": "SILICONFLOW_API_KEY",
        "key_url": "https://cloud.siliconflow.cn/account/ak",
    },
    "openrouter": {
        "label": "OpenRouter",
        "short": "OpenRouter",
        "protocol": "openai_compat",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-4o-mini",
        "models": (
            "openai/gpt-4o-mini",
            "anthropic/claude-sonnet-4",
            "google/gemini-4-hydrogen",
        ),
        "requires_key": True,
        "env_var": "OPENROUTER_API_KEY",
        "key_url": "https://openrouter.ai/keys",
    },
    "ollama": {
        "label": "本地 Ollama（免 Key）",
        "short": "Ollama",
        "protocol": "openai_compat",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "qwen2.5vl",
        "models": ("qwen2.5vl", "llama3.2-vision", "gemma3"),
        "requires_key": False,
        "env_var": "",
        "key_url": "https://ollama.com/",
    },
    "custom": {
        "label": "自定义 OpenAI 兼容接口",
        "short": "自定义",
        "protocol": "openai_compat",
        "base_url": "",
        "default_model": "",
        "models": (),
        "requires_key": True,
        "env_var": "CUSTOM_API_KEY",
        "key_url": "",
    },
}

PROVIDER_ORDER: Tuple[str, ...] = tuple(PROVIDERS.keys())
AVAILABLE_MODELS = PROVIDERS["gemini"]["models"]

# Preset key -> (label, icon, prompt_text)
PRESETS: Dict[str, Tuple[str, str, str]] = {
    "smart": (
        "智能识别",
        "✨",
        (
            "请自动识别并理解这张屏幕截图的核心内容，并按以下策略直接给出最有用的中文回答：\n"
            "1. 如果是代码、报错或终端日志：指出根本原因并给出可直接使用的修复代码/命令。\n"
            "2. 如果是题目、数学/逻辑问题或选择题：先给出明确答案，再给出简洁推导步骤。\n"
            "3. 如果是外文网页、文档或对话：自然流畅地翻译为中文，并提炼核心要点。\n"
            "4. 如果是图表、界面或普通文本：总结关键信息并给出可执行的建议。\n"
            "请结构清晰、重点突出、避免客套话。"
        ),
    ),
    "translate": (
        "翻译提炼",
        "🌐",
        (
            "请将截图中所有外文内容准确、自然地翻译成中文，"
            "如果内容较长，请在最后用 3~5 条要点总结核心意思。"
        ),
    ),
    "code": (
        "代码排错",
        "🐛",
        (
            "请分析截图中的代码、报错信息或终端日志："
            "1) 用一句话说明问题根因；2) 给出修复后的关键代码或命令；3) 如有潜在坑点简要点出。"
        ),
    ),
    "summary": (
        "要点总结",
        "📝",
        (
            "请对截图中的文章、PPT、表格或聊天内容进行结构化提炼，"
            "用简洁的中文分条列出核心观点、关键数据和行动项。"
        ),
    ),
    "solve": (
        "解题推导",
        "🧮",
        (
            "请解答截图中的问题或试题：先在第一行给出明确的最终答案/结论，"
            "随后按步骤简洁清晰地写出关键推导过程。"
        ),
    ),
}

SYSTEM_INSTRUCTION = (
    "你是“屏识 AI”，一个运行在用户桌面右侧边栏的极速屏幕助手。"
    "你会收到用户截取的屏幕画面与简短指令，请始终使用简洁、准确、条理清晰的中文回答，"
    "善用标准 Markdown（标题、加粗、分点列表、代码块）提升可读性。"
    "优先给出核心答案或结论，再补充必要细节；如果截图模糊或缺少上下文，请直接说明缺什么。"
)


def _clamp_int(value: object, default: int, min_val: int, max_val: int) -> int:
    try:
        num = int(value)
    except (TypeError, ValueError):
        return default
    return max(min_val, min(max_val, num))


def _clamp_float(value: object, default: float, min_val: float, max_val: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return max(min_val, min(max_val, num))


@dataclass
class AppConfig:
    """Application settings persisted in JSON."""

    provider: str = "gemini"
    provider_configs: Dict[str, Dict[str, str]] = field(default_factory=dict)
    api_key: str = ""
    model: str = "gemini-4-hydrogen"
    proxy: str = ""
    hotkey_region: str = "Alt+Q"
    hotkey_fullscreen: str = "Alt+S"
    hotkey_toggle: str = "Alt+A"
    default_preset: str = "smart"
    custom_presets: Dict[str, Dict[str, str]] = field(default_factory=dict)
    sidebar_width: int = 430
    opacity: float = 0.96
    always_on_top: bool = True
    capture_mode_instant: str = "active_window"
    edge_pill_y_ratio: float = 0.42

    def normalize(self) -> "AppConfig":
        """Clamp numeric fields, migrate legacy keys, and validate provider configs."""
        prov = str(self.provider or "gemini").strip()
        self.provider = prov if prov in PROVIDERS else "gemini"

        raw_cfgs = self.provider_configs if isinstance(self.provider_configs, dict) else {}
        cleaned_cfgs: Dict[str, Dict[str, str]] = {}
        for pid, entry in raw_cfgs.items():
            if pid not in PROVIDERS or not isinstance(entry, dict):
                continue
            meta = PROVIDERS[pid]
            cleaned_cfgs[pid] = {
                "api_key": dpapi_decrypt_str(str(entry.get("api_key", "") or "").strip()),
                "base_url": str(entry.get("base_url", meta["base_url"]) or "").strip(),
                "model": str(entry.get("model", meta["default_model"]) or "").strip()
                or meta["default_model"],
            }

        legacy_key = dpapi_decrypt_str(str(self.api_key or "").strip())
        legacy_model = str(self.model or "").strip()
        active_meta = PROVIDERS[self.provider]

        # Migrate legacy top-level api_key / model seamlessly into provider_configs
        if self.provider not in cleaned_cfgs:
            cleaned_cfgs[self.provider] = {
                "api_key": legacy_key,
                "base_url": active_meta["base_url"],
                "model": legacy_model or active_meta["default_model"],
            }
        else:
            if legacy_key and not cleaned_cfgs[self.provider]["api_key"]:
                cleaned_cfgs[self.provider]["api_key"] = legacy_key
            if legacy_model and not cleaned_cfgs[self.provider]["model"]:
                cleaned_cfgs[self.provider]["model"] = legacy_model

        self.provider_configs = cleaned_cfgs
        active_entry = cleaned_cfgs[self.provider]
        self.api_key = active_entry["api_key"]
        self.model = active_entry["model"] or active_meta["default_model"]

        raw_presets = self.custom_presets if isinstance(self.custom_presets, dict) else {}
        cleaned_presets: Dict[str, Dict[str, str]] = {}
        for pkey, entry in raw_presets.items():
            if pkey in PRESETS or not isinstance(entry, dict):
                continue
            label = str(entry.get("label", "") or "").strip()
            prompt = str(entry.get("prompt", "") or "").strip()
            icon = str(entry.get("icon", "✦") or "✦").strip()[:4] or "✦"
            if label and prompt:
                cleaned_presets[str(pkey).strip()] = {
                    "label": label,
                    "icon": icon,
                    "prompt": prompt,
                }
        self.custom_presets = cleaned_presets

        self.proxy = str(self.proxy or "").strip()
        self.hotkey_region = str(self.hotkey_region or "Alt+Q").strip() or "Alt+Q"
        self.hotkey_fullscreen = str(self.hotkey_fullscreen or "Alt+S").strip() or "Alt+S"
        self.hotkey_toggle = str(self.hotkey_toggle or "Alt+A").strip() or "Alt+A"
        if self.default_preset not in PRESETS and self.default_preset not in cleaned_presets:
            self.default_preset = "smart"
        self.sidebar_width = _clamp_int(self.sidebar_width, 430, 340, 720)
        self.opacity = round(_clamp_float(self.opacity, 0.96, 0.75, 1.0), 2)
        self.always_on_top = bool(self.always_on_top)
        if self.capture_mode_instant not in ("active_window", "primary_screen"):
            self.capture_mode_instant = "active_window"
        self.edge_pill_y_ratio = round(
            _clamp_float(self.edge_pill_y_ratio, 0.42, 0.05, 0.90), 3
        )
        return self


class ConfigManager:
    """Loads, validates, and persists AppConfig to JSON with DPAPI key protection."""

    def __init__(self, config_path: Path | str | None = None) -> None:
        self._is_default_path = config_path is None
        self.path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
        self.config = AppConfig()
        self.load()

    def load(self) -> AppConfig:
        """Load configuration from disk, migrating legacy app-dir config if needed."""
        data: dict = {}
        source_path = self.path
        migrated_from_legacy = False
        if not self.path.exists() and self._is_default_path and LEGACY_CONFIG_PATH.exists():
            source_path = LEGACY_CONFIG_PATH
            migrated_from_legacy = True

        if source_path.exists():
            try:
                raw = source_path.read_text(encoding="utf-8")
                loaded = json.loads(raw)
                if isinstance(loaded, dict):
                    data = loaded
            except (OSError, json.JSONDecodeError):
                data = {}

        defaults = asdict(AppConfig())
        merged = {k: data.get(k, defaults[k]) for k in defaults}
        self.config = AppConfig(**merged).normalize()
        if not self.path.exists() or migrated_from_legacy:
            self.save()
        return self.config

    def save(self) -> None:
        """Normalize and write current configuration to disk (DPAPI-encrypting API keys)."""
        self.config.normalize()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(self.config)
        if payload.get("api_key"):
            payload["api_key"] = dpapi_encrypt_str(payload["api_key"])
        cfgs = payload.get("provider_configs")
        if isinstance(cfgs, dict):
            for entry in cfgs.values():
                if isinstance(entry, dict) and entry.get("api_key"):
                    entry["api_key"] = dpapi_encrypt_str(entry["api_key"])
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def get_all_presets(self) -> Dict[str, Tuple[str, str, str]]:
        """Return built-in PRESETS merged with user-defined custom_presets."""
        merged: Dict[str, Tuple[str, str, str]] = dict(PRESETS)
        for pkey, entry in self.config.custom_presets.items():
            merged[pkey] = (entry["label"], entry["icon"], entry["prompt"])
        return merged

    def save_custom_preset(self, key: str, label: str, icon: str, prompt: str) -> str:
        """Create or update a custom preset instruction and persist to disk."""
        clean_label = str(label or "").strip()
        clean_prompt = str(prompt or "").strip()
        clean_icon = str(icon or "✦").strip()[:4] or "✦"
        if not clean_label or not clean_prompt:
            raise ValueError("预设名称和指令内容不能为空")

        clean_key = re.sub(r"[^a-zA-Z0-9_-]", "", str(key or "").strip())
        if not clean_key or clean_key in PRESETS:
            slug = re.sub(r"[^a-zA-Z0-9_-]", "", clean_label.lower().replace(" ", "_"))
            base = f"custom_{slug or 'mode'}"
            clean_key = base
            idx = 2
            while clean_key in PRESETS or clean_key in self.config.custom_presets:
                clean_key = f"{base}_{idx}"
                idx += 1

        self.config.custom_presets[clean_key] = {
            "label": clean_label,
            "icon": clean_icon,
            "prompt": clean_prompt,
        }
        self.save()
        return clean_key

    def delete_custom_preset(self, key: str) -> bool:
        """Delete a user-defined preset; returns False for built-ins or missing keys."""
        if key in PRESETS or key not in self.config.custom_presets:
            return False
        del self.config.custom_presets[key]
        if self.config.default_preset == key:
            self.config.default_preset = "smart"
        self.save()
        return True

    def get_provider_meta(self, provider_id: Optional[str] = None) -> Dict[str, Any]:
        """Return metadata dict for the specified or active provider."""
        pid = provider_id if provider_id in PROVIDERS else self.config.provider
        if pid not in PROVIDERS:
            pid = "gemini"
        return PROVIDERS[pid]

    def get_provider_settings(self, provider_id: Optional[str] = None) -> Dict[str, str]:
        """Return {api_key, base_url, model} for the specified or active provider."""
        pid = provider_id if provider_id in PROVIDERS else self.config.provider
        if pid not in PROVIDERS:
            pid = "gemini"
        meta = PROVIDERS[pid]
        stored = self.config.provider_configs.get(pid, {})
        return {
            "api_key": str(stored.get("api_key", "") or "").strip(),
            "base_url": str(stored.get("base_url", meta["base_url"]) or "").strip(),
            "model": str(stored.get("model", meta["default_model"]) or "").strip()
            or meta["default_model"],
        }

    def set_provider_settings(
        self,
        provider_id: str,
        api_key: str,
        base_url: str,
        model: str,
    ) -> None:
        """Store per-provider credentials & endpoint settings cleanly."""
        pid = provider_id if provider_id in PROVIDERS else "gemini"
        meta = PROVIDERS[pid]
        clean_key = str(api_key or "").strip()
        clean_url = str(base_url or "").strip()
        if not clean_url and pid != "custom":
            clean_url = meta["base_url"]
        clean_model = str(model or "").strip() or meta["default_model"]

        self.config.provider_configs[pid] = {
            "api_key": clean_key,
            "base_url": clean_url,
            "model": clean_model,
        }
        if pid == self.config.provider:
            self.config.api_key = clean_key
            self.config.model = clean_model

    def get_effective_api_key(self, provider_id: Optional[str] = None) -> str:
        """Return configured API key for provider or fall back to its env var."""
        pid = provider_id if provider_id in PROVIDERS else self.config.provider
        if pid not in PROVIDERS:
            pid = "gemini"
        settings = self.get_provider_settings(pid)
        if settings["api_key"]:
            return settings["api_key"]
        if pid == self.config.provider and self.config.api_key:
            return self.config.api_key
        env_name = PROVIDERS[pid].get("env_var", "")
        return os.environ.get(env_name, "").strip() if env_name else ""

    def is_provider_ready(self, provider_id: Optional[str] = None) -> bool:
        """Return True when active/given provider has all required credentials & fields."""
        pid = provider_id if provider_id in PROVIDERS else self.config.provider
        if pid not in PROVIDERS:
            pid = "gemini"
        meta = PROVIDERS[pid]
        settings = self.get_provider_settings(pid)
        if meta.get("requires_key", True) and not self.get_effective_api_key(pid):
            return False
        if not settings["model"]:
            return False
        if pid == "custom" and not settings["base_url"]:
            return False
        return True


class HistoryStore:
    """Persists recent capture sessions (up to 30 entries) with compact thumbnails."""

    MAX_ITEMS = 30

    def __init__(self, history_path: Path | str | None = None) -> None:
        self.path = Path(history_path) if history_path else (APPDATA_CONFIG_DIR / "history.json")

    def load(self) -> List[Dict[str, Any]]:
        """Load saved session dictionaries from disk."""
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [item for item in data if isinstance(item, dict)][-self.MAX_ITEMS :]
        except (OSError, json.JSONDecodeError):
            pass
        return []

    def save_entries(self, entries: List[Dict[str, Any]]) -> None:
        """Write normalized session list to disk."""
        trimmed = entries[-self.MAX_ITEMS :]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(trimmed, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def encode_thumbnail(img) -> str:
        """Encode PIL Image into compact JPEG base64 thumbnail (<=320px)."""
        try:
            rgb = img.convert("RGB")
            rgb.thumbnail((320, 200))
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=72, optimize=True)
            return base64.b64encode(buf.getvalue()).decode("ascii")
        except Exception:
            return ""

    @staticmethod
    def decode_thumbnail(thumb_b64: str):
        """Decode base64 JPEG thumbnail back into PIL Image, or None."""
        if not thumb_b64:
            return None
        try:
            from PIL import Image

            raw = base64.b64decode(thumb_b64.encode("ascii"))
            return Image.open(io.BytesIO(raw)).convert("RGB")
        except Exception:
            return None
