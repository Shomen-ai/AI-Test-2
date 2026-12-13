"""Извлечение текста из PDF, DOCX и изображений во временном каталоге одного запроса."""
import csv
import hashlib
import io
import os
import math
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageOps
from pypdfium2 import raw as pdfraw

from app.core.config import TESSDATA
from .grid import draft
from .quality import annotate, best_read, preview_uri
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

LIMIT_BYTES = 20 * 1024 * 1024
MAX_PAGES = 60
MAX_PIXELS = 20_000_000
BASE = Path(__file__).resolve().parent
TSV_HEADER = "level page_num block_num par_num line_num word_num left top width height conf text"


class InvalidDocument(ValueError):
    pass


class EngineUnavailable(RuntimeError):
    pass


def executable():
    if TESSDATA.is_dir():
        return sys.executable
    return shutil.which(os.environ.get("OCR_TESSERACT", "tesseract"))


def scan(image, folder):
    engine = executable()
    if not engine:
        raise EngineUnavailable("Не найден локальный Tesseract. Укажите OCR_TESSERACT.")
    path = folder / "page.png"
    image.save(path)
    if TESSDATA.is_dir():
        command = [engine, "-I", "-B", str(BASE / "ocr_worker.py"), str(path), str(TESSDATA.resolve())]
    else:
        command = [engine, str(path), "stdout", "-l", "rus+eng", "tsv"]
    try:
        proc = subprocess.run(command, capture_output=True, timeout=90, check=False)
    except subprocess.TimeoutExpired as exc:
        raise EngineUnavailable("Распознавание страницы превысило 90 секунд.") from exc
    except OSError as exc:
        raise EngineUnavailable("Не удалось запустить процесс OCR.") from exc
    if proc.returncode:
        raise EngineUnavailable("Ошибка Tesseract. Проверьте запуск и языковые данные rus и eng.")
    return parse_words(proc.stdout.decode("utf-8-sig"))


def parse_words(tsv):
    lines, words = {}, []
    # The C++ API emits data rows only, the standalone CLI includes a header.
    if not tsv.startswith("level\t"):
        tsv = "\t".join(TSV_HEADER.split()) + "\n" + tsv
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] != "5" or not row["text"].strip():
            continue
        key = tuple(row[k] for k in ("block_num", "par_num", "line_num"))
        lines.setdefault(key, []).append(row["text"])
        words.append({"line": len(lines), "text": row["text"], "confidence": float(row["conf"]),
                      "bbox": [int(row[k]) for k in ("left", "top", "width", "height")]})
    return "\n".join(" ".join(line) for line in lines.values()), words


def from_image(image, number, folder, preview=False):
    if image.width * image.height > MAX_PIXELS:
        raise InvalidDocument("Изображение слишком велико.")
    original, text, words, angle, attempts, enhanced = best_read(image, folder, scan)
    reasons = annotate(words, angle)
    size = list(image.size)
    result = {"page": number, "method": "ocr", "text": text, "words": words,
              "rotation": angle, "attempts": attempts, "contrast_enhanced": enhanced,
              "raster_size": size[::-1] if angle in (90, 270) else size,
              "review_reasons": reasons, "review": bool(reasons)}
    try:
        table = draft(original, angle, folder, scan)
    except EngineUnavailable:
        table = None
        reasons.append("Не удалось прочитать ячейки отдельно. Сверьте таблицу с оригиналом.")
        result["review"] = True
    if table is not None:
        result["table"] = table
        reasons.append("Сверьте таблицу, границы ячеек и итоговые суммы.")
        result["review"] = True
    if preview:
        result["preview"] = preview_uri(original.rotate(-angle, expand=True) if angle else original)
    return result


def has_scan(page, text, width, height):
    area = 0
    for obj in page.get_objects(filter=[pdfraw.FPDF_PAGEOBJ_IMAGE]):
        left, bottom, right, top = obj.get_bounds()
        area += abs((right - left) * (top - bottom))
        if area >= width * height * (0.03 if len(text) < 80 else 0.18):
            return True
    return False


def native_page(number, text, reasons):
    return {"page": number, "method": "text", "text": text,
            "review": bool(reasons), "review_reasons": reasons}


