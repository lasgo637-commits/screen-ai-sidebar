"""Screen capture utilities, image encoding, and region snipping overlay."""

from __future__ import annotations

import base64
import io
import tkinter as tk
from pathlib import Path
from typing import Callable, List, Optional, Set, Tuple

from PIL import Image, ImageDraw, ImageGrab, ImageTk

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif"}


def grab_clipboard_image() -> Optional[Tuple[Image.Image, str]]:
    """Return (PIL Image, source_label) if Windows clipboard holds an image or image file."""
    try:
        clip = ImageGrab.grabclipboard()
    except Exception:
        return None
    if isinstance(clip, Image.Image):
        return clip.convert("RGB"), "剪贴板图片"
    if isinstance(clip, list):
        for item in clip:
            try:
                p = Path(str(item))
                if p.is_file() and p.suffix.lower() in _IMAGE_EXTS:
                    img = Image.open(p).convert("RGB")
                    return img, f"本地图片 ({p.name})"
            except Exception:
                continue
    return None

from win_utils import (
    get_virtual_screen_bounds,
    get_window_rect_by_hwnd,
    get_work_area,
)


def capture_virtual_screen() -> Tuple[Image.Image, Tuple[int, int, int, int]]:
    """Capture all connected screens and return (image, (vx, vy, vw, vh))."""
    vx, vy, vw, vh = get_virtual_screen_bounds()
    try:
        img = ImageGrab.grab(all_screens=True)
    except Exception:
        img = ImageGrab.grab()
        vx, vy = 0, 0
        vw, vh = img.size
    return img, (vx, vy, img.width or vw, img.height or vh)


def capture_primary_screen() -> Image.Image:
    """Capture primary monitor screen."""
    try:
        return ImageGrab.grab(all_screens=False)
    except Exception:
        img, _ = capture_virtual_screen()
        return img


def capture_instant(
    mode: str,
    exclude_hwnds: Optional[Set[int]] = None,
    foreground_hwnd: int = 0,
) -> Tuple[Image.Image, str]:
    """Capture active window or primary screen immediately without user selection."""
    if mode == "active_window" and foreground_hwnd:
        rect = get_window_rect_by_hwnd(foreground_hwnd, exclude_hwnds=exclude_hwnds)
        if rect is not None:
            full_img, (vx, vy, vw, vh) = capture_virtual_screen()
            left = max(0, rect[0] - vx)
            top = max(0, rect[1] - vy)
            right = min(vw, rect[2] - vx)
            bottom = min(vh, rect[3] - vy)
            if right - left >= 40 and bottom - top >= 40:
                return full_img.crop((left, top, right, bottom)), "当前窗口"

    return capture_primary_screen(), "当前屏幕"


def encode_image_for_gemini(
    img: Image.Image,
    max_side: int = 1920,
    quality: int = 88,
) -> Tuple[str, str, Tuple[int, int]]:
    """Resize if oversized, encode as JPEG base64, and return (b64, mime, (w, h))."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    if max(w, h) > max_side:
        scale = max_side / float(max(w, h))
        new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
        rgb = rgb.resize(new_size, Image.Resampling.LANCZOS)
        w, h = rgb.size

    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=quality, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return b64, "image/jpeg", (w, h)


class SnipOverlay(tk.Toplevel):
    """Full-virtual-screen overlay for dragging a crisp rectangular capture area."""

    def __init__(
        self,
        master: tk.Misc,
        on_captured: Callable[[Image.Image, str], None],
        on_cancel: Callable[[], None],
    ) -> None:
        super().__init__(master)
        self._on_captured = on_captured
        self._on_cancel = on_cancel
        self._closed = False

        self._full_img, (self._vx, self._vy, self._vw, self._vh) = capture_virtual_screen()
        self._tk_bg = ImageTk.PhotoImage(self._full_img)

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.geometry(f"{self._vw}x{self._vh}+{self._vx}+{self._vy}")
        self.configure(cursor="crosshair", bg="#000000")

        self._canvas = tk.Canvas(
            self,
            width=self._vw,
            height=self._vh,
            highlightthickness=0,
            bd=0,
            bg="#000000",
        )
        self._canvas.pack(fill="both", expand=True)
        self._canvas.create_image(0, 0, anchor="nw", image=self._tk_bg)

        # Four dark stippled scrim regions surrounding the selection box
        scrim_opts = dict(fill="#000000", stipple="gray50", outline="")
        self._scrim_top = self._canvas.create_rectangle(0, 0, self._vw, self._vh, **scrim_opts)
        self._scrim_bottom = self._canvas.create_rectangle(0, 0, 0, 0, **scrim_opts)
        self._scrim_left = self._canvas.create_rectangle(0, 0, 0, 0, **scrim_opts)
        self._scrim_right = self._canvas.create_rectangle(0, 0, 0, 0, **scrim_opts)

        self._sel_rect = self._canvas.create_rectangle(
            0, 0, 0, 0, outline="#38BDF8", width=2, state="hidden"
        )
        self._guide_h = self._canvas.create_line(
            0, 0, 0, 0, fill="#38BDF8", dash=(4, 4), width=1, state="hidden"
        )
        self._guide_v = self._canvas.create_line(
            0, 0, 0, 0, fill="#38BDF8", dash=(4, 4), width=1, state="hidden"
        )
        self._size_bg = self._canvas.create_rectangle(
            0, 0, 0, 0, fill="#0F1117", outline="#38BDF8", width=1, state="hidden"
        )
        self._size_text = self._canvas.create_text(
            0,
            0,
            text="",
            fill="#F1F5F9",
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="nw",
            state="hidden",
        )

        # 4x pixel magnifier loupe tracking cursor
        self._loupe_size = 104
        self._loupe_photo: Optional[ImageTk.PhotoImage] = None
        self._loupe_bg = self._canvas.create_rectangle(
            0, 0, 0, 0, fill="#090910", outline="#38BDF8", width=2, state="hidden"
        )
        self._loupe_img_item = self._canvas.create_image(0, 0, anchor="nw", state="hidden")
        self._loupe_cross_h = self._canvas.create_line(
            0, 0, 0, 0, fill="#FF2A5F", width=1, state="hidden"
        )
        self._loupe_cross_v = self._canvas.create_line(
            0, 0, 0, 0, fill="#FF2A5F", width=1, state="hidden"
        )
        self._loupe_coord_bg = self._canvas.create_rectangle(
            0, 0, 0, 0, fill="#0F1117", outline="#26283B", width=1, state="hidden"
        )
        self._loupe_coord_txt = self._canvas.create_text(
            0, 0, text="", fill="#94A3B8", font=("Consolas", 8), anchor="nw", state="hidden"
        )

        # Top hint bar centered on primary monitor work area
        wl, wt, wr, _ = get_work_area()
        hint_cx = (wl + wr) // 2 - self._vx
        hint_y = max(24, wt - self._vy + 26)
        hint_w, hint_h = 430, 34
        self._canvas.create_rectangle(
            hint_cx - hint_w // 2,
            hint_y - hint_h // 2,
            hint_cx + hint_w // 2,
            hint_y + hint_h // 2,
            fill="#0F1117",
            outline="#334155",
            width=1,
        )
        self._canvas.create_text(
            hint_cx,
            hint_y,
            text="拖动框选识别区域  ·  Enter 识别全屏  ·  Esc / 右键取消",
            fill="#E2E8F0",
            font=("Microsoft YaHei UI", 10),
        )

        self._start_x: Optional[int] = None
        self._start_y: Optional[int] = None
        self._last_loupe_pos: Tuple[int, int] = (-999, -999)

        self._canvas.bind("<Motion>", self._on_motion)
        self._canvas.bind("<ButtonPress-1>", self._on_press)
        self._canvas.bind("<B1-Motion>", self._on_drag)
        self._canvas.bind("<ButtonRelease-1>", self._on_release)
        self._canvas.bind("<Button-3>", lambda _e: self._cancel())
        self.bind("<Escape>", lambda _e: self._cancel())
        self.bind("<Return>", lambda _e: self._capture_full())

        self.update_idletasks()
        self.lift()
        self.focus_force()
        try:
            self.grab_set()
        except Exception:
            pass

    def _on_motion(self, event: tk.Event) -> None:
        if self._start_x is None:
            self._update_crosshair_and_loupe(int(event.x), int(event.y))

    def _update_crosshair_and_loupe(self, cx: int, cy: int) -> None:
        cx = max(0, min(self._vw - 1, cx))
        cy = max(0, min(self._vh - 1, cy))
        self._canvas.itemconfigure(self._guide_h, state="normal")
        self._canvas.itemconfigure(self._guide_v, state="normal")
        self._canvas.coords(self._guide_h, 0, cy, self._vw, cy)
        self._canvas.coords(self._guide_v, cx, 0, cx, self._vh)

        if abs(cx - self._last_loupe_pos[0]) + abs(cy - self._last_loupe_pos[1]) < 2:
            return
        self._last_loupe_pos = (cx, cy)

        r = 13  # 26x26 source patch -> 4x zoom = 104x104 loupe
        sz = self._loupe_size
        patch = self._full_img.crop((cx - r, cy - r, cx + r, cy + r))
        zoomed = patch.resize((sz, sz), Image.Resampling.NEAREST)
        self._loupe_photo = ImageTk.PhotoImage(zoomed)

        lx = cx + 22 if cx + 22 + sz + 12 < self._vw else cx - sz - 22
        ly = cy + 22 if cy + 22 + sz + 30 < self._vh else cy - sz - 34
        lx = max(6, lx)
        ly = max(6, ly)

        self._canvas.itemconfigure(self._loupe_img_item, image=self._loupe_photo, state="normal")
        self._canvas.coords(self._loupe_img_item, lx, ly)
        self._canvas.itemconfigure(self._loupe_bg, state="normal")
        self._canvas.coords(self._loupe_bg, lx - 1, ly - 1, lx + sz + 1, ly + sz + 1)

        mid_x, mid_y = lx + sz // 2, ly + sz // 2
        self._canvas.itemconfigure(self._loupe_cross_h, state="normal")
        self._canvas.coords(self._loupe_cross_h, lx, mid_y, lx + sz, mid_y)
        self._canvas.itemconfigure(self._loupe_cross_v, state="normal")
        self._canvas.coords(self._loupe_cross_v, mid_x, ly, mid_x, ly + sz)

        coord_str = f" {cx}, {cy} "
        self._canvas.itemconfigure(self._loupe_coord_txt, text=coord_str, state="normal")
        self._canvas.coords(self._loupe_coord_txt, lx + 4, ly + sz + 4)
        tb = self._canvas.bbox(self._loupe_coord_txt)
        if tb:
            self._canvas.itemconfigure(self._loupe_coord_bg, state="normal")
            self._canvas.coords(self._loupe_coord_bg, lx - 1, ly + sz + 2, lx + sz + 1, tb[3] + 3)

        for item in (
            self._guide_h,
            self._guide_v,
            self._loupe_bg,
            self._loupe_img_item,
            self._loupe_cross_h,
            self._loupe_cross_v,
            self._loupe_coord_bg,
            self._loupe_coord_txt,
        ):
            self._canvas.tag_raise(item)

    def _on_press(self, event: tk.Event) -> None:
        self._start_x = int(event.x)
        self._start_y = int(event.y)
        self._update_selection(self._start_x, self._start_y, self._start_x, self._start_y)
        self._update_crosshair_and_loupe(self._start_x, self._start_y)

    def _on_drag(self, event: tk.Event) -> None:
        if self._start_x is None or self._start_y is None:
            return
        cx, cy = int(event.x), int(event.y)
        self._update_selection(self._start_x, self._start_y, cx, cy)
        self._update_crosshair_and_loupe(cx, cy)

    def _update_selection(self, x0: int, y0: int, x1: int, y1: int) -> None:
        left = max(0, min(x0, x1))
        top = max(0, min(y0, y1))
        right = min(self._vw, max(x0, x1))
        bottom = min(self._vh, max(y0, y1))

        self._canvas.coords(self._scrim_top, 0, 0, self._vw, top)
        self._canvas.coords(self._scrim_bottom, 0, bottom, self._vw, self._vh)
        self._canvas.coords(self._scrim_left, 0, top, left, bottom)
        self._canvas.coords(self._scrim_right, right, top, self._vw, bottom)

        if right - left >= 4 and bottom - top >= 4:
            self._canvas.itemconfigure(self._sel_rect, state="normal")
            self._canvas.coords(self._sel_rect, left, top, right, bottom)
            label = f" {right - left} × {bottom - top} px "
            badge_x = left
            badge_y = top - 24 if top >= 28 else bottom + 6
            self._canvas.itemconfigure(self._size_text, state="normal", text=label)
            self._canvas.coords(self._size_text, badge_x + 4, badge_y + 3)
            bbox = self._canvas.bbox(self._size_text)
            if bbox:
                self._canvas.itemconfigure(self._size_bg, state="normal")
                self._canvas.coords(
                    self._size_bg, bbox[0] - 4, bbox[1] - 2, bbox[2] + 4, bbox[3] + 2
                )
            self._canvas.tag_raise(self._sel_rect)
            self._canvas.tag_raise(self._size_bg)
            self._canvas.tag_raise(self._size_text)

    def _on_release(self, event: tk.Event) -> None:
        if self._start_x is None or self._start_y is None:
            return
        x0, y0 = self._start_x, self._start_y
        x1, y1 = int(event.x), int(event.y)
        self._start_x = None
        self._start_y = None

        left = max(0, min(x0, x1))
        top = max(0, min(y0, y1))
        right = min(self._vw, max(x0, x1))
        bottom = min(self._vh, max(y0, y1))

        if right - left < 12 or bottom - top < 12:
            self._cancel()
            return

        cropped = self._full_img.crop((left, top, right, bottom))
        self._close()
        self._on_captured(cropped, "框选区域")

    def _capture_full(self) -> None:
        wl, wt, wr, wb = get_work_area()
        left = max(0, wl - self._vx)
        top = max(0, wt - self._vy)
        right = min(self._vw, wr - self._vx)
        bottom = min(self._vh, wb - self._vy)
        if right - left >= 40 and bottom - top >= 40:
            img = self._full_img.crop((left, top, right, bottom))
        else:
            img = self._full_img.copy()
        self._close()
        self._on_captured(img, "当前屏幕")

    def _cancel(self) -> None:
        if self._closed:
            return
        self._close()
        self._on_cancel()

    def _close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


class AnnotatePopup(tk.Toplevel):
    """Lightweight annotation editor to draw red focus circles or boxes on a capture."""

    def __init__(
        self,
        master: tk.Misc,
        img: Image.Image,
        on_confirm: Callable[[Image.Image], None],
    ) -> None:
        super().__init__(master)
        self._orig_img = img.convert("RGB")
        self._on_confirm = on_confirm
        self._tool = "pen"  # "pen" | "rect"
        self._strokes: List[dict] = []
        self._active_pts: List[Tuple[int, int]] = []
        self._active_ids: List[int] = []
        self._rect_start: Optional[Tuple[int, int]] = None
        self._rect_preview_id: Optional[int] = None

        self.title("屏识 AI · 重点标注后识别")
        self.configure(bg="#090910")
        self.attributes("-topmost", True)
        self.resizable(False, False)

        wl, wt, wr, wb = get_work_area()
        max_w = max(480, min(1040, int((wr - wl) * 0.72)))
        max_h = max(320, min(680, int((wb - wt) * 0.72)))

        ow, oh = self._orig_img.size
        scale = min(1.0, max_w / float(max(1, ow)), max_h / float(max(1, oh)))
        self._disp_w = max(120, int(round(ow * scale)))
        self._disp_h = max(100, int(round(oh * scale)))
        self._scale_x = ow / float(self._disp_w)
        self._scale_y = oh / float(self._disp_h)

        disp_img = self._orig_img.resize((self._disp_w, self._disp_h), Image.Resampling.LANCZOS)
        self._tk_img = ImageTk.PhotoImage(disp_img)

        bar = tk.Frame(self, bg="#11121C", padx=12, pady=8)
        bar.pack(fill="x")

        self._btn_pen = tk.Button(
            bar,
            text="🔴 画笔圈选",
            font=("Microsoft YaHei UI", 9, "bold"),
            fg="#FFFFFF",
            bg="#FF2A5F",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            command=lambda: self._set_tool("pen"),
        )
        self._btn_pen.pack(side="left", padx=(0, 6))

        self._btn_rect = tk.Button(
            bar,
            text="⬜ 矩形框选",
            font=("Microsoft YaHei UI", 9),
            fg="#CBD5E1",
            bg="#1A1C2A",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            command=lambda: self._set_tool("rect"),
        )
        self._btn_rect.pack(side="left", padx=(0, 6))

        tk.Button(
            bar,
            text="↩ 撤销",
            font=("Microsoft YaHei UI", 9),
            fg="#CBD5E1",
            bg="#1A1C2A",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._undo,
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            bar,
            text="清空",
            font=("Microsoft YaHei UI", 9),
            fg="#CBD5E1",
            bg="#1A1C2A",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._clear,
        ).pack(side="left")

        tk.Button(
            bar,
            text="✓ 发送标注图识别",
            font=("Microsoft YaHei UI", 9, "bold"),
            fg="#FFFFFF",
            bg="#FF2A5F",
            bd=0,
            padx=14,
            pady=4,
            cursor="hand2",
            command=self._confirm,
        ).pack(side="right")

        self._canvas = tk.Canvas(
            self,
            width=self._disp_w,
            height=self._disp_h,
            bg="#06070B",
            highlightthickness=0,
            cursor="crosshair",
        )
        self._canvas.pack(padx=10, pady=(4, 10))
        self._canvas.create_image(0, 0, anchor="nw", image=self._tk_img)

        self._canvas.bind("<ButtonPress-1>", self._on_press)
        self._canvas.bind("<B1-Motion>", self._on_drag)
        self._canvas.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Escape>", lambda _e: self.destroy())

        win_w = max(self._disp_w + 20, 520)
        win_h = self._disp_h + 64
        x = wl + (wr - wl - win_w) // 2
        y = wt + (wb - wt - win_h) // 2
        self.geometry(f"{win_w}x{win_h}+{x}+{y}")

    def _set_tool(self, tool: str) -> None:
        self._tool = tool
        if tool == "pen":
            self._btn_pen.configure(bg="#FF2A5F", fg="#FFFFFF", font=("Microsoft YaHei UI", 9, "bold"))
            self._btn_rect.configure(bg="#1A1C2A", fg="#CBD5E1", font=("Microsoft YaHei UI", 9))
        else:
            self._btn_rect.configure(bg="#38BDF8", fg="#090910", font=("Microsoft YaHei UI", 9, "bold"))
            self._btn_pen.configure(bg="#1A1C2A", fg="#CBD5E1", font=("Microsoft YaHei UI", 9))

    def _on_press(self, event: tk.Event) -> None:
        cx, cy = int(event.x), int(event.y)
        if self._tool == "pen":
            self._active_pts = [(cx, cy)]
            self._active_ids = []
        else:
            self._rect_start = (cx, cy)
            self._rect_preview_id = self._canvas.create_rectangle(
                cx, cy, cx, cy, outline="#38BDF8", width=3
            )

    def _on_drag(self, event: tk.Event) -> None:
        cx, cy = int(event.x), int(event.y)
        if self._tool == "pen" and self._active_pts:
            px, py = self._active_pts[-1]
            line_id = self._canvas.create_line(
                px, py, cx, cy, fill="#FF2A5F", width=4, capstyle="round", smooth=True
            )
            self._active_pts.append((cx, cy))
            self._active_ids.append(line_id)
        elif self._tool == "rect" and self._rect_start and self._rect_preview_id:
            sx, sy = self._rect_start
            self._canvas.coords(self._rect_preview_id, sx, sy, cx, cy)

    def _on_release(self, event: tk.Event) -> None:
        cx, cy = int(event.x), int(event.y)
        if self._tool == "pen" and len(self._active_pts) >= 2:
            self._strokes.append(
                {
                    "tool": "pen",
                    "pts": list(self._active_pts),
                    "ids": list(self._active_ids),
                }
            )
        elif self._tool == "rect" and self._rect_start and self._rect_preview_id:
            sx, sy = self._rect_start
            if abs(cx - sx) >= 6 and abs(cy - sy) >= 6:
                self._strokes.append(
                    {
                        "tool": "rect",
                        "pts": [(sx, sy), (cx, cy)],
                        "ids": [self._rect_preview_id],
                    }
                )
            else:
                self._canvas.delete(self._rect_preview_id)
        self._active_pts = []
        self._active_ids = []
        self._rect_start = None
        self._rect_preview_id = None

    def _undo(self) -> None:
        if not self._strokes:
            return
        last = self._strokes.pop()
        for cid in last["ids"]:
            self._canvas.delete(cid)

    def _clear(self) -> None:
        while self._strokes:
            self._undo()

    def render_annotated_image(self) -> Image.Image:
        """Composite drawn vector strokes onto full-resolution PIL image."""
        out = self._orig_img.copy()
        if not self._strokes:
            return out
        draw = ImageDraw.Draw(out)
        stroke_w = max(3, int(round(4 * max(self._scale_x, self._scale_y))))
        for st in self._strokes:
            pts = [
                (int(round(px * self._scale_x)), int(round(py * self._scale_y)))
                for px, py in st["pts"]
            ]
            if st["tool"] == "pen" and len(pts) >= 2:
                draw.line(pts, fill="#FF2A5F", width=stroke_w, joint="curve")
            elif st["tool"] == "rect" and len(pts) == 2:
                x0, y0 = pts[0]
                x1, y1 = pts[1]
                draw.rectangle(
                    [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)],
                    outline="#38BDF8",
                    width=stroke_w,
                )
        return out

    def _confirm(self) -> None:
        annotated = self.render_annotated_image()
        self.destroy()
        self._on_confirm(annotated)
