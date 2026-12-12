"""Win32 utilities for DPI awareness, window bounds, hotkeys, and single-instance."""

from __future__ import annotations

import base64
import ctypes
import sys
import threading
import winreg
from ctypes import wintypes
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
try:
    dwmapi = ctypes.windll.dwmapi
except Exception:  # pragma: no cover - non-DWM fallback
    dwmapi = None

# Win32 constants
SPI_GETWORKAREA = 48
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWCP_ROUND = 2

ERROR_ALREADY_EXISTS = 183

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
PM_NOREMOVE = 0x0000

_MODIFIER_ALIASES = {
    "ALT": MOD_ALT,
    "CTRL": MOD_CONTROL,
    "CONTROL": MOD_CONTROL,
    "SHIFT": MOD_SHIFT,
    "WIN": MOD_WIN,
    "SUPER": MOD_WIN,
}

_SPECIAL_KEYS: Dict[str, int] = {
    "SPACE": 0x20,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "TAB": 0x09,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "BACKSPACE": 0x08,
    "DELETE": 0x2E,
    "DEL": 0x2E,
    "INSERT": 0x2D,
    "INS": 0x2D,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PGUP": 0x21,
    "PAGEDOWN": 0x22,
    "PGDN": 0x22,
    "UP": 0x26,
    "DOWN": 0x28,
    "LEFT": 0x25,
    "RIGHT": 0x27,
    "PRINTSCREEN": 0x2C,
    "PRTSC": 0x2C,
    "PAUSE": 0x13,
    "`": 0xC0,
    "~": 0xC0,
    "-": 0xBD,
    "=": 0xBB,
    "[": 0xDB,
    "]": 0xDD,
    "\\": 0xDC,
    ";": 0xBA,
    "'": 0xDE,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
}
for _i in range(1, 25):
    _SPECIAL_KEYS[f"F{_i}"] = 0x6F + _i


def enable_dpi_awareness() -> None:
    """Enable per-monitor DPI awareness before creating any Tk windows."""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def acquire_single_instance(
    name: str = "Global\\ScreenGeminiSidebarMutex",
) -> Tuple[bool, Optional[int]]:
    """Create a named Win32 mutex; return (is_primary, handle)."""
    try:
        handle = kernel32.CreateMutexW(None, False, name)
        last_err = kernel32.GetLastError()
        if not handle:
            return True, None
        if last_err == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False, None
        return True, handle
    except Exception:
        return True, None


def release_single_instance(handle: Optional[int]) -> None:
    """Close single-instance mutex handle on exit."""
    if handle:
        try:
            kernel32.CloseHandle(handle)
        except Exception:
            pass


def get_work_area() -> Tuple[int, int, int, int]:
    """Return primary monitor work area (left, top, right, bottom) excluding taskbar."""
    rect = wintypes.RECT()
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return rect.left, rect.top, rect.right, rect.bottom
    w = user32.GetSystemMetrics(0)
    h = user32.GetSystemMetrics(1)
    return 0, 0, w, h


def get_virtual_screen_bounds() -> Tuple[int, int, int, int]:
    """Return (vx, vy, vw, vh) spanning all connected monitors."""
    vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    vh = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    if vw <= 0 or vh <= 0:
        _, _, r, b = get_work_area()
        return 0, 0, r, b
    return vx, vy, vw, vh


def get_window_hwnd(tk_window) -> int:
    """Resolve top-level Win32 HWND for a Tk/Toplevel window."""
    try:
        wid = int(tk_window.winfo_id())
        parent = int(user32.GetParent(wid))
        return parent or wid
    except Exception:
        return 0


def get_foreground_hwnd() -> int:
    """Return current foreground window HWND."""
    try:
        return int(user32.GetForegroundWindow())
    except Exception:
        return 0


