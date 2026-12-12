"""Lightweight Markdown parser and dark-theme tk.Text renderer."""

from __future__ import annotations

import re
import tkinter as tk
from typing import Any, Callable, Dict, List, Set

_HEADING_RE = re.compile(r"^(#{1,3})\s+(.*)$")
_ORDERED_RE = re.compile(r"^(\d+\.)\s+(.*)$")
_BULLET_RE = re.compile(r"^[-*•]\s+(.*)$")
_RULE_RE = re.compile(r"^\s*([-*_])\1{2,}\s*$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$")
_INLINE_RE = re.compile(r"(`[^`\n]+`|\*\*[^*\n]+\*\*|\*[^*\n]+\*)")

_LATEX_SYMBOLS = {
    r"\times": "×",
    r"\cdot": "·",
    r"\div": "÷",
    r"\pm": "±",
    r"\mp": "∓",
    r"\leq": "≤",
    r"\le": "≤",
    r"\geq": "≥",
    r"\ge": "≥",
    r"\neq": "≠",
    r"\ne": "≠",
    r"\approx": "≈",
    r"\equiv": "≡",
    r"\infty": "∞",
    r"\sum": "∑",
    r"\prod": "∏",
    r"\int": "∫",
    r"\partial": "∂",
    r"\nabla": "∇",
    r"\alpha": "α",
    r"\beta": "β",
    r"\gamma": "γ",
    r"\delta": "δ",
    r"\theta": "θ",
    r"\lambda": "λ",
    r"\mu": "μ",
    r"\sigma": "σ",
    r"\phi": "φ",
    r"\omega": "ω",
    r"\pi": "π",
    r"\Delta": "Δ",
    r"\Sigma": "Σ",
    r"\Omega": "Ω",
    r"\rightarrow": "→",
    r"\to": "→",
    r"\leftarrow": "←",
    r"\Rightarrow": "⇒",
    r"\Leftrightarrow": "⇔",
    r"\in": "∈",
    r"\notin": "∉",
    r"\subset": "⊂",
    r"\subseteq": "⊆",
    r"\cup": "∪",
    r"\cap": "∩",
    r"\forall": "∀",
    r"\exists": "∃",
    r"\because": "∵",
    r"\therefore": "∴",
    r"\degree": "°",
}
_SUPERSCRIPTS = str.maketrans("0123456789+-=()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾")
_SUBSCRIPTS = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")


def _convert_math_expr(expr: str) -> str:
    s = expr.strip()
    for _ in range(3):
        s = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", s)
        s = re.sub(r"\\sqrt\{([^{}]+)\}", r"√(\1)", s)
    for k, v in _LATEX_SYMBOLS.items():
        s = s.replace(k, v)
    s = re.sub(r"\^\{([0-9+-=()]+)\}", lambda m: m.group(1).translate(_SUPERSCRIPTS), s)
    s = re.sub(r"\^([0-9])", lambda m: m.group(1).translate(_SUPERSCRIPTS), s)
    s = re.sub(r"_\{([0-9+-=()]+)\}", lambda m: m.group(1).translate(_SUBSCRIPTS), s)
    s = re.sub(r"_([0-9])", lambda m: m.group(1).translate(_SUBSCRIPTS), s)
    s = re.sub(r"\\(?:text|mathrm|mathbf|left|right)\b", "", s)
    s = s.replace("{", "").replace("}", "")
    return s.strip()


def prettify_math(text: str) -> str:
    """Convert LaTeX $...$ / $$...$$ expressions to crisp Unicode math outside code blocks."""
    if not text or "$" not in text:
        return text

    def replace_inline(segment: str) -> str:
        out = re.sub(r"\$\$(.+?)\$\$", lambda m: _convert_math_expr(m.group(1)), segment, flags=re.S)
        out = re.sub(
            r"(?<!\$)\$(?!\$)([^$\n]{1,120})(?<!\$)\$(?!\$)",
            lambda m: _convert_math_expr(m.group(1)),
            out,
        )
        return out

    # Preserve fenced code blocks and inline backticks untouched
    parts = re.split(r"(```[\s\S]*?```|`[^`\n]+`)", text)
    for i in range(0, len(parts), 2):
        parts[i] = replace_inline(parts[i])
    return "".join(parts)


