"""Clipboard round trip inside a private window station, which has its own clipboard. The user's is never touched."""
import ctypes, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
u = ctypes.WinDLL("user32", use_last_error=True); P = ctypes.c_void_p
u.CreateWindowStationW.restype = P; u.CreateWindowStationW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_uint, P]
u.SetProcessWindowStation.argtypes = [P]; u.GetProcessWindowStation.restype = P
station = u.CreateWindowStationW(None, 0, 0x37F, None); assert station and u.SetProcessWindowStation(station), ctypes.get_last_error()
from skydive.drivers.win32 import Win32Driver, kernel32, user32
from skydive.ui.base import NullUI
import struct, zlib
def png(w, h):
    raw = b"".join(b"\0" + b"".join(bytes((x * 40, y * 60, 200)) for x in range(w)) for y in range(h)); c = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + c(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + c(b"IDAT", zlib.compress(raw)) + c(b"IEND", b"")
d = Win32Driver(NullUI(), 1400); d._restore_text("keep me"); img = png(5, 3)
assert d._put_image(img) == "keep me"
kernel32.GlobalSize.restype = ctypes.c_size_t; kernel32.GlobalSize.argtypes = [P]
def read(fmt):
    hg = user32.GetClipboardData(fmt); assert hg, fmt; n = kernel32.GlobalSize(hg); b = ctypes.string_at(kernel32.GlobalLock(hg), n); kernel32.GlobalUnlock(hg); return b
with d._clipboard():
    dib, p = read(8), read(user32.RegisterClipboardFormatW("PNG"))
assert p[:len(img)] == img
size, w, h, planes, bits = struct.unpack_from("<IiiHH", dib); assert (w, h, bits) == (5, 3, 32), (w, h, bits)
bottom_left = dib[size:size + 3]; assert bottom_left == bytes((200, 120, 0)), bottom_left      # BGR, rows bottom-up
d._restore_text("keep me")
with d._clipboard(): assert d._read_text() == "keep me"; assert not user32.GetClipboardData(8)
print("clipboard ok")
