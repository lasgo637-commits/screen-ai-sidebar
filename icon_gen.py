"""Multi-resolution Windows icon with 3D Faceted Liquid-Glass Optical Prism."""

from __future__ import annotations

import math
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from glass_widgets import _hex_to_rgb, _lerp_rgb, _make_diagonal_gradient, _make_vertical_gradient

RAINBOW_STOPS = (
    _hex_to_rgb("#67E8F9"),  # cyan
    _hex_to_rgb("#818CF8"),  # lavender-blue
    _hex_to_rgb("#F472B6"),  # soft pink
    _hex_to_rgb("#FB923C"),  # warm coral-peach
    _hex_to_rgb("#FDE047"),  # soft gold
    _hex_to_rgb("#6EE7B7"),  # mint
)


def draw_four_point_star(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    outer_r: float,
    inner_r: float,
    fill: Tuple[int, int, int, int],
) -> None:
    """Draw a crisp geometric 4-point star emblem centered at (cx, cy)."""
    pts: List[Tuple[float, float]] = [
        (cx, cy - outer_r),
        (cx + inner_r, cy - inner_r),
        (cx + outer_r, cy),
        (cx + inner_r, cy + inner_r),
        (cx, cy + outer_r),
        (cx - inner_r, cy + inner_r),
        (cx - outer_r, cy),
        (cx - inner_r, cy - inner_r),
    ]
    draw.polygon(pts, fill=fill)


def make_rainbow_gradient(width: int, height: int) -> Image.Image:
    """Create a smooth iridescent pastel rainbow RGB image."""
    w = max(8, int(width))
    h = max(8, int(height))
    strip = Image.new("RGB", (w, 1))
    px = strip.load()
    n = len(RAINBOW_STOPS) - 1
    for x in range(w):
        pos = (x / float(max(1, w - 1))) * n
        idx = min(n - 1, int(pos))
        frac = pos - idx
        px[x, 0] = _lerp_rgb(RAINBOW_STOPS[idx], RAINBOW_STOPS[idx + 1], frac)
    return strip.resize((w, h), Image.Resampling.BILINEAR)


def _quad_bezier_points(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    steps: int = 28,
) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / float(steps)
        u = 1.0 - t
        x = u * u * p0[0] + 2.0 * u * t * p1[0] + t * t * p2[0]
        y = u * u * p0[1] + 2.0 * u * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def _round_corner_points(
    cx: float,
    cy: float,
    rx: int,
    ry: int,
    leg: float,
    corner_r: float,
    steps: int = 10,
) -> List[Tuple[float, float]]:
    """Return smooth polyline for one corner bracket (kept for compatibility)."""
    arm = leg - corner_r
    p_h = (cx + rx * arm, cy + ry * leg)
    p_corner = (cx + rx * leg, cy + ry * leg)
    p_v = (cx + rx * leg, cy + ry * arm)
    pts: List[Tuple[float, float]] = [(cx + rx * (leg * 0.42), cy + ry * leg)]
    pts.extend(_quad_bezier_points(p_h, p_corner, p_v, steps=steps))
    pts.append((cx + rx * leg, cy + ry * (leg * 0.42)))
    return pts


def _prism_contour_points(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    power: float = 1.85,
    steps: int = 160,
) -> List[Tuple[float, float]]:
    """Generate sleek sculptural 4-cusp concave optical prism contour with soft rounded tips."""
    pts: List[Tuple[float, float]] = []
    for i in range(steps):
        theta = (2.0 * math.pi * i) / float(steps)
        c = math.cos(theta)
        s = math.sin(theta)
        # Slightly soften near cardinal cusps so tips are smooth, not needle-sharp
        x = cx + rx * math.copysign(abs(c) ** power, c)
        y = cy + ry * math.copysign(abs(s) ** power, s)
        pts.append((x, y))
    return pts


def _make_tri_gradient(
    w: int,
    h: int,
    c_top: str,
    c_mid: str,
    c_bot: str,
    alpha: int = 235,
) -> Image.Image:
    return _make_vertical_gradient(
        w,
        h,
        _hex_to_rgb(c_top),
        _hex_to_rgb(c_mid),
        _hex_to_rgb(c_bot),
        alpha=alpha,
    )