def get_window_rect_by_hwnd(
    hwnd: int, exclude_hwnds: Optional[Set[int]] = None
) -> Optional[Tuple[int, int, int, int]]:
    """Return (left, top, right, bottom) for hwnd if valid and visible, else None."""
    if not hwnd:
        return None
    if exclude_hwnds and hwnd in exclude_hwnds:
        return None
    if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return None

    class_buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, class_buf, 64)
    if class_buf.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return None

    rect = wintypes.RECT()
    got_rect = False
    if dwmapi is not None:
        try:
            hr = dwmapi.DwmGetWindowAttribute(
                hwnd,
                DWMWA_EXTENDED_FRAME_BOUNDS,
                ctypes.byref(rect),
                ctypes.sizeof(rect),
            )
            if hr == 0:
                got_rect = True
        except Exception:
            got_rect = False

    if not got_rect:
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None

    if rect.right - rect.left < 80 or rect.bottom - rect.top < 80:
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def get_foreground_window_rect(
    exclude_hwnds: Optional[Set[int]] = None,
) -> Optional[Tuple[int, int, int, int]]:
    """Return rect of the active foreground window unless excluded or desktop."""
    return get_window_rect_by_hwnd(get_foreground_hwnd(), exclude_hwnds=exclude_hwnds)


def apply_windows11_glass_chrome(
    tk_window, border_colorref: int = 0x00462D38
) -> None:
    """Apply Windows 11 dark immersive chrome, rounded corners, and glass border tint."""
    if dwmapi is None:
        return
    try:
        hwnd = get_window_hwnd(tk_window)
        if not hwnd:
            return
        dark = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(dark),
            ctypes.sizeof(dark),
        )
        pref = ctypes.c_int(DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(pref),
            ctypes.sizeof(pref),
        )
        border = ctypes.c_uint32(border_colorref)
        dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_BORDER_COLOR,
            ctypes.byref(border),
            ctypes.sizeof(border),
        )
    except Exception:
        pass


def apply_windows11_rounded_corners(tk_window) -> None:
    """Backward-compatible wrapper applying Windows 11 rounded glass chrome."""
    apply_windows11_glass_chrome(tk_window)