def _split_table_row(line: str) -> List[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def parse_markdown_blocks(md_text: str) -> List[Dict[str, Any]]:
    """Parse Markdown text into structured blocks (handles code, tables, and math)."""
    blocks: List[Dict[str, Any]] = []
    cleaned = prettify_math((md_text or "").replace("\r\n", "\n"))
    lines = cleaned.split("\n")
    para_buf: List[str] = []
    in_code = False
    code_lang = ""
    code_lines: List[str] = []

    def flush_para() -> None:
        if para_buf:
            blocks.append({"type": "paragraph", "text": "\n".join(para_buf)})
            para_buf.clear()

    idx = 0
    total = len(lines)
    while idx < total:
        line = lines[idx]
        stripped = line.strip()
        if stripped.startswith("```"):
            if not in_code:
                flush_para()
                in_code = True
                code_lang = stripped[3:].strip()
                code_lines = []
            else:
                blocks.append(
                    {
                        "type": "code",
                        "lang": code_lang,
                        "code": "\n".join(code_lines),
                        "closed": True,
                    }
                )
                in_code = False
                code_lang = ""
                code_lines = []
            idx += 1
            continue

        if in_code:
            code_lines.append(line)
            idx += 1
            continue

        if not stripped:
            flush_para()
            idx += 1
            continue

        # Standard Markdown pipe table detection
        if (
            "|" in stripped
            and idx + 1 < total
            and _TABLE_SEP_RE.match(lines[idx + 1].strip())
        ):
            flush_para()
            headers = _split_table_row(stripped)
            idx += 2
            rows: List[List[str]] = []
            while idx < total:
                rline = lines[idx].strip()
                if not rline or "|" not in rline or rline.startswith("```"):
                    break
                rows.append(_split_table_row(rline))
                idx += 1
            blocks.append({"type": "table", "headers": headers, "rows": rows})
            continue

        if _RULE_RE.match(line):
            flush_para()
            blocks.append({"type": "hr"})
            idx += 1
            continue

        heading_m = _HEADING_RE.match(stripped)
        if heading_m:
            flush_para()
            blocks.append(
                {
                    "type": "heading",
                    "level": len(heading_m.group(1)),
                    "text": heading_m.group(2).strip(),
                }
            )
            idx += 1
            continue

        if stripped.startswith("> "):
            flush_para()
            blocks.append({"type": "quote", "text": stripped[2:].strip()})
            idx += 1
            continue

        bullet_m = _BULLET_RE.match(stripped)
        if bullet_m:
            flush_para()
            blocks.append({"type": "bullet", "prefix": "• ", "text": bullet_m.group(1)})
            idx += 1
            continue

        ordered_m = _ORDERED_RE.match(stripped)
        if ordered_m:
            flush_para()
            blocks.append(
                {
                    "type": "bullet",
                    "prefix": f"{ordered_m.group(1)} ",
                    "text": ordered_m.group(2),
                }
            )
            idx += 1
            continue

        para_buf.append(line)
        idx += 1

    if in_code:
        blocks.append(
            {
                "type": "code",
                "lang": code_lang,
                "code": "\n".join(code_lines),
                "closed": False,
            }
        )
    flush_para()
    return blocks


class MarkdownRenderer:
    """Configures dark-mode tags and renders Markdown conversation messages into tk.Text."""

    def __init__(self, text_widget: tk.Text, on_copy_code: Callable[[str], None]) -> None:
        self.text = text_widget
        self._on_copy_code = on_copy_code
        self._expanded_thoughts: Set[int] = set()
        self._last_messages: List[Dict[str, str]] = []
        self._configure_tags()

    def _configure_tags(self) -> None:
        t = self.text
        t.tag_configure(
            "user_badge",
            font=("Microsoft YaHei UI", 9, "bold"),
            foreground="#FF6B9D",
            spacing1=8,
            spacing3=2,
        )
        t.tag_configure(
            "user_msg",
            font=("Microsoft YaHei UI", 10),
            foreground="#F8FAFC",
            background="#1C192B",
            lmargin1=10,
            lmargin2=10,
            rmargin=10,
            spacing1=4,
            spacing3=8,
        )
        t.tag_configure(
            "ai_badge",
            font=("Microsoft YaHei UI", 9, "bold"),
            foreground="#FFB347",
            spacing1=8,
            spacing3=4,
        )
        t.tag_configure(
            "error_msg",
            font=("Microsoft YaHei UI", 10),
            foreground="#FCA5A5",
            background="#2B161B",
            lmargin1=10,
            lmargin2=10,
            rmargin=10,
            spacing1=4,
            spacing3=8,
        )
        t.tag_configure(
            "h1",
            font=("Microsoft YaHei UI", 13, "bold"),
            foreground="#F8FAFC",
            spacing1=8,
            spacing3=4,
        )
        t.tag_configure(
            "h2",
            font=("Microsoft YaHei UI", 12, "bold"),
            foreground="#F1F5F9",
            spacing1=7,
            spacing3=3,
        )
        t.tag_configure(
            "h3",
            font=("Microsoft YaHei UI", 11, "bold"),
            foreground="#E2E8F0",
            spacing1=6,
            spacing3=2,
        )
        t.tag_configure(
            "body",
            font=("Microsoft YaHei UI", 10),
            foreground="#E2E8F0",
            spacing1=2,
            spacing3=4,
        )
        t.tag_configure(
            "bold",
            font=("Microsoft YaHei UI", 10, "bold"),
            foreground="#FFFFFF",
        )
        t.tag_configure(
            "italic",
            font=("Microsoft YaHei UI", 10, "italic"),
            foreground="#CBD5E1",
        )
        t.tag_configure(
            "inline_code",
            font=("Consolas", 9),
            foreground="#FDBA74",
            background="#221D33",
        )
        t.tag_configure(
            "bullet",
            font=("Microsoft YaHei UI", 10),
            foreground="#E2E8F0",
            lmargin1=14,
            lmargin2=28,
            spacing1=2,
            spacing3=3,
        )
        t.tag_configure(
            "quote",
            font=("Microsoft YaHei UI", 10),
            foreground="#94A3B8",
            background="#151726",
            lmargin1=14,
            lmargin2=14,
            rmargin=8,
            spacing1=3,
            spacing3=4,
        )
        t.tag_configure(
            "hr",
            font=("Microsoft YaHei UI", 6),
            foreground="#26283B",
            spacing1=4,
            spacing3=4,
        )
        t.tag_configure(
            "code_header",
            font=("Consolas", 8, "bold"),
            foreground="#94A3B8",
            background="#141624",
            lmargin1=8,
            rmargin=8,
            spacing1=6,
        )
        t.tag_configure(
            "code_block",
            font=("Consolas", 9),
            foreground="#E2E8F0",
            background="#080A11",
            lmargin1=10,
            lmargin2=10,
            rmargin=8,
            spacing1=2,
            spacing3=6,
        )
        t.tag_configure(
            "table_header",
            font=("Consolas", 9, "bold"),
            foreground="#7DD3FC",
            background="#161A2B",
            lmargin1=10,
            rmargin=8,
            spacing1=4,
        )
        t.tag_configure(
            "table_row",
            font=("Consolas", 9),
            foreground="#E2E8F0",
            background="#0D101B",
            lmargin1=10,
            rmargin=8,
            spacing1=1,
            spacing3=2,
        )
        t.tag_configure(
            "thought_block",
            font=("Microsoft YaHei UI", 9),
            foreground="#94A3B8",
            background="#121422",
            lmargin1=12,
            lmargin2=12,
            rmargin=10,
            spacing1=3,
            spacing3=6,
        )

    def _insert_inline(self, text_str: str, base_tag: str) -> None:
        pos = 0
        for match in _INLINE_RE.finditer(text_str):
            if match.start() > pos:
                self.text.insert("end", text_str[pos : match.start()], (base_tag,))
            token = match.group(0)
            if token.startswith("`") and token.endswith("`"):
                self.text.insert("end", token[1:-1], (base_tag, "inline_code"))
            elif token.startswith("**") and token.endswith("**"):
                self.text.insert("end", token[2:-2], (base_tag, "bold"))
            elif token.startswith("*") and token.endswith("*"):
                self.text.insert("end", token[1:-1], (base_tag, "italic"))
            pos = match.end()
        if pos < len(text_str):
            self.text.insert("end", text_str[pos:], (base_tag,))

    def render_markdown(self, md_text: str, attach_copy_buttons: bool = True) -> None:
        """Insert parsed Markdown blocks at the current end of the text widget."""
        blocks = parse_markdown_blocks(md_text)
        for blk in blocks:
            btype = blk["type"]
            if btype == "heading":
                tag = f"h{min(3, max(1, blk['level']))}"
                self._insert_inline(blk["text"], tag)
                self.text.insert("end", "\n", (tag,))
            elif btype == "bullet":
                self.text.insert("end", blk["prefix"], ("bullet", "bold"))
                self._insert_inline(blk["text"], "bullet")
                self.text.insert("end", "\n", ("bullet",))
            elif btype == "quote":
                self._insert_inline(f"▏ {blk['text']}", "quote")
                self.text.insert("end", "\n", ("quote",))
            elif btype == "hr":
                self.text.insert("end", "────────────────────────────────────────\n", ("hr",))
            elif btype == "table":
                headers = blk["headers"]
                rows = blk["rows"]
                col_cnt = max(len(headers), *(len(r) for r in rows)) if rows else len(headers)
                widths = [0] * max(1, col_cnt)
                for row in [headers] + rows:
                    for ci in range(col_cnt):
                        cell = row[ci] if ci < len(row) else ""
                        widths[ci] = max(widths[ci], len(cell))

                def fmt_row(cells: List[str]) -> str:
                    padded = [
                        (cells[ci] if ci < len(cells) else "").ljust(widths[ci])
                        for ci in range(col_cnt)
                    ]
                    return " | ".join(padded)

                self.text.insert("end", fmt_row(headers) + "\n", ("table_header",))
                sep = "-+-".join("-" * max(3, w) for w in widths)
                self.text.insert("end", sep + "\n", ("table_row",))
                for row in rows:
                    self.text.insert("end", fmt_row(row) + "\n", ("table_row",))
                self.text.insert("end", "\n", ("body",))
            elif btype == "code":
                lang = blk["lang"] or "code"
                code_str = blk["code"]
                self.text.insert("end", f" {lang}  ", ("code_header",))
                if attach_copy_buttons and blk.get("closed", True) and code_str.strip():
                    btn = tk.Button(
                        self.text,
                        text="复制代码",
                        font=("Microsoft YaHei UI", 8),
                        fg="#E2E8F0",
                        bg="#1E2235",
                        activeforeground="#FFFFFF",
                        activebackground="#333A56",
                        bd=0,
                        padx=6,
                        pady=1,
                        cursor="hand2",
                        command=lambda c=code_str: self._copy_button_click(c),
                    )
                    self.text.window_create("end", window=btn)
                self.text.insert("end", "\n", ("code_header",))
                self.text.insert("end", code_str + "\n", ("code_block",))
            else:
                self._insert_inline(blk["text"], "body")
                self.text.insert("end", "\n", ("body",))

    def _copy_button_click(self, code_str: str) -> None:
        self._on_copy_code(code_str)

    def _toggle_thought(self, msg_idx: int) -> None:
        if msg_idx in self._expanded_thoughts:
            self._expanded_thoughts.remove(msg_idx)
        else:
            self._expanded_thoughts.add(msg_idx)
        if self._last_messages:
            self.render_messages(self._last_messages, is_streaming=False)

    def render_messages(
        self, messages: List[Dict[str, str]], is_streaming: bool = False
    ) -> None:
        """Render a full conversation list [{role, text, thought?}]."""
        self._last_messages = list(messages)
        yview = self.text.yview()
        at_bottom = yview[1] >= 0.96

        self.text.configure(state="normal")
        self.text.delete("1.0", "end")

        last_idx = len(messages) - 1
        for idx, msg in enumerate(messages):
            role = msg.get("role", "assistant")
            content = msg.get("text", "")
            thought = (msg.get("thought") or "").strip()
            if role == "user":
                self.text.insert("end", "你\n", ("user_badge",))
                self.text.insert("end", content.strip() + "\n", ("user_msg",))
            elif role == "error":
                self.text.insert("end", "⚠ 提示\n", ("ai_badge",))
                self.text.insert("end", content.strip() + "\n", ("error_msg",))
            else:
                self.text.insert("end", "✦ 屏识 AI", ("ai_badge",))
                if thought:
                    expanded = idx in self._expanded_thoughts or (is_streaming and idx == last_idx and not content.strip())
                    toggle_lbl = "💭 收起思考" if expanded else "💭 思考过程"
                    self.text.insert("end", "  ", ("ai_badge",))
                    tbtn = tk.Button(
                        self.text,
                        text=toggle_lbl,
                        font=("Microsoft YaHei UI", 8),
                        fg="#94A3B8",
                        bg="#181A2A",
                        activeforeground="#FFFFFF",
                        activebackground="#262A42",
                        bd=0,
                        padx=6,
                        pady=1,
                        cursor="hand2",
                        command=lambda i=idx: self._toggle_thought(i),
                    )
                    self.text.window_create("end", window=tbtn)
                    self.text.insert("end", "\n", ("ai_badge",))
                    if expanded:
                        self.text.insert("end", thought + "\n", ("thought_block",))
                else:
                    self.text.insert("end", "\n", ("ai_badge",))
                attach_btns = not (is_streaming and idx == last_idx)
                self.render_markdown(content, attach_copy_buttons=attach_btns)

        self.text.configure(state="disabled")
        if at_bottom or is_streaming:
            self.text.see("end")