def render_prism_ring_rgba(
    size: int,
    color_hex: Optional[str] = None,
    stroke_ratio: float = 0.040,
    blur_ratio: float = 0.055,
) -> Image.Image:
    """Render an anti-aliased 2x-supersampled glowing curved-prism outline ring."""
    s = max(24, int(size))
    ss = s * 2
    cx = cy = ss / 2.0
    rad = ss * 0.39
    sw = max(2, int(round(ss * stroke_ratio)))

    pts = _prism_contour_points(cx, cy, rad, rad, power=1.85, steps=160)
    closed = [pts[-1]] + pts + [pts[0], pts[1]]

    ring_mask = Image.new("L", (ss, ss), 0)
    rdraw = ImageDraw.Draw(ring_mask)
    rdraw.line(closed, fill=255, width=sw, joint="curve")

    if color_hex:
        base_color = Image.new("RGBA", (ss, ss), (*_hex_to_rgb(color_hex), 255))
    else:
        base_color = make_rainbow_gradient(ss, ss).convert("RGBA")

    out = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))

    # Wide outer neon bloom
    wide_blur = max(3, int(round(ss * blur_ratio)))
    wide_alpha = ring_mask.filter(ImageFilter.GaussianBlur(radius=wide_blur))
    wide_layer = base_color.copy()
    wide_layer.putalpha(wide_alpha.point(lambda p: min(255, int(p * 0.92))))
    out = Image.alpha_composite(out, wide_layer)

    # Tighter inner glow
    tight_blur = max(1, int(round(ss * 0.018)))
    tight_alpha = ring_mask.filter(ImageFilter.GaussianBlur(radius=tight_blur))
    tight_layer = base_color.copy()
    tight_layer.putalpha(tight_alpha.point(lambda p: min(255, int(p * 1.15))))
    out = Image.alpha_composite(out, tight_layer)

    # Crisp white-tinted luminous core stroke
    white_img = Image.new("RGBA", (ss, ss), (255, 255, 255, 255))
    core = Image.blend(base_color, white_img, 0.52)
    core.putalpha(ring_mask)
    out = Image.alpha_composite(out, core)

    return out.resize((s, s), Image.Resampling.LANCZOS)


def render_prism_jewel_rgba(size: int) -> Image.Image:
    """Render a 2x-supersampled 3D Faceted Liquid-Glass Optical Prism emblem."""
    s = max(24, int(size))
    ss = s * 2
    cx = cy = ss / 2.0
    rad = ss * 0.41
    pts = _prism_contour_points(cx, cy, rad, rad, power=1.85, steps=160)

    # Master prism silhouette mask
    prism_mask = Image.new("L", (ss, ss), 0)
    ImageDraw.Draw(prism_mask).polygon(pts, fill=255)

    out = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))

    # 1. Outer soft iridescent ambient aura bloom
    rainbow_full = make_rainbow_gradient(ss, ss).convert("RGBA")
    aura_alpha = prism_mask.filter(ImageFilter.GaussianBlur(radius=max(4, int(round(ss * 0.085)))))
    aura = rainbow_full.copy()
    aura.putalpha(aura_alpha.point(lambda p: min(255, int(p * 0.58))))
    out = Image.alpha_composite(out, aura)

    # 2. Four independently lit 3D cut-glass facets clipped inside prism silhouette
    facet_specs = [
        # (quadrant polygon, top, mid, bottom)
        (
            [(0, 0), (cx, 0), (cx, cy), (0, cy)],
            "#E0F7FF",
            "#67E8F9",
            "#1E293B",
        ),  # Top-Left: pearlescent cyan-white glass
        (
            [(cx, 0), (ss, 0), (ss, cy), (cx, cy)],
            "#FFF1D6",
            "#F472B6",
            "#311B36",
        ),  # Top-Right: champagne rose-gold refraction
        (
            [(0, cy), (cx, cy), (cx, ss), (0, ss)],
            "#6366F1",
            "#1E1B4B",
            "#0F172A",
        ),  # Bottom-Left: deep smoked sapphire-indigo
        (
            [(cx, cy), (ss, cy), (ss, ss), (cx, ss)],
            "#FB923C",
            "#A855F7",
            "#1C152B",
        ),  # Bottom-Right: sunset coral-violet bounce
    ]
    facets_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    for quad_poly, c1, c2, c3 in facet_specs:
        qmask = Image.new("L", (ss, ss), 0)
        ImageDraw.Draw(qmask).polygon(quad_poly, fill=255)
        qgrad = _make_tri_gradient(ss, ss, c1, c2, c3, alpha=236)
        r, g, b, a = qgrad.split()
        a = ImageChops.multiply(a, qmask)
        facets_layer = Image.alpha_composite(facets_layer, Image.merge("RGBA", (r, g, b, a)))

    # Softly blend internal diagonal facet seams before crisp bevel lines
    fr, fg, fb, fa = facets_layer.split()
    fa = ImageChops.multiply(fa, prism_mask)
    facets_layer = Image.merge("RGBA", (fr, fg, fb, fa))
    out = Image.alpha_composite(out, facets_layer)

    # 3. Curved upper liquid-glass dome specular sheen
    sheen = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(sheen)
    sdraw.ellipse(
        (cx - rad * 0.95, cy - rad * 1.15, cx + rad * 0.95, cy + rad * 0.16),
        fill=(255, 255, 255, 92),
    )
    sheen = sheen.filter(ImageFilter.GaussianBlur(radius=max(3, int(round(ss * 0.04)))))
    sr, sg, sb, sa = sheen.split()
    sa = ImageChops.multiply(sa, prism_mask)
    out = Image.alpha_composite(out, Image.merge("RGBA", (sr, sg, sb, sa)))

    # 4. Machined specular bevel ridges + inner glass diamond facet ring
    ridges = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(ridges)
    ridge_w = max(2, int(round(ss * 0.014)))
    # Vertical & horizontal main crystal ridges
    rdraw.line([(cx, cy - rad * 0.94), (cx, cy)], fill=(255, 255, 255, 195), width=ridge_w)
    rdraw.line([(cx - rad * 0.94, cy), (cx, cy)], fill=(224, 247, 255, 180), width=ridge_w)
    rdraw.line([(cx, cy), (cx + rad * 0.94, cy)], fill=(255, 228, 184, 155), width=ridge_w)
    rdraw.line([(cx, cy), (cx, cy + rad * 0.94)], fill=(196, 181, 253, 130), width=ridge_w)

    # Inner secondary diamond facet ring
    inner_pts = _prism_contour_points(cx, cy, rad * 0.42, rad * 0.42, power=1.55, steps=96)
    rdraw.line(inner_pts + [inner_pts[0]], fill=(255, 255, 255, 135), width=max(1, ridge_w - 1), joint="curve")
    rr, rg, rb, ra = ridges.split()
    ra = ImageChops.multiply(ra, prism_mask)
    out = Image.alpha_composite(out, Image.merge("RGBA", (rr, rg, rb, ra)))

    # 5. Luminous pearlescent optical core jewel
    core_halo = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    ch_r = rad * 0.24
    ImageDraw.Draw(core_halo).ellipse(
        (cx - ch_r, cy - ch_r, cx + ch_r, cy + ch_r),
        fill=(255, 232, 195, 210),
    )
    core_halo = core_halo.filter(ImageFilter.GaussianBlur(radius=max(3, int(round(ss * 0.032)))))
    out = Image.alpha_composite(out, core_halo)

    core_spark = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw_four_point_star(
        ImageDraw.Draw(core_spark),
        cx,
        cy,
        outer_r=rad * 0.20,
        inner_r=rad * 0.068,
        fill=(255, 255, 255, 250),
    )
    out = Image.alpha_composite(out, core_spark)

    # 6. Iridescent rainbow Fresnel outer rim border
    rim_ring = render_prism_ring_rgba(ss, color_hex=None, stroke_ratio=0.026, blur_ratio=0.028)
    out = Image.alpha_composite(out, rim_ring)

    return out.resize((s, s), Image.Resampling.LANCZOS)


