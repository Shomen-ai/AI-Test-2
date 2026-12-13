"""Повторное распознавание и отметки для сверки без автоматической замены цифр и слов."""
import base64
import io
import re
from statistics import median

from PIL import Image, ImageOps

WORD_THRESHOLD = 75
NUMBER_THRESHOLD = 90


def preview_uri(image):
    small = image.copy()
    small.thumbnail((1500, 1500))
    small = small.convert("RGB")
    # Keep one HTTP response bounded even for 60 photographic pages.
    for side in (1500, 1060, 760, 500):
        small.thumbnail((side, side))
        stream = io.BytesIO()
        small.save(stream, format="JPEG", quality=82)
        if stream.tell() <= 240_000:
            return "data:image/jpeg;base64," + base64.b64encode(stream.getvalue()).decode("ascii")
    return None


def normalize(image):
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        paper = Image.new("RGB", image.size, "white")
        paper.paste(rgba, mask=rgba.getchannel("A"))
        image = paper
    gray = image.convert("L")
    lo, hi = gray.getextrema()
    if 8 <= hi - lo < 120:
        return image, ImageOps.autocontrast(gray), True
    return image, gray, False


def score(words):
    if not words:
        return 0
    lengths = [max(1, sum(c.isalnum() for c in w["text"])) for w in words]
    confidence = sum(w["confidence"] * n for w, n in zip(words, lengths)) / sum(lengths)
    # A single confident speck must not beat a paragraph.
    return confidence * min(1, sum(lengths) / 18)


def vertical(words):
    return len(words) >= 3 and median(w["bbox"][3] / max(1, w["bbox"][2]) for w in words) > 1.4


def best_read(image, folder, scan):
    original, gray, enhanced = normalize(image)
    text, words = scan(gray, folder)
    best = score(words)
    rotation, attempts = 0, 1
    sideways = vertical(words)
    if (best < 58 or sideways) and gray.getextrema()[0] != gray.getextrema()[1]:
        # Try only the poor pages. Upright boxes are easier to inspect in the viewer.
        for angle in ((90, 270, 180) if sideways else (180, 90, 270)):
            with gray.rotate(-angle, expand=True) as trial:
                candidate, boxes = scan(trial, folder)
            attempts += 1
            new = score(boxes)
            if new > best + 4 or (sideways and new >= best - 1 and not vertical(boxes) and boxes):
                best, rotation, text, words = new, angle, candidate, boxes
                sideways = vertical(words)
            if best >= 82 and not sideways:
                break
    return original, text, words, rotation, attempts, enhanced


def annotate(words, rotation):
    reasons = []
    for w in words:
        numeric = any(c.isdigit() for c in w["text"])
        mixed = bool(re.search(r"\d[ОоOoIilЗз]|[ОоOoIilЗз]\d", w["text"]))
        w["review"] = w["confidence"] < (NUMBER_THRESHOLD if numeric else WORD_THRESHOLD) or mixed
    if not words:
        reasons.append("Текст не распознан. Проверьте, не пропущено ли содержимое.")
    if any(w["review"] and any(c.isdigit() for c in w["text"]) for w in words):
        reasons.append("Сверьте выделенные числа с оригиналом.")
    if any(w["review"] and not any(c.isdigit() for c in w["text"]) for w in words):
        reasons.append("Есть слова с низкой уверенностью распознавания.")
    if rotation:
        reasons.append(f"Страница автоматически повёрнута на {rotation}° по часовой стрелке.")
    return reasons
