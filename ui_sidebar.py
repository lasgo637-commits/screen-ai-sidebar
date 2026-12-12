"""Desktop floating sidebar UI with Blinding Lights Liquid Glass aesthetics."""

from __future__ import annotations

import threading
import time
import tkinter as tk
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Callable, Dict, List, Optional, Set

from PIL import Image, ImageTk

from ai_client import (
    StreamCallbacks,
    fetch_provider_models,
    stream_provider_response,
    test_provider_connection,
)
from capture import (
    AnnotatePopup,
    SnipOverlay,
    capture_instant,
    encode_image_for_gemini,
    grab_clipboard_image,
)
from config import (
    APP_AUTHOR,
    APP_DIR,
    APP_VERSION,
    PRESETS,
    PROVIDER_ORDER,
    PROVIDERS,
    SYSTEM_INSTRUCTION,
    ConfigManager,
    HistoryStore,
)
from glass_widgets import (
    LiquidGlassPill,
    LiquidGlassTile,
    render_aurora_banner,
)
from markdown_view import MarkdownRenderer
from win_utils import (
    GlobalHotkeyManager,
    TrayIconManager,
    apply_windows11_glass_chrome,
    get_foreground_hwnd,
    get_window_hwnd,
    get_work_area,
    is_autostart_enabled,
    set_autostart,
)

# Blinding Lights Obsidian & Glass Palette
BG_ROOT = "#090910"
BG_CARD = "#11121C"
BG_VIEWPORT = "#0E1019"
BG_ELEVATED = "#1A1C2A"
BG_INPUT = "#12131F"
BORDER_SUBTLE = "#26283B"
BORDER_GLASS_ONBOARDING = "#3A2644"
BORDER_FOCUS = "#FF2A5F"
ACCENT_PRIMARY = "#FF2A5F"
ACCENT_AMBER = "#FFB347"
ACCENT_CAPTURE = "#38BDF8"
TEXT_PRIMARY = "#F8FAFC"
TEXT_SECONDARY = "#94A3B8"
TEXT_MUTED = "#64748B"
SUCCESS_FG = "#34D399"
ERROR_FG = "#F87171"
WARNING_FG = "#FBBF24"

FONT_UI = "Microsoft YaHei UI"
FONT_CODE = "Consolas"


def _apply_app_icon(win: tk.Misc) -> None:
    """Attach generated multi-resolution .ico icon to a Tk window if available."""
    icon_path = APP_DIR / "assets" / "app_icon.ico"
    if icon_path.exists():
        try:
            win.iconbitmap(str(icon_path))  # type: ignore[attr-defined]
        except Exception:
            pass


@dataclass
class SessionRecord:
    """Represents one screen capture session and its follow-up thread."""

    timestamp: str
    source_label: str
    preset_key: str
    image: Image.Image
    image_b64: str
    image_mime: str
    dimensions: tuple[int, int]
    messages: List[Dict[str, str]] = field(default_factory=list)
    interaction_id: Optional[str] = None
    total_tokens: Optional[int] = None
    elapsed_sec: Optional[float] = None


class _AuroraHeader(tk.Canvas):
    """Dynamic Blinding Lights aurora banner canvas that adapts to resize."""

    def __init__(self, master: tk.Misc, height: int = 56, bg_hex: str = BG_ROOT) -> None:
        super().__init__(
            master,
            height=height,
            bg=bg_hex,
            highlightthickness=0,
            bd=0,
        )
        self._height = height
        self._bg_hex = bg_hex
        self._rendered_w = 0
        self._bg_photo: Optional[ImageTk.PhotoImage] = None
        self._bg_item: Optional[int] = None
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event: tk.Event) -> None:
        w = int(event.width)
        if w < 16 or w == self._rendered_w:
            return
        self._rendered_w = w
        img = render_aurora_banner(w, self._height, bg_hex=self._bg_hex)
        self._bg_photo = ImageTk.PhotoImage(img)
        if self._bg_item is None:
            self._bg_item = self.create_image(0, 0, anchor="nw", image=self._bg_photo)
            self.tag_lower(self._bg_item)
        else:
            self.itemconfigure(self._bg_item, image=self._bg_photo)


class EdgePillWindow(tk.Toplevel):
    """Collapsed right-edge floating dock with square Liquid Glass action tiles."""

    WIDTH = 48
    HEIGHT = 174

    def __init__(
        self,
        master: tk.Misc,
        cfg_mgr: ConfigManager,
        on_expand: Callable[[], None],
        on_region: Callable[[], None],
        on_instant: Callable[[], None],
    ) -> None:
        super().__init__(master)
        self._cfg_mgr = cfg_mgr
        self._on_expand = on_expand
        self._on_region = on_region
        self._on_instant = on_instant
        self._drag_start_y = 0
        self._drag_win_y = 0
        self._moved = False

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.95)
        self.configure(bg=BG_ROOT, highlightbackground="#3A2644", highlightthickness=1)

        self._build_ui()
        self.reposition()
        self.update_idletasks()
        apply_windows11_glass_chrome(self)

    def _build_ui(self) -> None:
        drag_bar = tk.Label(
            self,
            text="⋯",
            font=(FONT_UI, 9, "bold"),
            fg=TEXT_MUTED,
            bg=BG_ROOT,
            cursor="fleur",
            pady=2,
        )
        drag_bar.pack(fill="x", pady=(2, 2))
        drag_bar.bind("<ButtonPress-1>", self._start_drag)
        drag_bar.bind("<B1-Motion>", self._on_drag)
        drag_bar.bind("<ButtonRelease-1>", self._end_drag)

        tiles = [
            ("✦", "blinding", self._on_expand),
            ("✂", "prism", self._on_region),
            ("⚡", "violet", self._on_instant),
        ]
        for icon, palette, cmd in tiles:
            tile = LiquidGlassTile(
                self,
                icon=icon,
                palette=palette,
                radius=12,
                width=38,
                height=38,
                bg_hex=BG_ROOT,
                glow_pad=3,
                icon_size=13,
                command=cmd,
            )
            tile.pack(padx=4, pady=4)

    def reposition(self) -> None:
        wl, wt, wr, wb = get_work_area()
        avail_h = max(200, wb - wt - self.HEIGHT)
        y = wt + int(avail_h * self._cfg_mgr.config.edge_pill_y_ratio)
        x = wr - self.WIDTH
        self.geometry(f"{self.WIDTH}x{self.HEIGHT}+{x}+{y}")

    def _start_drag(self, event: tk.Event) -> None:
        self._drag_start_y = event.y_root
        self._drag_win_y = self.winfo_y()
        self._moved = False

    def _on_drag(self, event: tk.Event) -> None:
        dy = event.y_root - self._drag_start_y
        if abs(dy) > 2:
            self._moved = True
        _, wt, wr, wb = get_work_area()
        new_y = max(wt + 8, min(wb - self.HEIGHT - 8, self._drag_win_y + dy))
        self.geometry(f"{self.WIDTH}x{self.HEIGHT}+{wr - self.WIDTH}+{new_y}")

    def _end_drag(self, _event: tk.Event) -> None:
        if not self._moved:
            return
        _, wt, _, wb = get_work_area()
        avail_h = max(1, wb - wt - self.HEIGHT)
        ratio = (self.winfo_y() - wt) / float(avail_h)
        self._cfg_mgr.config.edge_pill_y_ratio = max(0.05, min(0.90, ratio))
        self._cfg_mgr.save()


