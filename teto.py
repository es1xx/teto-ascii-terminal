#!/usr/bin/env python3
"""
Інтерактивний ASCII-арт у терміналі: оригінальна співачка Касане Тето (UTAU).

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
    """Enable VT100/ANSI escape sequences and UTF-8 output on Windows."""
    if not IS_WINDOWS:
        return
    try:
        kernel32 = ctypes.windll.kernel32
        # Enable VIRTUAL_TERMINAL_PROCESSING on stdout (-11)
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_ulong()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        # Set UTF-8 console output code page
        kernel32.SetConsoleOutputCP(65001)
    except Exception:
        pass
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# ANSI 256-Color Palette (matched to classic UTAU Kasane Teto from reference)
# ---------------------------------------------------------------------------

RESET = "\x1b[0m"
BOLD = "\x1b[1m"

# 1-char color keys used in parallel sprite color-maps
PALETTE: Dict[str, str] = {
    " ": "",
    "R": "\x1b[38;5;204m",        # Bright coral-crimson hair / twin drills
    "r": "\x1b[38;5;168m",        # Deeper crimson hair shadow / spiral grooves
    "a": "\x1b[1;38;5;211m",      # Bright pink-coral ahoge highlight
    "m": "\x1b[1;38;5;170m",      # Magenta-purple headset earcups
    "p": "\x1b[1;38;5;211m",      # Pink uniform trim, placket, cuffs, skirt hem, belt
    "s": "\x1b[38;5;223m",        # Warm peach skin (face, neck, shoulders, hands, thighs)
    "e": "\x1b[1;38;5;197m",      # Expressive crimson-red anime eyes
    "k": "\x1b[38;5;248m",        # Crisp silver-dark eye frames / lashes
    "b": "\x1b[1;38;5;210m",      # Rosy cheek blush
    "u": "\x1b[38;5;67m",         # Classic slate-blue UTAU uniform
    "U": "\x1b[38;5;109m",        # Lighter slate-blue uniform highlight / pleats
    "d": "\x1b[38;5;242m",        # Dark charcoal thigh-highs / boots (readable on black)
    "D": "\x1b[38;5;248m",        # Boot shine highlight
    "g": "\x1b[1;38;5;221m",      # Golden French baguette
    "G": "\x1b[38;5;172m",        # Baguette crust score marks
    "w": "\x1b[1;38;5;255m",      # Crisp white / mic head / highlights
    "c": "\x1b[1;38;5;117m",      # Cyan stage / mic accent
    "y": "\x1b[1;38;5;227m",      # Gold notes / sparkles
    "h": "\x1b[1;38;5;204m",      # Pink-red hearts
    "v": "\x1b[38;5;141m",        # Soft lavender accent
    "x": "\x1b[38;5;245m",        # Muted gray (mic stand / subtle UI)
}

UI_BORDER = "\x1b[38;5;211m"
UI_BORDER_DIM = "\x1b[38;5;67m"
UI_TITLE = "\x1b[1;38;5;204m"
UI_SUBTITLE = "\x1b[38;5;117m"
UI_TEXT = "\x1b[38;5;255m"
UI_MUTED = "\x1b[38;5;246m"
UI_KEY = "\x1b[1;38;5;227m"
UI_KEY_ACTIVE = "\x1b[1;38;5;232;48;5;211m"
UI_BUBBLE_BORDER = "\x1b[38;5;176m"
UI_BUBBLE_TEXT = "\x1b[1;38;5;255m"
UI_BAR_FULL = "\x1b[38;5;204m"
UI_BAR_GOOD = "\x1b[38;5;114m"
UI_BAR_WARN = "\x1b[38;5;221m"
UI_BAR_LOW = "\x1b[38;5;203m"
UI_BAR_EMPTY = "\x1b[38;5;238m"
UI_STAGE_1 = "\x1b[38;5;67m"
UI_STAGE_2 = "\x1b[38;5;211m"
UI_STAGE_3 = "\x1b[38;5;117m"


# ---------------------------------------------------------------------------
# Sprite Canvas (2D char + color-key buffer for clean, zero-glitch compositing)
# ---------------------------------------------------------------------------

class Canvas:
    """2D character + color-key buffer ensuring exact alignment and zero ANSI bleed."""

    def __init__(self, width: int, height: int) -> None:
        self.width = max(1, width)
        self.height = max(1, height)
        self.chars: List[List[str]] = [[" "] * self.width for _ in range(self.height)]
        self.colors: List[List[str]] = [[" "] * self.width for _ in range(self.height)]

    def put(self, x: int, y: int, ch: str, color_key: str = "w") -> None:
        if 0 <= x < self.width and 0 <= y < self.height and len(ch) == 1:
            self.chars[y][x] = ch
            self.colors[y][x] = color_key

    def blit(
        self,
        x: int,
        y: int,
        art_rows: Sequence[str],
        col_rows: Sequence[str],
        transparent: str = " ",
    ) -> None:
        """Overlay an art+color sprite onto the canvas, skipping transparent cells."""
        for dy, (arow, crow) in enumerate(zip(art_rows, col_rows)):
            ty = y + dy
            if not (0 <= ty < self.height):
                continue
            for dx, (ch, ck) in enumerate(zip(arow, crow)):
                tx = x + dx
                if not (0 <= tx < self.width):
                    continue
                if ch == transparent and ck == " ":
                    continue
                self.chars[ty][tx] = ch
                self.colors[ty][tx] = ck

    def render_ansi_rows(self) -> List[str]:
        """Convert each canvas row into a compact ANSI string."""
        out: List[str] = []
        for y in range(self.height):
            parts: List[str] = []
            cur_code = ""
            row_chars = self.chars[y]
            row_cols = self.colors[y]
            for x in range(self.width):
                ch = row_chars[x]
                ck = row_cols[x]
                code = PALETTE.get(ck, "") if ch != " " else ""
                if code != cur_code:
                    if code == "":
                        parts.append(RESET)
                    else:
                        if cur_code:
                            parts.append(RESET)
                        parts.append(code)
                    cur_code = code
                parts.append(ch)
            if cur_code:
                parts.append(RESET)
            out.append("".join(parts))
        return out

    def render_plain_rows(self) -> List[str]:
        """Return plain uncolored rows for geometry verification."""
        return ["".join(row) for row in self.chars]


# ---------------------------------------------------------------------------
# Kasane Teto Full-Body & Compact ASCII Sprites (width=43 / width=31)
# Every row is validated to exact width with parallel color map!
# ---------------------------------------------------------------------------

FULL_W = 43
FULL_H = 24
COMPACT_W = 31
COMPACT_H = 14


def _make_sprite(pairs: Sequence[Tuple[str, str]], width: int) -> Tuple[List[str], List[str]]:
    """Validate and pad/check (art, color) row pairs to exact width."""
    arts: List[str] = []
    cols: List[str] = []
    for i, (a, c) in enumerate(pairs):
        if len(a) != len(c):
            raise ValueError(f"Sprite row {i} art/color length mismatch: {len(a)} != {len(c)}")
        if len(a) > width:
            raise ValueError(f"Sprite row {i} exceeds width {width}: {len(a)}")
        pad = width - len(a)
        arts.append(a + " " * pad)
        cols.append(c + " " * pad)
    return arts, cols


def _build_full_head(
    ahoge_phase: int,
    drill_sway: int,
    eye_mode: str,
    mouth_mode: str,
    blush: bool,
    mic_glow: bool,
) -> Tuple[List[str], List[str]]:
    """
    Build rows 0..10 (11 rows, width 43, exact center = col 21) of Teto's head:
    iconic ahoge, 3D spiral twin drills, magenta headset + mic, and expressive face.
    Structure per row: left(13: cols 0..12) + mid(17: cols 13..29) + right(13: cols 30..42) = 43.
    """
    # Ahoge curl (rows 0..1, centered around col 21)
    if ahoge_phase == 0:
        r0 = ("                     .-.                   ",
              "                     aaa                   ")
        r1 = ("                    /  '                   ",
              "                    a  a                   ")
    elif ahoge_phase == 1:
        r0 = ("                   .-.                     ",
              "                   aaa                     ")
        r1 = ("                   '  \\                    ",
              "                   a  a                    ")
    else:  # happy bounce
        r0 = ("                    .-'.                   ",
              "                    aaaa                   ")
        r1 = ("                    \\  '                   ",
              "                    a  a                   ")

    # Twin drill lower tips (rows 8..10): exact 13 chars left, exact 13 chars right, mirror-symmetric!
    if drill_sway < 0:
        # Sway gently left
        d8_l, d8_lc = "     `=====/ ", "     rRRRRRr "
        d9_l, d9_lc = "       \\~~/  ", "       rRRr  "
        d10_l, d10_lc = "        \\/   ", "        RR   "
        d8_r, d8_rc = "\\====='      ", "rRRRRRr      "
        d9_r, d9_rc = " \\~~/        ", " rRRr        "
        d10_r, d10_rc = "  \\/         ", "  RR         "
    elif drill_sway > 0:
        # Sway gently right
        d8_l, d8_lc = "      `=====/", "      rRRRRRr"
        d9_l, d9_lc = "        \\~~/ ", "        rRRr "
        d10_l, d10_lc = "         \\/  ", "         RR  "
        d8_r, d8_rc = " \\====='     ", " rRRRRRr     "
        d9_r, d9_rc = "  \\~~/       ", "  rRRr       "
        d10_r, d10_rc = "   \\/        ", "   RR        "
    else:
        # Perfect mirror symmetry around col 21
        d8_l, d8_lc = "      `====/ ", "      rRRRRr "
        d9_l, d9_lc = "       \\~~/  ", "       rRRr  "
        d10_l, d10_lc = "        \\/   ", "        RR   "
        d8_r, d8_rc = " \\===='      ", " rRRRRr      "
        d9_r, d9_rc = "  \\~~/       ", "  rRRr       "
        d10_r, d10_rc = "   \\/        ", "   RR        "

    # Eyes inside 11-char face box (cols 16..26, center = 21)
    eye_map: Dict[str, Tuple[str, str]] = {
        "open":    (" (o)   (o) ", " kek   kek "),
        "blink":   (" ---   --- ", " kkk   kkk "),
        "happy":   (" /^\\   /^\\ ", " eee   eee "),
        "excited": (" (*)   (*) ", " key   key "),
        "wink":    (" (o)   /^\\ ", " kek   eee "),
        "shy":     (" > <   > < ", " e e   e e "),
        "pet":     ("  ^     ^  ", "  e     e  "),
        "sad":     (" (;)   (;) ", " kck   kck "),
        "hungry":  (" (T)   (T) ", " kck   kck "),
    }
    eye_art, eye_col = eye_map.get(eye_mode, eye_map["open"])

    # Mouth + cheeks inside 11-char face box (cols 16..26, center = 21)
    mouth_map: Dict[str, Tuple[str, str]] = {
        "smile":   ("    \\_/    ", "    ppp    "),
        "cute":    ("     w     ", "     p     "),
        "sing_O":  ("    (O)    ", "    ppp    "),
        "sing_o":  ("    (o)    ", "    ppp    "),
        "sing_D":  ("    \\D/    ", "    ppp    "),
        "eat_1":   ("    (o)    ", "    ppp    "),
        "eat_2":   ("    ~w~    ", "    ppp    "),
        "pout":    ("    ._.    ", "    ppp    "),
        "sad":     ("    _-_    ", "    ppp    "),
        "happy":   ("    \\v/    ", "    ppp    "),
    }
    m_art, m_col = mouth_map.get(mouth_mode, mouth_map["smile"])
    if blush:
        ma = list(m_art)
        mc = list(m_col)
        ma[1], ma[2] = "/", "/"
        mc[1], mc[2] = "b", "b"
        ma[8], ma[9] = "\\", "\\"
        mc[8], mc[9] = "b", "b"
        m_art = "".join(ma)
        m_col = "".join(mc)

    mic_c = "c" if mic_glow else "p"

    # Alternating spiral ridges (= bright coral R, ~ crimson shadow r) for iconic twin drills
    r2 = (
        "     .-----. " + "  _.--^---^--._  " + " .-----.     ",
        "     rRRRRRr " + "  rRRRRRRRRRRRr  " + " rRRRRRr     ",
    )
    r3 = (
        "   /`~~~~~~~\\" + " /  /  /_\\  \\  \\ " + "/~~~~~~~`\\   ",
        "   rRRRRrrrrr" + " r  R  RrR  R  r " + "rrrrrRRRRr   ",
    )
    r4 = (
        "  (==========" + "\\/  /| / \\ |\\  \\/" + "==========)  ",
        "  rRRRRRRRRRR" + "rr  RR R R RR  rr" + "RRRRRRRRRRr  ",
    )
    r5 = (
        "   \\~~~~~~~~~" + "(| |/  \\_/  \\| |)" + "~~~~~~~~~/   ",
        "   rrrrrrrrrr" + "rr Rr  rRr  rR rr" + "rrrrrrrrrr   ",
    )
    r6 = (
        "    \\========" + "(O|" + eye_art + "|O)" + "========/    ",
        "    rRRRRRRRR" + "mmR" + eye_col + "Rmm" + "RRRRRRRRr    ",
    )
    r7 = (
        "     \\~~~~~~~" + "(O|" + m_art + "|O)" + "~~~~~~~/     ",
        "     rrrrrrrr" + "mmR" + m_col + "Rmm" + "rrrrrrrr     ",
    )
    r8 = (
        d8_l + " ~o\\  `---'  /   " + d8_r,
        d8_lc + f" {mic_c}{mic_c}s  sssss  s   " + d8_rc,
    )
    r9 = (
        d9_l + "       | |       " + d9_r,
        d9_lc + "       s s       " + d9_rc,
    )
    r10 = (
        d10_l + "     ._| |_.     " + d10_r,
        d10_lc + "     pps spp     " + d10_rc,
    )

    return _make_sprite([r0, r1, r2, r3, r4, r5, r6, r7, r8, r9, r10], FULL_W)


def _build_full_body(
    pose: str,
    breathe: int,
    eat_stage: int,
) -> Tuple[List[str], List[str]]:
    """
    Build rows 11..23 (13 rows, width 43, EXACT center = col 21!) of Teto's UTAU uniform:
    collar (v at col 21), bare shoulders, sleeveless slate-blue top with pink vertical placket
    (o at col 21) & chest pockets, detached sleeves with pink cuffs, pleated skirt with pink hem
    & hanging right-side strap, and black thigh-high boots with pink top bands & soles.
    """
    # Exact column alignment reference (center = 21):
    # 0         1         2         3         4
    # 0123456789012345678901234567890123456789012
    #                      ^ (col 21 = exact center)
    # Collar R11: cols 15..27 -> ".-'\ \v/ /`-." (13 chars, v at 21!)
    # Torso  R12: cols 17..25 -> "|[.]o[.]|" or "| [.]o[.] |" cols 16..26 (o at 21!)
    # Skirt  R19: cols 14..28 -> "/===|=|=|=|=|===\" (17 chars? cols 13..29 -> center 21!)
    # Legs   R20: cols 17..19 "| |" & cols 23..25 "| |" (gap 20..22 centered at 21!)

    if pose == "idle":
        if breathe == 0:
            pairs = [
                ("               .-'\\ \\v/ /`-.               ",
                 "               sssp upu psss               "),
                ("             /  | [.]o[.] |  \\             ",
                 "             s  u upupupu u  s             "),
                ("            /===|  ||o||  |===\\            ",
                 "            upppu  uupuu  upppu            "),
                ("           /   ||  ||o||  ||   \\           ",
                 "           u   Uu  uupuu  uU   u           "),
                ("          /   / |  ||o||  | \\   \\          ",
                 "          u   U u  uupuu  u U   u          "),
                ("         /===/  |__||o||__|  \\===\\         ",
                 "         upppu  uuuupppuuuu  upppu         "),
                ("         `--'  / | | | | | \\  `--'         ",
                 "         ssss  u U u U u U u  ssss         "),
                ("              /  | | | | |  \\              ",
                 "              u  U u U u U  u              "),
                ("             /===|=|=|=|=|===\\             ",
                 "             upppUpUpUpUpUpppu             "),
                ("                 | |   | |   \\             ",
                 "                 s s   s s    p            "),
                ("                 |=|   |=|    \\            ",
                 "                 ppp   ppp     p           "),
                ("                 |#|   |#|     '           ",
                 "                 dDd   dDd     p           "),
                ("                _|#|   |#|_                ",
                 "                pdDd   dDdp                "),
            ]
        else:
            # Subtle inhale: centered on exact col 21, arms gently tucked in
            pairs = [
                ("               .-'\\ \\v/ /`-.               ",
                 "               sssp upu psss               "),
                ("             |  | [.]o[.] |  |             ",
                 "             s  u upupupu u  s             "),
                ("            /===|  ||o||  |===\\            ",
                 "            upppu  uupuu  upppu            "),
                ("           /   ||  ||o||  ||   \\           ",
                 "           u   Uu  uupuu  uU   u           "),
                ("           |  / |  ||o||  | \\  |           ",
                 "           u  U u  uupuu  u U  u           "),
                ("          /==/  |__||o||__|  \\==\\          ",
                 "          uppu  uuuupppuuuu  uppu          "),
                ("          `-'  / | | | | | \\  `-'          ",
                 "          sss  u U u U u U u  sss          "),
                ("              /  | | | | |  \\              ",
                 "              u  U u U u U  u              "),
                ("             /===|=|=|=|=|===\\             ",
                 "             upppUpUpUpUpUpppu             "),
                ("                 | |   | |   \\             ",
                 "                 s s   s s    p            "),
                ("                 |=|   |=|    \\            ",
                 "                 ppp   ppp     p           "),
                ("                 |#|   |#|     '           ",
                 "                 dDd   dDd     p           "),
                ("                _|#|   |#|_                ",
                 "                pdDd   dDdp                "),
            ]

    elif pose == "sing_diva":
        # Photo 1 iconic pose: graceful raised arm with index finger pointing up!
        pairs = [
                ("               .-'\\ \\v/ /`-.      |        ",
                 "               sssp upu psss      s        "),
                ("             /  | [.]o[.] |  \\   `|'       ",
                 "             s  u upupupu u  s   sss       "),
                ("            /===|  ||o||  |===\\ /==/       ",
                 "            upppu  uupuu  upppu uppu       "),
                ("           /   ||  ||o||  ||   V  /        ",
                 "           u   Uu  uupuu  uU   u u         "),
                ("          /   / |  ||o||  | \\____/         ",
                 "          u   U u  uupuu  u  uuuu          "),
                ("         /===/  |__||o||__|                ",
                 "         upppu  uuuupppuuuu                "),
                ("         `--'  / | | | | | \\               ",
                 "         ssss  u U u U u U u               "),
                ("              /  | | | | |  \\              ",
                 "              u  U u U u U  u              "),
                ("             /===|=|=|=|=|===\\             ",
                 "             upppUpUpUpUpUpppu             "),
                ("                 | |   | |   \\             ",
                 "                 s s   s s    p            "),
                ("                 |=|   |=|    \\            ",
                 "                 ppp   ppp     p           "),
                ("                 |#|   |#|     '           ",
                 "                 dDd   dDd     p           "),
                ("                _|#|   |#|_                ",
                 "                pdDd   dDdp                "),
        ]

    elif pose == "sing_mic":
        # Holding a shiny handheld microphone near mouth, other arm out gracefully
        pairs = [
                ("         (O)   .-'\\ \\v/ /`-.               ",
                 "         wcw   sssp upu psss               "),
                ("          \\  /  | [.]o[.] |  \\             ",
                 "          x  s  u upupupu u  s             "),
                ("          /==\\  |  ||o||  |===\\            ",
                 "          uppu  u  uupuu  upppu            "),
                ("          \\   \\_|  ||o||  ||   \\           ",
                 "          u   Uuu  uupuu  uU   u           "),
                ("           \\____|  ||o||  | \\   \\          ",
                 "           uuuuuu  uupuu  u U   u          "),
                ("                |__||o||__|  \\===\\         ",
                 "                uuuupppuuuu  upppu         "),
                ("               / | | | | | \\  `--'         ",
                 "               u U u U u U u  ssss         "),
                ("              /  | | | | |  \\              ",
                 "              u  U u U u U  u              "),
                ("             /===|=|=|=|=|===\\             ",
                 "             upppUpUpUpUpUpppu             "),
                ("                 | |   | |   \\             ",
                 "                 s s   s s    p            "),
                ("                 |=|   |=|    \\            ",
                 "                 ppp   ppp     p           "),
                ("                 |#|   |#|     '           ",
                 "                 dDd   dDd     p           "),
                ("                _|#|   |#|_                ",
                 "                pdDd   dDdp                "),
        ]

    elif pose == "dance_0":
        # Dance left: left arm raised high, right arm angled out, skirt flared, right boot hopped!
        pairs = [
                ("       \\o/     .-'\\ \\v/ /`-.               ",
                 "       ysy     sssp upu psss               "),
                ("        \\===\\/  | [.]o[.] |  \\             ",
                 "        upppus  u upupupu u  s             "),
                ("         \\   \\  |  ||o||  |===\\            ",
                 "         u   U  u  uupuu  upppu            "),
                ("          \\___\\_|  ||o||  ||   \\           ",
                 "          uuuuuuu  uupuu  uU   u           "),
                ("                |  ||o||  | \\===\\          ",
                 "                u  uupuu  u upppu          "),
                ("                |__||o||__|  `--'          ",
                 "                uuuupppuuuu  ssss          "),
                ("               / | | | | | \\               ",
                 "               u U u U u U u               "),
                ("             /   | | | | |   \\             ",
                 "             u   U u U u U   u             "),
                ("            /====|=|=|=|=|====\\            ",
                 "            uppppUpUpUpUpUppppu            "),
                ("                 | |    \\ \\   \\            ",
                 "                 s s     s s   p           "),
                ("                 |=|     \\=\\   \\           ",
                 "                 ppp      ppp   p          "),
                ("                 |#|      \\#\\   '          ",
                 "                 dDd       dDd  p          "),
                ("                _|#|       `--'            ",
                 "                pdDd       pppp            "),
        ]

    elif pose == "dance_1":
        # Photo 2 inspired cute clapping / cheering pose at chest!
        pairs = [
                ("               .-'\\ \\v/ /`-.               ",
                 "               sssp upu psss               "),
                ("             /  | [.]o[.] |  \\             ",
                 "             s  u upupupu u  s             "),
                ("            /===|  \\o/o\\  |===\\            ",
                 "            upppu  sspss  upppu            "),
                ("            \\   \\==\\   /==/   /            ",
                 "            u   Uppu   uppU   u            "),
                ("             \\_____| o |_____/             ",
                 "             uuuuuuu p uuuuuuu             "),
                ("                |__||o||__|                ",
                 "                uuuupppuuuu                "),
                ("               / | | | | | \\               ",
                 "               u U u U u U u               "),
                ("              /  | | | | |  \\              ",
                 "              u  U u U u U  u              "),
                ("             /===|=|=|=|=|===\\             ",
                 "             upppUpUpUpUpUpppu             "),
                ("                 | |   | |   \\             ",
                 "                 s s   s s    p            "),
                ("                 |=|   |=|    \\            ",
                 "                 ppp   ppp     p           "),
                ("                 |#|   |#|     '           ",
                 "                 dDd   dDd     p           "),
                ("                _|#|   |#|_                ",
                 "                pdDd   dDdp                "),
        ]

    elif pose == "dance_2":
        # Dance right: mirror of dance_0 — right arm high, left arm out, left boot hopped!
        pairs = [
                ("               .-'\\ \\v/ /`-.     \\o/       ",
                 "               sssp upu psss      ysy      "),
                ("             /  | [.]o[.] |  \\/===/        ",
                 "             s  u upupupu u  supppu        "),
                ("            /===|  ||o||  |  /   /         ",
                 "            upppu  uupuu  u  U   u         "),
                ("           /   ||  ||o||  |_/___/          ",
                 "           u   Uu  uupuu  uuuuuuu          "),
                ("          /===/ |  ||o||  |                ",
                 "          upppu u  uupuu  u                "),
                ("          `--'  |__||o||__|                ",
                 "          ssss  uuuupppuuuu                "),
                ("               / | | | | | \\               ",
                 "               u U u U u U u               "),
                ("             /   | | | | |   \\             ",
                 "             u   U u U u U   u             "),
                ("            /====|=|=|=|=|====\\            ",
                 "            uppppUpUpUpUpUppppu            "),
                ("                / /    | |    \\            ",
                 "                s s    s s     p           "),
                ("               /=/     |=|     \\           ",
                 "               ppp     ppp      p          "),
                ("              /#/      |#|      '          ",
                 "              dDd      dDd      p          "),
                ("              `--'     |#|_                ",
                 "              pppp     dDdp                "),
        ]

    elif pose == "dance_3":
        # Double arms raised diva star pose!
        pairs = [
                ("        \\*/    .-'\\ \\v/ /`-.    \\*/        ",
                 "        ysy    sssp upu psss     ysy       "),
                ("         \\==\\/  | [.]o[.] |  \\/==/         ",
                 "         uppus  u upupupu u  suppu         "),
                ("          \\  \\  |  ||o||  |  /  /          ",
                 "          u  U  u  uupuu  u  U  u          "),
                ("           \\__\\_|  ||o||  |_/__/           ",
                 "           uuuuuu  uupuu  uuuuuu           "),
                ("                |  ||o||  |                ",
                 "                u  uupuu  u                "),
                ("                |__||o||__|                ",
                 "                uuuupppuuuu                "),
                ("               / | | | | | \\               ",
                 "               u U u U u U u               "),
                ("              /  | | | | |  \\              ",
                 "              u  U u U u U  u              "),
                ("             /===|=|=|=|=|===\\             ",
                 "             upppUpUpUpUpUpppu             "),
                ("                 | |   | |   \\             ",
                 "                 s s   s s    p            "),
                ("                 |=|   |=|    \\            ",
                 "                 ppp   ppp     p           "),
                ("                 |#|   |#|     '           ",
                 "                 dDd   dDd     p           "),
                ("                _|#|   |#|_                ",
                 "                pdDd   dDdp                "),
        ]

    elif pose == "feed":
        # Holding a crispy golden French baguette centered on col 21!
        if eat_stage == 0:
            b13_a = "(///=====///)"
            b13_c = "gGGGgggggGGGg"
        elif eat_stage == 1:
            b13_a = " * (//===/)  "
            b13_c = " y gGGgggGg  "
        else:
            b13_a = "  . (===) *  "
            b13_c = "  y gGggG y  "
        pairs = [
                ("               .-'\\ \\v/ /`-.               ",
                 "               sssp upu psss               "),
                ("             /  | [.]o[.] |  \\             ",
                 "             s  u upupupu u  s             "),
                ("            /==" + b13_a + "==\\            ",
                 "            upp" + b13_c + "ppu            "),
                ("            \\   \\==\\   /==/   /            ",
                 "            u   Uppu   uppU   u            "),
                ("             \\_____| o |_____/             ",
                 "             uuuuuuu p uuuuuuu             "),
                ("                |__||o||__|                ",
                 "                uuuupppuuuu                "),
                ("               / | | | | | \\               ",
                 "               u U u U u U u               "),
                ("              /  | | | | |  \\              ",
                 "              u  U u U u U  u              "),
                ("             /===|=|=|=|=|===\\             ",
                 "             upppUpUpUpUpUpppu             "),
                ("                 | |   | |   \\             ",
                 "                 s s   s s    p            "),
                ("                 |=|   |=|    \\            ",
                 "                 ppp   ppp     p           "),
                ("                 |#|   |#|     '           ",
                 "                 dDd   dDd     p           "),
                ("                _|#|   |#|_                ",
                 "                pdDd   dDdp                "),
        ]

    else:  # "pet"
        # Shy happy clasped hands centered cleanly at col 21!
        pairs = [
                ("               .-'\\ \\v/ /`-.               ",
                 "               sssp upu psss               "),
                ("             /  | [.]o[.] |  \\             ",
                 "             s  u upupupu u  s             "),
                ("            /===|  \\   /  |===\\            ",
                 "            upppu  s   s  upppu            "),
                ("            \\   \\===(o)===/   /            ",
                 "            u   UpppssspppU   u            "),
                ("             \\_____| o |_____/             ",
                 "             uuuuuuu p uuuuuuu             "),
                ("                |__||o||__|                ",
                 "                uuuupppuuuu                "),
                ("               / | | | | | \\               ",
                 "               u U u U u U u               "),
                ("              /  | | | | |  \\              ",
                 "              u  U u U u U  u              "),
                ("             /===|=|=|=|=|===\\             ",
                 "             upppUpUpUpUpUpppu             "),
                ("                 | |   | |   \\             ",
                 "                 s s   s s    p            "),
                ("                 |=|   |=|    \\            ",
                 "                 ppp   ppp     p           "),
                ("                 |#|   |#|     '           ",
                 "                 dDd   dDd     p           "),
                ("                _|#|   |#|_                ",
                 "                pdDd   dDdp                "),
        ]

    return _make_sprite(pairs, FULL_W)


def _build_compact_teto(
    ahoge_phase: int,
    eye_mode: str,
    mouth_mode: str,
    blush: bool,
    pose: str,
    eat_stage: int,
) -> Tuple[List[str], List[str]]:
    """
    Compact 31x14 bust/chibi Teto for narrow or short terminals (< 54 cols or < 31 rows).
    EXACT center = col 15 (0..30) on every single row!
    """
    eye_map: Dict[str, Tuple[str, str]] = {
        "open":    (" o   o ", " e   e "),
        "blink":   (" -   - ", " k   k "),
        "happy":   (" ^   ^ ", " e   e "),
        "excited": (" *   * ", " y   y "),
        "wink":    (" o   ^ ", " e   e "),
        "shy":     (" >   < ", " e   e "),
        "pet":     (" ^   ^ ", " e   e "),
        "sad":     (" ;   ; ", " c   c "),
        "hungry":  (" T   T ", " c   c "),
    }
    e_a, e_c = eye_map.get(eye_mode, eye_map["open"])

    m_map: Dict[str, Tuple[str, str]] = {
        "smile":  ("  \\_/  ", "  ppp  "),
        "cute":   ("   w   ", "   p   "),
        "sing_O": ("  (O)  ", "  ppp  "),
        "sing_o": ("  (o)  ", "  ppp  "),
        "sing_D": ("  \\D/  ", "  ppp  "),
        "eat_1":  ("  (o)  ", "  ppp  "),
        "eat_2":  ("  ~w~  ", "  ppp  "),
        "pout":   ("  ._.  ", "  ppp  "),
        "sad":    ("  _-_  ", "  ppp  "),
        "happy":  ("  \\v/  ", "  ppp  "),
    }
    m_a, m_c = m_map.get(mouth_mode, m_map["smile"])
    if blush:
        ma = list(m_a)
        mc = list(m_c)
        ma[0], ma[6] = "/", "\\"
        mc[0], mc[6] = "b", "b"
        m_a = "".join(ma)
        m_c = "".join(mc)

    # Left(9: cols 0..8) + Mid(13: cols 9..21) + Right(9: cols 22..30) = 31 (center = 15)
    head_pairs = [
        ("               .-.             ",
         "               aaa             ") if ahoge_phase == 0 else
        ("             .-.               ",
         "             aaa               "),
        ("   .----." + "  _.--^--._  " + ".----.   ",
         "   rRRRRr" + "  rRRRRRRRr  " + "rRRRRr   "),
        (" /`~~~~~~" + "\\/ / /_\\ \\ \\/" + "~~~~~~`\\ ",
         " rRRRRrrr" + "rr R RrR R rr" + "rrrRRRRr "),
        ("(========" + "(| /  v  \\ |)" + "========)",
         "rRRRRRRRR" + "rr R  r  R rr" + "RRRRRRRRr"),
        (" \\~~~~~~~" + "(O|" + e_a + "|O)" + "~~~~~~~/ ",
         " rrrrrrrr" + "mmR" + e_c + "Rmm" + "rrrrrrrr "),
        ("  \\======" + "(O|" + m_a + "|O)" + "======/  ",
         "  rRRRRRR" + "mmR" + m_c + "Rmm" + "RRRRRRr  "),
        ("   `~~~~/" + " ~o\\ `-' /   " + "\\~~~~'   ",
         "   rrrrrr" + " pps sss s   " + "rrrrrr   "),
        ("     \\=/ " + "    _|_|_    " + " \\=/     ",
         "     rRr " + "    pspsp    " + " rRr     "),
    ]

    # Exact column reference for compact body (width 31, center = col 15):
    # 0         1         2         3
    # 0123456789012345678901234567890
    #                ^ (col 15 = center)
    if pose == "feed":
        if eat_stage == 0:
            b9, bc9 = "(//===//)", "gGGgggGGg"
        elif eat_stage == 1:
            b9, bc9 = " *(/==/) ", " ygGggGg "
        else:
            b9, bc9 = " .(===)* ", " ygGggGy "
        body_pairs = [
            ("      \\/   .-'\\v/`-.   \\/      ",
             "      RR   ssspupsss   RR      "),
            ("          / | [o] | \\          ",
             "          s u upu u s          "),
            ("        /==" + b9 + "==\\        ",
             "        upp" + bc9 + "ppu        "),
            ("          \\__| o |__/          ",
             "          uuuu p uuuu          "),
            ("           / | | | \\           ",
             "           u U u U u           "),
            ("          /==|=|=|==\\          ",
             "          uppppUppppu          "),
        ]
    elif pose in ("dance_0", "sing_diva"):
        body_pairs = [
            ("     \\*/   .-'\\v/`-.   \\/      ",
             "     ysy   ssspupsss   RR      "),
            ("      \\==\\/ | [o] | \\          ",
             "      uppus u upu u s          "),
            ("       \\___\\| |o| |==\\         ",
             "       uuuuuu upu uppu         "),
            ("            |_|o|_| \\_\\        ",
             "            uupppuu  ss        "),
            ("           / | | | \\           ",
             "           u U u U u           "),
            ("          /==|=|=|==\\          ",
             "          uppppUppppu          "),
        ]
    elif pose in ("dance_2", "dance_3"):
        body_pairs = [
            ("      \\/   .-'\\v/`-.   \\*/     ",
             "      RR   ssspupsss   ysy     "),
            ("          / | [o] | \\/==/      ",
             "          s u upu u suppu      "),
            ("         /==| |o| |/___/       ",
             "         uppu upu uuuuuu       "),
            ("        /_/ |_|o|_|            ",
             "        ss  uupppuu            "),
            ("           / | | | \\           ",
             "           u U u U u           "),
            ("          /==|=|=|==\\          ",
             "          uppppUppppu          "),
        ]
    else:
        body_pairs = [
            ("      \\/   .-'\\v/`-.   \\/      ",
             "      RR   ssspupsss   RR      "),
            ("          / | [o] | \\          ",
             "          s u upu u s          "),
            ("         /==| |o| |==\\         ",
             "         uppu upu uppu         "),
            ("        /  /|_|o|_|\\  \\        ",
             "        u  UuupppuuU  u        "),
            ("        `-'/ | | | \\`-'        ",
             "        sssu U u U usss        "),
            ("          /==|=|=|==\\          ",
             "          uppppUppppu          "),
        ]

    return _make_sprite(head_pairs + body_pairs, COMPACT_W)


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
# Floating Particles (Musical Notes, Hearts, Crumbs, Stars)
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


# ---------------------------------------------------------------------------
# Teto Application State
# ---------------------------------------------------------------------------

@dataclass
class TetoState:
    mood: float = 76.0          # 0..100
    satiety: float = 68.0       # 0..100
    dancing: bool = False
    sing_timer: float = 0.0
    feed_timer: float = 0.0
    pet_timer: float = 0.0
    pet_streak: int = 0
    feed_streak: int = 0

    # Blink & animation clocks
    t: float = 0.0
    blink_timer: float = 0.0
    next_blink: float = 2.8
    double_blink: bool = False

    # Speech bubble
    speech: str = ""
    speech_timer: float = 0.0
    idle_quip_timer: float = 6.5

    # Particles
    particles: List[Particle] = field(default_factory=list)
    note_spawn_acc: float = 0.0

    # Bookkeeping for last quotes to avoid immediate repeats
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
            dx = side * random.uniform(7.0, max(9.0, min(20.0, stage_w * 0.38)))
            if kind == "notes":
                ch = random.choice(["♪", "♫", "♩", "♬"])
                col = random.choice(["p", "c", "y", "m", "R"])
                y0 = cy + random.uniform(-3.0, 4.0)
                vy = random.uniform(-2.6, -1.3)
            elif kind == "hearts":
                ch = random.choice(["♥", "♡", "*"])
                col = random.choice(["h", "p", "a"])
                dx = random.uniform(-10.0, 10.0)
                y0 = max(1.0, cy - random.uniform(2.0, 6.0))
                vy = random.uniform(-2.2, -1.0)
            elif kind == "crumbs":
                ch = random.choice(["*", ".", "'", "✦"])
                col = random.choice(["g", "y", "G", "h"])
                dx = random.uniform(-9.0, 9.0)
                y0 = cy + random.uniform(1.0, 4.0)
                vy = random.uniform(-1.8, -0.6)
            else:  # stars
                ch = random.choice(["★", "✦", "♪", "♫", "*"])
                col = random.choice(["y", "p", "c", "a"])
                y0 = cy + random.uniform(-4.0, 6.0)
                vy = random.uniform(-2.4, -1.0)
            self.particles.append(
                Particle(
                    x=max(1.0, min(stage_w - 2.0, cx + dx)),
                    y=max(1.0, min(stage_h - 2.0, y0)),
                    vx=side * random.uniform(0.15, 0.8),
                    vy=vy,
                    char=ch,
                    color=col,
                    max_age=random.uniform(2.2, 4.0),
                    phase=random.uniform(0.0, math.tau),
                    amp=random.uniform(0.3, 1.1),
                )
            )

    def update(self, dt: float, stage_w: int, stage_h: int) -> None:
        self.t += dt

        # Action timers
        if self.sing_timer > 0:
            self.sing_timer = max(0.0, self.sing_timer - dt)
        if self.feed_timer > 0:
            self.feed_timer = max(0.0, self.feed_timer - dt)
        if self.pet_timer > 0:
            self.pet_timer = max(0.0, self.pet_timer - dt)
        if self.speech_timer > 0:
            self.speech_timer = max(0.0, self.speech_timer - dt)

        # Gentle passive mood & satiety drift
        if self.dancing:
            self.mood = min(100.0, self.mood + dt * 0.65)
            self.satiety = max(0.0, self.satiety - dt * 0.55)
        else:
            self.satiety = max(0.0, self.satiety - dt * 0.28)
            if self.satiety < 20.0:
                self.mood = max(0.0, self.mood - dt * 0.85)
            else:
                # Slowly drift toward calm-happy baseline
                self.mood = max(15.0, self.mood - dt * 0.14)

        # Natural periodic blinking
        if self.blink_timer > 0:
            self.blink_timer = max(0.0, self.blink_timer - dt)
            if self.blink_timer == 0.0 and self.double_blink:
                self.double_blink = False
                self.next_blink = 0.14
        else:
            self.next_blink -= dt
            if self.next_blink <= 0:
                self.blink_timer = 0.15
                self.double_blink = random.random() < 0.22
                self.next_blink = random.uniform(2.4, 4.8)

        # Spontaneous idle Ukrainian remarks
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

        # Continuous floating musical notes around Teto
        spawn_rate = 1.6  # notes per second idle
        if self.sing_timer > 0:
            spawn_rate = 5.0
        elif self.dancing:
            spawn_rate = 3.4
        elif self.pet_timer > 0:
            spawn_rate = 3.2

        self.note_spawn_acc += dt * spawn_rate
        while self.note_spawn_acc >= 1.0:
            self.note_spawn_acc -= 1.0
            if len(self.particles) < 28:
                self._spawn_ambient_particle(stage_w, stage_h)

        # Advance particles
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
        # Keep ambient notes framing Teto on left/right margins (not covering her face!)
        cx = stage_w / 2.0
        half_sprite = 18 if stage_w >= 54 else 11
        side = random.choice([-1, 1])
        min_x = max(1.0, cx + side * max(6.0, half_sprite * 0.72))
        max_x = max(1.0, min(stage_w - 2.0, cx + side * min(stage_w * 0.46, half_sprite + 12)))
        x0 = random.uniform(min(min_x, max_x), max(min_x, max_x))
        y0 = random.uniform(stage_h * 0.25, stage_h * 0.85)

        if self.pet_timer > 0 and random.random() < 0.55:
            ch = random.choice(["♥", "♡", "✦"])
            col = random.choice(["h", "p", "a"])
        elif self.sing_timer > 0:
            ch = random.choice(["♪", "♫", "♩", "♬"])
            col = random.choice(["p", "c", "y", "R", "m"])
        elif self.dancing:
            ch = random.choice(["♪", "♫", "★", "✦", "♬"])
            col = random.choice(["y", "p", "c", "a", "m"])
        else:
            ch = random.choice(["♪", "♫", "♩"])
            col = random.choice(["p", "c", "y", "v"])

        self.particles.append(
            Particle(
                x=x0,
                y=y0,
                vx=side * random.uniform(-0.2, 0.35),
                vy=random.uniform(-1.9, -0.9),
                char=ch,
                color=col,
                max_age=random.uniform(2.5, 5.0),
                phase=random.uniform(0.0, math.tau),
                amp=random.uniform(0.35, 1.0),
            )
        )


# ---------------------------------------------------------------------------
# Text Wrapping & UI Helpers
# ---------------------------------------------------------------------------

def wrap_text(text: str, max_width: int, max_lines: int = 2) -> List[str]:
    """Word-wrap Ukrainian text strictly within max_width columns."""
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
        if len(last) >= max_width:
            lines[-1] = last[: max_width - 1] + "…"
        else:
            lines[-1] = last + "…"
    return lines


def make_plain_bar(value: float, width: int) -> str:
    """Render a plain uncolored progress bar of exact width."""
    width = max(4, width)
    filled = max(0, min(width, int(round((value / 100.0) * width))))
    return ("█" * filled) + ("░" * (width - filled))


def make_bar(value: float, width: int, fill_ansi: str) -> str:
    """Render an ANSI progress bar of exact visible width."""
    width = max(4, width)
    filled = max(0, min(width, int(round((value / 100.0) * width))))
    return f"{fill_ansi}{'█' * filled}{UI_BAR_EMPTY}{'░' * (width - filled)}{RESET}"


def pad_center(plain: str, colored: str, width: int) -> str:
    """Center a pre-colored string whose visible width is len(plain)."""
    vis = len(plain)
    if vis >= width:
        return colored
    left = (width - vis) // 2
    right = width - vis - left
    return (" " * left) + colored + (" " * right)


# ---------------------------------------------------------------------------
# Frame Renderer (Adapts to ANY terminal size, zero flicker)
# ---------------------------------------------------------------------------

def _resolve_expression(state: TetoState) -> Tuple[str, str, bool, str, int, int, int]:
    """
    Determine current (eye_mode, mouth_mode, blush, pose, ahoge_phase, drill_sway, x_shift).
    """
    t = state.t
    ahoge_phase = 0 if math.sin(t * 2.5) >= 0 else 1
    drill_sway = 0
    x_shift = 0
    blush = False

    if state.feed_timer > 0:
        pose = "feed"
        eat_progress = 1.0 - (state.feed_timer / 3.2)
        eat_stage = 0 if eat_progress < 0.35 else (1 if eat_progress < 0.7 else 2)
        mouth_mode = "eat_1" if int(t * 6) % 2 == 0 else "eat_2"
        eye_mode = "happy" if eat_stage >= 1 else "excited"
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

    # Override eyes with natural blink (unless already closed happy/pet)
    if state.blink_timer > 0 and eye_mode in ("open", "wink", "sad", "hungry"):
        eye_mode = "blink"

    return eye_mode, mouth_mode, blush, pose, ahoge_phase, drill_sway, x_shift


def _sprite_row_spans(arts: Sequence[str]) -> List[Optional[Tuple[int, int]]]:
    """Return (left_col, right_col) inclusive span of visible pixels on each sprite row."""
    spans: List[Optional[Tuple[int, int]]] = []
    for row in arts:
        stripped_l = len(row) - len(row.lstrip(" "))
        if stripped_l == len(row):
            spans.append(None)
        else:
            stripped_r = len(row.rstrip(" ")) - 1
            spans.append((stripped_l, stripped_r))
    return spans


def _render_stage_canvas(
    state: TetoState,
    stage_w: int,
    stage_h: int,
    compact: bool,
) -> Canvas:
    """Compose floating notes, Teto sprite, petting hand/hearts, and stage glow onto Canvas."""
    canvas = Canvas(stage_w, stage_h)

    eye_mode, mouth_mode, blush, pose, ahoge_phase, drill_sway, x_shift = _resolve_expression(state)
    breathe = 1 if math.sin(state.t * 2.5) > 0.2 else 0
    eat_stage = 0
    if state.feed_timer > 0:
        p = 1.0 - (state.feed_timer / 3.2)
        eat_stage = 0 if p < 0.35 else (1 if p < 0.7 else 2)

    # 1. Build Teto sprite first so we know her exact silhouette mask
    if compact:
        arts, cols = _build_compact_teto(ahoge_phase, eye_mode, mouth_mode, blush, pose, eat_stage)
        sw, sh = COMPACT_W, COMPACT_H
    else:
        head_a, head_c = _build_full_head(
            ahoge_phase=ahoge_phase,
            drill_sway=drill_sway,
            eye_mode=eye_mode,
            mouth_mode=mouth_mode,
            blush=blush,
            mic_glow=(state.sing_timer > 0),
        )
        body_a, body_c = _build_full_body(pose=pose, breathe=breathe, eat_stage=eat_stage)
        arts = head_a + body_a
        cols = head_c + body_c
        sw, sh = FULL_W, FULL_H

    # Vertical hop during dance!
    hop_y = 0
    if state.dancing and int(state.t * 4.4) % 2 == 1 and stage_h > sh + 1:
        hop_y = -1

    sx = (stage_w - sw) // 2 + (x_shift if stage_w >= sw + 6 else 0)
    has_floor = stage_h >= sh + 1
    sy = max(0, stage_h - sh - (1 if has_floor else 0) + hop_y)

    # Compute exact per-row silhouette spans to prevent particles poking through interior gaps
    spans = _sprite_row_spans(arts)

    # 2. Floating musical notes & particles strictly framing Teto's silhouette
    for pt in state.particles:
        px = int(round(pt.x))
        py = int(round(pt.y))
        local_y = py - sy
        if 0 <= local_y < sh:
            span = spans[local_y]
            if span is not None and (sx + span[0] - 1) <= px <= (sx + span[1] + 1):
                continue
        canvas.put(px, py, pt.char, pt.color)

    # 3. Illuminated stage floor under boots
    if has_floor:
        floor_y = min(stage_h - 1, sy + sh - hop_y)
        floor_w = min(stage_w - 4, sw + 4)
        fx0 = (stage_w - floor_w) // 2
        beat_idx = int(state.t * (6.0 if state.dancing else 2.0))
        for i in range(floor_w):
            if i == 0:
                ch, ck = "‹", "p"
            elif i == floor_w - 1:
                ch, ck = "›", "p"
            elif (i + beat_idx) % 6 == 0:
                ch, ck = "✦" if (state.dancing or state.sing_timer > 0) else "·", "y"
            elif (i + beat_idx) % 3 == 0:
                ch, ck = "═", "p" if (state.dancing or state.sing_timer > 0) else "u"
            else:
                ch, ck = "─", "u"
            canvas.put(fx0 + i, floor_y, ch, ck)

    # 4. Blit Teto sprite
    canvas.blit(sx, sy, arts, cols)

    # 5. Petting hand / sparkles gently stroking right above her ahoge!
    if state.pet_timer > 0:
        pet_dx = int(round(math.sin(state.t * 10.0) * 2.0))
        hx = sx + (sw // 2) - 4 + pet_dx
        hy = max(0, sy - 1)
        pet_art = [" ♥ \\|/~ ♥ "]
        pet_col = [" h sssy h "]
        canvas.blit(hx, hy, pet_art, pet_col)

    return canvas


def render_frame_lines(
    state: TetoState,
    term_w: int,
    term_h: int,
    plain: bool = False,
) -> List[str]:
    """
    Build the complete list of rendered lines sized strictly to (term_w, term_h).
    Never exceeds term_w columns or term_h rows on any terminal size.
    """
    # Avoid writing into the extreme last column on terminals that auto-wrap
    usable_w = max(20, term_w - 1)

    # Tiny terminal safety fallback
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

    # Choose Full vs Compact sprite mode based on available width & height
    use_compact = (usable_w < FULL_W + 4) or (term_h < FULL_H + 7)
    tight_h = term_h < (COMPACT_H + 8 if use_compact else FULL_H + 9)

    out_lines: List[str] = []

    # --- 1. HEADER (Title + Mood & Baguette meters) ---
    mood_txt, mood_ansi = state.mood_label()
    bar_w = 10 if usable_w >= 68 else (6 if usable_w >= 50 else 4)
    mood_pct = int(round(state.mood))
    sat_pct = int(round(state.satiety))

    if usable_w >= 64:
        title_p = "♪ КАСАНЕ ТЕТО (UTAU) ♪"
        mood_plain_bar = make_plain_bar(state.mood, bar_w)
        sat_plain_bar = make_plain_bar(state.satiety, bar_w)
        mood_p = f"Настрій: {mood_txt} [{mood_plain_bar}] {mood_pct:3d}%"
        sat_p = f"Багети: [{sat_plain_bar}] {sat_pct:3d}%"

        mood_bar = make_bar(state.mood, bar_w, mood_ansi)
        sat_ansi = UI_BAR_GOOD if state.satiety >= 45 else (UI_BAR_WARN if state.satiety >= 20 else UI_BAR_LOW)
        sat_bar = make_bar(state.satiety, bar_w, sat_ansi)

        if plain:
            gap1 = max(1, usable_w - len(title_p) - len(mood_p) - 2)
            row1 = f" {title_p}" + (" " * gap1) + mood_p + " "
            out_lines.append(row1[:usable_w])
            if not tight_h:
                state_tag = " [ТАНЦЮЄ]" if state.dancing else (" [СПІВАЄ]" if state.sing_timer > 0 else "")
                left2 = f" Оригінальна УТАУ-діва{state_tag}"
                gap2 = max(1, usable_w - len(left2) - len(sat_p) - 1)
                row2 = left2 + (" " * gap2) + sat_p + " "
                out_lines.append(row2[:usable_w])
        else:
            gap1 = max(1, usable_w - len(title_p) - len(mood_p) - 2)
            r1 = (
                f" {UI_TITLE}{title_p}{RESET}"
                + (" " * gap1)
                + f"{UI_MUTED}Настрій:{RESET} {mood_ansi}{mood_txt}{RESET} [{mood_bar}] {UI_TEXT}{mood_pct:3d}%{RESET} "
            )
            out_lines.append(r1)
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
                r2 = (
                    f" {UI_SUBTITLE}Оригінальна УТАУ-діва{RESET}{badge_c}"
                    + (" " * gap2)
                    + f"{UI_MUTED}Багети:{RESET} [{sat_bar}] {UI_TEXT}{sat_pct:3d}%{RESET} "
                )
                out_lines.append(r2)
    else:
        # Compact single-line header for narrow terminals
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

    # --- 2. SPEECH BUBBLE (Ukrainian quips, dynamically wrapped) ---
    bubble_max_w = min(usable_w - 2, 68)
    inner_w = max(16, bubble_max_w - 4)
    speech_lines = wrap_text(state.speech, inner_w, max_lines=(1 if tight_h else 2))
    box_inner = min(inner_w, max(len(l) for l in speech_lines) + 2)
    box_inner = max(box_inner, min(inner_w, 24))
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
            centered = sl.center(box_inner)
            out_lines.append(
                (" " * b_pad_l)
                + f"{UI_BUBBLE_BORDER}│{RESET}{UI_BUBBLE_TEXT}{centered}{RESET}{UI_BUBBLE_BORDER}│{RESET}"
                + (" " * b_pad_r)
            )
        out_lines.append((" " * b_pad_l) + f"{UI_BUBBLE_BORDER}{bot_b}{RESET}" + (" " * b_pad_r))

    # --- 3. FOOTER (3-tier responsive controls bar, never truncates [Q]!) ---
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
        sep_str = "  "
        join_sp = " "
    elif usable_w >= 54:
        ctrl_list = [
            ("Space", "Спів", state.sing_timer > 0),
            ("D", "Танець", state.dancing),
            ("F", "Багет", state.feed_timer > 0),
            ("H", "Глад", state.pet_timer > 0),
            ("Q", "Вихід", False),
        ]
        sep_str = "  "
        join_sp = " "
    elif usable_w >= 41:
        ctrl_list = [
            ("Spc", "Спів", state.sing_timer > 0),
            ("D", "Танц", state.dancing),
            ("F", "Їжа", state.feed_timer > 0),
            ("H", "Глад", state.pet_timer > 0),
            ("Q", "Вих", False),
        ]
        sep_str = " "
        join_sp = ""
    else:
        ctrl_list = [
            ("Spc", "♪", state.sing_timer > 0),
            ("D", "Тнц", state.dancing),
            ("F", "Їжа", state.feed_timer > 0),
            ("H", "Глд", state.pet_timer > 0),
            ("Q", "Вих", False),
        ]
        sep_str = " "
        join_sp = ""

    plain_parts = [f"[{k}]{join_sp}{lbl}" for k, lbl, _ in ctrl_list]
    ctrl_plain = sep_str.join(plain_parts)
    if len(ctrl_plain) > usable_w:
        sep_str = " "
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

    # --- 4. MAIN STAGE (fills remaining height!) ---
    stage_h = max(1, term_h - len(out_lines) - len(footer_lines))
    canvas = _render_stage_canvas(state, usable_w, stage_h, compact=use_compact)
    stage_rows = canvas.render_plain_rows() if plain else canvas.render_ansi_rows()

    all_rows = out_lines + stage_rows + footer_lines
    # Strictly clamp to term_h
    if len(all_rows) > term_h:
        all_rows = all_rows[:term_h]
    while len(all_rows) < term_h:
        all_rows.append(" " * usable_w)
    return all_rows


# ---------------------------------------------------------------------------
# Cross-Platform Non-Blocking Input & Flicker-Free Terminal Session
# ---------------------------------------------------------------------------

class TerminalSession:
    """Manages alternate screen, hidden cursor, raw/cbreak input, and clean restoration."""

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
        # Enter alternate screen buffer, hide cursor, clear once
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[2J\x1b[H")
        sys.stdout.flush()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        # Always restore cursor, attributes, and main screen buffer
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
        """Read a single key press non-blockingly (supports Latin & Ukrainian layouts)."""
        if IS_WINDOWS:
            end = time.monotonic() + max(0.0, timeout)
            while True:
                if msvcrt.kbhit():
                    ch = msvcrt.getwch()
                    if ch in ("\x00", "\xe0"):
                        if msvcrt.kbhit():
                            msvcrt.getwch()  # consume extended key code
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
            # Consume trailing escape sequence bytes (e.g. arrow keys)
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
    """
    Write the entire screen in ONE atomic stdout write wrapped in DEC 2026
    synchronized output and explicit per-row cursor addressing (zero flicker,
    zero accidental bottom-row scroll).
    """
    buf: List[str] = ["\x1b[?2026h"]
    if clear_first:
        buf.append("\x1b[2J")
    for idx, line in enumerate(lines, start=1):
        buf.append(f"\x1b[{idx};1H{line}\x1b[0m\x1b[K")
    buf.append("\x1b[?2026l")
    sys.stdout.write("".join(buf))
    sys.stdout.flush()


# ---------------------------------------------------------------------------
# Key Mapping (Latin + Ukrainian keyboard layout equivalents!)
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Main Interactive Loop + Snapshot/Inspect CLI
# ---------------------------------------------------------------------------

def run_interactive() -> None:
    state = TetoState()
    fps = 16.0
    frame_dt = 1.0 / fps

    with TerminalSession() as term:
        last_size = shutil.get_terminal_size(fallback=(80, 28))
        last_time = time.monotonic()
        need_clear = True

        while True:
            now = time.monotonic()
            dt = min(0.15, max(0.001, now - last_time))
            last_time = now

            size = shutil.get_terminal_size(fallback=(80, 28))
            if size != last_size or term.resized:
                last_size = size
                term.resized = False
                need_clear = True

            # Estimate stage dimensions for particle spawning
            stage_w = max(20, size.columns - 1)
            stage_h = max(10, size.lines - 7)

            state.update(dt, stage_w, stage_h)
            lines = render_frame_lines(state, size.columns, size.lines, plain=False)
            write_frame_flicker_free(lines, clear_first=need_clear)
            need_clear = False

            # Sleep / listen for keypresses until next frame deadline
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


def render_snapshot(
    mode: str,
    width: int,
    height: int,
    plain: bool = False,
) -> List[str]:
    """Render a deterministic frame for visual verification and testing."""
    random.seed(42)
    state = TetoState()
    stage_w = max(20, width - 1)
    stage_h = max(10, height - 7)

    # Pre-populate a few nice ambient notes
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
    parser = argparse.ArgumentParser(description="Інтерактивний ASCII-арт Касане Тето у терміналі.")
    parser.add_argument(
        "--snapshot",
        choices=[
            "idle", "breathe", "blink", "sing_diva", "sing_mic",
            "dance_0", "dance_1", "dance_2", "dance_3",
            "feed", "feed_bite", "pet", "hungry",
        ],
        help="Вивести один кадр для перевірки геометрії та вийти.",
    )
    parser.add_argument("--width", type=int, default=80, help="Ширина для --snapshot.")
    parser.add_argument("--height", type=int, default=33, help="Висота для --snapshot.")
    parser.add_argument("--plain", action="store_true", help="Без ANSI-кольорів (для перевірки ліній).")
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
