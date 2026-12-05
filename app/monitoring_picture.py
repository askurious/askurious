"""The monitoring feed as a picture: 240x200 pixels for a small desk display (a GeekMagic SmallTV Pro under ESPHome, the
repository askurious-dashboard-geekmagic), which draws date and time itself above it.

Only drawing, with Pillow: no web, no database. app/monitoring_feed.py hands in the feed (its payload) and the state of
the services (the JSON of the status page, app/status_node.py) and keeps the picture for a minute.

What it shows: a square for each service (green runs, grey unknown) and a word for the whole; across the top the
finished participations of the last 24 hours in quarter hours, the quarter hour now at the right; at the lower left the
last 31 days, today at the right, a mark at each Monday and a purple stroke below the days on which surveys were opened;
at the lower right a map of weekday (Monday to Sunday) and hour in bins of two hours, the hour now at the right and
outlined; five dots for the participations running now. When a service is down the whole picture turns red with a
warning sign and the names of the services. No numbers, no names, no answers.
"""
import io
import os
from datetime import date, datetime, timedelta
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

SIZE = (240, 200)
WEEKDAYS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "fonts")

BG, PANEL, GRID, MUTED, FG = (14, 17, 22), (22, 28, 37), (40, 47, 58), (125, 134, 148), (235, 238, 242)
ACCENT, TODAY, SURVEY = (60, 180, 210), (123, 224, 245), (150, 120, 235)
GREEN, GREY, RED, WHITE = (52, 199, 89), (125, 134, 148), (150, 22, 22), (255, 255, 255)
HEAT = ((30, 36, 46), (24, 84, 120), (28, 130, 170), (60, 180, 210), (170, 235, 250))   # no participation to most


@lru_cache(maxsize=16)
def font(size, bold=False):
    """Noto Sans of app/data/fonts (it has the umlauts), else Pillow's own font."""
    try:
        return ImageFont.truetype(os.path.join(FONTS, "NotoSans-Bold.ttf" if bold else "NotoSans-Regular.ttf"), size)
    except OSError:
        return ImageFont.load_default(size)


def _label(d, xy, text, size, fill=MUTED, anchor="la"):
    d.text(xy, text, font=font(size), fill=fill, anchor=anchor)


def _alarm(keys):
    img = Image.new("RGB", SIZE, RED)
    d = ImageDraw.Draw(img)
    d.polygon([(120, 22), (152, 78), (88, 78)], fill=WHITE)
    d.rectangle((117, 38, 123, 60), fill=RED)
    d.rectangle((117, 65, 123, 71), fill=RED)
    d.text((120, 94), "STÖRUNG", font=font(22, bold=True), fill=WHITE, anchor="ma")
    for i, key in enumerate(keys[:3]):
        _label(d, (120, 126 + 20 * i), key, 16, WHITE, "ma")
    return img


def weekday_grid(hours, now):
    """7 rows (Monday to Sunday, always) x 24 columns (the hours of the day, rolling: the hour now is the last column, the
    next one the first). hours: the last 168 hours oldest first, the last one the hour now. Every weekday and hour of day
    occurs exactly once in those 168 hours, so a cell is the latest time before now with that weekday and hour."""
    hours = ([0] * 168 + list(hours))[-168:]
    start = now.replace(minute=0, second=0, microsecond=0)
    grid = [[0] * 24 for _ in range(7)]
    for i, n in enumerate(hours):
        t = start - timedelta(hours=167 - i)
        grid[t.weekday()][(t.hour - (now.hour + 1)) % 24] = n
    return grid