def render_vision_emblem_rgba(
    size: int, stroke_width: Optional[int] = None
) -> Image.Image:
    """Render the luxury 3D Faceted Liquid-Glass Optical Prism emblem."""
    _ = stroke_width
    return render_prism_jewel_rgba(size)


def render_app_icon_image(size: int = 256) -> Image.Image:
    """Render an Apple/Raycast-grade obsidian Liquid-Glass squircle icon."""
    s = max(32, int(size))
    ss = s * 2
    canvas = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))

    pad = max(4, int(round(ss * 0.065)))
    x0, y0 = pad, pad
    x1, y1 = ss - 1 - pad, ss - 1 - pad
    bw = x1 - x0 + 1
    bh = y1 - y0 + 1
    rad = max(10, int(round(bw * 0.24)))

    # 1. Soft iridescent ambient underglow
    aura = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    adraw = ImageDraw.Draw(aura)
    adraw.rounded_rectangle(
        (x0, y0, int(x0 + bw * 0.56), y1),
        radius=rad,
        fill=(103, 232, 249, 86),
    )
    adraw.rounded_rectangle(
        (int(x0 + bw * 0.28), y0, int(x0 + bw * 0.76), y1),
        radius=rad,
        fill=(244, 114, 182, 92),
    )
    adraw.rounded_rectangle(
        (int(x0 + bw * 0.46), y0, x1, y1),
        radius=rad,
        fill=(253, 224, 71, 80),
    )
    aura = aura.filter(ImageFilter.GaussianBlur(radius=max(4, int(round(ss * 0.042)))))
    canvas = Image.alpha_composite(canvas, aura)

    # 2. Rich obsidian-glass squircle body
    mask = Image.new("L", (ss, ss), 0)
    ImageDraw.Draw(mask).rounded_rectangle((x0, y0, x1, y1), radius=rad, fill=255)

    body_grad = _make_vertical_gradient(
        bw,
        bh,
        _hex_to_rgb("#1B1C2B"),
        _hex_to_rgb("#0B0C13"),
        _hex_to_rgb("#171426"),
        alpha=253,
    )
    body_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    body_layer.paste(body_grad, (x0, y0))
    r, g, b, a = body_layer.split()
    a = ImageChops.multiply(a, mask)
    canvas = Image.alpha_composite(canvas, Image.merge("RGBA", (r, g, b, a)))

    # 3. Subtle radial atmospheric depth inside tile
    inner_bloom = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    ibdraw = ImageDraw.Draw(inner_bloom)
    ibdraw.ellipse(
        (x0 + int(bw * 0.14), y0 + int(bh * 0.14), x1 - int(bw * 0.14), y1 - int(bh * 0.14)),
        fill=(129, 140, 248, 52),
    )
    inner_bloom = inner_bloom.filter(ImageFilter.GaussianBlur(radius=max(6, int(round(ss * 0.09)))))
    ir, ig, ib, ia = inner_bloom.split()
    ia = ImageChops.multiply(ia, mask)
    canvas = Image.alpha_composite(canvas, Image.merge("RGBA", (ir, ig, ib, ia)))

    # 4. Curved upper liquid-glass dome sheen
    sheen = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    ImageDraw.Draw(sheen).ellipse(
        (x0 - int(bw * 0.15), y0 - int(bh * 0.48), x1 + int(bw * 0.15), y0 + int(bh * 0.46)),
        fill=(255, 255, 255, 68),
    )
    sheen = sheen.filter(ImageFilter.GaussianBlur(radius=max(4, int(round(ss * 0.04)))))
    sr, sg, sb, sa = sheen.split()
    sa = ImageChops.multiply(sa, mask)
    canvas = Image.alpha_composite(canvas, Image.merge("RGBA", (sr, sg, sb, sa)))

    # 5. Refined dark-chrome glass rim with subtle iridescent top-left specular glint
    rim_width = max(2, int(round(ss * 0.015)))
    rim_mask = Image.new("L", (ss, ss), 0)
    ImageDraw.Draw(rim_mask).rounded_rectangle((x0, y0, x1, y1), radius=rad, outline=255, width=rim_width)
    rim_rainbow = make_rainbow_gradient(ss, ss).convert("RGBA")
    rim_chrome = _make_diagonal_gradient(ss, ss, (226, 232, 240), (42, 45, 66), 210, 145)
    rim_color = Image.blend(rim_chrome, rim_rainbow, 0.28)
    rr, rg, rb, ra = rim_color.split()
    ra = ImageChops.multiply(ra, rim_mask)
    canvas = Image.alpha_composite(canvas, Image.merge("RGBA", (rr, rg, rb, ra)))

    # Subtle inner hairline specular bevel
    inner_bevel = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    ImageDraw.Draw(inner_bevel).rounded_rectangle(
        (x0 + rim_width, y0 + rim_width, x1 - rim_width, y1 - rim_width),
        radius=max(4, rad - rim_width),
        outline=(255, 255, 255, 34),
        width=max(1, rim_width // 2),
    )
    canvas = Image.alpha_composite(canvas, inner_bevel)

    # 6. Grounded drop shadow behind the 3D Prism Jewel
    emblem_size = max(32, int(round(bw * 0.88)))
    ex = (ss - emblem_size) // 2
    ey = (ss - emblem_size) // 2
    shadow_pts = _prism_contour_points(
        ss / 2.0, ss / 2.0 + ss * 0.025, emblem_size * 0.41, emblem_size * 0.41, power=1.85
    )
    shadow_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    ImageDraw.Draw(shadow_layer).polygon(shadow_pts, fill=(0, 0, 0, 165))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=max(4, int(round(ss * 0.035)))))
    canvas = Image.alpha_composite(canvas, shadow_layer)

    # 7. Bold centered 3D Faceted Liquid-Glass Optical Prism
    emblem = render_prism_jewel_rgba(emblem_size)
    emblem_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    emblem_layer.paste(emblem, (ex, ey), emblem)
    canvas = Image.alpha_composite(canvas, emblem_layer)

    return canvas.resize((s, s), Image.Resampling.LANCZOS)


def generate_app_icon(output_path: Path | str) -> Path:
    """Render and save multi-resolution Windows .ico file."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    master_img = render_app_icon_image(256)
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    master_img.save(out, format="ICO", sizes=ico_sizes)
    return out


if __name__ == "__main__":
    dest = Path(__file__).resolve().parent / "assets" / "app_icon.ico"
    generated = generate_app_icon(dest)
    print(f"ICON_GENERATED: {generated}")