def read_pdf_page(page, number, text, folder, force, preview):
    w, h = page.get_size()
    if not (math.isfinite(w) and math.isfinite(h) and min(w, h) > 0):
        raise InvalidDocument("Недопустимый размер страницы PDF.")
    reasons = []
    if len(text) < 30:
        reasons.append("В текстовом слое мало текста.")
    damaged = sum(1 for c in text if (ord(c) < 32 and c not in "\r\n\t") or c == "�")
    if damaged:
        reasons.append("Текстовый слой содержит повреждённые символы.")
    mixed = bool(text) and has_scan(page, text, w, h)
    if text and not force and not mixed and damaged < max(3, len(text) * 0.02):
        return native_page(number, text, reasons)
    scale = 4 if math.ceil(w * 4) * math.ceil(h * 4) <= MAX_PIXELS else 3
    if math.ceil(w * scale) * math.ceil(h * scale) > MAX_PIXELS:
        if text and not force:
            return native_page(number, text, reasons + ["Растр превышает лимит. Изображения не проверены."])
        raise InvalidDocument("Недопустимый размер страницы PDF.")
    bitmap = page.render(scale=scale)
    try:
        result = from_image(bitmap.to_pil(), number, folder, preview)
    finally:
        bitmap.close()
    if text:
        if not result["text"]:
            return native_page(number, text, reasons + ["OCR не нашёл текст. Сохранён текстовый слой."])
        result["native_text"] = text
        result["review"] = True
        different = re.findall(r"\d+", text) != re.findall(r"\d+", result["text"])
        result["numbers_differ"] = different
        comparison = ("Последовательности чисел в OCR и текстовом слое PDF различаются."
                      if different else "Доступны два варианта текста страницы.")
        result["review_reasons"].append(comparison)
        # Prefer an intact digital layer when the scan adds little or no text.
        ratio = len(result["text"].split()) / max(1, len(text.split()))
        if not force and not damaged and (ratio < 0.8 or (len(text) >= 80 and ratio <= 1.1)):
            native = native_page(number, text, reasons + [comparison, "Сохранён исходный текстовый слой."])
            native["ocr_text"] = result["text"]
            native["numbers_differ"] = different
            if "table" in result:
                native["table"] = result["table"]
                native["raster_size"] = result["raster_size"]
                native["rotation"] = result["rotation"]
            if preview:
                native["preview"] = result["preview"]
            return native
    return result


def pdf_pages(data, folder, force, preview=False):
    result = []
    with pdfium.PdfDocument(data) as document:
        if not 0 < len(document) <= MAX_PAGES:
            raise InvalidDocument("Допускается от 1 до 60 страниц PDF.")
        for n in range(len(document)):
            page = document[n]
            try:
                tp = page.get_textpage()
                try:
                    text = tp.get_text_bounded().strip()
                finally:
                    tp.close()
                result.append(read_pdf_page(page, n+1, text, folder, force, preview))
            finally:
                page.close()
    return result


def docx_text(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(e.file_size for e in archive.infolist()) > 60*1024*1024:
            raise InvalidDocument("Содержимое DOCX превышает лимит.")
    doc = Document(io.BytesIO(data))
    chunks = []
    for el in doc.element.body.iterchildren():
        if el.tag.endswith("}p"):
            p = Paragraph(el, doc)
            if p.text.strip():
                chunks.append(p.text)
        elif el.tag.endswith("}tbl"):
            rows = [[c.text.replace("|", r"\|").replace("\n", "<br>") for c in r.cells]
                    for r in Table(el, doc).rows]
            if rows:
                rows.insert(1, ["---"]*len(rows[0]))
                chunks.extend("| "+" | ".join(row)+" |" for row in rows)
                chunks.append("")
    return [{"page": None, "method": "docx", "text": "\n".join(chunks), "review": True,
             "review_reasons": ["Сверьте колонтитулы, изображения, правки и сложные таблицы с исходным DOCX."]}]


def recognize(data, kind, force=False, preview=False):
    if not data or len(data) > LIMIT_BYTES:
        raise InvalidDocument("Допускается непустой файл до 20 МиБ.")
    with tempfile.TemporaryDirectory(prefix="ocr-") as temp:
        folder = Path(temp)
        try:
            if kind == "pdf":
                pages = pdf_pages(data, folder, force, preview)
            elif kind == "docx":
                pages = docx_text(data)
            elif kind in {"png", "jpg", "jpeg"}:
                with Image.open(io.BytesIO(data), formats=["PNG", "JPEG"]) as image:
                    if image.width*image.height > MAX_PIXELS:
                        raise InvalidDocument("Изображение слишком велико.")
                    pages = [from_image(ImageOps.exif_transpose(image), 1, folder, preview)]
            else:
                raise InvalidDocument("Поддерживаются PDF, DOCX, PNG и JPEG.")
        except (InvalidDocument, EngineUnavailable):
            raise
        except Exception as exc:
            raise InvalidDocument("Не удалось прочитать файл. Проверьте формат и защиту паролем.") from exc
    md = "\n\n".join((f"## Страница {p['page']}\n\n" if p["page"] else "") +
                      (p["text"] or "[Текст не извлечён]") for p in pages)
    summary = {"ocr_pages": sum(p["method"] == "ocr" for p in pages),
               "review_pages": sum(p["review"] for p in pages),
               "review_words": sum(w["review"] for p in pages for w in p.get("words", []))}
    return {"schema_version": "1.1", "summary": summary, "sha256": hashlib.sha256(data).hexdigest(),
            "pages": pages, "markdown": md, "needs_review": any(p["review"] for p in pages)}