class SettingsDialog(tk.Toplevel):
    """Modal configuration dialog styled with Blinding Lights Liquid Glass."""

    def __init__(
        self,
        master: tk.Misc,
        cfg_mgr: ConfigManager,
        on_saved: Callable[[], Dict[str, str]],
        on_quit_app: Callable[[], None],
    ) -> None:
        super().__init__(master)
        self._cfg_mgr = cfg_mgr
        self._on_saved = on_saved
        self._on_quit_app = on_quit_app
        self._show_key = False

        self.title("屏识 AI · 设置")
        self.configure(bg=BG_ROOT)
        self.attributes("-topmost", True)
        self.resizable(False, False)

        cfg = cfg_mgr.config
        self._current_pid = cfg.provider if cfg.provider in PROVIDERS else "gemini"
        self._drafts: Dict[str, Dict[str, str]] = {
            pid: dict(cfg_mgr.get_provider_settings(pid)) for pid in PROVIDER_ORDER
        }
        self._pid_to_label = {pid: PROVIDERS[pid]["label"] for pid in PROVIDER_ORDER}
        self._label_to_pid = {PROVIDERS[pid]["label"]: pid for pid in PROVIDER_ORDER}

        cur_settings = self._drafts[self._current_pid]
        self._var_provider_label = tk.StringVar(value=self._pid_to_label[self._current_pid])
        self._var_api_key = tk.StringVar(value=cur_settings["api_key"])
        self._var_base_url = tk.StringVar(value=cur_settings["base_url"])
        self._var_model = tk.StringVar(value=cur_settings["model"])
        self._var_proxy = tk.StringVar(value=cfg.proxy)
        self._var_hk_region = tk.StringVar(value=cfg.hotkey_region)
        self._var_hk_instant = tk.StringVar(value=cfg.hotkey_fullscreen)
        self._var_hk_toggle = tk.StringVar(value=cfg.hotkey_toggle)
        self._var_instant_mode = tk.StringVar(value=cfg.capture_mode_instant)
        self._var_opacity = tk.DoubleVar(value=cfg.opacity)
        self._var_autostart = tk.BooleanVar(value=is_autostart_enabled())

        self._build_ui()
        self._apply_provider_ui(self._current_pid, load_values=False)
        self._center_near_master()
        self.update_idletasks()
        _apply_app_icon(self)
        apply_windows11_glass_chrome(self)

    def _center_near_master(self) -> None:
        w, h = 460, 745
        wl, wt, wr, wb = get_work_area()
        x = max(wl + 16, min(wr - w - 16, wr - w - 28))
        y = max(wt + 16, wt + (wb - wt - h) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _build_ui(self) -> None:
        header = _AuroraHeader(self, height=54, bg_hex=BG_ROOT)
        header.pack(fill="x")
        title_lbl = tk.Label(
            header,
            text="⚙  屏识 AI · 系统设置",
            font=(FONT_UI, 12, "bold"),
            fg=TEXT_PRIMARY,
            bg="#1E1021",
            padx=4,
        )
        header.create_window(16, 27, anchor="w", window=title_lbl)
        author_lbl = tk.Label(
            header,
            text=f"v{APP_VERSION} · by {APP_AUTHOR}",
            font=(FONT_UI, 8),
            fg="#6D728E",
            bg="#151122",
        )
        header.create_window(444, 27, anchor="e", window=author_lbl)

        body = tk.Frame(self, bg=BG_ROOT, padx=16, pady=10)
        body.pack(fill="both", expand=True)

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "GlassDark.TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_ELEVATED,
            foreground=TEXT_PRIMARY,
            arrowcolor=TEXT_SECONDARY,
            bordercolor=BORDER_SUBTLE,
        )
        style.map(
            "GlassDark.TCombobox",
            fieldbackground=[("readonly", BG_INPUT)],
            foreground=[("readonly", TEXT_PRIMARY)],
            selectbackground=[("readonly", BG_INPUT)],
            selectforeground=[("readonly", TEXT_PRIMARY)],
        )

        # Provider selector
        tk.Label(
            body,
            text="AI 服务厂商",
            font=(FONT_UI, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_ROOT,
            anchor="w",
        ).pack(fill="x", pady=(2, 3))
        self._provider_box = ttk.Combobox(
            body,
            textvariable=self._var_provider_label,
            values=[self._pid_to_label[pid] for pid in PROVIDER_ORDER],
            state="readonly",
            style="GlassDark.TCombobox",
            font=(FONT_UI, 9),
        )
        self._provider_box.pack(fill="x", pady=(0, 8), ipady=3)
        self._provider_box.bind("<<ComboboxSelected>>", self._on_provider_changed)

        # API Key
        key_row = tk.Frame(body, bg=BG_ROOT)
        key_row.pack(fill="x", pady=(2, 4))
        self._key_title_lbl = tk.Label(
            key_row, text="API Key", font=(FONT_UI, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_ROOT
        )
        self._key_title_lbl.pack(side="left")
        self._link_btn = tk.Button(
            key_row,
            text="获取 Key ↗",
            font=(FONT_UI, 8),
            fg="#38BDF8",
            bg=BG_ROOT,
            activeforeground="#7DD3FC",
            activebackground=BG_ROOT,
            bd=0,
            cursor="hand2",
            command=self._open_provider_key_url,
        )
        self._link_btn.pack(side="right")

        key_input_row = tk.Frame(body, bg=BG_ROOT)
        key_input_row.pack(fill="x", pady=(0, 8))
        self._key_entry = tk.Entry(
            key_input_row,
            textvariable=self._var_api_key,
            show="•",
            font=(FONT_CODE, 9),
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            highlightcolor=BORDER_FOCUS,
        )
        self._key_entry.pack(side="left", fill="x", expand=True, ipady=6)
        self._eye_btn = LiquidGlassPill(
            key_input_row,
            text="显示",
            palette="frosted",
            radius=10,
            width=52,
            height=30,
            bg_hex=BG_ROOT,
            font_size=8,
            command=self._toggle_key_vis,
        )
        self._eye_btn.pack(side="left", padx=(6, 0))

        # Base URL
        tk.Label(
            body,
            text="接口地址 (Base URL)",
            font=(FONT_UI, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_ROOT,
            anchor="w",
        ).pack(fill="x", pady=(2, 3))
        self._base_url_entry = tk.Entry(
            body,
            textvariable=self._var_base_url,
            font=(FONT_CODE, 9),
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            disabledbackground="#0C0D14",
            disabledforeground=TEXT_MUTED,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            highlightcolor=BORDER_FOCUS,
        )
        self._base_url_entry.pack(fill="x", pady=(0, 8), ipady=6)

        # Model + Auto-fetch button
        tk.Label(
            body, text="模型名称（支持下拉选择、手动输入或自动获取）", font=(FONT_UI, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_ROOT, anchor="w"
        ).pack(fill="x", pady=(2, 3))
        model_row = tk.Frame(body, bg=BG_ROOT)
        model_row.pack(fill="x", pady=(0, 8))
        self._model_box = ttk.Combobox(
            model_row,
            textvariable=self._var_model,
            values=[],
            style="GlassDark.TCombobox",
            font=(FONT_CODE, 9),
        )
        self._model_box.pack(side="left", fill="x", expand=True, ipady=3)
        LiquidGlassPill(
            model_row,
            text="🔄 获取",
            palette="prism",
            radius=10,
            width=64,
            height=29,
            bg_hex=BG_ROOT,
            font_size=8,
            command=self._fetch_models_clicked,
        ).pack(side="left", padx=(6, 0))

        # Proxy
        tk.Label(
            body,
            text="网络代理（可选，如 http://127.0.0.1:7890）",
            font=(FONT_UI, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_ROOT,
            anchor="w",
        ).pack(fill="x", pady=(2, 3))
        tk.Entry(
            body,
            textvariable=self._var_proxy,
            font=(FONT_CODE, 9),
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            highlightcolor=BORDER_FOCUS,
        ).pack(fill="x", pady=(0, 8), ipady=6)

        # Instant capture target
        tk.Label(
            body,
            text="一键识屏抓取目标",
            font=(FONT_UI, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_ROOT,
            anchor="w",
        ).pack(fill="x", pady=(2, 2))
        mode_row = tk.Frame(body, bg=BG_ROOT)
        mode_row.pack(fill="x", pady=(0, 8))
        for val, label in (
            ("active_window", "当前活动窗口（推荐）"),
            ("primary_screen", "整个主屏幕"),
        ):
            tk.Radiobutton(
                mode_row,
                text=label,
                variable=self._var_instant_mode,
                value=val,
                font=(FONT_UI, 9),
                fg=TEXT_PRIMARY,
                bg=BG_ROOT,
                selectcolor=BG_ELEVATED,
                activebackground=BG_ROOT,
                activeforeground=TEXT_PRIMARY,
            ).pack(side="left", padx=(0, 14))

        # Hotkeys
        tk.Label(
            body,
            text="全局快捷键（如 Alt+Q、Ctrl+Shift+S）",
            font=(FONT_UI, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_ROOT,
            anchor="w",
        ).pack(fill="x", pady=(2, 4))
        hk_grid = tk.Frame(body, bg=BG_ROOT)
        hk_grid.pack(fill="x", pady=(0, 8))
        for col, (lbl, var) in enumerate(
            [
                ("框选识屏", self._var_hk_region),
                ("一键识屏", self._var_hk_instant),
                ("展开/收起", self._var_hk_toggle),
            ]
        ):
            cell = tk.Frame(hk_grid, bg=BG_ROOT)
            cell.pack(side="left", fill="x", expand=True, padx=(0 if col == 0 else 6, 0))
            tk.Label(cell, text=lbl, font=(FONT_UI, 8), fg=TEXT_SECONDARY, bg=BG_ROOT, anchor="w").pack(
                fill="x"
            )
            tk.Entry(
                cell,
                textvariable=var,
                font=(FONT_CODE, 9),
                fg=TEXT_PRIMARY,
                bg=BG_INPUT,
                insertbackground=TEXT_PRIMARY,
                relief="flat",
                highlightthickness=1,
                highlightbackground=BORDER_SUBTLE,
                highlightcolor=BORDER_FOCUS,
            ).pack(fill="x", ipady=4)

        # Opacity slider + Autostart toggle
        op_row = tk.Frame(body, bg=BG_ROOT)
        op_row.pack(fill="x", pady=(2, 2))
        tk.Label(
            op_row, text="侧边栏不透明度", font=(FONT_UI, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_ROOT
        ).pack(side="left")
        self._op_val_lbl = tk.Label(
            op_row,
            text=f"{int(self._var_opacity.get() * 100)}%",
            font=(FONT_CODE, 9),
            fg=TEXT_SECONDARY,
            bg=BG_ROOT,
        )
        self._op_val_lbl.pack(side="right")
        tk.Scale(
            body,
            from_=0.75,
            to=1.0,
            resolution=0.01,
            orient="horizontal",
            variable=self._var_opacity,
            showvalue=False,
            bg=BG_ROOT,
            fg=TEXT_PRIMARY,
            troughcolor=BG_ELEVATED,
            activebackground=ACCENT_PRIMARY,
            highlightthickness=0,
            bd=0,
            command=lambda v: self._op_val_lbl.configure(text=f"{int(float(v) * 100)}%"),
        ).pack(fill="x", pady=(0, 4))

        tk.Checkbutton(
            body,
            text="开机自动启动 屏识 AI（最小化驻留托盘随时唤醒）",
            variable=self._var_autostart,
            font=(FONT_UI, 9),
            fg=TEXT_PRIMARY,
            bg=BG_ROOT,
            selectcolor=BG_ELEVATED,
            activebackground=BG_ROOT,
            activeforeground=TEXT_PRIMARY,
        ).pack(fill="x", anchor="w", pady=(0, 4))

        # Status label
        self._status_lbl = tk.Label(
            body,
            text="",
            font=(FONT_UI, 9),
            fg=TEXT_SECONDARY,
            bg=BG_ROOT,
            wraplength=406,
            justify="left",
            anchor="w",
        )
        self._status_lbl.pack(fill="x", pady=(4, 6))

        # Footer action bar
        footer = tk.Frame(self, bg=BG_CARD, padx=14, pady=10)
        footer.pack(fill="x", side="bottom")

        LiquidGlassPill(
            footer,
            text="退出程序",
            palette="danger",
            radius=11,
            width=78,
            height=32,
            bg_hex=BG_CARD,
            font_size=9,
            command=self._quit_clicked,
        ).pack(side="left")

        LiquidGlassPill(
            footer,
            text="测试连接",
            palette="prism",
            radius=11,
            width=82,
            height=32,
            bg_hex=BG_CARD,
            font_size=9,
            command=self._test_clicked,
        ).pack(side="left", padx=(8, 0))

        LiquidGlassPill(
            footer,
            text="保存设置",
            palette="blinding",
            radius=11,
            width=88,
            height=32,
            bg_hex=BG_CARD,
            font_size=9,
            bold=True,
            command=self._save_clicked,
        ).pack(side="right")

        LiquidGlassPill(
            footer,
            text="取消",
            palette="frosted",
            radius=11,
            width=64,
            height=32,
            bg_hex=BG_CARD,
            font_size=9,
            command=self.destroy,
        ).pack(side="right", padx=(0, 8))

    def _save_current_draft(self) -> None:
        meta = PROVIDERS[self._current_pid]
        base_url = (
            ""
            if meta["protocol"] == "gemini"
            else self._var_base_url.get().strip()
        )
        self._drafts[self._current_pid] = {
            "api_key": self._var_api_key.get().strip(),
            "base_url": base_url,
            "model": self._var_model.get().strip() or meta["default_model"],
        }

    def _apply_provider_ui(self, pid: str, load_values: bool = True) -> None:
        meta = PROVIDERS[pid]
        if load_values:
            draft = self._drafts.get(pid, self._cfg_mgr.get_provider_settings(pid))
            self._var_api_key.set(draft.get("api_key", ""))
            self._var_base_url.set(draft.get("base_url", meta["base_url"]))
            self._var_model.set(draft.get("model", meta["default_model"]))

        self._model_box.configure(values=list(meta["models"]))
        if meta["protocol"] == "gemini":
            self._var_base_url.set("官方 Gemini SDK 自动管理")
            self._base_url_entry.configure(state="disabled")
        else:
            self._base_url_entry.configure(state="normal")
            if self._var_base_url.get() == "官方 Gemini SDK 自动管理":
                self._var_base_url.set(meta["base_url"])

        if meta.get("requires_key", True):
            self._key_title_lbl.configure(text=f"{meta['short']} API Key")
        else:
            self._key_title_lbl.configure(text=f"{meta['short']} API Key（本地运行通常留空即可）")

        if meta.get("key_url"):
            self._link_btn.pack(side="right")
        else:
            self._link_btn.pack_forget()

    def _on_provider_changed(self, _event: tk.Event) -> None:
        self._save_current_draft()
        new_pid = self._label_to_pid.get(self._var_provider_label.get(), "gemini")
        self._current_pid = new_pid
        self._apply_provider_ui(new_pid, load_values=True)
        self._status_lbl.configure(text="", fg=TEXT_SECONDARY)

    def _open_provider_key_url(self) -> None:
        url = PROVIDERS.get(self._current_pid, {}).get("key_url", "")
        if url:
            webbrowser.open(url)

    def _toggle_key_vis(self) -> None:
        self._show_key = not self._show_key
        self._key_entry.configure(show="" if self._show_key else "•")
        self._eye_btn.set_text("隐藏" if self._show_key else "显示")

    def _fetch_models_clicked(self) -> None:
        pid = self._current_pid
        meta = PROVIDERS[pid]
        key = self._var_api_key.get().strip() or self._cfg_mgr.get_effective_api_key(pid)
        base_url = "" if meta["protocol"] == "gemini" else self._var_base_url.get().strip()
        proxy = self._var_proxy.get().strip()
        self._status_lbl.configure(text=f"正在拉取 {meta['short']} 可用模型列表...", fg=TEXT_SECONDARY)

        def worker() -> None:
            ok, models, msg = fetch_provider_models(
                provider_id=pid,
                api_key=key,
                base_url=base_url,
                proxy=proxy,
            )

            def apply() -> None:
                if not self.winfo_exists():
                    return
                if ok and models:
                    self._model_box.configure(values=models)
                    if not self._var_model.get().strip() and models:
                        self._var_model.set(models[0])
                    self._status_lbl.configure(text=msg, fg=SUCCESS_FG)
                else:
                    self._status_lbl.configure(text=msg, fg=WARNING_FG)

            self.after(0, apply)

        threading.Thread(target=worker, daemon=True).start()

    def _test_clicked(self) -> None:
        pid = self._current_pid
        meta = PROVIDERS[pid]
        key = self._var_api_key.get().strip() or self._cfg_mgr.get_effective_api_key(pid)
        base_url = "" if meta["protocol"] == "gemini" else self._var_base_url.get().strip()
        model = self._var_model.get().strip() or meta["default_model"]
        proxy = self._var_proxy.get().strip()
        self._status_lbl.configure(text=f"正在测试 {meta['label']} 连接...", fg=TEXT_SECONDARY)

        def worker() -> None:
            ok, msg = test_provider_connection(
                provider_id=pid,
                api_key=key,
                base_url=base_url,
                model=model,
                proxy=proxy,
            )
            if self.winfo_exists():
                self.after(
                    0,
                    lambda: self._status_lbl.configure(
                        text=msg, fg=SUCCESS_FG if ok else ERROR_FG
                    ),
                )

        threading.Thread(target=worker, daemon=True).start()

    def _save_clicked(self) -> None:
        self._save_current_draft()
        cfg = self._cfg_mgr.config
        cfg.provider = self._current_pid
        for pid, draft in self._drafts.items():
            self._cfg_mgr.set_provider_settings(
                pid,
                api_key=draft.get("api_key", ""),
                base_url=draft.get("base_url", ""),
                model=draft.get("model", ""),
            )
        cfg.proxy = self._var_proxy.get().strip()
        cfg.hotkey_region = self._var_hk_region.get().strip() or "Alt+Q"
        cfg.hotkey_fullscreen = self._var_hk_instant.get().strip() or "Alt+S"
        cfg.hotkey_toggle = self._var_hk_toggle.get().strip() or "Alt+A"
        cfg.capture_mode_instant = self._var_instant_mode.get()
        cfg.opacity = float(self._var_opacity.get())
        self._cfg_mgr.save()
        set_autostart(bool(self._var_autostart.get()))

        hk_errors = self._on_saved()
        if hk_errors:
            err_text = "；".join(f"{k}: {v}" for k, v in hk_errors.items())
            self._status_lbl.configure(
                text=f"设置已保存，但部分快捷键注册失败：{err_text}", fg=WARNING_FG
            )
            return
        self.destroy()

    def _quit_clicked(self) -> None:
        self.destroy()
        self._on_quit_app()


class ImageViewerPopup(tk.Toplevel):
    """Lightweight popup to view the full captured screenshot."""

    def __init__(self, master: tk.Misc, img: Image.Image, title_text: str) -> None:
        super().__init__(master)
        self.title(f"截图预览 · {title_text}")
        self.configure(bg="#06070B")
        self.attributes("-topmost", True)

        wl, wt, wr, wb = get_work_area()
        max_w = int((wr - wl) * 0.78)
        max_h = int((wb - wt) * 0.78)
        disp = img.copy()
        disp.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
        self._tk_img = ImageTk.PhotoImage(disp)

        w, h = disp.size
        x = wl + (wr - wl - w) // 2
        y = wt + (wb - wt - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")

        lbl = tk.Label(self, image=self._tk_img, bg="#06070B", bd=0)
        lbl.pack(fill="both", expand=True)
        self.bind("<Escape>", lambda _e: self.destroy())
        lbl.bind("<Button-1>", lambda _e: self.destroy())
        self.update_idletasks()
        apply_windows11_glass_chrome(self)


class HistoryPopup(tk.Toplevel):
    """Popup showing recent screenshot sessions (persisted across runs)."""

    def __init__(
        self,
        master: tk.Misc,
        records: List[SessionRecord],
        on_select: Callable[[SessionRecord], None],
        presets_map: Optional[Dict[str, tuple[str, str, str]]] = None,
    ) -> None:
        super().__init__(master)
        self.title("最近识屏记录")
        self.configure(bg=BG_ROOT)
        self.attributes("-topmost", True)
        self.resizable(False, False)

        wl, wt, wr, _wb = get_work_area()
        w, h = 370, 440
        x = max(wl + 12, wr - w - 36)
        y = wt + 58
        self.geometry(f"{w}x{h}+{x}+{y}")

        header = _AuroraHeader(self, height=48, bg_hex=BG_ROOT)
        header.pack(fill="x")
        header.create_window(
            14,
            24,
            anchor="w",
            window=tk.Label(
                header,
                text="🕒  最近识屏记录（点击切换查看）",
                font=(FONT_UI, 10, "bold"),
                fg=TEXT_PRIMARY,
                bg="#1E1021",
            ),
        )

        all_presets = presets_map or PRESETS
        if not records:
            tk.Label(
                self,
                text="暂无识屏记录。",
                font=(FONT_UI, 9),
                fg=TEXT_SECONDARY,
                bg=BG_ROOT,
                pady=36,
            ).pack(fill="both", expand=True)
        else:
            canvas = tk.Canvas(self, bg=BG_ROOT, highlightthickness=0, bd=0)
            scroll = tk.Scrollbar(self, orient="vertical", command=canvas.yview)
            inner = tk.Frame(canvas, bg=BG_ROOT)
            inner.bind(
                "<Configure>",
                lambda _e: canvas.configure(scrollregion=canvas.bbox("all")),
            )
            canvas.create_window((0, 0), window=inner, anchor="nw", width=w - 18)
            canvas.configure(yscrollcommand=scroll.set)
            canvas.pack(side="left", fill="both", expand=True, padx=6, pady=6)
            scroll.pack(side="right", fill="y")

            for rec in reversed(records):
                preset_label = all_presets.get(rec.preset_key, ("智能识别", "✨", ""))[0]
                first_ans = ""
                for m in rec.messages:
                    if m.get("role") == "assistant" and m.get("text"):
                        first_ans = m["text"].replace("\n", " ").strip()[:54]
                        break
                card = tk.Frame(
                    inner,
                    bg=BG_CARD,
                    highlightbackground=BORDER_SUBTLE,
                    highlightthickness=1,
                    padx=10,
                    pady=8,
                    cursor="hand2",
                )
                card.pack(fill="x", pady=4)
                top = tk.Label(
                    card,
                    text=f"{rec.timestamp}  ·  {rec.source_label}  ·  {preset_label}",
                    font=(FONT_UI, 8, "bold"),
                    fg=ACCENT_AMBER,
                    bg=BG_CARD,
                    anchor="w",
                )
                top.pack(fill="x")
                sub = tk.Label(
                    card,
                    text=first_ans or "（无回答内容）",
                    font=(FONT_UI, 9),
                    fg=TEXT_SECONDARY,
                    bg=BG_CARD,
                    anchor="w",
                )
                sub.pack(fill="x", pady=(3, 0))

                def pick(r: SessionRecord = rec) -> None:
                    self.destroy()
                    on_select(r)

                for widget in (card, top, sub):
                    widget.bind("<Button-1>", lambda _e, fn=pick: fn())

        self.bind("<Escape>", lambda _e: self.destroy())
        self.update_idletasks()
        apply_windows11_glass_chrome(self)


class PresetManagerDialog(tk.Toplevel):
    """Manage user-defined prompt presets (create, edit, delete)."""

    def __init__(
        self,
        master: tk.Misc,
        cfg_mgr: ConfigManager,
        on_changed: Callable[[str], None],
    ) -> None:
        super().__init__(master)
        self._cfg_mgr = cfg_mgr
        self._on_changed = on_changed
        self._selected_key = ""

        self.title("屏识 AI · 自定义识别预设")
        self.configure(bg=BG_ROOT)
        self.attributes("-topmost", True)
        self.resizable(False, False)

        wl, wt, wr, wb = get_work_area()
        w, h = 440, 480
        x = max(wl + 16, wr - w - 32)
        y = max(wt + 16, wt + (wb - wt - h) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")

        header = _AuroraHeader(self, height=48, bg_hex=BG_ROOT)
        header.pack(fill="x")
        header.create_window(
            16,
            24,
            anchor="w",
            window=tk.Label(
                header,
                text="✨  自定义识屏预设指令",
                font=(FONT_UI, 11, "bold"),
                fg=TEXT_PRIMARY,
                bg="#1E1021",
            ),
        )

        body = tk.Frame(self, bg=BG_ROOT, padx=16, pady=10)
        body.pack(fill="both", expand=True)

        tk.Label(
            body,
            text="已有自定义预设（点击可编辑或删除）",
            font=(FONT_UI, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_ROOT,
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        self._listbox = tk.Listbox(
            body,
            height=4,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            selectbackground=ACCENT_PRIMARY,
            selectforeground="#FFFFFF",
            font=(FONT_UI, 9),
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        self._listbox.pack(fill="x", pady=(0, 10))
        self._listbox.bind("<<ListboxSelect>>", self._on_select)

        row_top = tk.Frame(body, bg=BG_ROOT)
        row_top.pack(fill="x", pady=(0, 8))
        tk.Label(row_top, text="图标", font=(FONT_UI, 9), fg=TEXT_SECONDARY, bg=BG_ROOT).pack(side="left")
        self._var_icon = tk.StringVar(value="🔖")
        tk.Entry(
            row_top,
            textvariable=self._var_icon,
            width=5,
            font=(FONT_UI, 9),
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        ).pack(side="left", padx=(6, 12), ipady=4)

        tk.Label(row_top, text="名称", font=(FONT_UI, 9), fg=TEXT_SECONDARY, bg=BG_ROOT).pack(side="left")
        self._var_label = tk.StringVar()
        tk.Entry(
            row_top,
            textvariable=self._var_label,
            font=(FONT_UI, 9),
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        ).pack(side="left", fill="x", expand=True, padx=(6, 0), ipady=4)

        tk.Label(
            body,
            text="识别提示词（Prompt）",
            font=(FONT_UI, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_ROOT,
            anchor="w",
        ).pack(fill="x", pady=(0, 4))
        self._prompt_box = tk.Text(
            body,
            height=7,
            wrap="word",
            font=(FONT_UI, 9),
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=TEXT_PRIMARY,
            bd=0,
            padx=8,
            pady=6,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            highlightcolor=BORDER_FOCUS,
        )
        self._prompt_box.pack(fill="both", expand=True, pady=(0, 6))

        self._msg_lbl = tk.Label(
            body, text="", font=(FONT_UI, 8), fg=TEXT_SECONDARY, bg=BG_ROOT, anchor="w"
        )
        self._msg_lbl.pack(fill="x")

        footer = tk.Frame(self, bg=BG_CARD, padx=14, pady=10)
        footer.pack(fill="x", side="bottom")
        LiquidGlassPill(
            footer,
            text="新建空白",
            palette="frosted",
            radius=10,
            width=76,
            height=30,
            bg_hex=BG_CARD,
            font_size=8,
            command=self._reset_form,
        ).pack(side="left")
        LiquidGlassPill(
            footer,
            text="删除选中",
            palette="danger",
            radius=10,
            width=76,
            height=30,
            bg_hex=BG_CARD,
            font_size=8,
            command=self._delete_selected,
        ).pack(side="left", padx=(6, 0))
        LiquidGlassPill(
            footer,
            text="保存预设",
            palette="blinding",
            radius=10,
            width=84,
            height=30,
            bg_hex=BG_CARD,
            font_size=9,
            bold=True,
            command=self._save_preset,
        ).pack(side="right")

        self._keys: List[str] = []
        self._reload_list()
        self.bind("<Escape>", lambda _e: self.destroy())
        self.update_idletasks()
        _apply_app_icon(self)
        apply_windows11_glass_chrome(self)

    def _reload_list(self) -> None:
        self._listbox.delete(0, "end")
        self._keys = list(self._cfg_mgr.config.custom_presets.keys())
        for k in self._keys:
            item = self._cfg_mgr.config.custom_presets[k]
            self._listbox.insert("end", f"{item['icon']}  {item['label']}")
        if not self._keys:
            self._listbox.insert("end", "（暂无自定义预设，请在下方填写后点击保存）")

    def _on_select(self, _event: tk.Event) -> None:
        sel = self._listbox.curselection()
        if not sel or sel[0] >= len(self._keys):
            return
        k = self._keys[sel[0]]
        entry = self._cfg_mgr.config.custom_presets[k]
        self._selected_key = k
        self._var_icon.set(entry["icon"])
        self._var_label.set(entry["label"])
        self._prompt_box.delete("1.0", "end")
        self._prompt_box.insert("1.0", entry["prompt"])

    def _reset_form(self) -> None:
        self._selected_key = ""
        self._var_icon.set("🔖")
        self._var_label.set("")
        self._prompt_box.delete("1.0", "end")
        self._msg_lbl.configure(text="已清空，可输入新预设", fg=TEXT_SECONDARY)

    def _save_preset(self) -> None:
        try:
            key = self._cfg_mgr.save_custom_preset(
                self._selected_key,
                self._var_label.get(),
                self._var_icon.get(),
                self._prompt_box.get("1.0", "end"),
            )
        except ValueError as exc:
            self._msg_lbl.configure(text=str(exc), fg=ERROR_FG)
            return
        self._selected_key = key
        self._reload_list()
        self._msg_lbl.configure(text="已保存预设并同步到侧边栏 ✓", fg=SUCCESS_FG)
        self._on_changed(key)

    def _delete_selected(self) -> None:
        if not self._selected_key:
            self._msg_lbl.configure(text="请先在上方列表选中一个自定义预设", fg=WARNING_FG)
            return
        if self._cfg_mgr.delete_custom_preset(self._selected_key):
            self._reset_form()
            self._reload_list()
            self._msg_lbl.configure(text="已删除该自定义预设", fg=SUCCESS_FG)
            self._on_changed("smart")


class SidebarWindow(tk.Toplevel):
    """Main docked right-side Gemini assistant panel with Blinding Lights Liquid Glass."""

    def __init__(self, master: tk.Misc, app: "SidebarApp") -> None:
        super().__init__(master)
        self._app = app
        self._cfg_mgr = app.cfg_mgr
        self._resize_start_x = 0
        self._resize_start_w = self._cfg_mgr.config.sidebar_width
        self._anim_job: Optional[str] = None
        self._thumb_photo: Optional[ImageTk.PhotoImage] = None
        self._preset_pills: Dict[str, LiquidGlassPill] = {}
        self._active_preset = self._cfg_mgr.config.default_preset
        self._toast_job: Optional[str] = None

        self.overrideredirect(True)
        self.attributes("-topmost", self._cfg_mgr.config.always_on_top)
        self.attributes("-alpha", self._cfg_mgr.config.opacity)
        self.configure(bg=BG_ROOT, highlightbackground="#3A2644", highlightthickness=1)

        self._build_ui()
        self.update_idletasks()
        apply_windows11_glass_chrome(self)

    def _build_ui(self) -> None:
        # Left resize grip
        grip = tk.Frame(self, width=4, bg="#1E1B2E", cursor="sb_h_double_arrow")
        grip.pack(side="left", fill="y")
        grip.bind("<ButtonPress-1>", self._start_resize)
        grip.bind("<B1-Motion>", self._on_resize)
        grip.bind("<ButtonRelease-1>", self._end_resize)

        main = tk.Frame(self, bg=BG_ROOT)
        main.pack(side="left", fill="both", expand=True)

        # 1. Blinding Lights Aurora Header
        header_wrap = _AuroraHeader(main, height=56, bg_hex=BG_ROOT)
        header_wrap.pack(fill="x")

        header_inner = tk.Frame(header_wrap, bg="#1B1020")
        header_wrap.create_window(12, 28, anchor="w", window=header_inner)

        tk.Label(
            header_inner,
            text="◈ 屏识 AI",
            font=(FONT_UI, 12, "bold"),
            fg=TEXT_PRIMARY,
            bg="#1B1020",
        ).pack(side="left")

        self._model_badge = tk.Label(
            header_inner,
            text="",
            font=(FONT_CODE, 8),
            fg="#FFD2B8",
            bg="#2B1829",
            padx=7,
            pady=2,
            cursor="hand2",
        )
        self._model_badge.pack(side="left", padx=(8, 0))
        self._model_badge.bind("<Button-1>", self._open_quick_switch_menu)

        header_btns = tk.Frame(header_wrap, bg="#141122")
        header_wrap.bind(
            "<Configure>",
            lambda e: header_wrap.coords(self._header_btns_win, max(220, e.width - 10), 28),
            add="+",
        )
        self._header_btns_win = header_wrap.create_window(
            max(220, self._cfg_mgr.config.sidebar_width - 14),
            28,
            anchor="e",
            window=header_btns,
        )

        self._btn_pin = LiquidGlassPill(
            header_btns,
            text="📌",
            palette="frosted",
            active_palette="prism",
            radius=9,
            width=28,
            height=28,
            bg_hex="#141122",
            font_size=9,
            command=self._toggle_pin,
        )
        self._btn_pin.pack(side="left", padx=(0, 4))

        LiquidGlassPill(
            header_btns,
            text="🕒",
            palette="frosted",
            radius=9,
            width=28,
            height=28,
            bg_hex="#141122",
            font_size=9,
            command=self._app.open_history,
        ).pack(side="left", padx=(0, 4))

        LiquidGlassPill(
            header_btns,
            text="⚙",
            palette="frosted",
            radius=9,
            width=28,
            height=28,
            bg_hex="#141122",
            font_size=10,
            command=self._app.open_settings,
        ).pack(side="left", padx=(0, 4))

        LiquidGlassPill(
            header_btns,
            text="›",
            palette="frosted",
            radius=9,
            width=28,
            height=28,
            bg_hex="#141122",
            font_size=12,
            bold=True,
            command=self._app.collapse_sidebar,
        ).pack(side="left", padx=(0, 4))

        LiquidGlassPill(
            header_btns,
            text="✕",
            palette="danger",
            radius=9,
            width=28,
            height=28,
            bg_hex="#141122",
            font_size=9,
            bold=True,
            command=self._app.quit,
        ).pack(side="left")
        self._refresh_pin_style()

        # 2. Hero Blinding Lights Square Liquid Glass Action Dock
        actions = tk.Frame(main, bg=BG_ROOT, padx=12, pady=8)
        actions.pack(fill="x")
        actions.columnconfigure(0, weight=1, uniform="hero_tile")
        actions.columnconfigure(1, weight=1, uniform="hero_tile")

        self._tile_region = LiquidGlassTile(
            actions,
            icon="✂",
            title="框选识屏",
            subtitle=self._cfg_mgr.config.hotkey_region,
            palette="prism",
            radius=20,
            width=180,
            height=82,
            bg_hex=BG_ROOT,
            glow_pad=4,
            icon_size=17,
            command=self._app.trigger_region_capture,
        )
        self._tile_region.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self._tile_instant = LiquidGlassTile(
            actions,
            icon="⚡",
            title="一键识屏",
            subtitle=self._cfg_mgr.config.hotkey_fullscreen,
            palette="blinding",
            radius=20,
            width=180,
            height=82,
            bg_hex=BG_ROOT,
            glow_pad=4,
            icon_size=17,
            command=self._app.trigger_instant_capture,
        )
        self._tile_instant.grid(row=0, column=1, sticky="ew", padx=(6, 0))

        # 3. Preset mode Liquid Glass pills (built-in + custom + add button)
        self._chips_row = tk.Frame(main, bg=BG_ROOT, padx=12, pady=4)
        self._chips_row.pack(fill="x")
        self.rebuild_presets()

        # 4. Onboarding / Missing Provider Key Card (packed conditionally)
        self._onboarding_card = tk.Frame(
            main,
            bg=BG_CARD,
            highlightbackground=BORDER_GLASS_ONBOARDING,
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        tk.Label(
            self._onboarding_card,
            text="🔑 选择 AI 厂商并填入你的 API Key",
            font=(FONT_UI, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            self._onboarding_card,
            text="支持 Gemini、OpenAI、Claude、智谱、通义、硅基流动、OpenRouter 或本地 Ollama（密钥仅保存在本地）。",
            font=(FONT_UI, 8),
            fg=TEXT_SECONDARY,
            bg=BG_CARD,
            anchor="w",
            wraplength=370,
            justify="left",
        ).pack(fill="x", pady=(2, 6))

        self._onb_pid_to_label = {pid: PROVIDERS[pid]["label"] for pid in PROVIDER_ORDER}
        self._onb_label_to_pid = {PROVIDERS[pid]["label"]: pid for pid in PROVIDER_ORDER}
        cur_pid = self._cfg_mgr.config.provider
        self._onb_provider_var = tk.StringVar(
            value=self._onb_pid_to_label.get(cur_pid, PROVIDERS["gemini"]["label"])
        )
        self._onb_provider_box = ttk.Combobox(
            self._onboarding_card,
            textvariable=self._onb_provider_var,
            values=[self._onb_pid_to_label[pid] for pid in PROVIDER_ORDER],
            state="readonly",
            font=(FONT_UI, 9),
        )
        self._onb_provider_box.pack(fill="x", pady=(0, 6), ipady=2)
        self._onb_provider_box.bind("<<ComboboxSelected>>", lambda _e: self._sync_onboarding_provider_ui())

        self._onb_key_var = tk.StringVar()
        self._onb_key_entry = tk.Entry(
            self._onboarding_card,
            textvariable=self._onb_key_var,
            show="•",
            font=(FONT_CODE, 9),
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            highlightcolor=BORDER_FOCUS,
        )
        self._onb_key_entry.pack(fill="x", ipady=5, pady=(0, 6))

        self._onb_extra_frame = tk.Frame(self._onboarding_card, bg=BG_CARD)
        self._onb_base_url_var = tk.StringVar()
        self._onb_model_var = tk.StringVar()
        tk.Label(
            self._onb_extra_frame,
            text="Base URL / 模型名称",
            font=(FONT_UI, 8),
            fg=TEXT_SECONDARY,
            bg=BG_CARD,
            anchor="w",
        ).pack(fill="x")
        tk.Entry(
            self._onb_extra_frame,
            textvariable=self._onb_base_url_var,
            font=(FONT_CODE, 8),
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        ).pack(fill="x", ipady=4, pady=(2, 4))
        tk.Entry(
            self._onb_extra_frame,
            textvariable=self._onb_model_var,
            font=(FONT_CODE, 8),
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        ).pack(fill="x", ipady=4, pady=(0, 6))

        self._onb_hint_lbl = tk.Label(
            self._onboarding_card,
            text="",
            font=(FONT_UI, 8),
            fg="#34D399",
            bg=BG_CARD,
            anchor="w",
        )

        onb_btns = tk.Frame(self._onboarding_card, bg=BG_CARD)
        onb_btns.pack(fill="x")
        self._onb_link_btn = LiquidGlassPill(
            onb_btns,
            text="获取 Key ↗",
            palette="prism",
            radius=10,
            width=96,
            height=28,
            bg_hex=BG_CARD,
            font_size=8,
            command=self._open_onboarding_key_url,
        )
        self._onb_link_btn.pack(side="left")
        LiquidGlassPill(
            onb_btns,
            text="保存并开始使用",
            palette="blinding",
            radius=10,
            width=116,
            height=28,
            bg_hex=BG_CARD,
            font_size=8,
            bold=True,
            command=self._save_onboarding_key,
        ).pack(side="right")
        self._onb_btns_row = onb_btns
        self._sync_onboarding_provider_ui()

        # 5. Screenshot preview card (packed when capture exists)
        self._preview_card = tk.Frame(
            main,
            bg=BG_CARD,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        self._thumb_lbl = tk.Label(self._preview_card, bg="#06070B", cursor="hand2")
        self._thumb_lbl.pack(side="left", padx=(0, 10))
        self._thumb_lbl.bind("<Button-1>", lambda _e: self._app.view_current_image())

        meta_col = tk.Frame(self._preview_card, bg=BG_CARD)
        meta_col.pack(side="left", fill="both", expand=True)
        self._cap_meta_lbl = tk.Label(
            meta_col,
            text="",
            font=(FONT_UI, 8, "bold"),
            fg=ACCENT_AMBER,
            bg=BG_CARD,
            anchor="w",
        )
        self._cap_meta_lbl.pack(fill="x")
        self._cap_dim_lbl = tk.Label(
            meta_col,
            text="",
            font=(FONT_CODE, 8),
            fg=TEXT_SECONDARY,
            bg=BG_CARD,
            anchor="w",
        )
        self._cap_dim_lbl.pack(fill="x", pady=(1, 5))

        cap_btns = tk.Frame(meta_col, bg=BG_CARD)
        cap_btns.pack(fill="x")
        LiquidGlassPill(
            cap_btns,
            text="查看大图",
            palette="frosted",
            radius=9,
            width=64,
            height=26,
            bg_hex=BG_CARD,
            font_size=8,
            command=self._app.view_current_image,
        ).pack(side="left", padx=(0, 5))
        LiquidGlassPill(
            cap_btns,
            text="✏ 标注",
            palette="prism",
            radius=9,
            width=58,
            height=26,
            bg_hex=BG_CARD,
            font_size=8,
            command=self._app.annotate_current_capture,
        ).pack(side="left", padx=(0, 5))
        LiquidGlassPill(
            cap_btns,
            text="重识",
            palette="violet",
            radius=9,
            width=52,
            height=26,
            bg_hex=BG_CARD,
            font_size=8,
            command=self._app.rerun_current_capture,
        ).pack(side="left")

        # 6. Status strip (streaming indicator + stop)
        self._status_bar = tk.Frame(main, bg=BG_ROOT, padx=12, pady=4)
        self._status_bar.pack(fill="x")
        self._status_lbl = tk.Label(
            self._status_bar,
            text="● 就绪 · 按快捷键或上方液态玻璃按钮开始识屏",
            font=(FONT_UI, 8),
            fg=TEXT_SECONDARY,
            bg=BG_ROOT,
            anchor="w",
        )
        self._status_lbl.pack(side="left", fill="x", expand=True)
        self._btn_stop = LiquidGlassPill(
            self._status_bar,
            text="⏹ 停止",
            palette="danger",
            radius=9,
            width=66,
            height=24,
            bg_hex=BG_ROOT,
            font_size=8,
            bold=True,
            command=self._app.stop_streaming,
        )

        # 7. Conversation / Answer viewport
        chat_wrap = tk.Frame(
            main,
            bg=BG_VIEWPORT,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
        )
        chat_wrap.pack(fill="both", expand=True, padx=12, pady=(2, 6))

        self._chat_scroll = tk.Scrollbar(
            chat_wrap,
            orient="vertical",
            bg=BG_ELEVATED,
            troughcolor=BG_VIEWPORT,
            bd=0,
            width=8,
        )
        self._chat_text = tk.Text(
            chat_wrap,
            wrap="word",
            bg=BG_VIEWPORT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            selectbackground="#333A56",
            bd=0,
            padx=12,
            pady=10,
            spacing1=2,
            state="disabled",
            yscrollcommand=self._chat_scroll.set,
        )
        self._chat_scroll.configure(command=self._chat_text.yview)
        self._chat_scroll.pack(side="right", fill="y")
        self._chat_text.pack(side="left", fill="both", expand=True)
        self._renderer = MarkdownRenderer(self._chat_text, self._copy_text_to_clipboard)

        # 8. Answer toolbar
        tools_row = tk.Frame(main, bg=BG_ROOT, padx=12, pady=3)
        tools_row.pack(fill="x")
        LiquidGlassPill(
            tools_row,
            text="📋 复制",
            palette="frosted",
            radius=10,
            width=64,
            height=28,
            bg_hex=BG_ROOT,
            font_size=8,
            command=self._app.copy_latest_answer,
        ).pack(side="left", padx=(0, 4))
        LiquidGlassPill(
            tools_row,
            text="🖼 贴图",
            palette="prism",
            radius=10,
            width=64,
            height=28,
            bg_hex=BG_ROOT,
            font_size=8,
            command=self._app.paste_or_pick_image,
        ).pack(side="left", padx=(0, 4))
        LiquidGlassPill(
            tools_row,
            text="📤 导出",
            palette="frosted",
            radius=10,
            width=64,
            height=28,
            bg_hex=BG_ROOT,
            font_size=8,
            command=self._app.export_current_markdown,
        ).pack(side="left", padx=(0, 4))
        LiquidGlassPill(
            tools_row,
            text="🗑 清空",
            palette="frosted",
            radius=10,
            width=62,
            height=28,
            bg_hex=BG_ROOT,
            font_size=8,
            command=self._app.clear_conversation,
        ).pack(side="left")
        self._stats_lbl = tk.Label(
            tools_row,
            text="",
            font=(FONT_CODE, 8),
            fg=TEXT_MUTED,
            bg=BG_ROOT,
            anchor="e",
        )
        self._stats_lbl.pack(side="right", fill="x", expand=True)

        # 9. Floating glass follow-up input capsule
        self._input_wrap = tk.Frame(
            main,
            bg=BG_INPUT,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            padx=10,
            pady=7,
        )
        self._input_wrap.pack(fill="x", padx=12, pady=(4, 4))

        self._input_box = tk.Text(
            self._input_wrap,
            height=2,
            wrap="word",
            font=(FONT_UI, 9),
            fg=TEXT_PRIMARY,
            bg=BG_INPUT,
            insertbackground=TEXT_PRIMARY,
            bd=0,
            highlightthickness=0,
        )
        self._input_box.pack(side="left", fill="both", expand=True, padx=(0, 8))
        self._input_box.bind("<Return>", self._on_input_return)
        self._input_box.bind("<Control-v>", self._on_paste_shortcut)
        self._input_box.bind("<Control-V>", self._on_paste_shortcut)
        self.bind("<Control-v>", self._on_paste_shortcut)
        self.bind("<Control-V>", self._on_paste_shortcut)
        self._input_box.bind(
            "<FocusIn>",
            lambda _e: self._input_wrap.configure(highlightbackground=BORDER_FOCUS),
        )
        self._input_box.bind(
            "<FocusOut>",
            lambda _e: self._input_wrap.configure(highlightbackground=BORDER_SUBTLE),
        )

        self._btn_send = LiquidGlassPill(
            self._input_wrap,
            text="发送",
            palette="blinding",
            radius=12,
            width=64,
            height=34,
            bg_hex=BG_INPUT,
            font_size=9,
            bold=True,
            command=self._submit_followup,
        )
        self._btn_send.pack(side="right", anchor="s")

        tk.Label(
            main,
            text=f"屏识 AI · by {APP_AUTHOR}",
            font=(FONT_UI, 7),
            fg="#474C63",
            bg=BG_ROOT,
            anchor="e",
        ).pack(fill="x", padx=14, pady=(0, 6))

        self._anchor_widget = self._status_bar

    def _open_quick_switch_menu(self, event: tk.Event) -> None:
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            activebackground=ACCENT_PRIMARY,
            activeforeground="#FFFFFF",
            font=(FONT_UI, 9),
        )
        cur_pid = self._cfg_mgr.config.provider
        cur_model = self._cfg_mgr.get_provider_settings(cur_pid)["model"]
        cur_meta = PROVIDERS.get(cur_pid, PROVIDERS["gemini"])

        model_list = list(cur_meta.get("models", ()))
        if cur_model and cur_model not in model_list:
            model_list.insert(0, cur_model)
        if model_list:
            menu.add_command(label=f"— {cur_meta['short']} 模型快切 —", state="disabled")
            for mid in model_list[:8]:
                prefix = "● " if mid == cur_model else "   "
                menu.add_command(
                    label=f"{prefix}{mid}",
                    command=lambda p=cur_pid, m=mid: self._app.switch_provider_quick(p, m),
                )
            menu.add_separator()

        menu.add_command(label="— 切换 AI 服务厂商 —", state="disabled")
        for pid in PROVIDER_ORDER:
            meta = PROVIDERS[pid]
            ready = "✓" if self._cfg_mgr.is_provider_ready(pid) else "○"
            active = "● " if pid == cur_pid else "   "
            menu.add_command(
                label=f"{active}{meta['label']}  [{ready}]",
                command=lambda p=pid: self._app.switch_provider_quick(p, None),
            )
        menu.add_separator()
        menu.add_command(label="⚙ 打开完整设置...", command=self._app.open_settings)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _on_paste_shortcut(self, _event: tk.Event) -> Optional[str]:
        grabbed = grab_clipboard_image()
        if grabbed is None:
            return None
        img, src_label = grabbed
        draft_prompt = self._input_box.get("1.0", "end").strip()
        if draft_prompt:
            self._input_box.delete("1.0", "end")
        self._app.recognize_pil_image(img, src_label, custom_prompt=draft_prompt or None)
        return "break"

    def rebuild_presets(self) -> None:
        for child in self._chips_row.winfo_children():
            child.destroy()
        self._preset_pills.clear()

        all_presets = self._cfg_mgr.get_all_presets()
        if self._active_preset not in all_presets:
            self._active_preset = "smart"

        items = list(all_presets.items())
        if len(items) <= 5:
            for idx, (key, (label, icon, _prompt)) in enumerate(items):
                self._chips_row.columnconfigure(idx, weight=1, uniform="preset_chip")
                pill = LiquidGlassPill(
                    self._chips_row,
                    text=f"{icon} {label[:2]}",
                    palette="frosted",
                    active_palette="blinding",
                    radius=11,
                    width=62,
                    height=29,
                    bg_hex=BG_ROOT,
                    glow_pad=2,
                    font_size=8,
                    command=lambda k=key: self._select_preset(k),
                )
                pill.grid(row=0, column=idx, sticky="ew", padx=(0 if idx == 0 else 4, 0))
                self._preset_pills[key] = pill
            self._chips_row.columnconfigure(len(items), weight=0)
            add_pill = LiquidGlassPill(
                self._chips_row,
                text="＋",
                palette="prism",
                radius=11,
                width=30,
                height=29,
                bg_hex=BG_ROOT,
                glow_pad=2,
                font_size=9,
                bold=True,
                command=self._app.open_preset_manager,
            )
            add_pill.grid(row=0, column=len(items), padx=(4, 0))
        else:
            cols = 5
            for col in range(cols):
                self._chips_row.columnconfigure(col, weight=1, uniform="preset_chip")
            for idx, (key, (label, icon, _prompt)) in enumerate(items):
                r, c = divmod(idx, cols)
                pill = LiquidGlassPill(
                    self._chips_row,
                    text=f"{icon} {label[:3]}",
                    palette="frosted",
                    active_palette="blinding",
                    radius=11,
                    width=68,
                    height=29,
                    bg_hex=BG_ROOT,
                    glow_pad=2,
                    font_size=8,
                    command=lambda k=key: self._select_preset(k),
                )
                pill.grid(
                    row=r,
                    column=c,
                    sticky="ew",
                    padx=(0 if c == 0 else 4, 0),
                    pady=(0 if r == 0 else 4, 0),
                )
                self._preset_pills[key] = pill
            r_add, c_add = divmod(len(items), cols)
            add_pill = LiquidGlassPill(
                self._chips_row,
                text="＋ 预设",
                palette="prism",
                radius=11,
                width=68,
                height=29,
                bg_hex=BG_ROOT,
                glow_pad=2,
                font_size=8,
                command=self._app.open_preset_manager,
            )
            add_pill.grid(
                row=r_add,
                column=c_add,
                sticky="ew",
                padx=(0 if c_add == 0 else 4, 0),
                pady=(0 if r_add == 0 else 4, 0),
            )
        self._refresh_preset_styles()

    def _toggle_pin(self) -> None:
        self._cfg_mgr.config.always_on_top = not self._cfg_mgr.config.always_on_top
        self._cfg_mgr.save()
        self.attributes("-topmost", self._cfg_mgr.config.always_on_top)
        self._refresh_pin_style()

    def _refresh_pin_style(self) -> None:
        pinned = self._cfg_mgr.config.always_on_top
        self._btn_pin.set_active(pinned)

    def _select_preset(self, key: str) -> None:
        self._active_preset = key
        self._cfg_mgr.config.default_preset = key
        self._cfg_mgr.save()
        self._refresh_preset_styles()

    def _refresh_preset_styles(self) -> None:
        for key, pill in self._preset_pills.items():
            pill.set_active(key == self._active_preset)

    def get_active_preset(self) -> str:
        return self._active_preset

    def refresh_config_labels(self) -> None:
        cfg = self._cfg_mgr.config
        meta = self._cfg_mgr.get_provider_meta()
        settings = self._cfg_mgr.get_provider_settings()
        model_txt = settings["model"] or meta["default_model"] or "未设模型"
        badge = f"{meta['short']} · {model_txt}"
        if len(badge) > 24:
            badge = badge[:23] + "…"
        self._model_badge.configure(text=badge)
        self._tile_region.set_subtitle(cfg.hotkey_region)
        self._tile_instant.set_subtitle(cfg.hotkey_fullscreen)
        self.attributes("-alpha", cfg.opacity)
        self.attributes("-topmost", cfg.always_on_top)
        self._refresh_pin_style()
        self.update_onboarding_visibility()

    def update_onboarding_visibility(self) -> None:
        if self._cfg_mgr.is_provider_ready():
            self._onboarding_card.pack_forget()
        else:
            pid = self._cfg_mgr.config.provider
            self._onb_provider_var.set(
                self._onb_pid_to_label.get(pid, PROVIDERS["gemini"]["label"])
            )
            self._sync_onboarding_provider_ui()
            self._onboarding_card.pack(
                fill="x", padx=12, pady=(4, 4), before=self._anchor_widget
            )

    def _sync_onboarding_provider_ui(self) -> None:
        pid = self._onb_label_to_pid.get(self._onb_provider_var.get(), "gemini")
        meta = PROVIDERS[pid]
        settings = self._cfg_mgr.get_provider_settings(pid)
        self._onb_key_var.set(settings["api_key"])
        self._onb_base_url_var.set(settings["base_url"] or meta["base_url"])
        self._onb_model_var.set(settings["model"] or meta["default_model"])

        self._onb_extra_frame.pack_forget()
        self._onb_hint_lbl.pack_forget()
        if pid in ("custom", "ollama"):
            self._onb_extra_frame.pack(fill="x", before=self._onb_btns_row)
        if not meta.get("requires_key", True):
            self._onb_hint_lbl.configure(text="本地运行无需 API Key，点击保存即可开始使用")
            self._onb_hint_lbl.pack(fill="x", pady=(0, 6), before=self._onb_btns_row)

        if meta.get("key_url"):
            self._onb_link_btn.pack(side="left")
        else:
            self._onb_link_btn.pack_forget()

    def _open_onboarding_key_url(self) -> None:
        pid = self._onb_label_to_pid.get(self._onb_provider_var.get(), "gemini")
        url = PROVIDERS.get(pid, {}).get("key_url", "")
        if url:
            webbrowser.open(url)

    def _save_onboarding_key(self) -> None:
        pid = self._onb_label_to_pid.get(self._onb_provider_var.get(), "gemini")
        meta = PROVIDERS[pid]
        key_val = self._onb_key_var.get().strip()
        base_url = self._onb_base_url_var.get().strip() or meta["base_url"]
        model = self._onb_model_var.get().strip() or meta["default_model"]

        if meta.get("requires_key", True) and not key_val:
            self.set_status(f"请先填入 {meta['short']} 的 API Key", ERROR_FG)
            return
        if pid == "custom" and (not base_url or not model):
            self.set_status("自定义接口请填写完整的 Base URL 和模型名称", ERROR_FG)
            return

        self._cfg_mgr.config.provider = pid
        self._cfg_mgr.set_provider_settings(pid, api_key=key_val, base_url=base_url, model=model)
        self._cfg_mgr.save()
        self.refresh_config_labels()
        self.set_status(f"已启用 {meta['label']}，可以开始识屏了！", SUCCESS_FG)

    def show_preview(self, img: Image.Image, source_label: str, dims: tuple[int, int]) -> None:
        thumb = img.copy()
        thumb.thumbnail((112, 64), Image.Resampling.LANCZOS)
        self._thumb_photo = ImageTk.PhotoImage(thumb)
        self._thumb_lbl.configure(image=self._thumb_photo)
        self._cap_meta_lbl.configure(text=f"📷 {source_label}")
        self._cap_dim_lbl.configure(text=f"{dims[0]} × {dims[1]} px")
        self._preview_card.pack(
            fill="x", padx=12, pady=(4, 4), before=self._anchor_widget
        )

    def hide_preview(self) -> None:
        self._preview_card.pack_forget()
        self._thumb_photo = None

    def render_messages(
        self, messages: List[Dict[str, str]], is_streaming: bool = False
    ) -> None:
        if not messages:
            self._render_welcome()
            return
        self._renderer.render_messages(messages, is_streaming=is_streaming)

    def _render_welcome(self) -> None:
        cfg = self._cfg_mgr.config
        welcome = (
            "## 欢迎使用 屏识 AI\n\n"
            f"- 按 **{cfg.hotkey_region}** 自由框选屏幕任意区域\n"
            f"- 按 **{cfg.hotkey_fullscreen}** 一键抓取当前窗口并智能分析\n"
            f"- 按 **{cfg.hotkey_toggle}** 快速展开 / 收起侧边栏\n\n"
            "> 识别完成后，可在下方输入框继续追问，系统会自动保留上下文。"
        )
        self._chat_text.configure(state="normal")
        self._chat_text.delete("1.0", "end")
        self._renderer.render_markdown(welcome, attach_copy_buttons=False)
        self._chat_text.configure(state="disabled")

    def set_streaming_state(self, streaming: bool, status_text: str = "") -> None:
        if streaming:
            self._status_lbl.configure(
                text=f"● {status_text or '正在识别并生成回答...'}", fg="#FF6B9D"
            )
            self._btn_stop.pack(side="right")
            self._btn_send.set_enabled(False)
        else:
            self._btn_stop.pack_forget()
            self._btn_send.set_enabled(True)
            if status_text:
                self._status_lbl.configure(text=status_text, fg=TEXT_SECONDARY)

    def set_status(self, text: str, color: str = TEXT_SECONDARY) -> None:
        self._status_lbl.configure(text=text, fg=color)

    def set_stats(self, text: str) -> None:
        self._stats_lbl.configure(text=text)

    def _copy_text_to_clipboard(self, content: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(content)
        self.show_toast("已复制到剪贴板 ✓")

    def show_toast(self, msg: str) -> None:
        if self._toast_job:
            self.after_cancel(self._toast_job)
        prev_fg = self._status_lbl.cget("fg")
        prev_txt = self._status_lbl.cget("text")
        self._status_lbl.configure(text=msg, fg=SUCCESS_FG)

        def restore() -> None:
            self._toast_job = None
            if self.winfo_exists():
                self._status_lbl.configure(text=prev_txt, fg=prev_fg)

        self._toast_job = self.after(1800, restore)

    def _on_input_return(self, event: tk.Event) -> Optional[str]:
        if event.state & 0x0001:  # Shift+Return inserts newline
            return None
        self._submit_followup()
        return "break"

    def _submit_followup(self) -> None:
        text = self._input_box.get("1.0", "end").strip()
        if not text:
            return
        self._input_box.delete("1.0", "end")
        self._app.send_followup(text)

    def _start_resize(self, event: tk.Event) -> None:
        self._resize_start_x = event.x_root
        self._resize_start_w = self._cfg_mgr.config.sidebar_width

    def _on_resize(self, event: tk.Event) -> None:
        dx = self._resize_start_x - event.x_root
        new_w = max(340, min(720, self._resize_start_w + dx))
        _wl, wt, wr, wb = get_work_area()
        h = wb - wt
        self.geometry(f"{new_w}x{h}+{wr - new_w}+{wt}")
        self._cfg_mgr.config.sidebar_width = new_w

    def _end_resize(self, _event: tk.Event) -> None:
        self._cfg_mgr.save()

    def show_docked(self, alpha: Optional[float] = None) -> None:
        """Show sidebar docked flush on the right edge with optional alpha for cross-fade."""
        if self._anim_job:
            self.after_cancel(self._anim_job)
            self._anim_job = None
        _wl, wt, wr, wb = get_work_area()
        w = self._cfg_mgr.config.sidebar_width
        h = wb - wt
        self.geometry(f"{w}x{h}+{wr - w}+{wt}")
        target_alpha = self._cfg_mgr.config.opacity if alpha is None else float(alpha)
        self.attributes("-alpha", round(max(0.0, min(1.0, target_alpha)), 3))
        self.deiconify()

    def slide_in(self) -> None:
        if self._anim_job:
            self.after_cancel(self._anim_job)
            self._anim_job = None
        _wl, wt, wr, wb = get_work_area()
        w = self._cfg_mgr.config.sidebar_width
        h = wb - wt
        target_x = wr - w
        start_x = wr
        self.attributes("-alpha", self._cfg_mgr.config.opacity)
        self.geometry(f"{w}x{h}+{start_x}+{wt}")
        self.deiconify()
        self.lift()

        steps = 8

        def step(idx: int) -> None:
            t = idx / float(steps)
            eased = 1.0 - (1.0 - t) ** 3
            cur_x = int(round(start_x + (target_x - start_x) * eased))
            self.geometry(f"{w}x{h}+{cur_x}+{wt}")
            if idx < steps:
                self._anim_job = self.after(16, lambda: step(idx + 1))
            else:
                self._anim_job = None
                self.geometry(f"{w}x{h}+{target_x}+{wt}")

        step(1)

    def slide_out(self, on_done: Optional[Callable[[], None]] = None) -> None:
        if self._anim_job:
            self.after_cancel(self._anim_job)
            self._anim_job = None
        _wl, wt, wr, wb = get_work_area()
        w = self._cfg_mgr.config.sidebar_width
        h = wb - wt
        start_x = self.winfo_x()
        target_x = wr

        steps = 6

        def step(idx: int) -> None:
            t = idx / float(steps)
            eased = t * t
            cur_x = int(round(start_x + (target_x - start_x) * eased))
            self.geometry(f"{w}x{h}+{cur_x}+{wt}")
            if idx < steps:
                self._anim_job = self.after(14, lambda: step(idx + 1))
            else:
                self._anim_job = None
                self.withdraw()
                if on_done:
                    on_done()

        step(1)


class SidebarApp:
    """Top-level orchestrator binding Win32 hotkeys, capture, Gemini streaming, and UI."""

    def __init__(
        self,
        config_path: Optional[str] = None,
        start_expanded: bool = True,
        enable_tray: bool = True,
        history_path: Optional[str] = None,
    ) -> None:
        self.cfg_mgr = ConfigManager(config_path)
        resolved_hist = history_path or str(self.cfg_mgr.path.parent / "history.json")
        self._history_store = HistoryStore(resolved_hist)
        self.root = tk.Tk()
        self.root.withdraw()
        _apply_app_icon(self.root)

        self._expanded = start_expanded
        self._was_expanded_before_capture = start_expanded
        self._is_capturing = False
        self._cancel_event: Optional[threading.Event] = None
        self._is_streaming = False
        self._stream_dirty = False
        self._render_timer: Optional[str] = None
        self._stream_started_at = 0.0

        self._history: List[SessionRecord] = self._load_persisted_history()
        self._current: Optional[SessionRecord] = None

        self.sidebar = SidebarWindow(self.root, self)
        self.edge_pill = EdgePillWindow(
            self.root,
            self.cfg_mgr,
            on_expand=self.expand_sidebar,
            on_region=self.trigger_region_capture,
            on_instant=self.trigger_instant_capture,
        )

        self.sidebar.refresh_config_labels()
        self.sidebar.render_messages([])

        if self._expanded:
            self.edge_pill.withdraw()
            self.sidebar.slide_in()
        else:
            self.sidebar.withdraw()
            self.edge_pill.reposition()
            self.edge_pill.deiconify()

        self._hotkey_mgr = GlobalHotkeyManager(
            dispatch_fn=lambda fn: self.root.after(0, fn)
        )
        hk_errors = self.register_hotkeys()
        if hk_errors:
            err_msg = "；".join(f"{k}: {v}" for k, v in hk_errors.items())
            self.sidebar.set_status(f"部分快捷键注册失败：{err_msg}", WARNING_FG)

        self._tray_mgr: Optional[TrayIconManager] = None
        if enable_tray:
            icon_ico = APP_DIR / "assets" / "app_icon.ico"
            self._tray_mgr = TrayIconManager(
                tooltip="屏识 AI · 多模型一键识屏侧边栏",
                icon_path=icon_ico if icon_ico.exists() else None,
                dispatch_fn=lambda fn: self.root.after(0, fn),
                on_toggle=self.toggle_sidebar,
                menu_items=[
                    ("展开 / 收起侧边栏", self.toggle_sidebar),
                    ("框选识屏", self.trigger_region_capture),
                    ("一键识屏", self.trigger_instant_capture),
                    ("剪贴板 / 贴图识屏", self.paste_or_pick_image),
                    (None, None),
                    ("⚙ 系统设置", self.open_settings),
                    ("退出程序", self.quit),
                ],
            )
            self._tray_mgr.start()

        self.root.protocol("WM_DELETE_WINDOW", self.quit)

    def _load_persisted_history(self) -> List[SessionRecord]:
        records: List[SessionRecord] = []
        for entry in self._history_store.load():
            thumb_b64 = str(entry.get("thumb_b64", "") or "")
            img = HistoryStore.decode_thumbnail(thumb_b64)
            dims_raw = entry.get("dimensions") or [0, 0]
            dims = (int(dims_raw[0]), int(dims_raw[1])) if len(dims_raw) == 2 else (0, 0)
            if img is None:
                img = Image.new("RGB", (1, 1), BG_ROOT)
                dims = (0, 0)
                b64 = ""
            else:
                b64, _, _ = encode_image_for_gemini(img)
            msgs = entry.get("messages") if isinstance(entry.get("messages"), list) else []
            records.append(
                SessionRecord(
                    timestamp=str(entry.get("timestamp", "")),
                    source_label=str(entry.get("source_label", "历史截图")),
                    preset_key=str(entry.get("preset_key", "smart")),
                    image=img,
                    image_b64=b64,
                    image_mime="image/jpeg",
                    dimensions=dims,
                    messages=[dict(m) for m in msgs if isinstance(m, dict)],
                    total_tokens=entry.get("total_tokens"),
                    elapsed_sec=entry.get("elapsed_sec"),
                )
            )
        return records

    def _save_persisted_history(self) -> None:
        payload = []
        for rec in self._history[-HistoryStore.MAX_ITEMS :]:
            thumb_b64 = HistoryStore.encode_thumbnail(rec.image) if rec.dimensions != (0, 0) else ""
            payload.append(
                {
                    "timestamp": rec.timestamp,
                    "source_label": rec.source_label,
                    "preset_key": rec.preset_key,
                    "dimensions": [rec.dimensions[0], rec.dimensions[1]],
                    "thumb_b64": thumb_b64,
                    "messages": rec.messages,
                    "total_tokens": rec.total_tokens,
                    "elapsed_sec": rec.elapsed_sec,
                }
            )
        try:
            self._history_store.save_entries(payload)
        except Exception:
            pass

    def _own_hwnds(self) -> Set[int]:
        hwnds: Set[int] = set()
        for w in (self.root, self.sidebar, self.edge_pill):
            h = get_window_hwnd(w)
            if h:
                hwnds.add(h)
        return hwnds

    def register_hotkeys(self) -> Dict[str, str]:
        cfg = self.cfg_mgr.config
        mapping = {
            "框选识屏": (cfg.hotkey_region, self.trigger_region_capture),
            "一键识屏": (cfg.hotkey_fullscreen, self.trigger_instant_capture),
            "展开/收起": (cfg.hotkey_toggle, self.toggle_sidebar),
        }
        return self._hotkey_mgr.update_hotkeys(mapping)

    def expand_sidebar(self) -> None:
        if self._expanded:
            self.sidebar.lift()
            return
        self._expanded = True
        self.edge_pill.withdraw()
        self.sidebar.slide_in()

    def collapse_sidebar(self) -> None:
        if not self._expanded:
            return
        self._expanded = False

        def show_pill() -> None:
            self.edge_pill.reposition()
            self.edge_pill.deiconify()
            self.edge_pill.lift()

        self.sidebar.slide_out(on_done=show_pill)

    def toggle_sidebar(self) -> None:
        if self._expanded:
            self.collapse_sidebar()
        else:
            self.expand_sidebar()

    def trigger_region_capture(self) -> None:
        self._begin_capture(mode="region")

    def trigger_instant_capture(self) -> None:
        self._begin_capture(mode="instant")

    def _begin_capture(self, mode: str) -> None:
        if self._is_capturing:
            return
        self._is_capturing = True
        fg_hwnd = get_foreground_hwnd()
        exclude = self._own_hwnds()
        self._was_expanded_before_capture = self._expanded

        self.sidebar.withdraw()
        self.edge_pill.withdraw()

        def after_hide() -> None:
            if mode == "region":
                SnipOverlay(
                    self.root,
                    on_captured=self._on_image_captured,
                    on_cancel=self._on_capture_cancelled,
                )
            else:
                img, src = capture_instant(
                    self.cfg_mgr.config.capture_mode_instant,
                    exclude_hwnds=exclude,
                    foreground_hwnd=fg_hwnd,
                )
                self._on_image_captured(img, src)

        self.root.after(140, after_hide)

    def _on_capture_cancelled(self) -> None:
        self._is_capturing = False
        if self._was_expanded_before_capture:
            self.expand_sidebar()
        else:
            self.edge_pill.reposition()
            self.edge_pill.deiconify()

    def _on_image_captured(
        self,
        img: Image.Image,
        source_label: str,
        custom_prompt: Optional[str] = None,
    ) -> None:
        self._is_capturing = False
        self._expanded = True
        self.edge_pill.withdraw()
        self.sidebar.slide_in()

        b64, mime, dims = encode_image_for_gemini(img)
        preset_key = self.sidebar.get_active_preset()
        record = SessionRecord(
            timestamp=datetime.now().strftime("%H:%M:%S"),
            source_label=source_label,
            preset_key=preset_key,
            image=img,
            image_b64=b64,
            image_mime=mime,
            dimensions=dims,
        )
        self._current = record
        self._history.append(record)
        if len(self._history) > HistoryStore.MAX_ITEMS:
            self._history.pop(0)

        self.sidebar.show_preview(img, source_label, dims)
        self._run_vision_prompt(record, preset_key, custom_prompt=custom_prompt)

    def recognize_pil_image(
        self,
        img: Image.Image,
        source_label: str = "粘贴图片",
        custom_prompt: Optional[str] = None,
    ) -> None:
        """Analyze any PIL image (clipboard, file picker, or annotation)."""
        self._on_image_captured(img, source_label, custom_prompt=custom_prompt)

    def paste_or_pick_image(self) -> None:
        """Recognize image from clipboard if available, else open local image picker."""
        grabbed = grab_clipboard_image()
        if grabbed is not None:
            img, src_label = grabbed
            self.recognize_pil_image(img, src_label)
            return

        file_path = filedialog.askopenfilename(
            parent=self.sidebar,
            title="选择要识别的本地图片",
            filetypes=[
                ("图片文件", "*.png;*.jpg;*.jpeg;*.bmp;*.webp"),
                ("所有文件", "*.*"),
            ],
        )
        if not file_path:
            return
        try:
            img = Image.open(file_path).convert("RGB")
            self.recognize_pil_image(img, f"本地图片 ({Path(file_path).name})")
        except Exception as exc:
            self.sidebar.set_status(f"无法打开图片：{exc}", ERROR_FG)

    def annotate_current_capture(self) -> None:
        """Open annotation editor for current capture and send annotated result to AI."""
        if not self._current or self._current.dimensions == (0, 0):
            self.sidebar.show_toast("请先截图或贴图后再标注")
            return
        src = self._current.source_label.replace("（已标注）", "")
        AnnotatePopup(
            self.root,
            self._current.image,
            on_confirm=lambda img: self.recognize_pil_image(
                img,
                f"{src}（已标注）",
                custom_prompt="请重点关注我用红圈或蓝框标注的区域，结合全图直接给出清晰解答。",
            ),
        )

    def rerun_current_capture(self) -> None:
        if not self._current or self._current.dimensions == (0, 0):
            return
        preset_key = self.sidebar.get_active_preset()
        self._current.preset_key = preset_key
        self._current.interaction_id = None
        self._current.messages.clear()
        self._run_vision_prompt(self._current, preset_key)

    def _run_vision_prompt(
        self,
        record: SessionRecord,
        preset_key: str,
        custom_prompt: Optional[str] = None,
    ) -> None:
        all_presets = self.cfg_mgr.get_all_presets()
        label, icon, prompt_text = all_presets.get(preset_key, PRESETS["smart"])
        if custom_prompt:
            user_badge_txt = f"[{icon} {label}] {custom_prompt}"
            effective_prompt = custom_prompt
        else:
            user_badge_txt = f"[{icon} {label}] 识别当前截图"
            effective_prompt = prompt_text
        record.messages.append({"role": "user", "text": user_badge_txt})
        record.messages.append({"role": "assistant", "text": "", "thought": ""})
        self.sidebar.render_messages(record.messages, is_streaming=True)
        self._start_stream(
            record=record,
            prompt_text=effective_prompt,
            image_b64=record.image_b64,
            image_mime=record.image_mime,
            previous_interaction_id=None,
        )

    def send_followup(self, user_text: str) -> None:
        if self._is_streaming:
            return
        if not self._current:
            self._current = SessionRecord(
                timestamp=datetime.now().strftime("%H:%M:%S"),
                source_label="纯文本对话",
                preset_key=self.sidebar.get_active_preset(),
                image=Image.new("RGB", (1, 1), BG_ROOT),
                image_b64="",
                image_mime="image/jpeg",
                dimensions=(0, 0),
            )
        rec = self._current
        rec.messages.append({"role": "user", "text": user_text})
        rec.messages.append({"role": "assistant", "text": ""})
        self.sidebar.render_messages(rec.messages, is_streaming=True)

        attach_img = rec.image_b64 if (not rec.interaction_id and rec.image_b64) else None
        self._start_stream(
            record=rec,
            prompt_text=user_text,
            image_b64=attach_img,
            image_mime=rec.image_mime,
            previous_interaction_id=rec.interaction_id,
        )

    def _start_stream(
        self,
        record: SessionRecord,
        prompt_text: str,
        image_b64: Optional[str],
        image_mime: str,
        previous_interaction_id: Optional[str],
    ) -> None:
        pid = self._cfg_mgr.config.provider
        meta = self._cfg_mgr.get_provider_meta(pid)
        settings = self._cfg_mgr.get_provider_settings(pid)
        api_key = self._cfg_mgr.get_effective_api_key(pid)
        base_url = settings["base_url"]
        model = settings["model"]

        if not self._cfg_mgr.is_provider_ready(pid):
            record.messages[-1] = {
                "role": "error",
                "text": f"尚未完成 {meta['label']} 配置（缺少 API Key 或接口/模型信息）。请在上方卡片或右上角 ⚙ 设置中填写后重试。",
            }
            self.sidebar.update_onboarding_visibility()
            self.sidebar.render_messages(record.messages, is_streaming=False)
            self.sidebar.set_streaming_state(False, f"请先配置 {meta['short']}")
            return

        # Collect prior completed turns for OpenAI-compatible / Anthropic follow-ups
        prior_turns: List[Dict[str, str]] = []
        if len(record.messages) >= 2:
            for m in record.messages[:-2]:
                if m.get("role") in ("user", "assistant") and (m.get("text") or "").strip():
                    prior_turns.append({"role": m["role"], "text": m["text"]})

        # Ensure initial screenshot remains attached for stateless providers during follow-up turns
        effective_img_b64 = image_b64 or (record.image_b64 or None)
        if meta["protocol"] == "gemini":
            effective_img_b64 = image_b64

        self.stop_streaming()
        cancel_ev = threading.Event()
        self._cancel_event = cancel_ev
        self._is_streaming = True
        self._stream_started_at = time.monotonic()
        self.sidebar.set_streaming_state(True, f"正在连接 {meta['short']} 并识别画面...")
        self.sidebar.set_stats("")

        proxy = self._cfg_mgr.config.proxy

        def on_delta(chunk: str) -> None:
            def apply() -> None:
                if cancel_ev.is_set() or self._current is not record:
                    return
                if record.messages and record.messages[-1]["role"] == "assistant":
                    record.messages[-1]["text"] += chunk
                    self._schedule_stream_render()

            self.root.after(0, apply)

        def on_thought(thought_chunk: str) -> None:
            def apply() -> None:
                if cancel_ev.is_set() or self._current is not record:
                    return
                if record.messages and record.messages[-1]["role"] == "assistant":
                    record.messages[-1]["thought"] = record.messages[-1].get("thought", "") + thought_chunk
                    self._schedule_stream_render()

            self.root.after(0, apply)

        def on_status(status: str) -> None:
            self.root.after(
                0,
                lambda: None
                if cancel_ev.is_set()
                else self.sidebar.set_streaming_state(True, status),
            )

        def on_complete(interaction_id: Optional[str], total_tokens: Optional[int]) -> None:
            def finish() -> None:
                if cancel_ev.is_set():
                    return
                self._is_streaming = False
                self._cancel_render_timer()
                elapsed = time.monotonic() - self._stream_started_at
                if interaction_id:
                    record.interaction_id = interaction_id
                record.total_tokens = total_tokens
                record.elapsed_sec = elapsed
                self.sidebar.render_messages(record.messages, is_streaming=False)
                self.sidebar.set_streaming_state(False, "识别完成 ✓")
                tok_str = f"{total_tokens} tokens · " if total_tokens is not None else ""
                self.sidebar.set_stats(f"{tok_str}{elapsed:.1f}s")
                self._save_persisted_history()

            self.root.after(0, finish)

        def on_error(err_msg: str) -> None:
            def fail() -> None:
                if cancel_ev.is_set():
                    return
                self._is_streaming = False
                self._cancel_render_timer()
                if record.messages and not record.messages[-1].get("text"):
                    record.messages[-1] = {"role": "error", "text": err_msg}
                else:
                    record.messages.append({"role": "error", "text": err_msg})
                self.sidebar.render_messages(record.messages, is_streaming=False)
                self.sidebar.set_streaming_state(False, "识别失败")

            self.root.after(0, fail)

        callbacks = StreamCallbacks(
            on_delta=on_delta,
            on_status=on_status,
            on_complete=on_complete,
            on_error=on_error,
            on_thought=on_thought,
        )

        def worker() -> None:
            stream_provider_response(
                provider_id=pid,
                api_key=api_key,
                base_url=base_url,
                model=model,
                proxy=proxy,
                prompt_text=prompt_text,
                image_b64=effective_img_b64,
                image_mime=image_mime,
                system_instruction=SYSTEM_INSTRUCTION,
                conversation_history=prior_turns,
                previous_interaction_id=previous_interaction_id,
                cancel_event=cancel_ev,
                callbacks=callbacks,
            )

        threading.Thread(target=worker, name="AIStreamThread", daemon=True).start()

    def _schedule_stream_render(self) -> None:
        self._stream_dirty = True
        if self._render_timer is not None:
            return

        def flush() -> None:
            self._render_timer = None
            if self._stream_dirty and self._current:
                self._stream_dirty = False
                self.sidebar.render_messages(
                    self._current.messages, is_streaming=self._is_streaming
                )

        self._render_timer = self.root.after(75, flush)

    def _cancel_render_timer(self) -> None:
        if self._render_timer is not None:
            self.root.after_cancel(self._render_timer)
            self._render_timer = None
        self._stream_dirty = False

    def stop_streaming(self) -> None:
        if self._cancel_event:
            self._cancel_event.set()
            self._cancel_event = None
        if self._is_streaming:
            self._is_streaming = False
            self._cancel_render_timer()
            if self._current:
                self.sidebar.render_messages(self._current.messages, is_streaming=False)
            self.sidebar.set_streaming_state(False, "已停止生成")

    def copy_latest_answer(self) -> None:
        if not self._current:
            self.sidebar.show_toast("暂无可复制的回答")
            return
        for msg in reversed(self._current.messages):
            if msg.get("role") == "assistant" and msg.get("text"):
                self.sidebar._copy_text_to_clipboard(msg["text"])
                return
        self.sidebar.show_toast("暂无可复制的回答")

    def clear_conversation(self) -> None:
        self.stop_streaming()
        self._current = None
        self.sidebar.hide_preview()
        self.sidebar.render_messages([])
        self.sidebar.set_stats("")
        self.sidebar.set_status("● 已清空当前对话", TEXT_SECONDARY)

    def view_current_image(self) -> None:
        if self._current and self._current.dimensions != (0, 0):
            ImageViewerPopup(self.root, self._current.image, self._current.source_label)

    def switch_provider_quick(self, provider_id: str, model: Optional[str] = None) -> None:
        if provider_id not in PROVIDERS:
            return
        self.cfg_mgr.config.provider = provider_id
        settings = self.cfg_mgr.get_provider_settings(provider_id)
        if model:
            self.cfg_mgr.set_provider_settings(
                provider_id,
                api_key=settings["api_key"],
                base_url=settings["base_url"],
                model=model,
            )
        self.cfg_mgr.save()
        self.sidebar.refresh_config_labels()
        meta = self.cfg_mgr.get_provider_meta(provider_id)
        cur_model = self.cfg_mgr.get_provider_settings(provider_id)["model"]
        self.sidebar.set_status(f"● 已切换至 {meta['short']} · {cur_model}", SUCCESS_FG)

    def export_current_markdown(self) -> None:
        if not self._current or not self._current.messages:
            self.sidebar.show_toast("暂无可导出的对话内容")
            return
        default_name = f"屏识AI笔记_{self._current.timestamp.replace(':', '')}.md"
        out_path = filedialog.asksaveasfilename(
            parent=self.sidebar,
            title="导出 Markdown 笔记",
            defaultextension=".md",
            initialfile=default_name,
            filetypes=[("Markdown 文件", "*.md"), ("文本文件", "*.txt")],
        )
        if not out_path:
            return
        lines = [
            f"# 屏识 AI 识屏笔记 ({self._current.timestamp})",
            "",
            f"- 来源：{self._current.source_label}",
            f"- 尺寸：{self._current.dimensions[0]}×{self._current.dimensions[1]}",
            "",
        ]
        for msg in self._current.messages:
            role = msg.get("role", "assistant")
            text = (msg.get("text") or "").strip()
            thought = (msg.get("thought") or "").strip()
            if role == "user":
                lines.append(f"## 提问\n\n{text}\n")
            elif role == "assistant":
                lines.append("## 回答\n")
                if thought:
                    lines.append(f"> 思考过程：\n>\n> {thought.replace(chr(10), chr(10) + '> ')}\n")
                lines.append(f"{text}\n")
        try:
            Path(out_path).write_text("\n".join(lines), encoding="utf-8")
            self.sidebar.show_toast("已导出 Markdown ✓")
        except OSError as exc:
            self.sidebar.set_status(f"导出失败：{exc}", ERROR_FG)

    def open_preset_manager(self) -> None:
        def on_changed(new_key: str) -> None:
            self.sidebar._active_preset = new_key
            self.sidebar.rebuild_presets()

        PresetManagerDialog(self.root, self.cfg_mgr, on_changed=on_changed)

    def open_settings(self) -> None:
        def on_saved() -> Dict[str, str]:
            self.sidebar.refresh_config_labels()
            return self.register_hotkeys()

        SettingsDialog(
            self.root,
            self.cfg_mgr,
            on_saved=on_saved,
            on_quit_app=self.quit,
        )

    def open_history(self) -> None:
        HistoryPopup(
            self.root,
            self._history,
            on_select=self._restore_record,
            presets_map=self.cfg_mgr.get_all_presets(),
        )

    def _restore_record(self, rec: SessionRecord) -> None:
        self.stop_streaming()
        self._current = rec
        if rec.dimensions != (0, 0):
            self.sidebar.show_preview(rec.image, rec.source_label, rec.dimensions)
        else:
            self.sidebar.hide_preview()
        self.sidebar.render_messages(rec.messages, is_streaming=False)
        if rec.elapsed_sec is not None:
            tok_str = f"{rec.total_tokens} tokens · " if rec.total_tokens is not None else ""
            self.sidebar.set_stats(f"{tok_str}{rec.elapsed_sec:.1f}s")
        else:
            self.sidebar.set_stats("")
        self.sidebar.set_status(f"● 已切换到 {rec.timestamp} 的识屏记录", TEXT_SECONDARY)

    def run(self) -> None:
        self.root.mainloop()

    def quit(self) -> None:
        self.stop_streaming()
        self._hotkey_mgr.stop()
        if self._tray_mgr is not None:
            self._tray_mgr.stop()
            self._tray_mgr = None
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass
