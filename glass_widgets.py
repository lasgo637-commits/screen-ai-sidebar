"""Blinding Lights Liquid Glass shader textures and interactive Canvas widgets."""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Dict, Optional, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

FONT_UI = "Microsoft YaHei UI"
FONT_CODE = "Consolas"

# Palette definitions:
# glow: (primary_rgb, secondary_rgb)
# body: (top_rgb, mid_rgb, bottom_rgb)
# rim: (top_left_highlight_rgb, bottom_right_accent_rgb)
# text: primary text hex, subtext: secondary/hotkey text hex
PALETTES: Dict[str, dict] = {
    "blinding": {
        "glow": ("#FF2A5F", "#FF9F43"),
        "body": ("#3A192A", "#1B1120", "#2C1620"),
        "rim": ("#FFE4B8", "#FF3B6B"),
        "text": "#FFFFFF",
        "subtext": "#FFD2B8",
    },
    "prism": {
        "glow": ("#38BDF8", "#6366F1"),
        "body": ("#162C42", "#101728", "#1A1D38"),
        "rim": ("#CFFAFE", "#60A5FA"),
        "text": "#FFFFFF",
        "subtext": "#BAE6FD",
    },
    "violet": {
        "glow": ("#A855F7", "#EC4899"),
        "body": ("#291A3E", "#161226", "#261530"),
        "rim": ("#F5D0FE", "#C084FC"),
        "text": "#FFFFFF",
        "subtext": "#E9D5FF",
    },
    "frosted": {
        "glow": ("#94A3B8", "#6366F1"),
        "body": ("#222536", "#161824", "#1B1E2C"),
        "rim": ("#CBD5E1", "#475569"),
        "text": "#E2E8F0",
        "subtext": "#94A3B8",
    },
    "danger": {
        "glow": ("#EF4444", "#FF2A5F"),
        "body": ("#381822", "#201118", "#2C131B"),
        "rim": ("#FCA5A5", "#EF4444"),
        "text": "#FECACA",
        "subtext": "#FCA5A5",
    },
}


def _hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _lerp_channel(a: int, b: int, t: float) -> int:
    return max(0, min(255, int(round(a + (b - a) * t))))


def _lerp_rgb(
    c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float
) -> Tuple[int, int, int]:
    return (
        _lerp_channel(c1[0], c2[0], t),
        _lerp_channel(c1[1], c2[1], t),
        _lerp_channel(c1[2], c2[2], t),
    )


def _make_vertical_gradient(
    w: int,
    h: int,
    top_rgb: Tuple[int, int, int],
    mid_rgb: Tuple[int, int, int],
    bot_rgb: Tuple[int, int, int],
    alpha: int = 235,
) -> Image.Image:
    strip = Image.new("RGBA", (1, h))
    px = strip.load()
    mid_y = max(1, int(h * 0.48))
    for y in range(h):
        if y <= mid_y:
            t = y / float(mid_y)
            rgb = _lerp_rgb(top_rgb, mid_rgb, t)
        else:
            t = (y - mid_y) / float(max(1, h - 1 - mid_y))
            rgb = _lerp_rgb(mid_rgb, bot_rgb, t)
        px[0, y] = (*rgb, alpha)
    return strip.resize((w, h), Image.Resampling.BILINEAR)


def _make_diagonal_gradient(
    w: int,
    h: int,
    tl_rgb: Tuple[int, int, int],
    br_rgb: Tuple[int, int, int],
    tl_alpha: int,
    br_alpha: int,
) -> Image.Image:
    """Fast 2D bilinear gradient via 2x2 corner image upscaling."""
    grid = Image.new("RGBA", (2, 2))
    mid_rgb = _lerp_rgb(tl_rgb, br_rgb, 0.5)
    mid_alpha = _lerp_channel(tl_alpha, br_alpha, 0.5)
    px = grid.load()
    px[0, 0] = (*tl_rgb, tl_alpha)
    px[1, 0] = (*mid_rgb, mid_alpha)
    px[0, 1] = (*mid_rgb, mid_alpha)
    px[1, 1] = (*br_rgb, br_alpha)
    return grid.resize((w, h), Image.Resampling.BILINEAR)


def render_aurora_banner(width: int, height: int, bg_hex: str = "#090910") -> Image.Image:
    """Render an atmospheric Blinding Lights header banner blending smoothly into bg_hex."""
    w = max(8, int(width))
    h = max(8, int(height))
    bg_rgb = _hex_to_rgb(bg_hex)
    base = Image.new("RGBA", (w, h), (*bg_rgb, 255))
    blooms = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(blooms)

    # Crimson-magenta left bloom
    draw.ellipse(
        (-int(w * 0.14), -int(h * 0.85), int(w * 0.42), int(h * 1.1)),
        fill=(255, 42, 95, 118),
    )
    # Warm headlight amber center-right bloom
    draw.ellipse(
        (int(w * 0.25), -int(h * 0.95), int(w * 0.78), int(h * 0.9)),
        fill=(255, 159, 67, 88),
    )
    # Twilight indigo right bloom
    draw.ellipse(
        (int(w * 0.58), -int(h * 0.7), int(w * 1.15), int(h * 1.15)),
        fill=(99, 102, 241, 102),
    )

    blooms = blooms.filter(ImageFilter.GaussianBlur(radius=max(12, int(h * 0.48))))

    # Vertical fade-out so bottom row matches bg_hex seamlessly
    fade_strip = Image.new("L", (1, h))
    fpx = fade_strip.load()
    for y in range(h):
        t = y / float(max(1, h - 1))
        val = int(round(255 * (1.0 - (t ** 1.35))))
        fpx[0, y] = max(0, min(255, val))
    fade_mask = fade_strip.resize((w, h), Image.Resampling.BILINEAR)

    r, g, b, a = blooms.split()
    a = ImageChops.multiply(a, fade_mask)
    blooms = Image.merge("RGBA", (r, g, b, a))

    composed = Image.alpha_composite(base, blooms)
    # Subtle glass hairline along bottom edge of header
    line_overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(line_overlay)
    ldraw.line([(0, h - 1), (w - 1, h - 1)], fill=(255, 255, 255, 22), width=1)
    composed = Image.alpha_composite(composed, line_overlay)
    return composed.convert("RGB")


