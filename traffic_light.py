# -*- coding: utf-8 -*-
"""
Claude Code / Codex Traffic Light — HUD-style desktop widget.

Reflects what your AI agent is doing, aggregated across every session
(Claude + Codex windows) into ONE panel by priority:
    等待确认 / CONFIRM (red)   > 运行中 / RUNNING (yellow) > 已完成 / DONE (green)
Any window needing authorization turns it red. Idle -> the panel hides itself.
The header shows the active session's app (CLAUDE / CODEX).

Drag to move. Right-click to exit. Status comes from per-session JSON files under
~/.claude/traffic_status/ (keyed by session id, written by the hooks). Rendering
uses Pillow for smooth, glowing bulbs.
"""

import json
import os
import subprocess
import time
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageTk

# ── Behaviour ───────────────────────────────────────────────────

STATUS_DIR = Path(os.environ["USERPROFILE"]) / ".claude" / "traffic_status"
SLOT_TTL = 900          # seconds before a silent slot is dropped entirely
ACTIVE_TTL = 180        # a running/confirm slot silent longer than this stops
                        # forcing the light (session went quiet / ended without Stop)
FINISHED_TTL = 6        # seconds the green DONE light lingers, then -> gone
POLL_MS = 550
# finished outranks running: a just-finished session flashes green for FINISHED_TTL
# even while other sessions keep working (red still wins over everything).
PRIORITY = {"needs_confirmation": 3, "finished": 2.5, "running": 2, "idle": 0}

# PermissionRequest fires even for auto-approved tools (before the permission
# decision). Auto-approved calls get overwritten to running by PreToolUse almost
# instantly, so only treat confirm as red after it survives this long.
RED_DELAY = 1.2
AGENT_PROCS = ("claude.exe", "codex.exe")

# ── Palette / layout ────────────────────────────────────────────

W, H = 128, 228
KEYCOLOR = (1, 1, 1)
KEYHEX = "#010101"
CYAN = (72, 226, 226)
BORDER = (34, 78, 84)

ORDER = ("needs_confirmation", "running", "finished")
COLOR = {
    "idle":               (90, 96, 100),
    "running":            (255, 194, 12),
    "needs_confirmation": (255, 58, 52),
    "finished":           (46, 226, 122),
}
LABEL_CN = {"idle": "空闲", "running": "运行中",
            "needs_confirmation": "等待确认", "finished": "已完成"}
LABEL_EN = {"idle": "IDLE", "running": "RUNNING",
            "needs_confirmation": "CONFIRM", "finished": "DONE"}

BULB_D = 36
SOCKET_R = BULB_D // 2 + 5
TILE = BULB_D + 16
BULB_CX = W // 2
BULB_CY = (72, 112, 152)
HEAD_CY = 22
HOUSE_TOP, HOUSE_BOT = 36, 180
CN_CY, EN_CY = 196, 211
SS = 4

# ── State ───────────────────────────────────────────────────────

_status = "idle"
_active_app = "agent"
_blink_on = True
_session_count = 0
_win = _canvas = _img_id = _photo = None
_visible = False
_drag_x = _drag_y = 0
_PANEL = None
_SPR = {}                # _SPR[key][level] -> RGBA tile, level in on/mid/off
_FONT_HEAD = _FONT_CN = _FONT_EN = None

# ── Small helpers ───────────────────────────────────────────────

def _lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _font(paths, size):
    for p in paths:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _draw_spaced(dr, cx, cy, text, font, fill, spacing):
    widths = [font.getbbox(ch)[2] - font.getbbox(ch)[0] for ch in text]
    total = sum(widths) + spacing * (len(text) - 1) if text else 0
    x = cx - total / 2.0
    for ch, wd in zip(text, widths):
        try:
            dr.text((x, cy), ch, font=font, fill=fill, anchor="lm")
        except TypeError:
            dr.text((x, cy - 6), ch, font=font, fill=fill)
        x += wd + spacing


# ── Bulb / panel rendering ──────────────────────────────────────

def _bulb_face(base, level, d):
    """level: 'on' (lit) | 'mid' (pulsed) | 'off' (dark lens)."""
    if level == "on":
        center, edge, hl = _lerp(base, (255, 255, 255), 0.60), _lerp(base, (0, 0, 0), 0.08), 215
    elif level == "mid":
        center, edge, hl = _lerp(base, (255, 255, 255), 0.32), _lerp(base, (0, 0, 0), 0.28), 150
    else:
        center, edge, hl = _lerp(base, (0, 0, 0), 0.58), _lerp(base, (0, 0, 0), 0.82), 55

    img = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    steps = d // 2
    for i in range(steps, 0, -1):
        t = i / steps
        off = steps - i
        dr.ellipse([off, off, d - 1 - off, d - 1 - off], fill=_lerp(center, edge, t) + (255,))
    dr.ellipse([0, 0, d - 1, d - 1], outline=(0, 0, 0, 200), width=max(2, SS))
    gloss = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    ImageDraw.Draw(gloss).ellipse([d * 0.26, d * 0.16, d * 0.52, d * 0.42], fill=(255, 255, 255, hl))
    gloss = gloss.filter(ImageFilter.GaussianBlur(d * 0.03))
    img = Image.alpha_composite(img, gloss)
    mask = Image.new("L", (d, d), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, d - 1, d - 1], fill=255)
    img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", (d, d), 0), mask))
    return img