def parse_hotkey(hotkey_str: str) -> Tuple[int, int]:
    """Parse hotkey string like 'Alt+Q' or 'Ctrl+Shift+S' into (modifiers, vk)."""
    if not hotkey_str or not isinstance(hotkey_str, str):
        raise ValueError("快捷键不能为空")

    parts = [p.strip() for p in hotkey_str.split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError(f"快捷键格式无效（至少包含一个修饰键和按键）: {hotkey_str}")

    mods = 0
    key_token: Optional[str] = None
    for part in parts:
        upper = part.upper()
        if upper in _MODIFIER_ALIASES:
            mods |= _MODIFIER_ALIASES[upper]
        elif key_token is None:
            key_token = upper
        else:
            raise ValueError(f"快捷键包含多个普通按键: {hotkey_str}")

    if mods == 0:
        raise ValueError(f"快捷键必须包含修饰键 (Alt/Ctrl/Shift/Win): {hotkey_str}")
    if key_token is None:
        raise ValueError(f"快捷键缺少目标按键: {hotkey_str}")

    if len(key_token) == 1 and ("A" <= key_token <= "Z" or "0" <= key_token <= "9"):
        vk = ord(key_token)
    elif key_token in _SPECIAL_KEYS:
        vk = _SPECIAL_KEYS[key_token]
    else:
        raise ValueError(f"不支持的按键名称: {key_token}")

    return mods | MOD_NOREPEAT, vk


class GlobalHotkeyManager:
    """Manages Win32 global hotkeys on a dedicated message-loop thread."""

    def __init__(self, dispatch_fn: Callable[[Callable[[], None]], None]) -> None:
        self._dispatch = dispatch_fn
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._callbacks: Dict[int, Callable[[], None]] = {}
        self._registered_ids: list[int] = []
        self._pending_mapping: Dict[str, Tuple[str, Callable[[], None]]] = {}
        self._last_errors: Dict[str, str] = {}

    def start(self, mapping: Dict[str, Tuple[str, Callable[[], None]]]) -> Dict[str, str]:
        """Start listener thread and register initial hotkeys. Returns {name: error}."""
        self.stop()
        self._pending_mapping = dict(mapping)
        self._ready.clear()
        self._thread = threading.Thread(
            target=self._run_loop, name="GlobalHotkeyThread", daemon=True
        )
        self._thread.start()
        self._ready.wait(timeout=3.0)
        return dict(self._last_errors)

    def update_hotkeys(
        self, mapping: Dict[str, Tuple[str, Callable[[], None]]]
    ) -> Dict[str, str]:
        """Re-register hotkeys cleanly by restarting the hotkey thread."""
        return self.start(mapping)

    def stop(self) -> None:
        """Stop the message loop and unregister all hotkeys."""
        tid = self._thread_id
        if tid and self._thread and self._thread.is_alive():
            try:
                user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
            self._thread.join(timeout=2.0)
        self._thread = None
        self._thread_id = None
        self._registered_ids.clear()
        self._callbacks.clear()

    def _run_loop(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        # Force message queue creation before RegisterHotKey/PostThreadMessageW
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_NOREMOVE)

        errors: Dict[str, str] = {}
        callbacks: Dict[int, Callable[[], None]] = {}
        registered: list[int] = []

        for idx, (name, (hotkey_str, cb)) in enumerate(self._pending_mapping.items(), start=1):
            try:
                mods, vk = parse_hotkey(hotkey_str)
            except ValueError as exc:
                errors[name] = str(exc)
                continue

            if user32.RegisterHotKey(None, idx, mods, vk):
                registered.append(idx)
                callbacks[idx] = cb
            else:
                errors[name] = f"快捷键 {hotkey_str} 已被其他程序占用"

        with self._lock:
            self._callbacks = callbacks
            self._registered_ids = registered
            self._last_errors = errors
        self._ready.set()

        while True:
            ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret <= 0:
                break
            if msg.message == WM_HOTKEY:
                hotkey_id = int(msg.wParam)
                cb = self._callbacks.get(hotkey_id)
                if cb:
                    try:
                        self._dispatch(cb)
                    except Exception:
                        pass

        for hotkey_id in self._registered_ids:
            try:
                user32.UnregisterHotKey(None, hotkey_id)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# DPAPI Secret Storage (crypt32.dll)
# ---------------------------------------------------------------------------

_DPAPI_PREFIX = "dpapi:"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def dpapi_encrypt_str(plain: str) -> str:
    """Encrypt a secret string using Windows DPAPI (CurrentUser scope)."""
    text = (plain or "").strip()
    if not text:
        return ""
    if text.startswith(_DPAPI_PREFIX):
        return text
    try:
        crypt32 = ctypes.windll.crypt32
        raw_bytes = text.encode("utf-8")
        buf = (ctypes.c_ubyte * len(raw_bytes)).from_buffer_copy(raw_bytes)
        in_blob = _DATA_BLOB(len(raw_bytes), buf)
        out_blob = _DATA_BLOB()
        ok = crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "ScreenAISidebarKey",
            None,
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            return text
        try:
            encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return _DPAPI_PREFIX + base64.b64encode(encrypted).decode("ascii")
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return text


def dpapi_decrypt_str(token: str) -> str:
    """Decrypt a 'dpapi:' string; passes through plain legacy strings unchanged."""
    text = (token or "").strip()
    if not text:
        return ""
    if not text.startswith(_DPAPI_PREFIX):
        return text
    payload_b64 = text[len(_DPAPI_PREFIX) :]
    try:
        crypt32 = ctypes.windll.crypt32
        raw_enc = base64.b64decode(payload_b64.encode("ascii"))
        if not raw_enc:
            return ""
        buf = (ctypes.c_ubyte * len(raw_enc)).from_buffer_copy(raw_enc)
        in_blob = _DATA_BLOB(len(raw_enc), buf)
        out_blob = _DATA_BLOB()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            return ""
        try:
            plain_bytes = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return plain_bytes.decode("utf-8")
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Windows Autostart Registry Helper (HKCU Run)
# ---------------------------------------------------------------------------

_RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_AUTOSTART_NAME = "ScreenAISidebar"


def _default_autostart_command() -> str:
    local_app = Path.home() / "AppData" / "Local" / "Programs" / "ScreenGeminiSidebar"
    installed_exe = local_app / "屏识 AI.exe"
    if installed_exe.exists():
        return f'"{installed_exe}"'
    app_py = Path(__file__).resolve().parent / "app.py"
    py_exe = Path(sys.executable)
    pythonw = py_exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else py_exe
    return f'"{launcher}" "{app_py}"'


def is_autostart_enabled(app_name: str = _AUTOSTART_NAME) -> bool:
    """Return True if HKCU Run entry is registered for the current user."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, app_name)
            return bool(str(val or "").strip())
    except OSError:
        return False


def set_autostart(
    enabled: bool,
    command: Optional[str] = None,
    app_name: str = _AUTOSTART_NAME,
) -> bool:
    """Enable or disable HKCU Run autostart entry without elevated privileges."""
    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            _RUN_REG_PATH,
            0,
            winreg.KEY_SET_VALUE | winreg.KEY_READ,
        ) as key:
            if enabled:
                cmd = (command or _default_autostart_command()).strip()
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Native Win32 System Tray Icon Manager (shell32.dll)
# ---------------------------------------------------------------------------

_WM_USER = 0x0400
_WM_TRAYICON = _WM_USER + 20
_WM_COMMAND = 0x0111
_WM_DESTROY = 0x0002
_WM_LBUTTONUP = 0x0202
_WM_LBUTTONDBLCLK = 0x0203
_WM_RBUTTONUP = 0x0205

_NIM_ADD = 0x00000000
_NIM_DELETE = 0x00000002
_NIF_MESSAGE = 0x00000001
_NIF_ICON = 0x00000002
_NIF_TIP = 0x00000004

_IMAGE_ICON = 1
_LR_LOADFROMFILE = 0x00000010
_LR_DEFAULTSIZE = 0x00000040
_IDI_APPLICATION = 32512

_TPM_RIGHTALIGN = 0x0008
_TPM_BOTTOMALIGN = 0x0020
_TPM_RETURNCMD = 0x0100
_MF_STRING = 0x00000000
_MF_SEPARATOR = 0x00000800

_LRESULT = getattr(wintypes, "LRESULT", ctypes.c_ssize_t)
_WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", _WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HICON),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uTimeoutOrVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON),
    ]


class TrayIconManager:
    """Lightweight Windows system tray icon on a background Win32 message thread."""

    def __init__(
        self,
        tooltip: str,
        icon_path: Optional[Path],
        dispatch_fn: Callable[[Callable[[], None]], None],
        on_toggle: Callable[[], None],
        menu_items: List[Tuple[Optional[str], Optional[Callable[[], None]]]],
    ) -> None:
        self._tooltip = (tooltip or "屏识 AI")[:120]
        self._icon_path = icon_path
        self._dispatch = dispatch_fn
        self._on_toggle = on_toggle
        self._menu_items = list(menu_items)
        self._hwnd: Optional[int] = None
        self._hicon: Optional[int] = None
        self._thread_id: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._wndproc_ref: Optional[_WNDPROC] = None

    def start(self) -> None:
        """Start background Win32 message loop and register tray icon."""
        if self._thread and self._thread.is_alive():
            return
        self._ready.clear()
        self._thread = threading.Thread(target=self._run_loop, name="TrayIconThread", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=2.5)

    def stop(self) -> None:
        """Remove tray icon and exit the tray thread."""
        hwnd = self._hwnd
        tid = self._thread_id
        if hwnd:
            try:
                user32.PostMessageW(hwnd, _WM_DESTROY, 0, 0)
            except Exception:
                pass
        elif tid:
            try:
                user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
        self._hwnd = None
        self._thread_id = None

    def _run_loop(self) -> None:
        shell32 = ctypes.windll.shell32
        self._thread_id = kernel32.GetCurrentThreadId()
        user32.DefWindowProcW.restype = _LRESULT
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

        hinst = kernel32.GetModuleHandleW(None)
        class_name = f"ScreenAISidebarTray_{self._thread_id}"

        def wnd_proc(hwnd: int, msg_id: int, wparam: int, lparam: int) -> int:
            if msg_id == _WM_TRAYICON:
                ev = lparam & 0xFFFF
                if ev in (_WM_LBUTTONUP, _WM_LBUTTONDBLCLK):
                    try:
                        self._dispatch(self._on_toggle)
                    except Exception:
                        pass
                    return 0
                if ev == _WM_RBUTTONUP:
                    self._show_context_menu(hwnd)
                    return 0
            elif msg_id == _WM_DESTROY:
                self._remove_nid(shell32, hwnd)
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg_id, wparam, lparam)

        self._wndproc_ref = _WNDPROC(wnd_proc)
        wc = _WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = class_name

        try:
            user32.RegisterClassExW(ctypes.byref(wc))
            hwnd = user32.CreateWindowExW(
                0,
                class_name,
                class_name,
                0,
                0,
                0,
                0,
                0,
                None,
                None,
                hinst,
                None,
            )
            self._hwnd = int(hwnd) if hwnd else None
            if not self._hwnd:
                self._ready.set()
                return

            if self._icon_path and self._icon_path.exists():
                self._hicon = user32.LoadImageW(
                    None,
                    str(self._icon_path),
                    _IMAGE_ICON,
                    32,
                    32,
                    _LR_LOADFROMFILE | _LR_DEFAULTSIZE,
                )
            if not self._hicon:
                self._hicon = user32.LoadIconW(None, _IDI_APPLICATION)

            nid = _NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
            nid.hWnd = self._hwnd
            nid.uID = 1
            nid.uFlags = _NIF_MESSAGE | _NIF_ICON | _NIF_TIP
            nid.uCallbackMessage = _WM_TRAYICON
            nid.hIcon = self._hicon
            nid.szTip = self._tooltip
            shell32.Shell_NotifyIconW(_NIM_ADD, ctypes.byref(nid))
        except Exception:
            self._ready.set()
            return

        self._ready.set()
        msg = wintypes.MSG()
        while True:
            ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret <= 0:
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        if self._hicon and self._icon_path and self._icon_path.exists():
            try:
                user32.DestroyIcon(self._hicon)
            except Exception:
                pass
            self._hicon = None
        try:
            user32.UnregisterClassW(class_name, hinst)
        except Exception:
            pass

    def _remove_nid(self, shell32, hwnd: int) -> None:
        try:
            nid = _NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
            nid.hWnd = hwnd
            nid.uID = 1
            shell32.Shell_NotifyIconW(_NIM_DELETE, ctypes.byref(nid))
        except Exception:
            pass

    def _show_context_menu(self, hwnd: int) -> None:
        hmenu = user32.CreatePopupMenu()
        if not hmenu:
            return
        cmd_map: Dict[int, Callable[[], None]] = {}
        try:
            for idx, (label, cb) in enumerate(self._menu_items, start=1001):
                if label is None:
                    user32.AppendMenuW(hmenu, _MF_SEPARATOR, 0, None)
                else:
                    user32.AppendMenuW(hmenu, _MF_STRING, idx, label)
                    if cb:
                        cmd_map[idx] = cb
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            cmd = user32.TrackPopupMenu(
                hmenu,
                _TPM_RIGHTALIGN | _TPM_BOTTOMALIGN | _TPM_RETURNCMD,
                pt.x,
                pt.y,
                0,
                hwnd,
                None,
            )
            user32.PostMessageW(hwnd, 0, 0, 0)
            if cmd and cmd in cmd_map:
                self._dispatch(cmd_map[cmd])
        finally:
            user32.DestroyMenu(hmenu)
