#!/usr/bin/env python3
"""
Інтерактивний ANSI/ASCII-арт у терміналі: оригінальна співачка Касане Тето (UTAU).

Високодеталізований піксельний ANSI-арт на напівблоках (▀/▄) з плавними анімаціями,
живими емоціями, настроєм та кумедними репліками українською.

Керування:
  Space - співати
  D     - танцювати (вкл/викл)
  F     - погодувати (французький багет!)
  H     - погладити
  Q     - вийти

Працює на Windows, macOS і Linux без сторонніх залежностей (лише stdlib Python 3).
"""

from __future__ import annotations

import argparse
import math
import os
import random
import shutil
import signal
import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Cross-platform ANSI & Keyboard support (Windows / macOS / Linux)
# ---------------------------------------------------------------------------

IS_WINDOWS = os.name == "nt"

if IS_WINDOWS:
    import ctypes
    import msvcrt
else:
    import select
    import termios
    import tty


def _enable_windows_ansi() -> None:
    """Enable VT100/ANSI TrueColor escape sequences and UTF-8 output on Windows."""
    if not IS_WINDOWS:
        return
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_ulong()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        kernel32.SetConsoleOutputCP(65001)
    except Exception:
        pass
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _supports_truecolor() -> bool:
    """Detect 24-bit TrueColor support; fallback cleanly to xterm-256 on macOS Terminal.app."""
    ct = os.environ.get("COLORTERM", "").lower()
    if "truecolor" in ct or "24bit" in ct:
        return True
    term_prog = os.environ.get("TERM_PROGRAM", "")
    if term_prog == "Apple_Terminal":
        return False
    if term_prog in ("iTerm.app", "WezTerm", "vscode", "Hyper", "WarpTerminal"):
        return True
    if IS_WINDOWS:
        return True
    term = os.environ.get("TERM", "").lower()
    if "kitty" in term or "alacritty" in term or "wezterm" in term or "256color" in term:
        return True
    return False


USE_TRUECOLOR = _supports_truecolor()


def _rgb_to_xterm256(r: int, g: int, b: int) -> int:
    """Map an RGB triplet to the closest xterm-256 color index."""
    # Check grayscale ramp
    if abs(r - g) < 10 and abs(g - b) < 10 and abs(r - b) < 10:
        if r < 8:
            return 16
        if r > 248:
            return 231
        return 232 + int(round(((r - 8) / 247.0) * 24))
    levels = [0, 95, 135, 175, 215, 255]
    ri = min(range(6), key=lambda i: abs(levels[i] - r))
    gi = min(range(6), key=lambda i: abs(levels[i] - g))
    bi = min(range(6), key=lambda i: abs(levels[i] - b))
    return 16 + 36 * ri + 6 * gi + bi


def _fg_code(rgb: Tuple[int, int, int], truecolor: bool = USE_TRUECOLOR) -> str:
    r, g, b = rgb
    if truecolor:
        return f"\x1b[38;2;{r};{g};{b}m"
    return f"\x1b[38;5;{_rgb_to_xterm256(r, g, b)}m"


def _bg_code(rgb: Tuple[int, int, int], truecolor: bool = USE_TRUECOLOR) -> str:
    r, g, b = rgb
    if truecolor:
        return f"\x1b[48;2;{r};{g};{b}m"
    return f"\x1b[48;5;{_rgb_to_xterm256(r, g, b)}m"


RESET = "\x1b[0m"

# ---------------------------------------------------------------------------
# Color Palette (Sampled directly from the Kasane Teto reference photos!)
# ---------------------------------------------------------------------------

RGB_PALETTE: Dict[str, Tuple[int, int, int]] = {
    # Hair & iconic twin drills (coral-rose pink with deep crimson grooves & soft shine)
    "H": (252, 148, 170),  # Bright hair highlight
    "R": (235, 92, 124),   # Main coral-pink Teto hair
    "r": (196, 58, 92),    # Mid-dark crimson spiral groove / hair shadow
    "d": (132, 34, 62),    # Deep hair outline / drill crease
    # Purple-magenta headset + pink cheek mic (Photo 1 & 2)
    "M": (214, 114, 198),  # Headset highlight
    "m": (158, 68, 148),   # Headset shadow
    "q": (108, 228, 255),  # Glowing cyan mic tip when singing
    # Skin (warm anime ivory-peach with subtle blush & shading)
    "S": (255, 232, 214),  # Main warm skin
    "s": (234, 196, 174),  # Skin shadow (chin, neck, under bangs)
    "B": (250, 152, 166),  # Rosy anime cheek blush
    # Eyes (vivid ruby-crimson irises + dark lashes + white sparkle)
    "K": (54, 24, 34),     # Dark lash / pupil outline
    "E": (214, 42, 78),    # Vivid crimson upper iris
    "e": (252, 112, 142),  # Luminous pink-red lower iris glow
    "W": (255, 255, 255),  # Crisp white eye shine / boot specular
    "w": (240, 236, 242),  # Soft eye sclera
    # Mouth
    "o": (222, 92, 118),   # Cute smile / open mouth interior
    "O": (162, 46, 74),    # Deep singing mouth interior
    # Classic UTAU uniform (slate-teal blue with bright pink trim & placket)
    "U": (96, 140, 164),   # Light slate-blue uniform highlight
    "u": (66, 102, 124),   # Main slate-blue uniform
    "v": (44, 70, 88),     # Dark slate-blue pleats / shadow
    "P": (252, 134, 166),  # Bright pink trim (placket, collar, cuffs, skirt hem, belt, soles)
    "p": (212, 86, 122),   # Deeper pink trim shadow
    # Glossy black thigh-high boots (readable against dark terminals!)
    "k": (42, 44, 54),     # Deep boot black-charcoal
    "c": (76, 82, 98),     # Boot mid-tone sheen
    "C": (132, 142, 164),  # Boot glossy highlight
    # Props: golden French baguette & handheld microphone & sparkles
    "G": (246, 198, 102),  # Golden baguette crust
    "g": (204, 138, 58),   # Baguette toasted shadow / slashes
    "Y": (255, 224, 126),  # Bright baguette crumb / gold star
    "A": (196, 206, 220),  # Silver microphone head
    "a": (96, 106, 124),   # Microphone handle
    "X": (255, 92, 136),   # Floating heart red-pink
}

# Particle / UI colors
PARTICLE_RGB: Dict[str, Tuple[int, int, int]] = {
    "p": (252, 134, 174),
    "c": (118, 226, 255),
    "y": (255, 222, 114),
    "m": (214, 128, 232),
    "h": (255, 96, 138),
    "g": (246, 196, 102),
    "w": (248, 248, 255),
    "u": (96, 144, 174),
}

UI_BORDER = _fg_code((252, 134, 166))
UI_BORDER_DIM = _fg_code((76, 112, 136))
UI_TITLE = "\x1b[1m" + _fg_code((252, 108, 144))
UI_SUBTITLE = _fg_code((118, 214, 242))
UI_TEXT = _fg_code((244, 244, 250))
UI_MUTED = _fg_code((148, 156, 174))
UI_KEY = "\x1b[1m" + _fg_code((255, 222, 114))
UI_KEY_ACTIVE = "\x1b[1m" + _fg_code((24, 24, 34)) + _bg_code((252, 134, 166))
UI_BUBBLE_BORDER = _fg_code((214, 128, 210))
UI_BUBBLE_TEXT = "\x1b[1m" + _fg_code((252, 250, 255))
UI_BAR_FULL = _fg_code((252, 108, 148))
UI_BAR_GOOD = _fg_code((128, 226, 152))
UI_BAR_WARN = _fg_code((255, 208, 102))
UI_BAR_LOW = _fg_code((252, 102, 102))
UI_BAR_EMPTY = _fg_code((62, 68, 84))


# ---------------------------------------------------------------------------
# High-Res Pixel Buffer -> Half-Block ANSI Renderer (2 vertical pixels / cell!)
# ---------------------------------------------------------------------------

class PixelGrid:
    """2D pixel-art sprite buffer (palette char or '.' for transparent)."""

    def __init__(self, width: int, height: int) -> None:
        self.w = width
        self.h = height
        self.px: List[List[str]] = [["."] * width for _ in range(height)]

    def set(self, x: int, y: int, c: str) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x] = c

    def get(self, x: int, y: int) -> str:
        if 0 <= x < self.w and 0 <= y < self.h:
            return self.px[y][x]
        return "."

    def hline(self, x0: int, x1: int, y: int, c: str) -> None:
        if x0 > x1:
            x0, x1 = x1, x0
        for x in range(x0, x1 + 1):
            self.set(x, y, c)

    def vline(self, x: int, y0: int, y1: int, c: str) -> None:
        if y0 > y1:
            y0, y1 = y1, y0
        for y in range(y0, y1 + 1):
            self.set(x, y, c)

    def rect(self, x0: int, y0: int, x1: int, y1: int, c: str) -> None:
        for y in range(y0, y1 + 1):
            self.hline(x0, x1, y, c)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, c: str) -> None:
        if rx <= 0 or ry <= 0:
            return
        for y in range(int(math.floor(cy - ry - 1)), int(math.ceil(cy + ry + 1)) + 1):
            for x in range(int(math.floor(cx - rx - 1)), int(math.ceil(cx + rx + 1)) + 1):
                dx = (x - cx) / rx
                dy = (y - cy) / ry
                if dx * dx + dy * dy <= 1.0:
                    self.set(x, y, c)

    def blit_pattern(self, ox: int, oy: int, rows: Sequence[str]) -> None:
        for dy, row in enumerate(rows):
            for dx, ch in enumerate(row):
                if ch != "." and ch != " ":
                    self.set(ox + dx, oy + dy, ch)

    def add_dark_outline(self, color_map: Optional[Dict[str, str]] = None) -> None:
        """Optional subtle auto-outline helper."""
        pass

    def downsample_half(self) -> "PixelGrid":
        """Downsample 44x48 -> ~28x30 cleanly for narrow/compact terminals."""
        tw, th = 28, 30
        out = PixelGrid(tw, th)
        for ty in range(th):
            sy = int(round((ty + 0.5) * self.h / th - 0.5))
            sy = max(0, min(self.h - 1, sy))
            for tx in range(tw):
                sx = int(round((tx + 0.5) * self.w / tw - 0.5))
                sx = max(0, min(self.w - 1, sx))
                out.px[ty][tx] = self.px[sy][sx]
        return out


# ---------------------------------------------------------------------------
# Sculpted Pixel-Art Kasane Teto Sprite Builder (44 x 48 pixels -> 44 x 24 cells)
# Directly modeled on Photo 1 (figurine) & Photo 2 (standing outfit)!
# ---------------------------------------------------------------------------

SPRITE_PX_W = 44
SPRITE_PX_H = 48  # 24 terminal rows!
COMPACT_PX_W = 28
COMPACT_PX_H = 30  # 15 terminal rows!