def _make_tile(base, level):
    s = SS
    tile, d = TILE * s, BULB_D * s
    img = Image.new("RGBA", (tile, tile), (0, 0, 0, 0))
    c = tile // 2
    if level in ("on", "mid"):               # glow contained within the socket
        a = 165 if level == "on" else 80
        gr = int(d * 0.5)
        glow = Image.new("RGBA", (tile, tile), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse([c - gr, c - gr, c + gr, c + gr], fill=base + (a,))
        glow = glow.filter(ImageFilter.GaussianBlur(d * 0.09))
        img = Image.alpha_composite(img, glow)
    img.alpha_composite(_bulb_face(base, level, d), (c - d // 2, c - d // 2))
    return img.resize((TILE, TILE), Image.LANCZOS)


def _brackets(dr, s):
    col = CYAN + (255,)
    m, a, w = 8 * s, 13 * s, max(2, 2 * s)
    x0, y0 = 4 * s + m, 4 * s + m
    x1, y1 = W * s - 4 * s - m, H * s - 4 * s - m
    for (cx, cy, dx, dy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        dr.line([cx, cy, cx + dx * a, cy], fill=col, width=w)
        dr.line([cx, cy, cx, cy + dy * a], fill=col, width=w)


def _make_panel():
    s = SS
    W2, H2 = W * s, H * s
    img = Image.new("RGB", (W2, H2), KEYCOLOR)
    # vertical gradient body
    grad = Image.new("RGB", (1, H2))
    for y in range(H2):
        grad.putpixel((0, y), _lerp((26, 33, 38), (12, 15, 18), y / H2))
    grad = grad.resize((W2, H2))
    mask = Image.new("L", (W2, H2), 0)
    ImageDraw.Draw(mask).rounded_rectangle([4 * s, 4 * s, W2 - 4 * s, H2 - 4 * s], radius=16 * s, fill=255)
    img.paste(grad, (0, 0), mask)

    dr = ImageDraw.Draw(img, "RGBA")
    dr.rounded_rectangle([4 * s, 4 * s, W2 - 4 * s, H2 - 4 * s], radius=16 * s, outline=BORDER, width=max(1, s))
    dr.line([16 * s, 6 * s, (W - 16) * s, 6 * s], fill=(90, 120, 126, 90), width=max(1, s))  # top sheen
    # inner housing
    dr.rounded_rectangle([16 * s, HOUSE_TOP * s, (W - 16) * s, HOUSE_BOT * s], radius=13 * s,
                         fill=(9, 12, 14), outline=(30, 52, 56), width=max(1, s))
    # recessed sockets
    for cy in BULB_CY:
        r = SOCKET_R * s
        cx = BULB_CX * s
        dr.ellipse([cx - r, cy * s - r, cx + r, cy * s + r], fill=(4, 6, 7), outline=(34, 44, 48), width=max(1, s))
    # header divider
    dr.line([20 * s, 30 * s, (W - 20) * s, 30 * s], fill=(30, 66, 70, 150), width=max(1, s))
    _brackets(dr, s)
    return img.resize((W, H), Image.LANCZOS)


def _build_sprites():
    global _PANEL, _FONT_HEAD, _FONT_CN, _FONT_EN
    _PANEL = _make_panel()
    _FONT_HEAD = _font([r"C:\Windows\Fonts\consolab.ttf", r"C:\Windows\Fonts\segoeuib.ttf"], 11)
    _FONT_CN = _font([r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc",
                      r"C:\Windows\Fonts\simhei.ttf"], 13)
    _FONT_EN = _font([r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\segoeui.ttf"], 8)
    for key in ORDER:
        _SPR[key] = {lvl: _make_tile(COLOR[key], lvl) for lvl in ("on", "mid", "off")}


def _render(status, blink_on, count, app):
    img = _PANEL.copy()
    dr = ImageDraw.Draw(img, "RGBA")
    _draw_spaced(dr, W / 2, HEAD_CY, (app or "agent").upper(), _FONT_HEAD, CYAN + (255,), 3)

    for key, cy in zip(ORDER, BULB_CY):
        if key == status:
            lvl = "on" if blink_on else "mid"
        else:
            lvl = "off"
        tile = _SPR[key][lvl]
        img.paste(tile, (BULB_CX - TILE // 2, cy - TILE // 2), tile)

    base = COLOR.get(status, (200, 200, 200))
    cn, en = LABEL_CN.get(status, ""), LABEL_EN.get(status, "")
    if count > 1:
        en = "%s x%d" % (en, count)
    try:
        dr.text((W / 2, CN_CY), cn, font=_FONT_CN,
                fill=_lerp(base, (255, 255, 255), 0.30) + (255,), anchor="mm")
    except TypeError:
        dr.text((W / 2 - 16, CN_CY - 8), cn, font=_FONT_CN, fill=base + (255,))
    _draw_spaced(dr, W / 2, EN_CY, en, _FONT_EN, _lerp(base, (0, 0, 0), 0.10) + (220,), 2)
    return ImageTk.PhotoImage(img)


# ── Status aggregation ──────────────────────────────────────────

def _alive_agent_pids():
    pids, ok = set(), False
    for name in AGENT_PROCS:
        try:
            out = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq %s" % name, "/FO", "CSV", "/NH"],
                capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW,
            ).stdout
            ok = True
            for line in out.splitlines():
                parts = line.split('","')
                if len(parts) >= 2 and parts[1].strip('"').strip().isdigit():
                    pids.add(int(parts[1].strip('"').strip()))
        except Exception:
            pass
    return pids if ok else None


def _safe_unlink(f):
    try:
        f.unlink()
    except Exception:
        pass


def _read_status():
    global _session_count, _active_app
    now = time.time()
    alive = _alive_agent_pids()
    best_status, best_priority, best_app, active = "idle", 0, "agent", 0

    if STATUS_DIR.exists():
        for f in STATUS_DIR.glob("*.json"):
            if f.name.startswith("__"):
                continue
            try:
                raw = f.read_bytes()
                if raw.startswith(b"\xef\xbb\xbf"):
                    raw = raw[3:]
                data = json.loads(raw)
            except Exception:
                _safe_unlink(f)
                continue
            status = data.get("status", "idle")
            ts = data.get("ts", 0)
            if now - ts > SLOT_TTL:
                _safe_unlink(f)
                continue
            if status == "finished" and now - ts >= FINISHED_TTL:
                _safe_unlink(f)
                continue
            # A running/confirm slot that has gone quiet is no longer driving the
            # light — otherwise one stale session keeps it stuck on yellow forever.
            if status in ("running", "needs_confirmation") and now - ts > ACTIVE_TTL:
                continue
            if status == "needs_confirmation" and now - ts < RED_DELAY:
                status = "running"      # too fresh: may be an auto-approved call
            active += 1
            p = PRIORITY.get(status, 0)
            if p > best_priority:
                best_priority, best_status = p, status
                best_app = data.get("app") or "agent"

    # Global safety: if no agent host is alive at all, force idle (closed VS Code /
    # all terminals). This is what makes the panel vanish when you're done.
    if alive is not None and not alive:
        best_status, active = "idle", 0

    _session_count = active
    _active_app = best_app
    return best_status


# ── Window ──────────────────────────────────────────────────────

def _start_drag(e):
    global _drag_x, _drag_y
    _drag_x, _drag_y = e.x, e.y


def _do_drag(e):
    if _win:
        _win.geometry("+%d+%d" % (_win.winfo_x() + e.x - _drag_x, _win.winfo_y() + e.y - _drag_y))


def _exit_app():
    global _win
    if _win:
        _win.destroy()
        _win = None


def _show_menu(e):
    m = tk.Menu(_win, tearoff=0, bg="#12201f", fg="#8ff", activebackground="#1c3b3a")
    m.add_command(label="退出 Exit", command=_exit_app)
    m.post(e.x_root, e.y_root)


def _set_visible(v):
    global _visible
    if v == _visible:
        return
    _visible = v
    if v:
        _win.deiconify()
        _win.lift()
        _win.attributes("-topmost", True)
    else:
        _win.withdraw()


def _poll():
    global _status, _blink_on, _photo
    _status = _read_status()
    _blink_on = not _blink_on
    if _status == "idle":
        _set_visible(False)
    else:
        _set_visible(True)
        _photo = _render(_status, _blink_on, _session_count, _active_app)
        _canvas.itemconfig(_img_id, image=_photo)
    _win.after(POLL_MS, _poll)


def main():
    global _win, _canvas, _img_id, _photo, _visible
    _win = tk.Tk()
    _win.title("Traffic Light")
    _win.overrideredirect(True)
    _win.attributes("-topmost", True)
    _win.resizable(False, False)
    _win.configure(bg=KEYHEX)
    try:
        _win.attributes("-transparentcolor", KEYHEX)
    except Exception:
        pass

    _canvas = tk.Canvas(_win, width=W, height=H, bg=KEYHEX, highlightthickness=0)
    _canvas.pack()

    _build_sprites()
    _photo = _render("idle", True, 0, "agent")
    _img_id = _canvas.create_image(0, 0, anchor="nw", image=_photo)
    _canvas.bind("<Button-1>", _start_drag)
    _canvas.bind("<B1-Motion>", _do_drag)
    _canvas.bind("<Button-3>", _show_menu)

    sw, sh = _win.winfo_screenwidth(), _win.winfo_screenheight()
    _win.geometry("+%d+%d" % (sw - W - 24, (sh - H) // 2))
    _win.withdraw()
    _visible = False
    _win.after(POLL_MS, _poll)
    _win.mainloop()


if __name__ == "__main__":
    main()
