"""Черновая разметка одной сетки таблицы. Основной текст OCR сохраняется отдельно."""
import re
from PIL import Image, ImageOps


def bands(indices):
    result = []
    for position in indices:
        if result and position <= result[-1][1] + 2:
            result[-1][1] = position
        else:
            result.append([position, position])
    return result


def detect(gray):
    width, height = gray.size
    if width < 160 or height < 80:
        return
    binary = gray.point(lambda v: 1 if v < 150 else 0)
    # Long continuous lines only. Ignore underlines and short rules.
    rule = re.compile(b"\x01{%d,}" % int(width * 0.45))
    pixels = binary.tobytes()
    horizontal = bands(y for y in range(height) if rule.search(pixels, y*width, (y+1)*width))
    if not 3 <= len(horizontal) <= 61:
        return
    y0, y1 = horizontal[0][1] + 1, horizontal[1][0]
    if y1 - y0 < 16:
        return
    stripe = binary.crop((0, y0, width, y1)).transpose(Image.Transpose.TRANSPOSE).tobytes()
    n = y1 - y0
    vertical = bands(x for x in range(width) if stripe[x*n:(x+1)*n].count(1) >= 0.95 * n)
    if not 3 <= len(vertical) <= 33 or vertical[-1][0] - vertical[0][0] < width * 0.44:
        return
    if any(b[0] - a[1] < 12 for axis in (horizontal, vertical) for a,b in zip(axis, axis[1:])):
        return
    return horizontal, vertical, binary


def draft(image, rotation, folder, scan):
    gray = image.convert("L")
    if rotation:
        gray = gray.rotate(-rotation, expand=True)
    layout = detect(gray)
    if not layout:
        return None
    ys, xs, binary = layout
    rows = [["" for _ in xs[1:]] for _ in ys[1:]]
    irregular = False
    strips = []
    # Stack non-empty cells with whitespace so one recognizer invocation serves
    # the whole grid. Its coordinates are internal, never published as page boxes.
    offset, width = 25, 0
    for row, (upper, lower) in enumerate(zip(ys, ys[1:])):
        top, bottom = upper[1]+1, lower[0]
        for edge in xs:
            x = (edge[0] + edge[1]) // 2
            if binary.crop((x, top, x+1, bottom)).tobytes().count(1) < 0.85 * (bottom-top):
                irregular = True
        for col, (a, b) in enumerate(zip(xs, xs[1:])):
            rect = (a[1]+2, top+1, b[0]-1, bottom-1)
            ink = binary.crop(rect).getbbox()
            if not ink or ink[3] - ink[1] < 5:
                continue
            cell = gray.crop(rect).crop(ink)
            width = max(width, cell.width + 50)
            if (offset + cell.height + 35) * width > 6_000_000 or offset + cell.height > 10000:
                return None
            strips.append((row, col, offset, cell))
            offset += cell.height + 35
    if strips:
        canvas = Image.new("L", (width, offset), 255)
        for _, _, y, cell in strips:
            canvas.paste(cell, (25, y))
        _, words = scan(ImageOps.autocontrast(canvas), folder)
        for row, col, y, cell in strips:
            items = [w for w in words if y <= w["bbox"][1]+w["bbox"][3]/2 < y+cell.height]
            items.sort(key=lambda word: (word["line"], word["bbox"][0]))
            rows[row][col] = " ".join(w["text"] for w in items)
    return {"rows": rows, "irregular": irregular, "review": True,
            "x_edges": [(a+b)//2 for a,b in xs], "y_edges": [(a+b)//2 for a,b in ys]}