def render_liquid_glass_texture(
    width: int,
    height: int,
    radius: int,
    palette_name: str,
    state: str = "normal",
    bg_hex: str = "#090910",
    glow_pad: int = 4,
) -> Image.Image:
    """Render a 2x-supersampled Liquid Glass surface texture of exact size (width, height)."""
    w = max(8, int(width))
    h = max(8, int(height))
    pal = PALETTES.get(palette_name, PALETTES["blinding"])
    bg_rgb = _hex_to_rgb(bg_hex)

    scale = 2
    sw, sh = w * scale, h * scale
    pad = max(1, min(glow_pad, min(w, h) // 5)) * scale
    bx0, by0 = pad, pad
    bx1, by1 = sw - 1 - pad, sh - 1 - pad
    bw = max(4, bx1 - bx0 + 1)
    bh = max(4, by1 - by0 + 1)
    rad = max(2, min(radius * scale, min(bw, bh) // 2))

    # State-driven lighting intensities
    if state == "hover":
        glow_alpha = 115
        sheen_peak = 102
        rim_tl_alpha = 215
        rim_br_alpha = 175
        body_lift = 14
    elif state == "pressed":
        glow_alpha = 65
        sheen_peak = 58
        rim_tl_alpha = 165
        rim_br_alpha = 130
        body_lift = -6
    elif state == "active":
        glow_alpha = 128
        sheen_peak = 108
        rim_tl_alpha = 230
        rim_br_alpha = 190
        body_lift = 18
    else:
        glow_alpha = 52 if palette_name != "frosted" else 22
        sheen_peak = 78
        rim_tl_alpha = 160
        rim_br_alpha = 115 if palette_name != "frosted" else 75
        body_lift = 0

    canvas = Image.new("RGBA", (sw, sh), (*bg_rgb, 255))

    # 1. Outer chromatic aura glow
    glow_rgb1 = _hex_to_rgb(pal["glow"][0])
    glow_rgb2 = _hex_to_rgb(pal["glow"][1])
    glow_layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow_layer)
    mid_x = (bx0 + bx1) // 2
    gdraw.rounded_rectangle(
        (bx0, by0, mid_x + rad // 2, by1),
        radius=rad,
        fill=(*glow_rgb1, glow_alpha),
    )
    gdraw.rounded_rectangle(
        (mid_x - rad // 2, by0, bx1, by1),
        radius=rad,
        fill=(*glow_rgb2, int(glow_alpha * 0.85)),
    )
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=max(4, pad)))
    canvas = Image.alpha_composite(canvas, glow_layer)

    # 2. Squircle body mask
    body_mask = Image.new("L", (sw, sh), 0)
    mdraw = ImageDraw.Draw(body_mask)
    mdraw.rounded_rectangle((bx0, by0, bx1, by1), radius=rad, fill=255)

    def lift_rgb(rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
        if body_lift == 0:
            return rgb
        return (
            max(0, min(255, rgb[0] + body_lift)),
            max(0, min(255, rgb[1] + body_lift)),
            max(0, min(255, rgb[2] + body_lift)),
        )

    top_rgb = lift_rgb(_hex_to_rgb(pal["body"][0]))
    mid_rgb = lift_rgb(_hex_to_rgb(pal["body"][1]))
    bot_rgb = lift_rgb(_hex_to_rgb(pal["body"][2]))

    grad_body = _make_vertical_gradient(bw, bh, top_rgb, mid_rgb, bot_rgb, alpha=236)
    body_layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    body_layer.paste(grad_body, (bx0, by0))

    # Apply rounded mask to body
    r, g, b, a = body_layer.split()
    a = ImageChops.multiply(a, body_mask)
    body_layer = Image.merge("RGBA", (r, g, b, a))
    canvas = Image.alpha_composite(canvas, body_layer)

    # 3. Curved elliptical upper specular sheen
    sheen_layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(sheen_layer)
    # Bright curved dome over upper ~46% of glass surface
    sdraw.ellipse(
        (bx0 - int(bw * 0.12), by0 - int(bh * 0.45), bx1 + int(bw * 0.12), by0 + int(bh * 0.56)),
        fill=(255, 255, 255, sheen_peak),
    )
    sheen_layer = sheen_layer.filter(ImageFilter.GaussianBlur(radius=max(3, int(bh * 0.08))))
    sr, sg, sb, sa = sheen_layer.split()
    sa = ImageChops.multiply(sa, body_mask)
    sheen_layer = Image.merge("RGBA", (sr, sg, sb, sa))
    canvas = Image.alpha_composite(canvas, sheen_layer)

    # 4. Crisp inner top bevel highlight + directional Fresnel rim border
    bevel_layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(bevel_layer)
    bdraw.rounded_rectangle(
        (bx0 + 2, by0 + 2, bx1 - 2, by1 - 2),
        radius=max(2, rad - 2),
        outline=(255, 255, 255, 48 if state != "pressed" else 28),
        width=2,
    )
    canvas = Image.alpha_composite(canvas, bevel_layer)

    rim_mask = Image.new("L", (sw, sh), 0)
    rdraw = ImageDraw.Draw(rim_mask)
    rdraw.rounded_rectangle((bx0, by0, bx1, by1), radius=rad, outline=255, width=3)
    rim_grad = _make_diagonal_gradient(
        sw,
        sh,
        _hex_to_rgb(pal["rim"][0]),
        _hex_to_rgb(pal["rim"][1]),
        rim_tl_alpha,
        rim_br_alpha,
    )
    rr, rg, rb, ra = rim_grad.split()
    ra = ImageChops.multiply(ra, rim_mask)
    rim_layer = Image.merge("RGBA", (rr, rg, rb, ra))
    canvas = Image.alpha_composite(canvas, rim_layer)

    downsampled = canvas.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
    return downsampled


class _BaseGlassCanvas(tk.Canvas):
    """Shared interactive state machine & texture cache for Liquid Glass Canvas widgets."""

    def __init__(
        self,
        master: tk.Misc,
        width: int,
        height: int,
        radius: int,
        palette: str,
        bg_hex: str,
        glow_pad: int,
        command: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(
            master,
            width=width,
            height=height,
            bg=bg_hex,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._palette = palette
        self._radius = radius
        self._bg_hex = bg_hex
        self._glow_pad = glow_pad
        self._command = command
        self._enabled = True
        self._hover = False
        self._pressed = False
        self._active = False
        self._rendered_w = 0
        self._rendered_h = 0
        self._cache: Dict[Tuple[int, int, str, str], ImageTk.PhotoImage] = {}
        self._photo_ref: Optional[ImageTk.PhotoImage] = None
        self._bg_item: Optional[int] = None

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Configure>", self._on_configure)

    def _current_state(self) -> str:
        if not self._enabled:
            return "normal"
        if self._pressed:
            return "pressed"
        if self._active:
            return "active"
        if self._hover:
            return "hover"
        return "normal"

    def _get_photo(self, w: int, h: int) -> ImageTk.PhotoImage:
        state = self._current_state()
        key = (w, h, self._palette, state)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        if len(self._cache) > 16:
            self._cache.clear()
        img = render_liquid_glass_texture(
            width=w,
            height=h,
            radius=self._radius,
            palette_name=self._palette,
            state=state,
            bg_hex=self._bg_hex,
            glow_pad=self._glow_pad,
        )
        photo = ImageTk.PhotoImage(img)
        self._cache[key] = photo
        return photo

    def _on_configure(self, event: tk.Event) -> None:
        w, h = int(event.width), int(event.height)
        if w < 8 or h < 8:
            return
        if w == self._rendered_w and h == self._rendered_h:
            return
        self._redraw(w, h)

    def _on_enter(self, _event: tk.Event) -> None:
        if not self._enabled:
            return
        self._hover = True
        self._redraw()

    def _on_leave(self, _event: tk.Event) -> None:
        self._hover = False
        self._pressed = False
        self._redraw()

    def _on_press(self, _event: tk.Event) -> None:
        if not self._enabled:
            return
        self._pressed = True
        self._redraw()

    def _on_release(self, event: tk.Event) -> None:
        if not self._enabled:
            return
        was_pressed = self._pressed
        self._pressed = False
        self._redraw()
        w = max(1, self.winfo_width())
        h = max(1, self.winfo_height())
        if was_pressed and 0 <= event.x <= w and 0 <= event.y <= h and self._command:
            self._command()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.configure(cursor="hand2" if self._enabled else "arrow")
        if not self._enabled:
            self._hover = False
            self._pressed = False
        self._redraw()

    def set_palette(self, palette: str) -> None:
        if palette != self._palette:
            self._palette = palette
            self._redraw()

    def _redraw(self, w: Optional[int] = None, h: Optional[int] = None) -> None:
        raise NotImplementedError


class LiquidGlassTile(_BaseGlassCanvas):
    """Square/squircle Blinding Lights Liquid Glass button with icon, title, and badge."""

    def __init__(
        self,
        master: tk.Misc,
        icon: str,
        title: str = "",
        subtitle: str = "",
        palette: str = "blinding",
        radius: int = 20,
        width: int = 160,
        height: int = 82,
        bg_hex: str = "#090910",
        glow_pad: int = 4,
        icon_size: int = 18,
        command: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(
            master,
            width=width,
            height=height,
            radius=radius,
            palette=palette,
            bg_hex=bg_hex,
            glow_pad=glow_pad,
            command=command,
        )
        self._icon = icon
        self._title = title
        self._subtitle = subtitle
        self._icon_size = icon_size
        self._redraw(width, height)

    def set_subtitle(self, subtitle: str) -> None:
        if subtitle != self._subtitle:
            self._subtitle = subtitle
            self._redraw()

    def set_title(self, title: str) -> None:
        if title != self._title:
            self._title = title
            self._redraw()

    def _redraw(self, w: Optional[int] = None, h: Optional[int] = None) -> None:
        cw = w or self.winfo_width() or int(self["width"])
        ch = h or self.winfo_height() or int(self["height"])
        if cw < 8 or ch < 8:
            return
        self._rendered_w, self._rendered_h = cw, ch
        self._photo_ref = self._get_photo(cw, ch)
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=self._photo_ref)

        pal = PALETTES.get(self._palette, PALETTES["blinding"])
        fg = pal["text"] if self._enabled else "#64748B"
        sub_fg = pal["subtext"] if self._enabled else "#475569"
        dy = 1 if self._pressed else 0

        cx = cw // 2
        if not self._title and not self._subtitle:
            self.create_text(
                cx,
                ch // 2 + dy,
                text=self._icon,
                fill=fg,
                font=(FONT_UI, self._icon_size, "bold"),
            )
            return

        if self._title and self._subtitle:
            self.create_text(
                cx,
                int(ch * 0.30) + dy,
                text=self._icon,
                fill=fg,
                font=(FONT_UI, self._icon_size, "bold"),
            )
            self.create_text(
                cx,
                int(ch * 0.58) + dy,
                text=self._title,
                fill=fg,
                font=(FONT_UI, 10, "bold"),
            )
            self.create_text(
                cx,
                int(ch * 0.80) + dy,
                text=self._subtitle,
                fill=sub_fg,
                font=(FONT_CODE, 8),
            )
        else:
            self.create_text(
                cx,
                int(ch * 0.38) + dy,
                text=self._icon,
                fill=fg,
                font=(FONT_UI, self._icon_size, "bold"),
            )
            self.create_text(
                cx,
                int(ch * 0.72) + dy,
                text=self._title or self._subtitle,
                fill=fg,
                font=(FONT_UI, 9, "bold"),
            )


class LiquidGlassPill(_BaseGlassCanvas):
    """Compact rounded Liquid Glass button for chips, headers, and action bars."""

    def __init__(
        self,
        master: tk.Misc,
        text: str,
        palette: str = "frosted",
        active_palette: str = "blinding",
        radius: int = 12,
        width: int = 84,
        height: int = 30,
        bg_hex: str = "#090910",
        glow_pad: int = 2,
        font_size: int = 9,
        bold: bool = False,
        command: Optional[Callable[[], None]] = None,
    ) -> None:
        self._inactive_palette = palette
        self._active_palette = active_palette
        super().__init__(
            master,
            width=width,
            height=height,
            radius=radius,
            palette=palette,
            bg_hex=bg_hex,
            glow_pad=glow_pad,
            command=command,
        )
        self._text = text
        self._font_size = font_size
        self._bold = bold
        self._redraw(width, height)

    def set_active(self, active: bool) -> None:
        self._active = bool(active)
        self._palette = self._active_palette if self._active else self._inactive_palette
        self._redraw()

    def set_text(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self._redraw()

    def _redraw(self, w: Optional[int] = None, h: Optional[int] = None) -> None:
        cw = w or self.winfo_width() or int(self["width"])
        ch = h or self.winfo_height() or int(self["height"])
        if cw < 8 or ch < 8:
            return
        self._rendered_w, self._rendered_h = cw, ch
        self._photo_ref = self._get_photo(cw, ch)
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=self._photo_ref)

        pal = PALETTES.get(self._palette, PALETTES["frosted"])
        fg = pal["text"] if self._enabled else "#64748B"
        dy = 1 if self._pressed else 0
        weight = "bold" if (self._bold or self._active) else "normal"
        self.create_text(
            cw // 2,
            ch // 2 + dy,
            text=self._text,
            fill=fg,
            font=(FONT_UI, self._font_size, weight),
        )
