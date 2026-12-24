"""Draws a sample character sheet that follows CHARACTERS.md: a little square fighter dashes in and lands one big hit. Standard library only."""
import struct, sys, zlib
from pathlib import Path
W, H, N = 144, 36, 48
INK, RED, SKIN, HAIR, GOLD, WHITE, DUST = (30, 24, 40), (214, 72, 60), (244, 200, 160), (70, 110, 220), (250, 200, 70), (255, 250, 235), (190, 170, 150)


def sheet() -> list:
    rows = []
    for n in range(N):
        px = {}
        def box(x, y, w, h, c):
            for j in range(int(y), int(y + h)):
                for i in range(int(x), int(x + w)):
                    px[i, j] = c
        def fighter(x, y, reach=0, lean=0):          # y: the floor under the feet
            box(x - 5 + lean, y - 21, 10, 9, INK); box(x - 4 + lean, y - 18, 8, 5, SKIN); box(x + 1 + lean, y - 16, 1, 2, INK)
            box(x - 5 + lean, y - 22, 10, 4, HAIR); [box(x - 6 + 3 * k + lean, y - 25 + k % 2, 2, 4, HAIR) for k in range(4)]
            box(x - 5, y - 12, 10, 8, INK); box(x - 4, y - 12, 8, 7, RED); box(x - 4, y - 7, 8, 1, GOLD)
            box(x - 4, y - 4, 3, 4, INK); box(x + 1, y - 4, 3, 4, INK)
            box(x + 4, y - 11, 3 + reach, 3, INK); box(x + 5, y - 10, 1 + reach, 1, SKIN); box(x + 6 + reach, y - 12, 4, 5, INK); box(x + 7 + reach, y - 11, 2, 3, GOLD)
        shake = (-1, 1, -1, 1, 0)[n - 24] if 24 <= n < 29 else 0
        if n < 14: fighter(26, H - n // 3 % 2, 0); [box(26 + 11 * s + (n * 5 + 7 * k) % 5, H - 3 - (n * 2 + 9 * k) % 26, 1, 3, GOLD) for k in range(min(5, n // 2)) for s in (-1, 1)]       # charging up
        elif n < 20: fighter(26 - (n - 14) // 2, H, 0, -1)                                                            # the wind-up
        elif n < 24: x = 34 + (n - 20) * 16; fighter(x, H, 3, 2); [box(x - 14 - 9 * k, H - 6 - 5 * k, 10 + 4 * k, 1, WHITE) for k in range(4)]                                                 # the dash
        else:
            fighter(88 + shake, H, 6 if n < 34 else 0, 2 if n < 34 else 0)
            if n < 34:
                r = (n - 24) * 2 + 5
                for k in range(16):
                    dx, dy = ((1, 0), (2, 1), (1, 1), (1, 2), (0, 1), (-1, 2), (-1, 1), (-2, 1))[k % 8]; s = 1 if k < 8 else -1; d = r / (dx * dx + dy * dy) ** .5; box(112 + s * dx * d, H - 15 + s * dy * d * .7, 2, 2, GOLD if k % 2 else WHITE)
                if n < 28: box(107, H - 20, 10, 10, WHITE); box(109, H - 22, 6, 14, GOLD)
            [box(80 + (k * 13 + n) % 40, H - 1 - (n - 24) // 4 % 3 - k % 2, 2, 1, DUST) for k in range(5) if n < 40]
        for y in range(H):
            rows.append(b"\0" + b"".join(bytes((*px[x, y], 255)) if (x, y) in px else b"\0\0\0\0" for x in range(W)))
    return rows


def png(rows: list, w: int) -> bytes:
    part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, len(rows), 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(b"".join(rows), 9)) + part(b"IEND", b"")


if __name__ == "__main__":
    out = Path(sys.argv[1]); out.write_bytes(png(sheet(), W)); print(out, f"{W} x {H * N}")
