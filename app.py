"""Entry point for Screen Gemini Sidebar (屏识 AI)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from tkinter import messagebox

# Enable DPI awareness BEFORE creating any Tk windows
from win_utils import acquire_single_instance, enable_dpi_awareness, release_single_instance

enable_dpi_awareness()

from PIL import Image, ImageDraw  # noqa: E402
from ui_sidebar import SettingsDialog, SidebarApp  # noqa: E402


def _run_smoke_test() -> int:
    """Exercise UI layout, Markdown rendering, and SettingsDialog, then exit cleanly."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_cfg = str(Path(tmpdir) / "smoke_config.json")
        app = SidebarApp(
            config_path=tmp_cfg,
            start_expanded=True,
            enable_tray=False,
        )

        # Render a synthetic screenshot + rich Markdown response
        sample_img = Image.new("RGB", (640, 360), "#1E293B")
        draw = ImageDraw.Draw(sample_img)
        draw.rectangle([20, 20, 620, 340], outline="#38BDF8", width=4)

        app.sidebar.show_preview(sample_img, "冒烟测试截图", (640, 360))
        app.sidebar.render_messages(
            [
                {"role": "user", "text": "[✨ 智能识别] 识别当前截图"},
                {
                    "role": "assistant",
                    "thought": "先定位公式 $E = mc^2$ 与表格数据，再给出结论。",
                    "text": (
                        "### 测试结论\n\n"
                        "| 项目 | 状态 |\n"
                        "| --- | --- |\n"
                        "| UI 渲染 | 正常 |\n\n"
                        "- **公式**：$\\frac{a+b}{2} \\ge \\sqrt{ab}$\n"
                        "- **代码块**：\n"
                        "```python\nprint('hello screen gemini')\n```\n"
                    ),
                },
            ],
            is_streaming=False,
        )

        # Open and close SettingsDialog
        dlg = SettingsDialog(
            app.root,
            app.cfg_mgr,
            on_saved=lambda: {},
            on_quit_app=lambda: None,
        )
        app.root.update()
        dlg.destroy()

        # Verify collapse/expand cycle
        app.root.after(250, app.collapse_sidebar)
        app.root.after(500, app.expand_sidebar)

        def finish() -> None:
            print("SMOKE_TEST_OK")
            app.quit()

        app.root.after(850, finish)
        app.run()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="屏识 AI - 桌面一键识屏侧边栏")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Run non-interactive GUI smoke test and exit.",
    )
    args = parser.parse_args(argv)

    if args.smoke_test:
        return _run_smoke_test()

    is_primary, mutex_handle = acquire_single_instance()
    if not is_primary:
        import tkinter as tk

        tmp = tk.Tk()
        tmp.withdraw()
        messagebox.showinfo(
            "屏识 AI",
            "屏识 AI 已在运行中。\n请按 Alt+A 展开侧边栏，或按 Alt+Q / Alt+S 直接识屏。",
        )
        tmp.destroy()
        return 0

    try:
        app = SidebarApp(start_expanded=True)
        app.run()
    finally:
        release_single_instance(mutex_handle)
    return 0


if __name__ == "__main__":
    sys.exit(main())
