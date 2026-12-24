"""Windows desktop driver: GDI capture and SendInput, through ctypes only."""
from __future__ import annotations

import contextlib
import ctypes
import math
import os
import time
from ctypes import wintypes as w

from ..harness.models import (MODIFIERS, NAMED_KEYS, Action, Capture, HarnessError, Target)
from .base import MAX_LOSSLESS, Driver, fit

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shcore = ctypes.WinDLL("shcore")
ole32 = ctypes.WinDLL("ole32")
gdiplus = ctypes.WinDLL("gdiplus")
P = ctypes.c_void_p


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, args


_sig(user32.GetDC, P, w.HWND)
_sig(user32.ReleaseDC, ctypes.c_int, w.HWND, P)
_sig(user32.WindowFromPoint, w.HWND, w.POINT)
_sig(user32.GetAncestor, w.HWND, w.HWND, w.UINT)
_sig(user32.GetForegroundWindow, w.HWND)
_sig(user32.SetForegroundWindow, w.BOOL, w.HWND)
_sig(user32.MonitorFromWindow, P, w.HWND, w.DWORD)
_sig(user32.MonitorFromPoint, P, w.POINT, w.DWORD)
_sig(user32.GetWindowThreadProcessId, w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
_sig(user32.GetWindowTextW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
_sig(user32.IsWindowVisible, w.BOOL, w.HWND)
_sig(user32.IsIconic, w.BOOL, w.HWND)
_sig(user32.ShowWindow, w.BOOL, w.HWND, ctypes.c_int)
_sig(user32.GetWindowLongW, ctypes.c_long, w.HWND, ctypes.c_int)
_sig(user32.IsWindow, w.BOOL, w.HWND)
_sig(user32.SetWindowPos, w.BOOL, w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT)
_sig(user32.GetWindowPlacement, w.BOOL, w.HWND, P)
_sig(user32.SetWindowPlacement, w.BOOL, w.HWND, P)
_sig(gdi32.CreateRectRgn, P, *[ctypes.c_int] * 4)
_sig(gdi32.CombineRgn, ctypes.c_int, P, P, P, ctypes.c_int)
_sig(gdi32.FillRgn, w.BOOL, P, P, P)
_sig(gdi32.OffsetRgn, ctypes.c_int, P, ctypes.c_int, ctypes.c_int)
_sig(gdi32.GetStockObject, P, ctypes.c_int)
_sig(ctypes.windll.dwmapi.DwmGetWindowAttribute, ctypes.c_long, w.HWND, w.DWORD, P, w.DWORD)
_sig(user32.GetWindowRect, w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_sig(user32.PrintWindow, w.BOOL, w.HWND, P, w.UINT)
_sig(user32.ScreenToClient, w.BOOL, w.HWND, ctypes.POINTER(w.POINT))
_sig(user32.GetClientRect, w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_sig(user32.ChildWindowFromPointEx, w.HWND, w.HWND, w.POINT, w.UINT)
_sig(user32.GetClassNameW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
_sig(user32.PostMessageW, w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_sig(user32.SendMessageTimeoutW, w.LPARAM, w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.POINTER(ctypes.c_size_t))
_sig(gdi32.CreateCompatibleDC, P, P)
_sig(gdi32.CreateCompatibleBitmap, P, P, ctypes.c_int, ctypes.c_int)
_sig(gdi32.SelectObject, P, P, P)
_sig(gdi32.DeleteObject, w.BOOL, P)
_sig(gdi32.DeleteDC, w.BOOL, P)
_sig(gdi32.SetStretchBltMode, ctypes.c_int, P, ctypes.c_int)
_sig(gdi32.StretchBlt, w.BOOL, P, *[ctypes.c_int] * 4, P, *[ctypes.c_int] * 4, w.DWORD)
_sig(gdi32.BitBlt, w.BOOL, P, *[ctypes.c_int] * 4, P, ctypes.c_int, ctypes.c_int, w.DWORD)
_sig(gdi32.GetDIBits, ctypes.c_int, P, P, w.UINT, w.UINT, P, P, w.UINT)
_sig(kernel32.OpenProcess, w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
_sig(kernel32.CloseHandle, w.BOOL, w.HANDLE)
_sig(kernel32.QueryFullProcessImageNameW, w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))
_sig(kernel32.CreateMutexW, w.HANDLE, P, w.BOOL, w.LPCWSTR)
_sig(kernel32.WaitForSingleObject, w.DWORD, w.HANDLE, w.DWORD)
_sig(kernel32.ReleaseMutex, w.BOOL, w.HANDLE)
_sig(kernel32.GlobalLock, P, P)
_sig(kernel32.GlobalAlloc, P, w.UINT, ctypes.c_size_t)
_sig(kernel32.GlobalFree, P, P)
_sig(user32.OpenClipboard, w.BOOL, w.HWND)
_sig(user32.SetClipboardData, P, w.UINT, P)
_sig(user32.GetClipboardData, P, w.UINT)
_sig(user32.RegisterClipboardFormatW, w.UINT, w.LPCWSTR)
_sig(gdiplus.GdipCreateBitmapFromStream, ctypes.c_int, P, ctypes.POINTER(P))
_sig(gdiplus.GdipCreateHBITMAPFromBitmap, ctypes.c_int, P, ctypes.POINTER(P), w.DWORD)
_sig(gdiplus.GdipGetImageWidth, ctypes.c_int, P, ctypes.POINTER(w.UINT))
_sig(gdiplus.GdipGetImageHeight, ctypes.c_int, P, ctypes.POINTER(w.UINT))
_sig(kernel32.GlobalUnlock, w.BOOL, P)
_sig(kernel32.GlobalSize, ctypes.c_size_t, P)
_sig(ole32.CreateStreamOnHGlobal, ctypes.c_long, P, w.BOOL, ctypes.POINTER(P))
_sig(ole32.GetHGlobalFromStream, ctypes.c_long, P, ctypes.POINTER(P))
_sig(gdiplus.GdipCreateBitmapFromHBITMAP, ctypes.c_int, P, P, ctypes.POINTER(P))
_sig(gdiplus.GdipSaveImageToStream, ctypes.c_int, P, P, P, P)
_sig(gdiplus.GdipDisposeImage, ctypes.c_int, P)


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", _U)]


class MONITORINFOEX(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT),
                ("dwFlags", w.DWORD), ("szDevice", w.WCHAR * 32)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG), ("biPlanes", w.WORD),
                ("biBitCount", w.WORD), ("biCompression", w.DWORD), ("biSizeImage", w.DWORD),
                ("biXPels", w.LONG), ("biYPels", w.LONG), ("biClrUsed", w.DWORD), ("biClrImportant", w.DWORD)]


class GUID(ctypes.Structure):
    _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]


class ENCPARAMS(ctypes.Structure):
    _fields_ = [("count", w.UINT), ("guid", GUID), ("n", w.ULONG), ("type", w.ULONG), ("value", P)]


_JPEG = GUID(0x557CF401, 0x1A04, 0x11D3, (ctypes.c_ubyte * 8)(0x9A, 0x73, 0, 0, 0xF8, 0x1E, 0xF3, 0x2E))
_PNG = GUID(0x557CF406, 0x1A04, 0x11D3, (ctypes.c_ubyte * 8)(0x9A, 0x73, 0, 0, 0xF8, 0x1E, 0xF3, 0x2E))
_QUALITY = GUID(0x1D5BE4B5, 0xFA4A, 0x452D, (ctypes.c_ubyte * 8)(0x9C, 0xDD, 0x5D, 0xB3, 0x51, 0x05, 0xE7, 0xEB))
SRCCOPY = 0x00CC0020
INPUT_TAG = 0x5D1FE
_gdip_token = None


def set_dpi_aware() -> None:
    """Physical pixels everywhere, so image, UIA and input coordinates agree."""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass


# Pressing these through the app itself does what a click does. Fields, lists and pictures want the real thing.
DIRECT_ROLES = {"button", "hyperlink", "link", "tabitem", "checkbox", "radiobutton", "menuitem", "splitbutton"}


class WinMutex:
    """Named OS mutex. Windows frees it if the owning process crashes."""

    def __init__(self, name: str):
        self._h = kernel32.CreateMutexW(None, False, "Local\\" + name)
        if not self._h:
            raise HarnessError("driver_error", "could not create the desktop lock")

    def acquire(self, timeout: float) -> bool:
        return kernel32.WaitForSingleObject(self._h, int(timeout * 1000)) in (0, 0x80)  # ok, abandoned

    def release(self) -> None:
        kernel32.ReleaseMutex(self._h)


def _send(*inputs: INPUT) -> None:
    arr = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) != len(inputs):
        raise HarnessError("driver_error", "Windows refused the input (the app may be running as administrator).")


def _mouse(flags, dx=0, dy=0, data=0) -> INPUT:
    return INPUT(0, _U(mi=MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, INPUT_TAG)))


_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B}