def render(feed, status):
    """The picture as a Pillow image. feed: the payload of app/monitoring_feed.py; status: {"services": [{"key", "state":
    "ok" | "down" | "none"}]} of the status page, or None when it could not be asked (the word says so)."""
    services = (status or {}).get("services") or []
    down = [s["key"] for s in services if s.get("state") == "down"]
    if down:
        return _alarm(down)

    img = Image.new("RGB", SIZE, BG)
    d = ImageDraw.Draw(img)

    # services: one square each, then a word for the whole
    for i, s in enumerate(services[:10]):
        d.rounded_rectangle((8 + i * 17, 7, 20 + i * 17, 19), radius=3, fill=GREEN if s.get("state") == "ok" else GREY)
    word = ("keine Daten" if status is None
            else "alles läuft" if services and all(s.get("state") == "ok" for s in services) else "unklar")
    _label(d, (232, 13), word, 11, MUTED, "rm")

    days = (feed or {}).get("days") or []
    quarters = (feed or {}).get("quarters") or []
    try:
        now = datetime.fromisoformat((feed or {})["now"])
    except (KeyError, ValueError, TypeError):
        now = datetime.now()

    # the last 24 hours in quarter hours, rolling: the quarter hour now is the last bar, at the right
    _label(d, (8, 27), "24 STUNDEN  ·  15 MIN", 9)
    active = (feed or {}).get("active", 0)
    for i in range(5):
        d.ellipse((197 + i * 7, 28, 203 + i * 7, 34), fill=GREEN if i < min(5, active) else GRID)
    d.rounded_rectangle((6, 38, 234, 87), radius=6, fill=PANEL)
    base, top, left, right = 73, 43, 12, 228
    for y in (top, (top + base) // 2, base):
        d.line((10, y, 230, y), fill=GRID)
    if quarters:
        quarters = ([0] * 96 + list(quarters))[-96:]
        peak = max(quarters) or 1
        step = (right - left) / 96
        quarter_now = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
        for i, n in enumerate(quarters):
            x0, x1 = round(left + i * step), round(left + (i + 1) * step) - 1
            if n:
                h = max(2, round((base - top) * n / peak))
                d.rectangle((x0, base - h, x1, base), fill=TODAY if i == 95 else ACCENT)
            t = quarter_now - timedelta(minutes=15 * (95 - i))
            if t.minute == 0 and t.hour % 6 == 0 and x0 < right - 12:        # a mark every six hours
                d.line((x0, base + 2, x0, base + 4), fill=MUTED)
                _label(d, (x0, 76), f"{t.hour:02d}", 9, MUTED, "ma")
    else:
        _label(d, (120, 58), "keine Daten", 12, MUTED, "mm")

    # the last 31 days at the left: a bar for the finished participations, a purple stroke for the days with surveys opened
    _label(d, (8, 91), "31 TAGE", 9)
    d.rounded_rectangle((6, 101, 110, 197), radius=6, fill=PANEL)
    base, top, pitch, width = 170, 108, 3, 2
    for y in (top, (top + base) // 2, base):
        d.line((10, y, 106, y), fill=GRID)
    shown = days[-31:]
    peak = max([x.get("done", 0) for x in shown] or [0]) or 1
    first = 10 + (31 - len(shown)) * pitch
    for i, x in enumerate(shown):
        x0, last = first + i * pitch, i == len(shown) - 1
        n = x.get("done", 0)
        if n:
            d.rectangle((x0, base - max(2, round((base - top) * n / peak)), x0 + width - 1, base),
                        fill=TODAY if last else ACCENT)
        else:
            d.rectangle((x0, base - 1, x0 + width - 1, base), fill=GRID)
        try:
            monday = date.fromisoformat(x["date"]).weekday() == 0
        except (KeyError, ValueError, TypeError):
            monday = False
        if monday:                                                          # a mark at each Monday
            d.line((x0, base + 2, x0, base + 4), fill=MUTED)
            _label(d, (x0, 175), "Mo", 8, MUTED, "ma")
        if x.get("opened", 0):
            d.rectangle((x0, 187, x0 + width - 1, 190), fill=SURVEY)        # purple: one or more surveys opened
    if not days:
        _label(d, (58, 150), "keine Daten", 11, MUTED, "mm")

    # the last seven days by weekday and hour at the right: the rows are always Monday (top) to Sunday (bottom), the
    # columns roll: the hour now is the last one, at the right; the cell outlined is the hour now
    _label(d, (116, 91), "TAGE × STUNDEN", 9)
    d.rounded_rectangle((114, 101, 234, 197), radius=6, fill=PANEL)
    grid = [[row[c] + row[c + 1] for c in range(0, 24, 2)] for row in weekday_grid((feed or {}).get("hours") or [], now)]
    top_n = max(max(row) for row in grid) or 1        # 12 columns of two hours: the last one the hour now and the one before
    x0, y0, cw, ch = 134, 107, 8, 11
    for row in range(7):
        _label(d, (x0 - 4, y0 + row * ch + 5), WEEKDAYS[row], 9, FG if row == now.weekday() else MUTED, "rm")
        for col in range(12):
            n = grid[row][col]
            level = 0 if not n else min(4, 1 + int(3 * n / top_n))
            x, y = x0 + col * cw, y0 + row * ch
            d.rectangle((x, y, x + cw - 2, y + ch - 2), fill=HEAT[level])
    here = y0 + now.weekday() * ch
    d.rectangle((x0 + 11 * cw - 1, here - 1, x0 + 11 * cw + cw - 1, here + ch - 1), outline=FG)   # the hour now
    for col in (2, 5, 8, 11):                                                 # the hour of the day each of these begins
        _label(d, (x0 + col * cw + 3, 186), f"{(now.hour - (23 - 2 * col)) % 24:02d}", 8, FG if col == 11 else MUTED, "ma")
    return img


def jpeg(feed, status):
    """render() as a baseline JPEG (the display's decoder takes no progressive ones), about 12 KB."""
    out = io.BytesIO()
    render(feed, status).save(out, "JPEG", quality=82, progressive=False)
    return out.getvalue()