def _draw_twin_drill(
    g: PixelGrid,
    side: int,
    dy: int,
    dx_tip: int,
) -> None:
    """
    Draw one sculpted conical spiral twin-drill matching Kasane Teto's iconic hair!
    side = -1 (viewer-left) or +1 (viewer-right).
    dy = vertical bounce offset (for dancing/breathing).
    dx_tip = gentle horizontal tip sway.
    """
    # Center of head is between col 21 and 22 (center = 21.5).
    # Drill spans y = 5..24: wide rounded spiral base near top, tapering smoothly to a curled tip!
    # Profile: (row_offset, inner_dist_from_center, outer_dist_from_center, groove_flag)
    profile = [
        (5,  10, 14, False),
        (6,   9, 17, False),
        (7,   9, 19, True),   # spiral groove 1
        (8,   9, 20, False),
        (9,   9, 20, False),
        (10,  9, 19, True),   # spiral groove 2
        (11, 10, 19, False),
        (12, 10, 18, False),
        (13, 10, 17, True),   # spiral groove 3
        (14, 11, 17, False),
        (15, 11, 16, False),
        (16, 11, 15, True),   # spiral groove 4
        (17, 12, 15, False),
        (18, 12, 14, False),
        (19, 12, 14, True),   # spiral groove 5
        (20, 12, 14, False),
        (21, 13, 14, False),
        (22, 13, 13, True),   # curled spiral tip!
        (23, 13, 13, False),
    ]
    for y0, d_in, d_out, is_groove in profile:
        y = y0 + dy
        sway = dx_tip if y0 >= 17 else (dx_tip // 2 if y0 >= 12 else 0)
        if side < 0:
            x_left = int(21 - d_out) + sway
            x_right = int(21 - d_in) + sway
        else:
            x_left = int(22 + d_in) + sway
            x_right = int(22 + d_out) + sway

        if x_left > x_right:
            x_left, x_right = x_right, x_left

        width = x_right - x_left + 1
        for x in range(x_left, x_right + 1):
            # Outer/tip dark outline for crisp silhouette
            is_edge = (x == x_left or x == x_right or y0 in (5, 23))
            # Position from outer edge inward (0..width-1)
            rel = (x - x_left) if side < 0 else (x_right - x)
            if is_edge:
                ch = "d"
            elif is_groove:
                # Diagonal spiral ridge shading!
                ch = "d" if rel < 2 else "r"
            else:
                # Soft 3D cylindrical coral highlight on upper coil swell
                if width >= 5 and rel in (2, 3) and y0 in (6, 8, 11, 14, 17):
                    ch = "H"
                elif rel >= width - 2:
                    ch = "r"
                else:
                    ch = "R"
            g.set(x, y, ch)


def _draw_head(
    g: PixelGrid,
    hx: int,
    hy: int,
    ahoge_phase: int,
    drill_dy: int,
    drill_sway: int,
    eye_mode: str,
    mouth_mode: str,
    blush: bool,
    mic_glow: bool,
) -> None:
    """
    Draw Teto's iconic head (center x = 21.5 + hx, y = 0..24 + hy):
    - Twin spiral drills behind/beside head
    - Curved coral ahoge on crown
    - Rounded anime head & warm peach face
    - Purple-magenta over-ear headset + pink cheek microphone
    - Big expressive ruby-crimson anime eyes with white specular highlights
    - Layered triangular anime bangs dipping between the eyes (just like Photo 1!)
    """
    # 1. Twin spiral drills first (slightly behind head crown & headset)
    # Apply hx offset cleanly by drawing into temp or shifting coordinates
    tmp = PixelGrid(g.w, g.h)
    _draw_twin_drill(tmp, -1, drill_dy, drill_sway)
    _draw_twin_drill(tmp, +1, drill_dy, drill_sway)
    for y in range(tmp.h):
        for x in range(tmp.w):
            ch = tmp.px[y][x]
            if ch != ".":
                g.set(x + hx, y + hy, ch)

    cx = 21.5 + hx

    # 2. Back hair volume / silhouette around cheeks & crown
    g.ellipse(cx, 12.0 + hy, 10.6, 8.2, "d")
    g.ellipse(cx, 12.0 + hy, 9.8, 7.5, "R")
    # Hair highlight halo across crown
    g.ellipse(cx, 8.2 + hy, 7.0, 2.2, "H")
    g.ellipse(cx, 10.0 + hy, 8.2, 2.6, "R")

    # 3. Purple-magenta over-ear headset cups (Photo 1 & 2!)
    for sy in range(14, 20):
        # Left cup (viewer's left)
        g.set(11 + hx, sy + hy, "d")
        g.set(12 + hx, sy + hy, "M" if sy in (15, 16) else "m")
        # Right cup (viewer's right)
        g.set(32 + hx, sy + hy, "d")
        g.set(31 + hx, sy + hy, "M" if sy in (15, 16) else "m")
    # Headset headband hints peeking above ears
    g.set(12 + hx, 13 + hy, "m")
    g.set(31 + hx, 13 + hy, "m")

    # 4. Warm anime face oval (cute rounded cheeks & tapered chin!)
    # Rows y = 11..22
    face_spans = [
        (11, 14, 29),
        (12, 13, 30),
        (13, 13, 30),
        (14, 13, 30),
        (15, 13, 30),
        (16, 13, 30),
        (17, 13, 30),
        (18, 14, 29),
        (19, 14, 29),
        (20, 15, 28),
        (21, 17, 26),
        (22, 19, 24),
    ]
    for fy, fx0, fx1 in face_spans:
        g.hline(fx0 + hx, fx1 + hx, fy + hy, "S")
    # Subtle soft chin & cheek shadow
    g.hline(19 + hx, 24 + hx, 22 + hy, "s")
    g.set(17 + hx, 21 + hy, "s")
    g.set(26 + hx, 21 + hy, "s")
    # Soft under-bangs forehead shadow
    g.hline(15 + hx, 28 + hx, 12 + hy, "s")

    # 5. Side hair locks framing both cheeks (tapered inward like Photo 1!)
    side_locks = [
        (12, 12, 14), (13, 12, 14), (14, 12, 13), (15, 12, 13),
        (16, 12, 13), (17, 12, 13), (18, 13, 14), (19, 13, 14),
        (20, 14, 14), (21, 15, 15),
    ]
    for ly, lx0, lx1 in side_locks:
        for lx in range(lx0, lx1 + 1):
            c = "r" if lx == lx0 else "R"
            g.set(lx + hx, ly + hy, c)
            # Exact mirror on right side
            rx = 43 - lx
            g.set(rx + hx, ly + hy, c)
    # Dark outer edge along lower side-locks
    for ly, lx in [(19, 12), (20, 13), (21, 14)]:
        g.set(lx + hx, ly + hy, "d")
        g.set((43 - lx) + hx, ly + hy, "d")

    # 6. Iconic pointed anime bangs (central V lock dipping between her eyes like Photo 1!)
    # Upper forehead hair
    g.hline(14 + hx, 29 + hx, 10 + hy, "R")
    g.hline(14 + hx, 29 + hx, 11 + hy, "R")
    # Three lush pointed bangs: left side-bang, iconic center spike, right side-bang!
    bang_pixels = [
        # y=12
        (14, 12, "R"), (15, 12, "R"), (16, 12, "r"),
        (19, 12, "r"), (20, 12, "R"), (21, 12, "H"), (22, 12, "R"), (23, 12, "R"), (24, 12, "r"),
        (27, 12, "r"), (28, 12, "R"), (29, 12, "R"),
        # y=13
        (14, 13, "R"), (15, 13, "r"),
        (20, 13, "r"), (21, 13, "R"), (22, 13, "R"), (23, 13, "r"),
        (28, 13, "r"), (29, 13, "R"),
        # y=14 (sharp pointed center bang tip between eyes!)
        (14, 14, "r"),
        (21, 14, "R"), (22, 14, "r"),
        (29, 14, "r"),
        # y=15 (delicate single tip)
        (21, 15, "r"),
    ]
    for bx, by, bc in bang_pixels:
        g.set(bx + hx, by + hy, bc)

    # 7. Iconic Ahoge curl on top of her head!
    if ahoge_phase == 0:
        ahoge = [
            (21, 4, "R"), (21, 3, "R"), (21, 2, "H"),
            (22, 1, "H"), (23, 1, "R"), (24, 2, "r"),
            (20, 4, "r"),
        ]
    elif ahoge_phase == 1:
        ahoge = [
            (21, 4, "R"), (22, 3, "R"), (22, 2, "H"),
            (23, 1, "H"), (24, 1, "R"), (25, 2, "r"),
            (21, 3, "r"),
        ]
    else:  # happy bouncy curl!
        ahoge = [
            (21, 4, "R"), (21, 3, "H"), (20, 2, "H"),
            (21, 1, "H"), (22, 0, "R"), (23, 1, "R"), (24, 1, "r"),
        ]
    for ax, ay, ac in ahoge:
        g.set(ax + hx, ay + hy, ac)

    # 8. Expressive Anime Eyes (4x4 px each: left x=15..18, right x=25..28, y=14..18)
    def draw_open_eye(ex0: int, mirror: bool = False) -> None:
        # Crisp dark upper lash line (y=14)
        g.hline(ex0, ex0 + 3, 14 + hy, "K")
        # Sclera & deep crimson iris (y=15..17)
        if not mirror:
            # Left eye (x = ex0..ex0+3)
            g.set(ex0,     15 + hy, "w"); g.set(ex0 + 1, 15 + hy, "W"); g.set(ex0 + 2, 15 + hy, "K"); g.set(ex0 + 3, 15 + hy, "E")
            g.set(ex0,     16 + hy, "w"); g.set(ex0 + 1, 16 + hy, "E"); g.set(ex0 + 2, 16 + hy, "K"); g.set(ex0 + 3, 16 + hy, "E")
            g.set(ex0,     17 + hy, "w"); g.set(ex0 + 1, 17 + hy, "e"); g.set(ex0 + 2, 17 + hy, "e"); g.set(ex0 + 3, 17 + hy, "W")
        else:
            # Right eye (mirrored sclera on outside, white sparkle on top-left for consistent light!)
            g.set(ex0,     15 + hy, "W"); g.set(ex0 + 1, 15 + hy, "K"); g.set(ex0 + 2, 15 + hy, "E"); g.set(ex0 + 3, 15 + hy, "w")
            g.set(ex0,     16 + hy, "E"); g.set(ex0 + 1, 16 + hy, "K"); g.set(ex0 + 2, 16 + hy, "E"); g.set(ex0 + 3, 16 + hy, "w")
            g.set(ex0,     17 + hy, "e"); g.set(ex0 + 1, 17 + hy, "e"); g.set(ex0 + 2, 17 + hy, "W"); g.set(ex0 + 3, 17 + hy, "w")

    def draw_half_blink_eye(ex0: int) -> None:
        g.hline(ex0, ex0 + 3, 15 + hy, "K")
        g.set(ex0, 16 + hy, "w"); g.set(ex0 + 1, 16 + hy, "E"); g.set(ex0 + 2, 16 + hy, "E"); g.set(ex0 + 3, 16 + hy, "w")
        g.hline(ex0 + 1, ex0 + 2, 17 + hy, "e")

    def draw_closed_eye(ex0: int) -> None:
        g.hline(ex0, ex0 + 3, 16 + hy, "K")
        g.set(ex0, 17 + hy, "s"); g.set(ex0 + 3, 17 + hy, "s")

    def draw_happy_eye(ex0: int) -> None:
        # Curved anime happy arc ^
        g.set(ex0, 16 + hy, "K")
        g.set(ex0 + 1, 15 + hy, "K")
        g.set(ex0 + 2, 15 + hy, "K")
        g.set(ex0 + 3, 16 + hy, "K")

    def draw_excited_eye(ex0: int) -> None:
        # Sparkling star eyes!
        g.hline(ex0, ex0 + 3, 14 + hy, "K")
        g.set(ex0, 15 + hy, "E"); g.set(ex0 + 1, 15 + hy, "Y"); g.set(ex0 + 2, 15 + hy, "W"); g.set(ex0 + 3, 15 + hy, "E")
        g.set(ex0, 16 + hy, "E"); g.set(ex0 + 1, 16 + hy, "W"); g.set(ex0 + 2, 16 + hy, "Y"); g.set(ex0 + 3, 16 + hy, "E")
        g.set(ex0, 17 + hy, "e"); g.set(ex0 + 1, 17 + hy, "e"); g.set(ex0 + 2, 17 + hy, "e"); g.set(ex0 + 3, 17 + hy, "e")

    def draw_shy_eye(ex0: int, is_right: bool) -> None:
        # Cute > < anime squeeze!
        if not is_right:
            g.set(ex0, 15 + hy, "K"); g.set(ex0 + 1, 15 + hy, "K")
            g.set(ex0 + 2, 16 + hy, "K")
            g.set(ex0, 17 + hy, "K"); g.set(ex0 + 1, 17 + hy, "K")
        else:
            g.set(ex0 + 2, 15 + hy, "K"); g.set(ex0 + 3, 15 + hy, "K")
            g.set(ex0 + 1, 16 + hy, "K")
            g.set(ex0 + 2, 17 + hy, "K"); g.set(ex0 + 3, 17 + hy, "K")

    def draw_sad_eye(ex0: int, is_right: bool) -> None:
        # Droopy watery anime eyes
        if not is_right:
            g.set(ex0 + 2, 14 + hy, "K"); g.set(ex0 + 3, 14 + hy, "K")
            g.set(ex0, 15 + hy, "K"); g.set(ex0 + 1, 15 + hy, "K")
        else:
            g.set(ex0, 14 + hy, "K"); g.set(ex0 + 1, 14 + hy, "K")
            g.set(ex0 + 2, 15 + hy, "K"); g.set(ex0 + 3, 15 + hy, "K")
        g.set(ex0, 16 + hy, "w"); g.set(ex0 + 1, 16 + hy, "E"); g.set(ex0 + 2, 16 + hy, "E"); g.set(ex0 + 3, 16 + hy, "w")
        g.set(ex0 + 1, 17 + hy, "q"); g.set(ex0 + 2, 17 + hy, "W")

    lx, rx = 15 + hx, 25 + hx
    if eye_mode == "open":
        draw_open_eye(lx, False)
        draw_open_eye(rx, True)
    elif eye_mode == "half_blink":
        draw_half_blink_eye(lx)
        draw_half_blink_eye(rx)
    elif eye_mode == "blink":
        draw_closed_eye(lx)
        draw_closed_eye(rx)
    elif eye_mode in ("happy", "pet"):
        draw_happy_eye(lx)
        draw_happy_eye(rx)
    elif eye_mode == "excited":
        draw_excited_eye(lx)
        draw_excited_eye(rx)
    elif eye_mode == "wink":
        draw_open_eye(lx, False)
        draw_happy_eye(rx)
    elif eye_mode == "shy":
        draw_shy_eye(lx, False)
        draw_shy_eye(rx, True)
    else:  # sad / hungry
        draw_sad_eye(lx, False)
        draw_sad_eye(rx, True)

    # 9. Rosy anime cheek blush!
    if blush:
        g.hline(14 + hx, 16 + hx, 18 + hy, "B")
        g.hline(27 + hx, 29 + hx, 18 + hy, "B")
    else:
        # Subtle natural cheek tint
        g.set(15 + hx, 18 + hy, "B")
        g.set(28 + hx, 18 + hy, "B")

    # 10. Expressive anime mouth (around x = 20..23, y = 19..21)
    if mouth_mode == "smile":
        g.set(20 + hx, 19 + hy, "o")
        g.set(21 + hx, 20 + hy, "o")
        g.set(22 + hx, 20 + hy, "o")
        g.set(23 + hx, 19 + hy, "o")
    elif mouth_mode == "cute":
        # Cat-like cute 'w' smile!
        g.set(19 + hx, 19 + hy, "o")
        g.set(20 + hx, 20 + hy, "o")
        g.set(21 + hx, 19 + hy, "o")
        g.set(22 + hx, 19 + hy, "o")
        g.set(23 + hx, 20 + hy, "o")
        g.set(24 + hx, 19 + hy, "o")
    elif mouth_mode == "happy":
        g.hline(20 + hx, 23 + hx, 19 + hy, "o")
        g.hline(21 + hx, 22 + hx, 20 + hy, "O")
    elif mouth_mode == "sing_O":
        g.hline(20 + hx, 23 + hx, 19 + hy, "O")
        g.set(20 + hx, 20 + hy, "O"); g.set(21 + hx, 20 + hy, "o"); g.set(22 + hx, 20 + hy, "o"); g.set(23 + hx, 20 + hy, "O")
        g.hline(21 + hx, 22 + hx, 21 + hy, "o")
    elif mouth_mode == "sing_o":
        g.hline(21 + hx, 22 + hx, 19 + hy, "O")
        g.hline(21 + hx, 22 + hx, 20 + hy, "o")
    elif mouth_mode == "sing_D":
        g.hline(20 + hx, 23 + hx, 19 + hy, "W")
        g.hline(20 + hx, 23 + hx, 20 + hy, "O")
        g.hline(21 + hx, 22 + hx, 21 + hy, "o")
    elif mouth_mode in ("eat_1", "eat_2"):
        if mouth_mode == "eat_1":
            g.hline(20 + hx, 23 + hx, 19 + hy, "o")
            g.hline(21 + hx, 22 + hx, 20 + hy, "O")
        else:
            # Blissful happy munching 'w' smile!
            g.set(19 + hx, 19 + hy, "o")
            g.set(20 + hx, 20 + hy, "o")
            g.set(21 + hx, 19 + hy, "o")
            g.set(22 + hx, 19 + hy, "o")
            g.set(23 + hx, 20 + hy, "o")
            g.set(24 + hx, 19 + hy, "o")
    else:  # pout / sad
        g.set(20 + hx, 20 + hy, "o")
        g.hline(21 + hx, 22 + hx, 19 + hy, "o")
        g.set(23 + hx, 20 + hy, "o")

    # 11. Pink headset microphone curving near her left cheek (just like Photo 1!)
    mic_c = "q" if mic_glow else "P"
    g.set(13 + hx, 19 + hy, "m")
    g.set(14 + hx, 20 + hy, "m")
    g.set(15 + hx, 20 + hy, "P")
    g.set(16 + hx, 21 + hy, "P")
    g.set(17 + hx, 21 + hy, mic_c)


def _draw_body(
    g: PixelGrid,
    bx: int,
    by: int,
    pose: str,
    breathe: int,
    eat_stage: int,
) -> None:
    """
    Draw Teto's iconic classic UTAU outfit (y = 22..47 + by, center = 21.5 + bx):
    - Slim peach neck & bare shoulders
    - Slate-blue collared sleeveless top with bright pink vertical center placket, buttons & pockets
    - Detached slate-blue flared sleeves with pink upper band & pink cuffs
    - Flared pleated slate-blue mini-skirt with bright pink bottom hem & hanging right-side belt strap
    - Bare thighs + glossy black thigh-high boots with pink top bands, white sheen & pink soles
    """
    # 1. Neck (y=22..24)
    g.rect(20 + bx, 22 + by, 23 + bx, 24 + by, "S")
    g.hline(20 + bx, 23 + bx, 23 + by, "s")

    # 2. Bare shoulders (y=24..27) — classic sleeveless Teto look!
    g.hline(14 + bx, 16 + bx, 25 + by, "S")
    g.hline(27 + bx, 29 + bx, 25 + by, "S")
    g.hline(13 + bx, 15 + bx, 26 + by, "S")
    g.hline(28 + bx, 30 + bx, 26 + by, "S")
    g.set(14 + bx, 25 + by, "s")
    g.set(29 + bx, 25 + by, "s")

    # 3. Sleeveless slate-blue collared top (y=24..34, x=16..27)
    # Shirt collar with pink trim
    g.hline(17 + bx, 20 + bx, 24 + by, "U")
    g.hline(23 + bx, 26 + bx, 24 + by, "U")
    g.set(17 + bx, 24 + by, "P"); g.set(26 + bx, 24 + by, "P")
    g.hline(17 + bx, 26 + bx, 25 + by, "U")
    g.set(18 + bx, 25 + by, "P"); g.set(25 + bx, 25 + by, "P")

    # Main fitted torso
    for ty in range(26, 34):
        inset = 1 if ty in (31, 32) else 0  # cute fitted waist taper!
        x0 = 16 + inset + bx
        x1 = 27 - inset + bx
        g.hline(x0, x1, ty + by, "u")
        g.set(x0, ty + by, "v")  # left contour shadow
        g.set(x1, ty + by, "v")  # right contour shadow
        g.set(x0 + 1, ty + by, "U")  # subtle fabric highlight

    # Bright pink vertical center placket (2 px wide at x=21..22!) + slate-blue buttons
    for ty in range(25, 34):
        g.set(21 + bx, ty + by, "P")
        g.set(22 + bx, ty + by, "P")
    for btn_y in (27, 29, 31):
        g.set(21 + bx, btn_y + by, "u")
    # Two cute breast pockets with pink dots (Photo 1!)
    g.hline(17 + bx, 19 + bx, 27 + by + breathe, "v")
    g.hline(17 + bx, 19 + bx, 28 + by + breathe, "U")
    g.set(18 + bx, 27 + by + breathe, "P")
    g.hline(24 + bx, 26 + bx, 27 + by + breathe, "v")
    g.hline(24 + bx, 26 + bx, 28 + by + breathe, "U")
    g.set(25 + bx, 27 + by + breathe, "P")

    # 4. Pleated slate-blue mini-skirt with bright pink bottom trim (y=34..39)
    skirt_flare = 1 if pose in ("dance_0", "dance_2") else 0
    skirt_shift = -1 if pose == "dance_0" else (1 if pose == "dance_2" else 0)
    for idx, sy in enumerate(range(34, 40)):
        half_w = 6 + idx + skirt_flare
        sx0 = 21 - half_w + 1 + bx + (skirt_shift if idx >= 2 else 0)
        sx1 = 22 + half_w - 1 + bx + (skirt_shift if idx >= 2 else 0)
        for x in range(sx0, sx1 + 1):
            if sy == 39:
                # Bright pink skirt hem!
                ch = "p" if (x - sx0) % 4 == 0 else "P"
            elif sy == 38:
                ch = "P" if (x - sx0) % 3 == 1 else "u"
            else:
                # Crisp alternating pleats!
                mod = (x - bx) % 3
                ch = "v" if mod == 0 else ("U" if mod == 1 else "u")
            g.set(x, sy + by, ch)
        # Clean dark skirt edges
        g.set(sx0, sy + by, "v" if sy < 39 else "p")
        g.set(sx1, sy + by, "v" if sy < 39 else "p")

    # Iconic hanging pink-red belt strap on viewer's right side of skirt (Photo 2!)
    belt_x = 28 + bx + skirt_shift
    g.set(belt_x,     39 + by, "P"); g.set(belt_x + 1, 39 + by, "p")
    g.set(belt_x + 1, 40 + by, "P"); g.set(belt_x + 2, 40 + by, "p")
    g.set(belt_x + 2, 41 + by, "P"); g.set(belt_x + 3, 41 + by, "p")
    g.set(belt_x + 3, 42 + by, "p")

    # 5. Bare thighs + glossy black thigh-high boots (y=40..47)
    def draw_leg(lx0: int, tilt: int = 0, hop: int = 0) -> None:
        # Bare thighs (y=40..41)
        for ly in (40, 41):
            ox = lx0 + (tilt if ly == 41 else 0)
            g.hline(ox, ox + 3, ly + by - hop, "S")
            g.set(ox, ly + by - hop, "s")
        # Pink top trim band of thigh-highs (y=42)
        ox2 = lx0 + tilt
        g.hline(ox2, ox2 + 3, 42 + by - hop, "P")
        g.set(ox2, 42 + by - hop, "p")
        # Sleek glossy black thigh-high socks/boots (y=43..46)
        for ly in range(43, 47):
            ox = lx0 + tilt * (2 if ly >= 45 else 1)
            g.set(ox,     ly + by - hop, "k")
            g.set(ox + 1, ly + by - hop, "C" if ly in (43, 44) else "c")  # glossy shine!
            g.set(ox + 2, ly + by - hop, "c")
            g.set(ox + 3, ly + by - hop, "k")
        # Boots + bright pink soles (y=47)
        oxf = lx0 + tilt * 2
        g.hline(oxf - (1 if lx0 < 21 else 0), oxf + 3 + (1 if lx0 > 21 else 0), 46 + by - hop, "k")
        g.hline(oxf - (1 if lx0 < 21 else 0), oxf + 3 + (1 if lx0 > 21 else 0), 47 + by - hop, "P")

    if pose == "dance_0":
        draw_leg(16 + bx, tilt=0, hop=0)
        draw_leg(24 + bx, tilt=1, hop=2)
    elif pose == "dance_2":
        draw_leg(16 + bx, tilt=-1, hop=2)
        draw_leg(24 + bx, tilt=0, hop=0)
    else:
        draw_leg(16 + bx, tilt=0, hop=0)
        draw_leg(24 + bx, tilt=0, hop=0)

    # 6. Detached slate-blue arm-warmers with pink trim & cuffs (pose-dependent!)
    def draw_down_arm(side: int, tuck: int = 0) -> None:
        # side=-1 (left), +1 (right)
        for dy_a in range(8):
            y = 27 + dy_a + by
            spread = (dy_a // 2) - tuck
            if side < 0:
                x1 = 15 - (dy_a // 3) + bx + tuck
                x0 = x1 - 2 - (1 if dy_a >= 5 else 0)
            else:
                x0 = 28 + (dy_a // 3) + bx - tuck
                x1 = x0 + 2 + (1 if dy_a >= 5 else 0)
            if dy_a == 0:
                # Pink top trim of detached sleeve
                g.hline(x0, x1, y, "P")
            elif dy_a == 6:
                # Pink flared cuff!
                g.hline(x0, x1, y, "P")
            elif dy_a == 7:
                # Cute peach hand peeking out of sleeve
                g.hline(x0 + (1 if side < 0 else 0), x1 - (0 if side < 0 else 1), y, "S")
            else:
                g.hline(x0, x1, y, "u")
                g.set(x0 if side < 0 else x1, y, "v")
                g.set(x1 if side < 0 else x0, y, "U")

    def draw_raised_arm(side: int, pointing: bool = False) -> None:
        # Upper arm going out, elbow curving UP with flared pink cuff & cute anime hand!
        if side > 0:
            g.hline(28 + bx, 30 + bx, 27 + by, "P")
            g.rect(28 + bx, 28 + by, 31 + bx, 30 + by, "u")
            g.rect(30 + bx, 29 + by, 33 + bx, 31 + by, "u")
            g.hline(29 + bx, 33 + bx, 31 + by, "v")
            g.rect(32 + bx, 25 + by, 35 + bx, 29 + by, "u")
            g.vline(35 + bx, 25 + by, 29 + by, "v")
            g.vline(33 + bx, 25 + by, 28 + by, "U")
            # Flared pink cuff (4 px wide)
            g.hline(32 + bx, 35 + bx, 24 + by, "P")
            # Cute anime hand
            g.rect(32 + bx, 22 + by, 35 + bx, 23 + by, "S")
            g.set(35 + bx, 23 + by, "s")
            if pointing:
                # Iconic Photo 1 index finger pointing straight up!
                g.vline(33 + bx, 19 + by, 21 + by, "S")
                g.set(34 + bx, 21 + by, "s")
            else:
                # Cute rounded waving idol hand!
                g.hline(33 + bx, 35 + bx, 21 + by, "S")
                g.set(32 + bx, 21 + by, "s")
        else:
            # Left arm raised (mirror!)
            g.hline(13 + bx, 15 + bx, 27 + by, "P")
            g.rect(12 + bx, 28 + by, 15 + bx, 30 + by, "u")
            g.rect(10 + bx, 29 + by, 13 + bx, 31 + by, "u")
            g.hline(10 + bx, 14 + bx, 31 + by, "v")
            g.rect(8 + bx, 25 + by, 11 + bx, 29 + by, "u")
            g.vline(8 + bx, 25 + by, 29 + by, "v")
            g.vline(10 + bx, 25 + by, 28 + by, "U")
            g.hline(8 + bx, 11 + bx, 24 + by, "P")
            g.rect(8 + bx, 22 + by, 11 + bx, 23 + by, "S")
            g.set(8 + bx, 23 + by, "s")
            g.hline(8 + bx, 10 + bx, 21 + by, "S")
            g.set(11 + bx, 21 + by, "s")

    def draw_clasped_arms() -> None:
        # Both sleeves bent inward toward chest (Photo 2 clap / petting / holding baguette!)
        g.hline(13 + bx, 15 + bx, 27 + by, "P")
        g.rect(12 + bx, 28 + by, 15 + bx, 31 + by, "u")
        g.rect(13 + bx, 30 + by, 18 + bx, 32 + by, "u")
        g.vline(18 + bx, 29 + by, 32 + by, "P")
        g.hline(28 + bx, 30 + bx, 27 + by, "P")
        g.rect(28 + bx, 28 + by, 31 + bx, 31 + by, "u")
        g.rect(25 + bx, 30 + by, 30 + bx, 32 + by, "u")
        g.vline(25 + bx, 29 + by, 32 + by, "P")
        g.rect(19 + bx, 29 + by, 24 + bx, 31 + by, "S")
        g.set(21 + bx, 30 + by, "s"); g.set(22 + bx, 30 + by, "s")

    if pose == "idle":
        draw_down_arm(-1, tuck=breathe)
        draw_down_arm(+1, tuck=breathe)
    elif pose == "sing_diva":
        draw_down_arm(-1, tuck=0)
        draw_raised_arm(+1, pointing=True)
    elif pose == "sing_mic":
        # Left arm raised holding a crisp, clearly visible microphone!
        g.hline(13 + bx, 15 + bx, 27 + by, "P")
        g.rect(11 + bx, 28 + by, 15 + bx, 31 + by, "u")
        g.rect(10 + bx, 26 + by, 14 + bx, 30 + by, "u")
        g.vline(10 + bx, 26 + by, 30 + by, "v")
        g.hline(10 + bx, 14 + bx, 25 + by, "P")
        g.rect(11 + bx, 23 + by, 13 + bx, 24 + by, "S")
        # Clear dark-outlined handheld microphone with bright silver/cyan head!
        g.set(12 + bx, 22 + by, "k"); g.set(13 + bx, 22 + by, "a")
        g.set(13 + bx, 21 + by, "a"); g.set(14 + bx, 21 + by, "k")
        g.rect(13 + bx, 18 + by, 16 + bx, 20 + by, "k")
        g.rect(14 + bx, 19 + by, 15 + bx, 20 + by, "A")
        g.set(14 + bx, 19 + by, "W"); g.set(15 + bx, 19 + by, "q")
        draw_down_arm(+1, tuck=0)
    elif pose == "dance_0":
        draw_raised_arm(-1, pointing=False)
        draw_down_arm(+1, tuck=0)
    elif pose == "dance_1":
        draw_clasped_arms()
    elif pose == "dance_2":
        draw_down_arm(-1, tuck=0)
        draw_raised_arm(+1, pointing=False)
    elif pose == "dance_3":
        draw_raised_arm(-1, pointing=False)
        draw_raised_arm(+1, pointing=False)
    elif pose == "feed":
        draw_clasped_arms()
        # Draw a delicious shaded golden French baguette right in her hands!!
        if eat_stage == 0:
            # Full golden baguette (15 px wide!)
            bx0, bx1 = 15 + bx, 28 + bx
        elif eat_stage == 1:
            # Half-eaten baguette!
            bx0, bx1 = 17 + bx, 27 + bx
        else:
            # Cute last crispy bite!
            bx0, bx1 = 19 + bx, 25 + bx
        g.hline(bx0 + 1, bx1 - 1, 26 + by, "g")
        g.hline(bx0,     bx1,     27 + by, "G")
        g.hline(bx0,     bx1,     28 + by, "G")
        g.hline(bx0 + 1, bx1 - 1, 29 + by, "g")
        # Crispy golden diagonal crust slashes + crumb highlights
        for sx in range(bx0 + 2, bx1 - 1, 3):
            g.set(sx, 27 + by, "Y")
            g.set(sx + 1, 28 + by, "g")
        if eat_stage >= 1:
            # Floating crumbs!
            g.set(bx0 - 2, 25 + by, "Y")
            g.set(bx0 - 1, 29 + by, "G")
    else:  # "pet"
        draw_clasped_arms()


def build_teto_pixels(
    pose: str,
    eye_mode: str,
    mouth_mode: str,
    blush: bool,
    ahoge_phase: int,
    breathe: int,
    drill_dy: int,
    drill_sway: int,
    eat_stage: int,
    mic_glow: bool,
    compact: bool = False,
) -> PixelGrid:
    """Build complete pixel-art frame of Kasane Teto."""
    g = PixelGrid(SPRITE_PX_W, SPRITE_PX_H)
    # Subtle head bob when breathing or dancing
    head_y = 1 if (pose == "idle" and breathe == 1) else 0
    _draw_body(g, bx=0, by=0, pose=pose, breathe=breathe, eat_stage=eat_stage)
    _draw_head(
        g,
        hx=0,
        hy=head_y,
        ahoge_phase=ahoge_phase,
        drill_dy=drill_dy,
        drill_sway=drill_sway,
        eye_mode=eye_mode,
        mouth_mode=mouth_mode,
        blush=blush,
        mic_glow=mic_glow,
    )
    if pose == "sing_mic":
        # Foreground shiny microphone head so hair never clips it
        g.set(12, 22, "k"); g.set(13, 22, "a")
        g.set(13, 21, "a"); g.set(14, 21, "k")
        g.rect(13, 18, 16, 20, "k")
        g.rect(14, 19, 15, 20, "A")
        g.set(14, 19, "W"); g.set(15, 19, "q")
    if compact:
        return g.downsample_half()
    return g


# ---------------------------------------------------------------------------
# Stage Compositor (Half-block pixels + Floating Notes + Stage Glow + Pet Hand)
# ---------------------------------------------------------------------------

def render_stage_rows(
    state: "TetoState",
    stage_w: int,
    stage_h: int,
    compact: bool,
    plain: bool = False,
) -> List[str]:
    """
    Composite Teto half-block pixel sprite, floating musical notes/hearts/crumbs,
    petting sparkles, and illuminated stage floor onto (stage_w x stage_h) terminal rows.
    """
    eye_mode, mouth_mode, blush, pose, ahoge_phase, drill_sway, x_shift = _resolve_expression(state)
    breathe = 1 if math.sin(state.t * 2.5) > 0.25 else 0
    drill_dy = -1 if (state.dancing and int(state.t * 4.4) % 2 == 1) else 0
    eat_stage = 0
    if state.feed_timer > 0:
        p = 1.0 - (state.feed_timer / 3.2)
        eat_stage = 0 if p < 0.35 else (1 if p < 0.7 else 2)

    grid = build_teto_pixels(
        pose=pose,
        eye_mode=eye_mode,
        mouth_mode=mouth_mode,
        blush=blush,
        ahoge_phase=ahoge_phase,
        breathe=breathe,
        drill_dy=drill_dy,
        drill_sway=drill_sway,
        eat_stage=eat_stage,
        mic_glow=(state.sing_timer > 0),
        compact=compact,
    )

    sw = grid.w
    sh = (grid.h + 1) // 2  # terminal rows occupied by sprite

    hop_y = -1 if (state.dancing and int(state.t * 4.4) % 2 == 1 and stage_h > sh + 1) else 0
    sx = (stage_w - sw) // 2 + (x_shift if stage_w >= sw + 6 else 0)
    has_floor = stage_h >= sh + 1
    sy = max(0, stage_h - sh - (1 if has_floor else 0) + hop_y)

    # Cell buffer: each cell holds (char, fg_rgb_or_None, bg_rgb_or_None)
    cells: List[List[Tuple[str, Optional[Tuple[int, int, int]], Optional[Tuple[int, int, int]]]]] = [
        [(" ", None, None) for _ in range(stage_w)] for _ in range(stage_h)
    ]

    # Per-row sprite silhouette span so background particles NEVER poke through Teto
    row_spans: List[Optional[Tuple[int, int]]] = []
    for tr in range(sh):
        y_top = tr * 2
        y_bot = min(grid.h - 1, y_top + 1)
        left_x, right_x = sw, -1
        for x in range(sw):
            if grid.px[y_top][x] != "." or grid.px[y_bot][x] != ".":
                if x < left_x:
                    left_x = x
                if x > right_x:
                    right_x = x
        row_spans.append((left_x, right_x) if right_x >= left_x else None)

    # 1. Floating notes, hearts, stars, crumbs framing Teto
    for pt in state.particles:
        px = int(round(pt.x))
        py = int(round(pt.y))
        if not (0 <= px < stage_w and 0 <= py < stage_h):
            continue
        local_r = py - sy
        if 0 <= local_r < sh:
            sp = row_spans[local_r]
            if sp is not None and (sx + sp[0] - 1) <= px <= (sx + sp[1] + 1):
                continue
        cells[py][px] = (pt.char, PARTICLE_RGB.get(pt.color, (255, 255, 255)), None)

    # 2. Illuminated stage floor under boots
    if has_floor:
        floor_y = min(stage_h - 1, sy + sh - hop_y)
        floor_w = min(stage_w - 4, sw + 4)
        fx0 = (stage_w - floor_w) // 2
        beat_idx = int(state.t * (6.0 if state.dancing else 2.0))
        active_stage = state.dancing or state.sing_timer > 0
        for i in range(floor_w):
            tx = fx0 + i
            if not (0 <= tx < stage_w):
                continue
            if i == 0:
                cells[floor_y][tx] = ("‹", PARTICLE_RGB["p"], None)
            elif i == floor_w - 1:
                cells[floor_y][tx] = ("›", PARTICLE_RGB["p"], None)
            elif (i + beat_idx) % 6 == 0:
                cells[floor_y][tx] = ("✦" if active_stage else "·", PARTICLE_RGB["y"], None)
            elif (i + beat_idx) % 3 == 0:
                cells[floor_y][tx] = ("═", PARTICLE_RGB["p"] if active_stage else PARTICLE_RGB["u"], None)
            else:
                cells[floor_y][tx] = ("─", PARTICLE_RGB["u"], None)

    # 3. Blit Teto half-block pixel art onto cells
    for tr in range(sh):
        ty = sy + tr
        if not (0 <= ty < stage_h):
            continue
        y_top = tr * 2
        y_bot = y_top + 1
        for x in range(sw):
            tx = sx + x
            if not (0 <= tx < stage_w):
                continue
            ct = grid.px[y_top][x]
            cb = grid.px[y_bot][x] if y_bot < grid.h else "."
            if ct == "." and cb == ".":
                continue
            elif ct != "." and cb != ".":
                rgb_t = RGB_PALETTE[ct]
                rgb_b = RGB_PALETTE[cb]
                if rgb_t == rgb_b:
                    cells[ty][tx] = ("█", rgb_t, None)
                else:
                    cells[ty][tx] = ("▀", rgb_t, rgb_b)
            elif ct != ".":
                cells[ty][tx] = ("▀", RGB_PALETTE[ct], None)
            else:
                cells[ty][tx] = ("▄", RGB_PALETTE[cb], None)

    # 4. Petting sparkles & hearts gently floating right above her ahoge!
    if state.pet_timer > 0:
        pet_dx = int(round(math.sin(state.t * 9.0) * 2.0))
        hy = max(0, sy - 1)
        hx = sx + (sw // 2) - 5 + pet_dx
        pet_str = "♥ ✦ ~ ♥ ~ ✦ ♥"
        pet_cols = "h y p h p y h"
        for i, ch in enumerate(pet_str):
            if ch != " " and 0 <= hx + i < stage_w:
                ck = pet_cols[i] if i < len(pet_cols) else "h"
                cells[hy][hx + i] = (ch, PARTICLE_RGB.get(ck, PARTICLE_RGB["h"]), None)

    # 5. Serialize cells -> compact ANSI strings (or plain ASCII preview)
    out: List[str] = []
    if plain:
        for r in range(stage_h):
            out.append("".join(cells[r][c][0] for c in range(stage_w)))
        return out

    for r in range(stage_h):
        parts: List[str] = []
        cur_fg: Optional[Tuple[int, int, int]] = None
        cur_bg: Optional[Tuple[int, int, int]] = None
        for c in range(stage_w):
            ch, fg, bg = cells[r][c]
            if fg != cur_fg or bg != cur_bg:
                if fg is None and bg is None:
                    parts.append(RESET)
                else:
                    if bg is None and cur_bg is not None:
                        parts.append(RESET)
                        cur_fg = None
                        cur_bg = None
                    if fg is not None and fg != cur_fg:
                        parts.append(_fg_code(fg))
                    if bg is not None and bg != cur_bg:
                        parts.append(_bg_code(bg))
                cur_fg, cur_bg = fg, bg
            parts.append(ch)
        if cur_fg is not None or cur_bg is not None:
            parts.append(RESET)
        out.append("".join(parts))
    return out


# ---------------------------------------------------------------------------
# Ukrainian Personality, Lines & Mood System
# ---------------------------------------------------------------------------

LINES_GREETING = [
    "Привіт! Я Касане Тето — оригінальна УТАУ-діва! Готовий до концерту?",
    "Тетто-тетто-те! Сьогодні співаємо голосно, але спочатку — де багет?",
    "Ого, ти прийшов! Зараз покажу справжній вокал із подвійними дрилями!",
]

LINES_IDLE_HAPPY = [
    "Мої дрилі сьогодні закручені просто ідеально, правда?",
    "Я не вокалоїд, я хімера й горда УТАУ! Але співаю ще краще!",
    "Хм-м, чуєш? Десь поруч пахне свіжим французьким багетом...",
    "Мені 31 рік, але в душі 15.5! Це офіційна математика хімер.",
    "Тисни Space, якщо хочеш почути мій фірмовий високий регістр!",
    "Ці навушники — не просто стиль, вони ловлять ритм Всесвіту!",
]

LINES_IDLE_CALM = [
    "Ла-ла-ла~ Розігріваю зв'язки перед наступним хітом.",
    "Щось тут тихо... Може потанцюємо? Натисни D!",
    "Цікаво, скільки багетів поміститься в цьому терміналі?",
    "Перевіряю мікрофон: раз, два, Тето в ефірі!",
]

LINES_IDLE_HUNGRY = [
    "Живіт співає соло гучніше за мене... Погодуй мене багетом (F)!",
    "Увага! Рівень багета в організмі критично низький! Натисни F!",
    "Без французького багета мої дрилі втрачають аеродинаміку...",
    "Я б заспівала, але думаю тільки про хрустку скоринку...",
]

LINES_IDLE_SAD = [
    "Гей, ти про мене забув? Погладь мене (H) або вмикай танці (D)!",
    "Навіть у хімери інколи падає настрій... Дай багет або пісню!",
    "Сиджу тут сама в консолі... Нумо разом запалимо сцену!",
]

LINES_SING = [
    "♪ Ла-ла-ла! Тето-Тето-Те, сцена вся моя! ♫",
    "♫ До-ре-мі-фа-соль! Цю ноту витримає тільки справжня УТАУ! ♪",
    "♪ Хрусткий багет і висока октава — ось секрет ідеального хіта! ♬",
    "♫ Тетто-ріторі! Співаю так, що пікселі вібрують! ♪",
    "♬ А-а-а-А-А! Бережіть колонки, йде кульмінація! ♫",
    "♪ Не потрібен автотюн, коли в тебе є два турбо-дрилі! ♫",
]

LINES_SING_DANCE = [
    "♫ І співаю, і танцюю! Оце справжнє шоу на 100 балів! ♪",
    "♬ Концерт у розпалі! Лови ритм і підспівуй! ♫",
    "♪ Хто ще так вміє — дрилі в такт і чистий вокал?! ♫",
]

LINES_DANCE_ON = [
    "Вмикаємо режим зірки! Дивись, як мої дрилі тримають ритм!",
    "Танці? Обожнюю! Сцена термінала — мій танцпол!",
    "Раз-два, крок уліво, крок управо — Тето запалює!",
    "Музику голосніше! Зараз буде фірмове УТАУ-диско!",
]

LINES_DANCE_OFF = [
    "Фух, класний був танець! Дай секунду перевести подих~",
    "Оп, стоп-кадр! Ідеальне фінальне позування, правда?",
    "Трошки відпочину, а то чоботи зараз задиміють!",
]

LINES_FEED = [
    "БАГЕТ!! Хрум-хрум-хрум... О боже, це найкращий хліб у світі!",
    "О-о-о, тепленький французький багет! Дякую, ти — золото!",
    "Хрум! Оце підзарядка! Тепер голосу вистачить на три концерти!",
    "Ням-ням~ Справжня діва працює на чистому багетовому паливі!",
]

LINES_OVERFED = [
    "Хрум... я вже як маленький багет, але ще шматочок поміститься!",
    "Стоп-стоп, я лусну! ...хоча ні, для багета завжди є друге місце!",
    "Животик повний на 100%, настрій — космос! Дякую за щедрість!",
]

LINES_PET = [
    "Е-ей, обережно з моїми дрилями! ...ну гаразд, погладь ще трохи~",
    "Хе-хе, приємно! Я не кішка, я хімера... але мені подобається!",
    "Ой, ти мене збентежив! // Ще трохи — і я заспіваю на біс!",
    "Мур-р... тобто, я хотіла сказати — кхм, дякую за турботу!",
]


# ---------------------------------------------------------------------------
# Floating Particles & Teto State
# ---------------------------------------------------------------------------

@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    char: str
    color: str
    age: float = 0.0
    max_age: float = 4.0
    phase: float = 0.0
    amp: float = 0.6


@dataclass
class TetoState:
    mood: float = 76.0
    satiety: float = 68.0
    dancing: bool = False
    sing_timer: float = 0.0
    feed_timer: float = 0.0
    pet_timer: float = 0.0

    t: float = 0.0
    blink_timer: float = 0.0
    next_blink: float = 2.6
    double_blink: bool = False

    speech: str = ""
    speech_timer: float = 0.0
    idle_quip_timer: float = 6.5

    particles: List[Particle] = field(default_factory=list)
    note_spawn_acc: float = 0.0
    last_quotes: Dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.speech = random.choice(LINES_GREETING)
        self.speech_timer = 7.0

    def pick_line(self, category: str, pool: Sequence[str]) -> str:
        prev = self.last_quotes.get(category)
        choices = [s for s in pool if s != prev] or list(pool)
        line = random.choice(choices)
        self.last_quotes[category] = line
        return line

    def say(self, category: str, pool: Sequence[str], duration: float = 5.5) -> None:
        self.speech = self.pick_line(category, pool)
        self.speech_timer = duration

    def mood_label(self) -> Tuple[str, str]:
        if self.satiety < 20:
            return "Голодна драма!", UI_BAR_LOW
        if self.mood >= 85:
            return "Супер-діва!", UI_BAR_FULL
        if self.mood >= 65:
            return "Весела", UI_BAR_GOOD
        if self.mood >= 40:
            return "Спокійна", UI_SUBTITLE
        if self.mood >= 20:
            return "Сумна", UI_BAR_WARN
        return "Засмучена", UI_BAR_LOW

    def trigger_sing(self, stage_w: int, stage_h: int) -> None:
        self.sing_timer = 4.6
        self.feed_timer = 0.0
        self.pet_timer = 0.0
        self.mood = min(100.0, self.mood + 9.0)
        self.satiety = max(0.0, self.satiety - 2.0)
        if self.dancing:
            self.say("sing_dance", LINES_SING_DANCE, 5.2)
        else:
            self.say("sing", LINES_SING, 5.2)
        self._spawn_burst(stage_w, stage_h, kind="notes", count=7)

    def trigger_dance(self, stage_w: int, stage_h: int) -> None:
        self.dancing = not self.dancing
        if self.dancing:
            self.mood = min(100.0, self.mood + 10.0)
            self.say("dance_on", LINES_DANCE_ON, 5.0)
            self._spawn_burst(stage_w, stage_h, kind="stars", count=6)
        else:
            self.say("dance_off", LINES_DANCE_OFF, 4.5)

    def trigger_feed(self, stage_w: int, stage_h: int) -> None:
        self.feed_timer = 3.2
        self.sing_timer = 0.0
        self.pet_timer = 0.0
        overfed = self.satiety >= 90.0
        self.satiety = min(100.0, self.satiety + 28.0)
        self.mood = min(100.0, self.mood + (5.0 if overfed else 14.0))
        if overfed:
            self.say("overfed", LINES_OVERFED, 5.0)
        else:
            self.say("feed", LINES_FEED, 5.0)
        self._spawn_burst(stage_w, stage_h, kind="crumbs", count=6)

    def trigger_pet(self, stage_w: int, stage_h: int) -> None:
        self.pet_timer = 2.8
        self.feed_timer = 0.0
        self.mood = min(100.0, self.mood + 12.0)
        self.say("pet", LINES_PET, 5.0)
        self._spawn_burst(stage_w, stage_h, kind="hearts", count=6)

    def _spawn_burst(self, stage_w: int, stage_h: int, kind: str, count: int) -> None:
        cx = stage_w / 2.0
        cy = max(4.0, stage_h * 0.35)
        for _ in range(count):
            side = random.choice([-1, 1])
            dx = side * random.uniform(11.0, max(13.0, min(24.0, stage_w * 0.42)))
            if kind == "notes":
                ch = random.choice(["♪", "♫", "♩", "♬"])
                col = random.choice(["p", "c", "y", "m"])
                y0 = cy + random.uniform(-3.0, 5.0)
                vy = random.uniform(-2.6, -1.3)
            elif kind == "hearts":
                ch = random.choice(["♥", "♡", "✦"])
                col = random.choice(["h", "p"])
                y0 = max(1.0, cy - random.uniform(2.0, 5.0))
                vy = random.uniform(-2.2, -1.0)
            elif kind == "crumbs":
                ch = random.choice(["✦", "*", "·", "♥"])
                col = random.choice(["g", "y", "h"])
                y0 = cy + random.uniform(1.0, 4.0)
                vy = random.uniform(-1.8, -0.7)
            else:
                ch = random.choice(["★", "✦", "♪", "♫"])
                col = random.choice(["y", "p", "c", "m"])
                y0 = cy + random.uniform(-4.0, 6.0)
                vy = random.uniform(-2.4, -1.0)
            self.particles.append(
                Particle(
                    x=max(1.0, min(stage_w - 2.0, cx + dx)),
                    y=max(1.0, min(stage_h - 2.0, y0)),
                    vx=side * random.uniform(0.15, 0.7),
                    vy=vy,
                    char=ch,
                    color=col,
                    max_age=random.uniform(2.2, 4.0),
                    phase=random.uniform(0.0, math.tau),
                    amp=random.uniform(0.3, 1.0),
                )
            )

    def update(self, dt: float, stage_w: int, stage_h: int) -> None:
        self.t += dt
        if self.sing_timer > 0:
            self.sing_timer = max(0.0, self.sing_timer - dt)
        if self.feed_timer > 0:
            self.feed_timer = max(0.0, self.feed_timer - dt)
        if self.pet_timer > 0:
            self.pet_timer = max(0.0, self.pet_timer - dt)
        if self.speech_timer > 0:
            self.speech_timer = max(0.0, self.speech_timer - dt)

        if self.dancing:
            self.mood = min(100.0, self.mood + dt * 0.65)
            self.satiety = max(0.0, self.satiety - dt * 0.55)
        else:
            self.satiety = max(0.0, self.satiety - dt * 0.28)
            if self.satiety < 20.0:
                self.mood = max(0.0, self.mood - dt * 0.85)
            else:
                self.mood = max(15.0, self.mood - dt * 0.14)

        if self.blink_timer > 0:
            self.blink_timer = max(0.0, self.blink_timer - dt)
            if self.blink_timer == 0.0 and self.double_blink:
                self.double_blink = False
                self.next_blink = 0.14
        else:
            self.next_blink -= dt
            if self.next_blink <= 0:
                self.blink_timer = 0.20
                self.double_blink = random.random() < 0.22
                self.next_blink = random.uniform(2.4, 4.6)

        self.idle_quip_timer -= dt
        if self.idle_quip_timer <= 0 and self.speech_timer <= 0:
            if self.satiety < 25:
                self.say("hungry", LINES_IDLE_HUNGRY, 5.5)
            elif self.mood < 35:
                self.say("sad", LINES_IDLE_SAD, 5.5)
            elif self.mood >= 65:
                self.say("happy", LINES_IDLE_HAPPY, 5.5)
            else:
                self.say("calm", LINES_IDLE_CALM, 5.5)
            self.idle_quip_timer = random.uniform(6.5, 11.0)

        spawn_rate = 1.8
        if self.sing_timer > 0:
            spawn_rate = 5.2
        elif self.dancing:
            spawn_rate = 3.6
        elif self.pet_timer > 0:
            spawn_rate = 3.2

        self.note_spawn_acc += dt * spawn_rate
        while self.note_spawn_acc >= 1.0:
            self.note_spawn_acc -= 1.0
            if len(self.particles) < 28:
                self._spawn_ambient_particle(stage_w, stage_h)

        alive: List[Particle] = []
        for p in self.particles:
            p.age += dt
            if p.age >= p.max_age:
                continue
            p.y += p.vy * dt
            p.x += (p.vx + math.sin(self.t * 2.6 + p.phase) * p.amp) * dt
            if 0 <= p.x < stage_w and 0 <= p.y < stage_h:
                alive.append(p)
        self.particles = alive

    def _spawn_ambient_particle(self, stage_w: int, stage_h: int) -> None:
        cx = stage_w / 2.0
        half_sprite = 21 if stage_w >= 54 else 14
        side = random.choice([-1, 1])
        min_x = max(1.0, cx + side * max(10.0, half_sprite * 0.85))
        max_x = max(1.0, min(stage_w - 2.0, cx + side * min(stage_w * 0.47, half_sprite + 13)))
        x0 = random.uniform(min(min_x, max_x), max(min_x, max_x))
        y0 = random.uniform(stage_h * 0.22, stage_h * 0.85)

        if self.pet_timer > 0 and random.random() < 0.55:
            ch = random.choice(["♥", "♡", "✦"])
            col = random.choice(["h", "p"])
        elif self.sing_timer > 0:
            ch = random.choice(["♪", "♫", "♩", "♬"])
            col = random.choice(["p", "c", "y", "m"])
        elif self.dancing:
            ch = random.choice(["♪", "♫", "★", "✦", "♬"])
            col = random.choice(["y", "p", "c", "m"])
        else:
            ch = random.choice(["♪", "♫", "♩"])
            col = random.choice(["p", "c", "y", "m"])

        self.particles.append(
            Particle(
                x=x0,
                y=y0,
                vx=side * random.uniform(-0.2, 0.3),
                vy=random.uniform(-1.9, -0.9),
                char=ch,
                color=col,
                max_age=random.uniform(2.5, 5.0),
                phase=random.uniform(0.0, math.tau),
                amp=random.uniform(0.35, 0.9),
            )
        )


# ---------------------------------------------------------------------------
# Expression & Animation State Resolver
# ---------------------------------------------------------------------------

def _resolve_expression(state: TetoState) -> Tuple[str, str, bool, str, int, int, int]:
    """Determine (eye_mode, mouth_mode, blush, pose, ahoge_phase, drill_sway, x_shift)."""
    t = state.t
    ahoge_phase = 0 if math.sin(t * 2.5) >= 0 else 1
    drill_sway = 0
    x_shift = 0
    blush = False

    if state.feed_timer > 0:
        pose = "feed"
        eat_progress = 1.0 - (state.feed_timer / 3.2)
        mouth_mode = "eat_1" if int(t * 6) % 2 == 0 else "eat_2"
        eye_mode = "happy" if eat_progress >= 0.3 else "excited"
        blush = True
        ahoge_phase = 2 if int(t * 5) % 2 == 0 else 0
        drill_sway = -1 if int(t * 4) % 2 == 0 else 1
        return eye_mode, mouth_mode, blush, pose, ahoge_phase, drill_sway, x_shift

    if state.pet_timer > 0:
        pose = "pet"
        eye_mode = "pet" if int(t * 3) % 2 == 0 else "shy"
        mouth_mode = "cute" if int(t * 3) % 2 == 0 else "happy"
        blush = True
        ahoge_phase = 2 if int(t * 7) % 2 == 0 else 1
        drill_sway = -1 if int(t * 5) % 2 == 0 else 1
        return eye_mode, mouth_mode, blush, pose, ahoge_phase, drill_sway, x_shift

    if state.dancing:
        beat = int(t * 4.4) % 4
        pose = f"dance_{beat}"
        x_shift = -2 if beat == 0 else (2 if beat == 2 else 0)
        drill_sway = -1 if beat == 0 else (1 if beat == 2 else 0)
        ahoge_phase = 2 if beat in (1, 3) else (0 if beat == 0 else 1)
        if state.sing_timer > 0:
            sing_step = int(t * 7.5) % 4
            mouth_mode = ("sing_O", "sing_o", "sing_D", "happy")[sing_step]
            eye_mode = "excited" if beat in (0, 2) else "happy"
            blush = True
        else:
            mouth_mode = "happy" if beat in (1, 3) else "smile"
            eye_mode = "wink" if beat == 1 else ("happy" if beat == 3 else "open")
            blush = state.mood >= 80
    elif state.sing_timer > 0:
        sing_step = int(t * 7.0) % 4
        pose = "sing_diva" if int(t * 1.4) % 2 == 0 else "sing_mic"
        mouth_mode = ("sing_O", "sing_o", "sing_D", "smile")[sing_step]
        eye_mode = "happy" if sing_step in (0, 2) else "open"
        blush = True
        drill_sway = -1 if int(t * 3.5) % 2 == 0 else 1
        ahoge_phase = 2 if sing_step % 2 == 0 else 0
    else:
        pose = "idle"
        drill_sway = -1 if math.sin(t * 1.6) < -0.55 else (1 if math.sin(t * 1.6) > 0.55 else 0)
        if state.satiety < 20:
            eye_mode = "hungry"
            mouth_mode = "pout"
        elif state.mood < 30:
            eye_mode = "sad"
            mouth_mode = "sad"
        elif state.mood >= 85:
            eye_mode = "open"
            mouth_mode = "cute"
            blush = True
        else:
            eye_mode = "open"
            mouth_mode = "smile"

    # Smooth 2-stage natural blink (half-blink -> closed -> open)
    if state.blink_timer > 0 and eye_mode in ("open", "wink", "sad", "hungry"):
        eye_mode = "blink" if 0.05 < state.blink_timer < 0.15 else "half_blink"

    return eye_mode, mouth_mode, blush, pose, ahoge_phase, drill_sway, x_shift


# ---------------------------------------------------------------------------
# Text Wrapping & Responsive Full-Screen Renderer
# ---------------------------------------------------------------------------

def wrap_text(text: str, max_width: int, max_lines: int = 2) -> List[str]:
    max_width = max(8, max_width)
    words = text.split()
    if not words:
        return [""]
    lines: List[str] = []
    cur = ""
    for w in words:
        while len(w) > max_width:
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(w[: max_width - 1] + "-")
            w = w[max_width - 1 :]
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= max_width:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        lines[-1] = (last[: max_width - 1] + "…") if len(last) >= max_width else (last + "…")
    return lines


def make_plain_bar(value: float, width: int) -> str:
    width = max(4, width)
    filled = max(0, min(width, int(round((value / 100.0) * width))))
    return ("█" * filled) + ("░" * (width - filled))


def make_bar(value: float, width: int, fill_ansi: str) -> str:
    width = max(4, width)
    filled = max(0, min(width, int(round((value / 100.0) * width))))
    return f"{fill_ansi}{'█' * filled}{UI_BAR_EMPTY}{'░' * (width - filled)}{RESET}"


def render_frame_lines(
    state: TetoState,
    term_w: int,
    term_h: int,
    plain: bool = False,
) -> List[str]:
    usable_w = max(20, term_w - 1)

    if usable_w < 34 or term_h < 16:
        lines: List[str] = []
        msg1 = "♪ Касане Тето ♪"
        msg2 = f"Збільште вікно ({term_w}x{term_h})"
        msg3 = "Q — вийти"
        mid = term_h // 2
        for r in range(term_h):
            if r == max(0, mid - 1):
                s = msg1[:usable_w].center(usable_w)
                lines.append(s if plain else f"{UI_TITLE}{s}{RESET}")
            elif r == mid:
                s = msg2[:usable_w].center(usable_w)
                lines.append(s if plain else f"{UI_MUTED}{s}{RESET}")
            elif r == mid + 1:
                s = msg3[:usable_w].center(usable_w)
                lines.append(s if plain else f"{UI_KEY}{s}{RESET}")
            else:
                lines.append(" " * usable_w)
        return lines

    full_rows = (SPRITE_PX_H + 1) // 2
    compact_rows = (COMPACT_PX_H + 1) // 2
    use_compact = (usable_w < SPRITE_PX_W + 4) or (term_h < full_rows + 7)
    tight_h = term_h < (compact_rows + 8 if use_compact else full_rows + 9)

    out_lines: List[str] = []

    # --- 1. HEADER ---
    mood_txt, mood_ansi = state.mood_label()
    bar_w = 10 if usable_w >= 68 else (6 if usable_w >= 50 else 4)
    mood_pct = int(round(state.mood))
    sat_pct = int(round(state.satiety))

    if usable_w >= 64:
        title_p = "♪ КАСАНЕ ТЕТО (UTAU) ♪"
        mood_p = f"Настрій: {mood_txt} [{make_plain_bar(state.mood, bar_w)}] {mood_pct:3d}%"
        sat_p = f"Багети: [{make_plain_bar(state.satiety, bar_w)}] {sat_pct:3d}%"
        mood_bar = make_bar(state.mood, bar_w, mood_ansi)
        sat_ansi = UI_BAR_GOOD if state.satiety >= 45 else (UI_BAR_WARN if state.satiety >= 20 else UI_BAR_LOW)
        sat_bar = make_bar(state.satiety, bar_w, sat_ansi)

        if plain:
            gap1 = max(1, usable_w - len(title_p) - len(mood_p) - 2)
            out_lines.append((f" {title_p}" + (" " * gap1) + mood_p + " ")[:usable_w])
            if not tight_h:
                left2 = " Оригінальна УТАУ-діва"
                gap2 = max(1, usable_w - len(left2) - len(sat_p) - 1)
                out_lines.append((left2 + (" " * gap2) + sat_p + " ")[:usable_w])
        else:
            gap1 = max(1, usable_w - len(title_p) - len(mood_p) - 2)
            out_lines.append(
                f" {UI_TITLE}{title_p}{RESET}"
                + (" " * gap1)
                + f"{UI_MUTED}Настрій:{RESET} {mood_ansi}{mood_txt}{RESET} [{mood_bar}] {UI_TEXT}{mood_pct:3d}%{RESET} "
            )
            if not tight_h:
                if state.feed_timer > 0:
                    badge_p, badge_c = " ✦ ХРУМАЄ БАГЕТ", f" {UI_KEY}✦ ХРУМАЄ БАГЕТ{RESET}"
                elif state.pet_timer > 0:
                    badge_p, badge_c = " ♥ МУРКОЧЕ", f" {UI_TITLE}♥ МУРКОЧЕ{RESET}"
                elif state.dancing and state.sing_timer > 0:
                    badge_p, badge_c = " ★ КОНЦЕРТ! ★", f" {UI_KEY}★ КОНЦЕРТ! ★{RESET}"
                elif state.dancing:
                    badge_p, badge_c = " ♪ ТАНЦЮЄ", f" {UI_TITLE}♪ ТАНЦЮЄ{RESET}"
                elif state.sing_timer > 0:
                    badge_p, badge_c = " ♫ СПІВАЄ", f" {UI_SUBTITLE}♫ СПІВАЄ{RESET}"
                else:
                    badge_p, badge_c = " · ВІДПОЧИВАЄ", f" {UI_MUTED}· ВІДПОЧИВАЄ{RESET}"
                left2_p = f" Оригінальна УТАУ-діва{badge_p}"
                gap2 = max(1, usable_w - len(left2_p) - len(sat_p) - 1)
                out_lines.append(
                    f" {UI_SUBTITLE}Оригінальна УТАУ-діва{RESET}{badge_c}"
                    + (" " * gap2)
                    + f"{UI_MUTED}Багети:{RESET} [{sat_bar}] {UI_TEXT}{sat_pct:3d}%{RESET} "
                )
    else:
        hdr_p = f"♪ ТЕТО | {mood_txt} {mood_pct}% | Багет {sat_pct}%"
        use_short_mood = len(hdr_p) > usable_w
        if use_short_mood:
            hdr_p = f"♪ ТЕТО | ♥ {mood_pct}% | Багет {sat_pct}%"
        hdr_p = hdr_p[:usable_w]
        if plain:
            out_lines.append(hdr_p.center(usable_w))
        else:
            pad_l = max(0, (usable_w - len(hdr_p)) // 2)
            m_seg = f"{mood_ansi}♥ {mood_pct}%{RESET}" if use_short_mood else f"{mood_ansi}{mood_txt} {mood_pct}%{RESET}"
            out_lines.append(
                (" " * pad_l)
                + f"{UI_TITLE}♪ ТЕТО{RESET} {UI_MUTED}|{RESET} {m_seg} {UI_MUTED}|{RESET} {UI_KEY}Багет {sat_pct}%{RESET}"
            )

    # --- 2. SPEECH BUBBLE ---
    bubble_max_w = min(usable_w - 2, 68)
    inner_w = max(16, bubble_max_w - 4)
    speech_lines = wrap_text(state.speech, inner_w, max_lines=(1 if tight_h else 2))
    box_inner = max(min(inner_w, 24), min(inner_w, max(len(l) for l in speech_lines) + 2))
    box_w = box_inner + 2
    b_pad_l = (usable_w - box_w) // 2
    b_pad_r = usable_w - box_w - b_pad_l

    top_b = "╭" + ("─" * box_inner) + "╮"
    tail_pos = box_inner // 2
    bot_inner = ("─" * max(0, tail_pos - 1)) + "╮╭" + ("─" * max(0, box_inner - tail_pos - 1))
    bot_b = "╰" + bot_inner[:box_inner] + "╯"

    if plain:
        out_lines.append((" " * b_pad_l) + top_b + (" " * b_pad_r))
        for sl in speech_lines:
            out_lines.append((" " * b_pad_l) + "│" + sl.center(box_inner) + "│" + (" " * b_pad_r))
        out_lines.append((" " * b_pad_l) + bot_b + (" " * b_pad_r))
    else:
        out_lines.append((" " * b_pad_l) + f"{UI_BUBBLE_BORDER}{top_b}{RESET}" + (" " * b_pad_r))
        for sl in speech_lines:
            out_lines.append(
                (" " * b_pad_l)
                + f"{UI_BUBBLE_BORDER}│{RESET}{UI_BUBBLE_TEXT}{sl.center(box_inner)}{RESET}{UI_BUBBLE_BORDER}│{RESET}"
                + (" " * b_pad_r)
            )
        out_lines.append((" " * b_pad_l) + f"{UI_BUBBLE_BORDER}{bot_b}{RESET}" + (" " * b_pad_r))

    # --- 3. FOOTER (4-tier responsive controls) ---
    footer_lines: List[str] = []
    if not tight_h:
        sep = "─" * usable_w
        footer_lines.append(sep if plain else f"{UI_BORDER_DIM}{sep}{RESET}")

    if usable_w >= 72:
        ctrl_list = [
            ("Space", "Співати", state.sing_timer > 0),
            ("D", "Танцювати", state.dancing),
            ("F", "Погодувати", state.feed_timer > 0),
            ("H", "Погладити", state.pet_timer > 0),
            ("Q", "Вийти", False),
        ]
        sep_str, join_sp = "  ", " "
    elif usable_w >= 57:
        ctrl_list = [
            ("Space", "Спів", state.sing_timer > 0),
            ("D", "Танець", state.dancing),
            ("F", "Багет", state.feed_timer > 0),
            ("H", "Глад", state.pet_timer > 0),
            ("Q", "Вихід", False),
        ]
        sep_str, join_sp = "  ", " "
    elif usable_w >= 41:
        ctrl_list = [
            ("Spc", "Спів", state.sing_timer > 0),
            ("D", "Танц", state.dancing),
            ("F", "Їжа", state.feed_timer > 0),
            ("H", "Глад", state.pet_timer > 0),
            ("Q", "Вих", False),
        ]
        sep_str, join_sp = " ", ""
    else:
        ctrl_list = [
            ("Spc", "♪", state.sing_timer > 0),
            ("D", "Тнц", state.dancing),
            ("F", "Їжа", state.feed_timer > 0),
            ("H", "Глд", state.pet_timer > 0),
            ("Q", "Вих", False),
        ]
        sep_str, join_sp = " ", ""

    plain_parts = [f"[{k}]{join_sp}{lbl}" for k, lbl, _ in ctrl_list]
    ctrl_plain = sep_str.join(plain_parts)[:usable_w]

    if plain:
        footer_lines.append(ctrl_plain.center(usable_w))
    else:
        colored_parts = []
        vis_len = 0
        for i, (k, lbl, active) in enumerate(ctrl_list):
            if i > 0:
                vis_len += len(sep_str)
            if active and usable_w >= 54:
                colored_parts.append(f"{UI_KEY_ACTIVE} [{k}]{join_sp}{lbl} {RESET}")
                vis_len += len(f" [{k}]{join_sp}{lbl} ")
            elif active:
                colored_parts.append(f"{UI_KEY_ACTIVE}[{k}]{join_sp}{lbl}{RESET}")
                vis_len += len(f"[{k}]{join_sp}{lbl}")
            else:
                colored_parts.append(f"{UI_KEY}[{k}]{RESET}{join_sp}{UI_TEXT}{lbl}{RESET}")
                vis_len += len(f"[{k}]{join_sp}{lbl}")
        if vis_len > usable_w:
            colored_parts = [
                f"{UI_KEY_ACTIVE}[{k}]{RESET}{join_sp}{UI_TITLE}{lbl}{RESET}" if active
                else f"{UI_KEY}[{k}]{RESET}{join_sp}{UI_TEXT}{lbl}{RESET}"
                for k, lbl, active in ctrl_list
            ]
            vis_len = len(ctrl_plain)
        pad_l = max(0, (usable_w - vis_len) // 2)
        footer_lines.append((" " * pad_l) + sep_str.join(colored_parts))

    # --- 4. MAIN STAGE ---
    stage_h = max(1, term_h - len(out_lines) - len(footer_lines))
    stage_rows = render_stage_rows(state, usable_w, stage_h, compact=use_compact, plain=plain)

    all_rows = out_lines + stage_rows + footer_lines
    if len(all_rows) > term_h:
        all_rows = all_rows[:term_h]
    while len(all_rows) < term_h:
        all_rows.append(" " * usable_w)
    return all_rows


# ---------------------------------------------------------------------------
# Cross-Platform Non-Blocking Input & Flicker-Free Terminal Session
# ---------------------------------------------------------------------------

class TerminalSession:
    def __init__(self) -> None:
        self._orig_termios = None
        self._fd: Optional[int] = None
        self.resized = False

    def __enter__(self) -> "TerminalSession":
        _enable_windows_ansi()
        if not IS_WINDOWS and sys.stdin.isatty():
            self._fd = sys.stdin.fileno()
            self._orig_termios = termios.tcgetattr(self._fd)
            tty.setcbreak(self._fd)
            if hasattr(signal, "SIGWINCH"):
                signal.signal(signal.SIGWINCH, self._on_winch)
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[2J\x1b[H")
        sys.stdout.flush()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            sys.stdout.write("\x1b[0m\x1b[?25h\x1b[?1049l")
            sys.stdout.flush()
        except Exception:
            pass
        if not IS_WINDOWS and self._fd is not None and self._orig_termios is not None:
            try:
                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._orig_termios)
            except Exception:
                pass

    def _on_winch(self, signum, frame) -> None:
        self.resized = True

    def read_key(self, timeout: float) -> Optional[str]:
        if IS_WINDOWS:
            end = time.monotonic() + max(0.0, timeout)
            while True:
                if msvcrt.kbhit():
                    ch = msvcrt.getwch()
                    if ch in ("\x00", "\xe0"):
                        if msvcrt.kbhit():
                            msvcrt.getwch()
                        return None
                    return ch
                if time.monotonic() >= end:
                    return None
                time.sleep(min(0.01, max(0.0, end - time.monotonic())))
        else:
            if self._fd is None:
                time.sleep(max(0.0, timeout))
                return None
            rlist, _, _ = select.select([self._fd], [], [], max(0.0, timeout))
            if not rlist:
                return None
            raw = os.read(self._fd, 4)
            if not raw:
                return None
            if raw == b"\x1b":
                r2, _, _ = select.select([self._fd], [], [], 0.005)
                if r2:
                    os.read(self._fd, 8)
                    return None
                return "\x1b"
            try:
                return raw.decode("utf-8", errors="ignore")[:1]
            except Exception:
                return None


def write_frame_flicker_free(lines: Sequence[str], clear_first: bool = False) -> None:
    buf: List[str] = ["\x1b[?2026h"]
    if clear_first:
        buf.append("\x1b[2J")
    for idx, line in enumerate(lines, start=1):
        buf.append(f"\x1b[{idx};1H{line}\x1b[0m\x1b[K")
    buf.append("\x1b[?2026l")
    sys.stdout.write("".join(buf))
    sys.stdout.flush()


def map_key_action(ch: str) -> Optional[str]:
    if not ch:
        return None
    if ch == " ":
        return "sing"
    low = ch.lower()
    if low in ("d", "в"):
        return "dance"
    if low in ("f", "а"):
        return "feed"
    if low in ("h", "р"):
        return "pet"
    if low in ("q", "й", "\x03", "\x1b"):
        return "quit"
    return None


def run_interactive() -> None:
    state = TetoState()
    fps = 16.0
    frame_dt = 1.0 / fps

    with TerminalSession() as term:
        last_size = shutil.get_terminal_size(fallback=(80, 32))
        last_time = time.monotonic()
        need_clear = True

        while True:
            now = time.monotonic()
            dt = min(0.15, max(0.001, now - last_time))
            last_time = now

            size = shutil.get_terminal_size(fallback=(80, 32))
            if size != last_size or term.resized:
                last_size = size
                term.resized = False
                need_clear = True

            stage_w = max(20, size.columns - 1)
            stage_h = max(10, size.lines - 7)

            state.update(dt, stage_w, stage_h)
            lines = render_frame_lines(state, size.columns, size.lines, plain=False)
            write_frame_flicker_free(lines, clear_first=need_clear)
            need_clear = False

            deadline = now + frame_dt
            while True:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    break
                ch = term.read_key(min(rem, 0.03))
                if ch is None:
                    continue
                action = map_key_action(ch)
                if action == "quit":
                    return
                elif action == "sing":
                    state.trigger_sing(stage_w, stage_h)
                    break
                elif action == "dance":
                    state.trigger_dance(stage_w, stage_h)
                    break
                elif action == "feed":
                    state.trigger_feed(stage_w, stage_h)
                    break
                elif action == "pet":
                    state.trigger_pet(stage_w, stage_h)
                    break


def render_snapshot(mode: str, width: int, height: int, plain: bool = False) -> List[str]:
    random.seed(42)
    state = TetoState()
    stage_w = max(20, width - 1)
    stage_h = max(10, height - 7)
    for _ in range(8):
        state._spawn_ambient_particle(stage_w, stage_h)

    if mode == "idle":
        state.t = 0.2
    elif mode == "breathe":
        state.t = 0.65
    elif mode == "blink":
        state.t = 0.2
        state.blink_timer = 0.1
    elif mode == "sing_diva":
        state.trigger_sing(stage_w, stage_h)
        state.t = 0.1
    elif mode == "sing_mic":
        state.trigger_sing(stage_w, stage_h)
        state.t = 0.85
    elif mode == "dance_0":
        state.trigger_dance(stage_w, stage_h)
        state.t = 0.05
    elif mode == "dance_1":
        state.trigger_dance(stage_w, stage_h)
        state.t = 0.28
    elif mode == "dance_2":
        state.trigger_dance(stage_w, stage_h)
        state.t = 0.50
    elif mode == "dance_3":
        state.trigger_dance(stage_w, stage_h)
        state.t = 0.72
    elif mode == "feed":
        state.trigger_feed(stage_w, stage_h)
        state.t = 0.2
    elif mode == "feed_bite":
        state.trigger_feed(stage_w, stage_h)
        state.feed_timer = 1.6
        state.t = 0.5
    elif mode == "pet":
        state.trigger_pet(stage_w, stage_h)
        state.t = 0.3
    elif mode == "hungry":
        state.satiety = 12.0
        state.mood = 28.0
        state.say("hungry", LINES_IDLE_HUNGRY, 5.5)
        state.t = 0.2

    return render_frame_lines(state, width, height, plain=plain)


def main() -> None:
    parser = argparse.ArgumentParser(description="Інтерактивний ANSI-арт Касане Тето у терміналі.")
    parser.add_argument(
        "--snapshot",
        choices=[
            "idle", "breathe", "blink", "sing_diva", "sing_mic",
            "dance_0", "dance_1", "dance_2", "dance_3",
            "feed", "feed_bite", "pet", "hungry",
        ],
        help="Вивести один кадр для перевірки та вийти.",
    )
    parser.add_argument("--width", type=int, default=80, help="Ширина для --snapshot.")
    parser.add_argument("--height", type=int, default=33, help="Висота для --snapshot.")
    parser.add_argument("--plain", action="store_true", help="Без ANSI-кольорів.")
    args = parser.parse_args()

    if args.snapshot:
        _enable_windows_ansi()
        lines = render_snapshot(args.snapshot, args.width, args.height, plain=args.plain)
        sys.stdout.write("\n".join(lines) + "\n")
        return

    try:
        run_interactive()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