def _key(vk=0, scan=0, flags=0) -> INPUT:
    if vk in _EXTENDED:
        flags |= 1
    return INPUT(1, _U(ki=KEYBDINPUT(vk, scan, flags, 0, INPUT_TAG)))


_BTN = {"left": (0x2, 0x4), "right": (0x8, 0x10)}
_MOD_VK = dict(zip(MODIFIERS, (0x11, 0x12, 0x10, 0x5B)))


class Win32Driver(Driver):
    surface = "desktop"
    needs_ui = True
    isolated = False

    def __init__(self, ui, max_edge: int = 1400):
        set_dpi_aware()
        self.ui = ui
        self._places: dict = {}          # where arranged windows were before
        self.max_edge = max_edge
        self._buttons: set[str] = set()
        self._keys: set[int] = set()

    # -------------------------------------------------------------- windows
    @staticmethod
    def _root(hwnd):
        return user32.GetAncestor(hwnd, 2) or hwnd

    @staticmethod
    def _title(hwnd) -> str:
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        return buf.value

    @staticmethod
    def _pid(hwnd) -> int:
        pid = w.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def _app(self, hwnd) -> str:
        h = kernel32.OpenProcess(0x1000, False, self._pid(hwnd))
        if not h:
            return ""
        try:
            buf, n = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
            ok = kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
            return os.path.splitext(os.path.basename(buf.value))[0].lower() if ok else ""
        finally:
            kernel32.CloseHandle(h)

    def _target(self, hwnd, el: dict | None = None) -> Target:
        el = el or {}
        return Target(self._app(hwnd) if hwnd else "", str(hwnd or 0), self._title(hwnd) if hwnd else "",
                      el.get("name") or "", el.get("role") or "", bool(el.get("password")),
                      bool(hwnd) and self._pid(hwnd) == getattr(self.ui, "pid", -1), el.get("value"))

    def describe_point(self, x, y) -> Target:
        hwnd = self._root(user32.WindowFromPoint(w.POINT(int(x), int(y))))
        # Ask inside the window that would get the click. See-through overlays, such as NVIDIA's, cover the whole screen and
        # would otherwise answer for everything under them.
        return self._target(hwnd, self.ui.element_in(hwnd, int(x), int(y)) if hwnd else {})

    def describe_focus(self) -> Target:
        return self._target(user32.GetForegroundWindow(), self.ui.focused())

    def describe_window(self, window_id) -> Target:
        if window_id not in {x["window_id"] for x in self.windows()}:
            raise HarnessError("wrong_target", "That window no longer exists.")
        return self._target(int(window_id))

    def windows(self) -> list[dict]:
        out = []

        @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def each(hwnd, _):
            if user32.IsWindowVisible(hwnd) and not user32.GetWindowLongW(hwnd, -20) & 0x80:
                title = self._title(hwnd)
                if title and self._pid(hwnd) != getattr(self.ui, "pid", -1):
                    out.append({"window_id": str(hwnd), "title": title[:100], "app": self._app(hwnd),
                                "minimized": bool(user32.IsIconic(hwnd))})
            return True
        user32.EnumWindows(each, 0)
        return out

    # ------------------------------------------------------------ split view
    @staticmethod
    def cells(n: int, left: int, top: int, right: int, bottom: int, gap: int = 8) -> list[tuple]:
        """n tidy, non-overlapping boxes: halves, then one big and two small, then a grid. Tall screens split downwards."""
        wide = right - left >= bottom - top
        cols = {1: [1], 2: [1, 1], 3: [1, 2], 4: [2, 2], 5: [2, 3], 6: [2, 2, 2]}[n]      # windows in each strip
        out, length, across = [], (right - left if wide else bottom - top), (bottom - top if wide else right - left)
        for i, count in enumerate(cols):
            a, b = gap + (length - gap) * i // len(cols), (length - gap) * (i + 1) // len(cols)
            for j in range(count):
                c, d = gap + (across - gap) * j // count, (across - gap) * (j + 1) // count
                out.append((left + a, top + c, left + b, top + d) if wide else (left + c, top + a, left + d, top + b))
        return out

    @staticmethod
    def _frame(hwnd) -> tuple:
        """The edges a person sees. Windows adds an invisible border around most windows."""
        r = w.RECT()
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)):
            user32.GetWindowRect(hwnd, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def arrange(self, window_ids, display=0) -> list[dict]:
        mons = self._monitors()
        if not 0 <= display <= len(mons):
            raise HarnessError("bad_params", f"There is no display {display}. This computer has {len(mons)}.")
        for i in window_ids:
            self.describe_window(i)                      # refuses unknown windows and the overlay itself
        mon, info = mons[max(display, 1) - 1]
        area, dx, dy = info.rcWork, w.UINT(96), w.UINT(96)
        shcore.GetDpiForMonitor(P(mon), 0, ctypes.byref(dx), ctypes.byref(dy))
        # The gap grows with the display's scale. If even an invisible border reached the next display, Windows would mis-size the window.
        boxes = self.cells(len(window_ids), area.left, area.top, area.right, area.bottom, 8 * dx.value // 96 + 1)
        for i in window_ids:
            old = ctypes.create_string_buffer(44)
            ctypes.memmove(old, ctypes.byref(w.UINT(44)), 4)
            if user32.GetWindowPlacement(int(i), old):
                self._places.setdefault(i, (old.raw, self._pid(int(i))))
            if user32.IsIconic(int(i)) or user32.GetWindowLongW(int(i), -16) & 0x01000000:
                user32.ShowWindow(int(i), 4)             # normal size, without taking focus
        near = lambda f, box: all(abs(a - b) <= 3 for a, b in zip(f, box))
        moved = {}
        for turn in range(6):        # a display with another scale makes apps resize themselves a moment later, so check again
            if turn > 1 and all(near(self._frame(int(i)), b) for i, b in zip(window_ids, boxes)):
                break
            for i, (x0, y0, x1, y1) in zip(window_ids, boxes):
                hwnd, r = int(i), w.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                f = self._frame(hwnd)
                x, y = x0 - (f[0] - r.left), y0 - (f[1] - r.top)
                moved[i] = bool(user32.SetWindowPos(hwnd, None, x, y, x1 - x0 + (f[0] - r.left) + (r.right - f[2]),
                                                    y1 - y0 + (f[1] - r.top) + (r.bottom - f[3]), 0x4010))   # no focus, do not wait on the app
            time.sleep(0.25)
        out = []
        for i, box in zip(window_ids, boxes):
            f = self._frame(int(i))
            out.append({"window_id": i, "title": self._title(int(i))[:60], "moved": moved[i],
                        "fits": near(f, box), "at": [f[0], f[1], f[2] - f[0], f[3] - f[1]]})
        return out

    def put_back(self) -> int:
        n = 0
        for i, (raw, pid) in self._places.items():
            if user32.IsWindow(int(i)) and self._pid(int(i)) == pid:       # ids are reused after a window closes
                old = ctypes.create_string_buffer(raw, 44)
                if int.from_bytes(raw[8:12], "little") == 2:
                    old[8:12] = (7).to_bytes(4, "little")                  # minimized, without taking focus
                n += bool(user32.SetWindowPlacement(int(i), old))
        self._places.clear()
        return n

    # -------------------------------------------------------------- capture
    @staticmethod
    def _pixels(dc, bmp, width, height, up=False) -> bytes:
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, height if up else -height, 1, 32)
        buf = ctypes.create_string_buffer(width * height * 4)
        if not gdi32.GetDIBits(dc, bmp, 0, height, buf, ctypes.byref(bi), 0):
            raise HarnessError("driver_error", "Screen capture failed (is the PC locked?).")
        return buf.raw

    @staticmethod
    def _gdip() -> None:
        global _gdip_token
        if _gdip_token is None:
            _gdip_token = ctypes.c_size_t()
            startup = (ctypes.c_uint32 * 6)(1)          # GdiplusStartupInput, version 1
            gdiplus.GdiplusStartup(ctypes.byref(_gdip_token), startup, None)

    @staticmethod
    def _release(stream) -> None:
        vtbl = ctypes.cast(ctypes.cast(stream, ctypes.POINTER(P))[0], ctypes.POINTER(P))
        ctypes.WINFUNCTYPE(ctypes.c_ulong, P)(vtbl[2])(stream)          # IUnknown::Release

    @classmethod
    def _encode(cls, bmp, quality=0) -> bytes:
        """Quality 0 means lossless PNG."""
        cls._gdip()
        img, stream, hg = P(), P(), P()
        q = w.ULONG(quality)
        params = ENCPARAMS(1, _QUALITY, 1, 4, ctypes.cast(ctypes.byref(q), P))
        if gdiplus.GdipCreateBitmapFromHBITMAP(bmp, None, ctypes.byref(img)):
            raise HarnessError("driver_error", "image encode failed")
        ole32.CreateStreamOnHGlobal(None, True, ctypes.byref(stream))
        try:
            if gdiplus.GdipSaveImageToStream(img, stream, ctypes.byref(_JPEG if quality else _PNG),
                                            ctypes.byref(params) if quality else None):
                raise HarnessError("driver_error", "image encode failed")
            ole32.GetHGlobalFromStream(stream, ctypes.byref(hg))
            data = ctypes.string_at(kernel32.GlobalLock(hg), kernel32.GlobalSize(hg))
            kernel32.GlobalUnlock(hg)
            # Drop allocator slack after the end marker.
            return data[:data.rfind(b"\xff\xd9") + 2] if quality else data[:data.rfind(b"IEND") + 8]
        finally:
            gdiplus.GdipDisposeImage(img)
            cls._release(stream)

    @staticmethod
    def _print(screen, dc, hwnd, left, top, width, height) -> bool:
        """Copy part of one window's own picture, even if it is covered."""
        r = Win32Driver._rect(hwnd)
        full_w, full_h = r[2], r[3]
        src = gdi32.CreateCompatibleDC(screen)
        bmp = gdi32.CreateCompatibleBitmap(screen, full_w, full_h)
        old = gdi32.SelectObject(src, bmp)
        try:
            return bool(user32.PrintWindow(hwnd, src, 2)) and bool(      # 2: include GPU-drawn content
                gdi32.BitBlt(dc, 0, 0, width, height, src, left - r[0], top - r[1], SRCCOPY))
        finally:
            gdi32.SelectObject(src, old)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(src)

    def _grab(self, left, top, width, height, scale_to=None, detail=False, hwnd=None):
        screen = user32.GetDC(None)
        dc = gdi32.CreateCompatibleDC(screen)
        bmp = gdi32.CreateCompatibleBitmap(screen, width, height)
        old = gdi32.SelectObject(dc, bmp)
        try:
            if hwnd:
                if not self._print(screen, dc, hwnd, left, top, width, height):
                    raise HarnessError("driver_error", "That window could not be pictured. Observe without window_id instead.")
            elif not gdi32.BitBlt(dc, 0, 0, width, height, screen, left, top, SRCCOPY):
                raise HarnessError("driver_error", "Screen capture failed (is the PC locked?).")
            elif cover := self._covered():
                gdi32.OffsetRgn(cover, -left, -top)
                gdi32.FillRgn(dc, cover, gdi32.GetStockObject(4))        # black
                gdi32.DeleteObject(cover)
            gdi32.SelectObject(dc, old)              # GDI+ needs the bitmap deselected
            image = None
            if scale_to == (width, height):
                image = self._encode(bmp) if detail else b""
                if not image or len(image) > MAX_LOSSLESS:
                    image = self._encode(bmp, 92)
            elif scale_to:
                gdi32.SelectObject(dc, bmp)
                dc2 = gdi32.CreateCompatibleDC(screen)
                bmp2 = gdi32.CreateCompatibleBitmap(screen, *scale_to)
                old2 = gdi32.SelectObject(dc2, bmp2)
                gdi32.SetStretchBltMode(dc2, 4)
                gdi32.StretchBlt(dc2, 0, 0, *scale_to, dc, 0, 0, width, height, SRCCOPY)
                gdi32.SelectObject(dc2, old2)
                try:
                    image = self._encode(bmp2, 88)
                finally:
                    gdi32.DeleteObject(bmp2)
                    gdi32.DeleteDC(dc2)
                gdi32.SelectObject(dc, old)
            return self._pixels(screen, bmp, width, height), image
        finally:
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(dc)
            user32.ReleaseDC(None, screen)

    @staticmethod
    def _monitors() -> list:
        """(handle, info), primary first, then left to right."""
        out = []

        @ctypes.WINFUNCTYPE(w.BOOL, P, P, P, w.LPARAM)
        def each(mon, _dc, _rect, _):
            mi = MONITORINFOEX(cbSize=ctypes.sizeof(MONITORINFOEX))
            if user32.GetMonitorInfoW(P(mon), ctypes.byref(mi)):
                out.append((mon, mi))
            return True
        user32.EnumDisplayMonitors(None, None, each, w.LPARAM(0))
        return sorted(out, key=lambda m: (not m[1].dwFlags & 1, m[1].rcMonitor.left, m[1].rcMonitor.top))

    def displays(self) -> list[dict]:
        return [{"display": i, "display_id": mi.szDevice, "primary": bool(mi.dwFlags & 1),
                 "width": mi.rcMonitor.right - mi.rcMonitor.left, "height": mi.rcMonitor.bottom - mi.rcMonitor.top}
                for i, (_, mi) in enumerate(self._monitors(), 1)]

    def _covered(self):
        """The visible part of every off-limits window, as a region to paint over, or None. The caller frees it."""
        found, above = None, []

        @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def each(hwnd, _):                       # from the front window to the back
            nonlocal found
            cloaked = w.DWORD(0)
            ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd) or cloaked.value or self._pid(hwnd) == getattr(self.ui, "pid", -1):
                return True
            title = self._title(hwnd)
            if self.off_limits(self._app(hwnd), title):
                r = w.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                part = gdi32.CreateRectRgn(r.left, r.top, r.right, r.bottom)
                for box in above:
                    hole = gdi32.CreateRectRgn(*box)
                    gdi32.CombineRgn(part, part, hole, 4)        # what lies in front of it stays visible
                    gdi32.DeleteObject(hole)
                if found is None:
                    found = part
                else:
                    gdi32.CombineRgn(found, found, part, 2)
                    gdi32.DeleteObject(part)
            elif title and not user32.GetWindowLongW(hwnd, -20) & 0x80020:       # see-through windows hide nothing
                above.append(self._frame(hwnd))
            return True
        user32.EnumWindows(each, 0)
        return found

    def capture(self, elements=False, region=None, display=0) -> Capture:
        hwnd = user32.GetForegroundWindow()
        if display:
            mons = self._monitors()
            if not 1 <= display <= len(mons):
                raise HarnessError("bad_params", f"There is no display {display}. This computer has {len(mons)}.")
            mon = mons[display - 1][0]
        elif region:
            mon = user32.MonitorFromPoint(w.POINT(int(region[0] + region[2] / 2), int(region[1] + region[3] / 2)), 2)
        else:
            mon = user32.MonitorFromWindow(hwnd, 1)      # falls back to the primary display
        mi = MONITORINFOEX(cbSize=ctypes.sizeof(MONITORINFOEX))
        user32.GetMonitorInfoW(P(mon), ctypes.byref(mi))
        dx, dy = w.UINT(96), w.UINT(96)
        shcore.GetDpiForMonitor(P(mon), 0, ctypes.byref(dx), ctypes.byref(dy))
        r = mi.rcMonitor
        left, top, right, bottom = r.left, r.top, r.right, r.bottom
        if region:                                       # whole physical pixels, inside this display
            x, y, rw, rh = region
            left, top = max(left, math.floor(x)), max(top, math.floor(y))
            right, bottom = min(right, math.ceil(x + rw)), min(bottom, math.ceil(y + rh))
        width, height = right - left, bottom - top
        k = fit(width, height, self.max_edge)
        iw, ih = max(1, round(width * k)), max(1, round(height * k))
        pixels, image = self._grab(left, top, width, height, (iw, ih), bool(region))
        els = self._place(self.ui.elements(), left, top, iw / width, ih / height, iw, ih) if elements else []
        return Capture(image, "image/png" if image[:4] == b"\x89PNG" else "image/jpeg", iw, ih, left, top, width / iw, height / ih, dx.value,
                       mi.szDevice, str(hwnd or 0), self._title(hwnd) if hwnd else "",
                       self._app(hwnd) if hwnd else "", (pixels, left, top, width, height), els)

    @staticmethod
    def _place(found, left, top, kx, ky, iw, ih) -> list:
        """Screen positions to picture positions, leaving out what the picture does not show."""
        els = []
        for e in found:
            x, y = (e.pop("cx") - left) * kx, (e.pop("cy") - top) * ky
            if 0 <= x < iw and 0 <= y < ih:
                size = {"w": max(1, round(e["w"] * kx)), "h": max(1, round(e["h"] * ky))} if "w" in e and "h" in e else {}      # in the picture's own pixels, like x and y
                els.append({**e, **size, "x": int(x), "y": int(y)})
        return els

    # ----------------------------------------------------- background window
    @staticmethod
    def _rect(hwnd) -> tuple:
        r = w.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(r)) or r.right <= r.left or r.bottom <= r.top:
            raise HarnessError("wrong_target", "That window no longer exists.")
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def _window(self, window_id) -> int:
        self.describe_window(window_id)                  # refuses unknown windows and the overlay itself
        if user32.IsIconic(int(window_id)):
            raise HarnessError("wrong_target", "That window is minimized. Restore it with focus_window first, or ask the user to.")
        return int(window_id)

    def capture_window(self, window_id, elements=False, region=None) -> Capture:
        hwnd = self._window(window_id)
        left, top, width, height = whole = self._rect(hwnd)
        if region:
            x, y, rw, rh = region
            right, bottom = min(left + width, math.ceil(x + rw)), min(top + height, math.ceil(y + rh))
            left, top = max(left, math.floor(x)), max(top, math.floor(y))
            width, height = right - left, bottom - top
            if width < 1 or height < 1:
                raise HarnessError("stale_frame", "The window moved. Observe it again.")
        k = fit(width, height, self.max_edge)
        iw, ih = max(1, round(width * k)), max(1, round(height * k))
        pixels, image = self._grab(left, top, width, height, (iw, ih), bool(region), hwnd)
        els = self._place(self.ui.elements(hwnd), left, top, iw / width, ih / height, iw, ih) if elements else []
        cap = Capture(image, "image/png" if image[:4] == b"\x89PNG" else "image/jpeg", iw, ih, left, top, width / iw, height / ih,
                      user32.GetDpiForWindow(w.HWND(hwnd)) or 96, "window", str(hwnd), self._title(hwnd), self._app(hwnd),
                      (pixels, left, top, width, height), els, True)
        cap.whole = whole
        return cap

    def describe_in(self, window_id, x, y) -> Target:
        hwnd = self._window(window_id)
        return self._target(hwnd, self.ui.element_in(hwnd, int(x), int(y)))

    def perform_in(self, a, p, target, abort) -> str:
        """UI Automation first; window messages for controls that do not offer it. Never SendInput."""
        if abort():
            raise HarnessError("interrupted", abort())
        hwnd, x, y = int(target.window_id), int(p[0]), int(p[1])
        r = self.ui.act_in(hwnd, a.kind, x, y, target.name, target.role, text=a.text, replace=a.replace, dx=a.dx, dy=a.dy)
        if r is None:
            raise HarnessError("driver_error", "The app did not answer, so this may or may not have happened. Observe before trying again.")
        if r.get("ok"):
            return ""
        why = r.get("why")
        if why != "none":
            raise HarnessError("wrong_target", {
                "changed": "The target changed before the action. Observe again.", "disabled": "That control is disabled.",
                "password": "Password fields are off limits. Ask the user to type it.",
                "refused": "The app did not accept the text.",
            }.get(why, "The app refused the action."))
        if abort():
            raise HarnessError("interrupted", abort())
        self._message(a, hwnd, x, y)
        return "This control has no direct way to be used in the background, so it was sent window messages, which some apps ignore. Check the result."

    @staticmethod
    def _child(hwnd, x, y) -> tuple:
        """The innermost child window at a screen point, and the point inside it."""
        while True:
            pt = w.POINT(x, y)
            user32.ScreenToClient(hwnd, ctypes.byref(pt))
            c = user32.ChildWindowFromPointEx(hwnd, pt, 0x7)         # skip invisible, disabled and transparent
            if not c or c == hwnd:
                return hwnd, pt
            hwnd = c

    @staticmethod
    def _post(hwnd, msg, wp, x, y) -> None:
        if not user32.PostMessageW(hwnd, msg, wp & 0xFFFFFFFF, (y & 0xFFFF) << 16 | x & 0xFFFF):
            raise HarnessError("driver_error", "Windows refused the message (the app may be running as administrator).")

    def _message(self, a, top, x, y) -> None:
        hwnd, pt = self._child(top, x, y)
        if a.kind == "scroll":
            for msg, n in ((0x20A, -a.dy), (0x20E, a.dx)):
                if n:
                    self._post(hwnd, msg, (120 * n & 0xFFFF) << 16, x, y)       # wheel messages use screen points
            return
        area = w.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(area))
        if not (0 <= pt.x < area.right and 0 <= pt.y < area.bottom):
            raise HarnessError("unsupported_action", "Title bars and window frames cannot be used in the background.")
        if a.kind == "fill":
            return self._edit(hwnd, a.text, a.replace)
        down, up, double, held = (0x204, 0x205, 0x206, 2) if a.kind == "right_click" else (0x201, 0x202, 0x203, 1)
        self._post(hwnd, 0x200, 0, pt.x, pt.y)
        self._post(hwnd, down, held, pt.x, pt.y)
        self._post(hwnd, up, 0, pt.x, pt.y)
        if a.kind == "double_click":
            self._post(hwnd, double, held, pt.x, pt.y)
            self._post(hwnd, up, 0, pt.x, pt.y)

    @staticmethod
    def _edit(hwnd, text, replace) -> None:
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, name, 64)
        style = user32.GetWindowLongW(hwnd, -16)
        if not name.value.lower().startswith(("edit", "richedit")) or style & 0x820:      # read-only, password
            raise HarnessError("unsupported_action", "This field cannot be typed into in the background. Observe without window_id, then use fill.")
        out = ctypes.c_size_t()
        buf = ctypes.create_unicode_buffer(text.replace("\r\n", "\n").replace("\n", "\r\n"))
        end = 0x7FFFFFFF
        for msg, wp, lp in ((0xB1, 0 if replace else end, -1 if replace else end), (0xC2, 1, ctypes.addressof(buf))):     # select, then insert
            if not user32.SendMessageTimeoutW(hwnd, msg, wp, lp, 2, 3000, ctypes.byref(out)):
                raise HarnessError("driver_error", "The app did not answer, so the text may or may not be there. Observe before trying again.")

    def unchanged_at(self, cap, x, y) -> bool:
        hwnd = int(cap.window_id) if cap.background else None
        if hwnd and self._rect(hwnd) != cap.whole:
            return False                                 # moved or resized, so every point is off
        pixels, left, top, width, height = cap.snapshot
        half = 24
        x0, y0 = max(left, int(x) - half), max(top, int(y) - half)
        x1, y1 = min(left + width, int(x) + half), min(top + height, int(y) + half)
        now, _ = self._grab(x0, y0, x1 - x0, y1 - y0, hwnd=hwnd)
        diff = 0
        for row in range(y1 - y0):
            o = ((y0 - top + row) * width + (x0 - left)) * 4
            a, b = pixels[o:o + (x1 - x0) * 4], now[row * (x1 - x0) * 4:(row + 1) * (x1 - x0) * 4]
            if a != b:
                diff += sum(1 for i in range(0, len(a), 4)
                            if max(abs(a[i] - b[i]), abs(a[i + 1] - b[i + 1]), abs(a[i + 2] - b[i + 2])) > 24)
        return diff <= 0.35 * (x1 - x0) * (y1 - y0)       # tolerate carets and hover tints

    def differs(self, a, b) -> bool:
        (pa, *ra), (pb, *rb) = a.snapshot, b.snapshot
        if ra != rb:
            return True
        width, height = ra[2], ra[3]
        limit, n, row = max(150, 0.0003 * width * height) / 3, 0, width * 4      # ignores a caret or a clock digit
        for y in range(height):
            o = y * row
            if pa[o:o + row] != pb[o:o + row]:
                n += sum(pa[i:i + 3] != pb[i:i + 3] for i in range(o, o + row, 12))
                if n > limit:
                    return True
        return False

    def controls(self, window_id):
        return self.ui.elements(int(window_id or 0))

    def find(self, window_id, name):
        return self.ui.named(int(window_id or 0), name) or self.controls(window_id)      # the slow way finds a part of a name

    def bring(self, window_id, abort) -> None:
        self.perform(Action("", "", "focus_window", window_id=str(window_id)), None, None, abort, lambda x, y: None)

    def buttons(self, window_id):
        return self.ui.buttons(window_id)

    # ------------------------------------------------------------ clipboard
    def _put_image(self, image: bytes) -> str | None:
        """Place a picture on the clipboard. Returns the text that was there, so it can be put back."""
        self._gdip()
        hg = kernel32.GlobalAlloc(2, len(image))
        ctypes.memmove(kernel32.GlobalLock(hg), image, len(image))
        kernel32.GlobalUnlock(hg)
        stream, img, bmp = P(), P(), P()
        ole32.CreateStreamOnHGlobal(hg, True, ctypes.byref(stream))
        try:
            if gdiplus.GdipCreateBitmapFromStream(stream, ctypes.byref(img)) or \
                    gdiplus.GdipCreateHBITMAPFromBitmap(img, ctypes.byref(bmp), 0xFF000000):
                raise HarnessError("driver_error", "The picture could not be prepared for pasting.")
            size = w.UINT(), w.UINT()
            gdiplus.GdipGetImageWidth(img, ctypes.byref(size[0]))
            gdiplus.GdipGetImageHeight(img, ctypes.byref(size[1]))
            iw, ih = size[0].value, size[1].value
            screen = user32.GetDC(None)
            pixels = self._pixels(screen, bmp, iw, ih, up=True)
            user32.ReleaseDC(None, screen)
            head = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), iw, ih, 1, 32, 0, len(pixels))
            png = image if image[:4] == b"\x89PNG" else self._encode(bmp)
        finally:
            if bmp:
                gdi32.DeleteObject(bmp)
            if img:
                gdiplus.GdipDisposeImage(img)
            self._release(stream)
        with self._clipboard():
            before = self._read_text()
            user32.EmptyClipboard()
            self._put(8, bytes(head) + pixels)                                   # CF_DIB
            self._put(user32.RegisterClipboardFormatW("PNG"), png)
            # Keeps the picture out of clipboard history and cloud clipboard.
            self._put(user32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"), b"\0")
        return before

    @staticmethod
    @contextlib.contextmanager
    def _clipboard():
        for _ in range(20):
            if user32.OpenClipboard(None):
                break
            time.sleep(0.05)
        else:
            raise HarnessError("driver_error", "Another app is using the clipboard.")
        try:
            yield
        finally:
            user32.CloseClipboard()

    @staticmethod
    def _put(fmt: int, data: bytes) -> None:
        hg = kernel32.GlobalAlloc(2, len(data))
        ctypes.memmove(kernel32.GlobalLock(hg), data, len(data))
        kernel32.GlobalUnlock(hg)
        if not user32.SetClipboardData(fmt, hg):
            kernel32.GlobalFree(hg)
            raise HarnessError("driver_error", "Windows refused the clipboard data.")

    @staticmethod
    def _read_text() -> str | None:
        hg = user32.GetClipboardData(13)
        if not hg:
            return None
        text = ctypes.wstring_at(kernel32.GlobalLock(hg))
        kernel32.GlobalUnlock(hg)
        return text

    def _restore_text(self, text: str | None) -> None:
        with self._clipboard():
            user32.EmptyClipboard()
            if text:
                self._put(13, text.encode("utf-16-le") + b"\0\0")

    def paste_image(self, image, mime, abort) -> None:
        before = self._put_image(image)
        try:
            if abort():
                raise HarnessError("interrupted", abort())
            self._vk(0x11, True)
            self._tap(0x56)
            self._vk(0x11, False)
            time.sleep(0.9)              # the app reads the clipboard after the keystroke
        finally:
            self._restore_text(before)

    def to_screen(self, x, y):
        return x, y

    # ---------------------------------------------------------------- input
    def _move(self, x, y) -> None:
        vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
        vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
        _send(_mouse(0x8000 | 0x4000 | 0x1, math.ceil((int(x) - vx) * 65536 / vw),
                     math.ceil((int(y) - vy) * 65536 / vh)))

    def _button(self, name, down) -> None:
        if down:
            self._buttons.add(name)          # recorded first, so failure still releases it
        _send(_mouse(_BTN[name][0 if down else 1]))
        if not down:
            self._buttons.discard(name)

    def _vk(self, vk, down) -> None:
        if down:
            self._keys.add(vk)
        _send(_key(vk, flags=0 if down else 2))
        if not down:
            self._keys.discard(vk)

    def _tap(self, vk) -> None:
        self._vk(vk, True)
        time.sleep(0.012)
        self._vk(vk, False)

    def release_all(self) -> None:
        for b in list(self._buttons):
            self._button(b, False)
        for k in list(self._keys):
            self._vk(k, False)

    def open_item(self, a: Action, p, target, abort) -> None:
        """Open an icon: one real click selects it, then File Explorer is asked to open it. Two quick clicks sometimes only select."""
        self.perform(Action(a.agent_id, a.frame_id, "click", x=a.x, y=a.y), p, None, abort, lambda x, y: None)
        if abort():
            raise HarnessError("interrupted", abort())
        r = self.ui.act_in(target.window_id, "double_click", int(p[0]), int(p[1]), target.name, target.role) or {}
        if r.get("why") == "none":                   # it offers no such way: press Enter, if that very icon has the focus
            f = self.describe_focus()
            if (f.app, f.name, f.role) == (target.app, target.name, target.role):
                self._tap(0x0D)
                return
        if not r.get("ok"):
            raise HarnessError("wrong_target", "The icon is selected but did not open. Observe, then press enter.")

    def perform(self, a: Action, p1, p2, abort, progress) -> None:
        """Real input. The person's pointer is borrowed for a moment and then put back where they left it."""
        if not p1 or a.kind == "move":                # a hover has to stay
            return self._perform(a, p1, p2, abort, progress)
        home, now = w.POINT(), w.POINT()
        known = user32.GetCursorPos(ctypes.byref(home))
        self._perform(a, p1, p2, abort, progress)
        time.sleep(0.12 if a.kind == "scroll" else 0.05)          # some apps ask where the pointer is a little late
        end = p2 or p1
        if known and not abort() and user32.GetCursorPos(ctypes.byref(now)) and abs(now.x - end[0]) <= 3 and abs(now.y - end[1]) <= 3:
            self._move(home.x, home.y)

    def press_direct(self, a: Action, p, target) -> bool:
        """Use a button or link in the front window without the pointer. False: this control needs a real click."""
        hwnd = int(target.window_id or 0)
        if a.kind != "click" or target.role not in DIRECT_ROLES or not target.name or user32.GetForegroundWindow() != hwnd:
            return False
        r = self.ui.act_in(hwnd, "click", int(p[0]), int(p[1]), target.name, target.role)
        if r is None:
            raise HarnessError("driver_error", "The app did not answer, so this may or may not have happened. Observe before trying again.")
        if r.get("ok"):
            return True
        if r.get("why") == "none":
            return False
        raise HarnessError("wrong_target", "That control is disabled." if r.get("why") == "disabled" else "The target changed before the action. Observe again.")

    def _perform(self, a: Action, p1, p2, abort, progress) -> None:
        def check():
            r = abort()
            if r:
                raise HarnessError("interrupted", r)

        def pause(s):
            end = time.monotonic() + s
            while time.monotonic() < end:
                check()
                time.sleep(0.005)
        check()
        if a.kind == "focus_window":
            hwnd = int(a.window_id)
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)
            # Windows only lets a process that just sent input change the foreground.
            _send(_key(0, flags=2))
            user32.SetForegroundWindow(hwnd)
            pause(0.15)
            if user32.GetForegroundWindow() != hwnd:
                raise HarnessError("wrong_target", "Windows did not bring that window forward. Click it instead.")
            return
        if p1:
            self._move(*p1)
            pause(0.06)
            pos = w.POINT()
            user32.GetCursorPos(ctypes.byref(pos))
            if abs(pos.x - p1[0]) > 3 or abs(pos.y - p1[1]) > 3:
                raise HarnessError("interrupted", "The pointer was moved by someone else.")
        if a.kind in ("click", "right_click", "double_click"):
            b = "right" if a.kind == "right_click" else "left"
            for i in range(2 if a.kind == "double_click" else 1):
                if i:
                    pause(0.07)
                self._button(b, True)
                time.sleep(0.035)
                self._button(b, False)
        elif a.kind == "drag":
            self._button("left", True)
            pause(0.08)
            steps = max(12, min(70, int(math.dist(p1, p2) / 12)))
            for i in range(1, steps + 1):
                check()
                t = i / steps
                t = t * t * (3 - 2 * t)      # ease in and out, like a hand
                x, y = p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t
                self._move(x, y)
                progress(x, y)
                time.sleep(0.011)
            pause(0.08)
            self._button("left", False)
        elif a.kind == "scroll":
            for axis, n in ((0x800, a.dy), (0x1000, a.dx)):
                for _ in range(abs(n)):
                    check()
                    # Positive dy scrolls down the page; Windows wheel-down is negative.
                    _send(_mouse(axis, data=(-120 if n > 0 else 120) * (1 if axis == 0x800 else -1)))
                    time.sleep(0.03)
        elif a.kind == "type_text":
            home = user32.GetForegroundWindow()
            for ch in a.text.replace("\r\n", "\n"):
                check()
                if user32.GetForegroundWindow() != home:
                    raise HarnessError("wrong_target", "Focus moved while typing, so typing stopped partway.")
                if ch in "\n\t" and a.soft:
                    if ch == "\t":
                        self._tap(0x20)
                        continue
                    self._vk(0x10, True)               # Shift+Enter: a new line in a chat, never a send
                    try:
                        self._tap(0x0D)
                    finally:
                        self._vk(0x10, False)
                elif ch in "\n\t":
                    self._tap(0x0D if ch == "\n" else 0x09)
                else:
                    raw = ch.encode("utf-16-le")
                    for i in range(0, len(raw), 2):
                        u = int.from_bytes(raw[i:i + 2], "little")
                        _send(_key(scan=u, flags=4), _key(scan=u, flags=6))
                time.sleep(0.014 if len(a.text) < 240 else 0.008)
        elif a.kind == "press_keys":
            parts = a.keys.split("+")
            mods = [_MOD_VK[p] for p in parts if p in _MOD_VK]
            keys = [NAMED_KEYS.get(p) or ord(p.upper()) for p in parts if p not in _MOD_VK]
            for m in mods:
                self._vk(m, True)
            for k in keys:
                self._tap(k)
            for m in reversed(mods):
                self._vk(m, False)
