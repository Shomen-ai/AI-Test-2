"""Локальная сверка текста договора и приложений по формальным признакам."""
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cached_property
from itertools import islice, zip_longest
import re

_MAX_CHARS, _MAX_CLAUSES = 160_000, 500  # на документ
_MAX_FINDINGS, _MAX_FIELDS = 200, 80  # на пакет
_UNNUMBERED = "Без номера"
_NUMBER = r"\d{1,3}(?:\.\d{1,3}){0,6}"
_DATE = (r"\d{1,2}[./-]\d{1,2}[./-](?:\d{4}|\d{2})\b|"
         r"\d{1,2}»?\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)\s+\d{4}\b")
_HEADING = re.compile(
    r"^[ \t]*(?!\d{1,2}\.\d{1,2}\.\d{4}\b)"
    rf"(?:(?P<marked>{_NUMBER})[.)]|(?P<bare>\d{{1,3}}(?:\.\d{{1,3}}){{1,6}}))(?=\s|$)",
    re.MULTILINE,
)
_TARGET = re.compile(rf"\b(?:пункт[аеу]?|п\.)\s*({_NUMBER})\b", re.I)
_AMEND = re.compile(r"\b(?:изложить|заменить|изменить|исключить|дополнить|считать|излагается|читать)\b", re.I)
_FIELDS = (
    ("number", "Номер договора", re.compile(r"\bдоговор\b[^\n№]{0,80}?(?:№|N\b)\s*([\w/-][\w./-]{0,60})", re.I)),
    ("date", "Дата договора", re.compile(rf"\b(?:договор\b[^\n]{{0,100}}?\bот|дата договора)\s*(?::\s*)?«?({_DATE})", re.I)),
    ("inn", "ИНН", re.compile(r"\bИНН\s*(?::\s*)?(\d{10}(?:\d{2})?)\b", re.I)),
)
_RISKS = (
    (r"односторонн\w*|без согласия", "Упомянуто действие одной стороны.",
     "Уточните основания, срок и способ уведомления другой стороны."),
    (r"неустойк\w*|штраф\w*|пен(?:и|я|ей|ю)", "Упомянуты санкции.",
     "Сверьте основание начисления, ставку, период и предельную сумму."),
    (r"автоматическ\w* продл\w*|пролонг\w*", "Упомянуто продление.",
     "Проверьте срок продления и порядок отказа от него."),
    (r"не нес[её]т ответственности|без ограничени\w*|неограниченн\w* ответственност\w*",
     "Стоит проверить объём ответственности.", "Сопоставьте исключения и пределы ответственности обеих сторон."),
)
_MARKERS = {
    "amount": (
        re.compile(r"(?<!\w)(\d{1,18}(?:[ \u00a0\u202f]\d{3}){0,5}(?:[.,]\d{1,4})?)"
                   r"\s*(?:\([^()\n]{1,120}\)\s*)?(₽|%|[$€]|руб(?:лей|ля|ль)?\b|RUB\b|USD\b|EUR\b)", re.I),
        "Различаются суммы или ставки.", "Сверьте сумму, валюту, ставку и порядок расчёта."),
    "deadline": (
        re.compile(rf"\b(?:{_DATE}|\d{{1,5}}\s*(?:\([^()\n]{{1,60}}\)\s*)?"
                   r"(?:(?:рабоч\w*|календарн\w*|банковск\w*)\s+)?"
                   r"(?:дней|дн[яеию]?|день|суток|сутки|час\w*|недел\w*|месяц\w*|год\w*|лет))\b", re.I),
        "Различаются даты или сроки.", "Сверьте дату, начало отсчёта и тип дней."),
    "negation": (
        re.compile(r"\b(?:не|нет|без|запрещается|нельзя)\b(?:\s+\w+)?", re.I),
        "Различается отрицание.", "Уточните, какая сторона вправе или обязана совершить действие."),
}


def _source(doc, page, clause, text):
    return {"role": doc["role"], "document": doc["name"], "page": page, "clause": clause, "quote": text}


def _quote(text, offset):
    start = max(0, offset - 100)
    return text[start:start + 320]


def _finding(kind, source, message, suggestion, reference=None, level="review"):
    result = {**source, "kind": kind, "level": level, "message": message, "suggestion": suggestion}
    if reference is not None:
        result["reference"] = reference
    return result


def _normalize(text):
    return " ".join(text.casefold().split())


def _marker_value(kind, match):
    if kind != "amount":
        return _normalize(match[0])
    number = Decimal("".join(match[1].split()).replace(",", "."))
    currency = match[2].casefold()
    if currency.startswith("руб") or currency == "₽":
        currency = "rub"
    return number, currency


@dataclass
class _Clause:
    number: str
    parts: list[dict] = field(default_factory=list)

    @cached_property
    def text(self):
        return "\n".join(p["quote"] for p in self.parts)

    @cached_property
    def body(self):
        return _normalize(_HEADING.sub("", self.text, count=1))

    @cached_property
    def target(self):
        match = _TARGET.search(self.text)
        return match[1] if match else None

    @cached_property
    def markers(self):
        return {kind: [(_marker_value(kind, m), m.start()) for m in pattern.finditer(self.text)]
                for kind, (pattern, _, _) in _MARKERS.items()}

    def source(self, offset=0):
        """Цитата ограничена одной страницей, даже когда пункт занимает несколько."""
        for part in self.parts:
            if offset < len(part["quote"]):
                return {**part, "quote": _quote(part["quote"], offset)}
            offset -= len(part["quote"]) + 1
        return {**self.parts[-1], "quote": self.parts[-1]["quote"][-320:]}


def _ocr_review(doc, page, text, headings, previous):
    # В OCR строки нумеруются с единицы. В первую очередь показываем сомнительное число.
    words = (w for w in page.get("words", []) if w.get("review"))
    word = min(words, key=lambda w: not any(c.isdigit() for c in w["text"]), default=None)
    offset, clause = 0, ""
    if word:
        lines = text.splitlines(keepends=True)
        i = word["line"] - 1
        if 0 <= i < len(lines) and word["text"] in lines[i]:
            offset = sum(map(len, lines[:i])) + lines[i].index(word["text"])
            clause = next((h[h.lastgroup] for h in reversed(headings) if h.start() <= offset), previous)
    reasons = " ".join(page.get("review_reasons", []))
    if not text:
        reasons = "Текст не извлечён. " + reasons
    return _finding(
        "ocr", _source(doc, page["page"], clause, _quote(text, offset)),
        reasons or "Нужна сверка распознавания.",
        "Сопоставьте текст и числа с оригиналом до проверки условий.",
        level="warning" if not text or page.get("numbers_differ") else "review",
    )


def _structure(doc, findings):
    clauses = []
    remaining = _MAX_CHARS
    reviewed = False
    for page in doc["pages"]:
        if not remaining:
            return clauses, True
        text = page["text"][:remaining].strip()
        number = page["page"]
        remaining -= len(page["text"])
        headings = list(islice(_HEADING.finditer(text), _MAX_CLAUSES + 1))
        if page.get("review") or page.get("numbers_differ") or not text:
            reviewed = True
            findings.append(_ocr_review(doc, page, text, headings, clauses[-1].number if clauses else _UNNUMBERED))
        prefix = text[:headings[0].start()].strip() if headings else text
        if prefix:
            if not clauses:
                clauses.append(_Clause(_UNNUMBERED))
            clauses[-1].parts.append(_source(doc, number, clauses[-1].number, prefix))
        for i, match in enumerate(headings):
            if len(clauses) >= _MAX_CLAUSES:
                return clauses, True
            end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
            part = _source(doc, number, match[match.lastgroup], text[match.start():end].strip())
            clauses.append(_Clause(part["clause"], [part]))
        if remaining < 0:
            return clauses, True
    if not reviewed and (doc.get("needs_review") or not clauses):
        findings.append(_finding("ocr", _source(doc, None, "", ""), "Нужна сверка документа.",
                                 "Проверьте полноту извлечённого текста по оригиналу."))
    return clauses, False


def _fields(clauses):
    for clause in clauses:
        for kind, label, pattern in _FIELDS:
            for match in pattern.finditer(clause.text):
                yield {**clause.source(match.start(1)), "kind": kind, "label": label,
                       "value": match[1], "verified": False}


def _index(clauses, findings):
    index, bodies = {}, {}
    for clause in clauses:
        number = clause.number
        if number in index:
            if index[number]:
                findings.append(_finding("duplicate", clause.source(), "Повторяется номер пункта.",
                                         "Уточните нумерацию и ссылки перед сравнением.", index[number].source()))
            index[number] = None  # Не выбираем произвольно одну из редакций.
        else:
            index[number] = clause
            if len(clause.body) >= 15 and clause.body in bodies:
                findings.append(_finding("duplicate", clause.source(), "Повторяется текст пункта.",
                                         "Уточните, к каким случаям относится каждый пункт.", bodies[clause.body].source()))
            bodies[clause.body] = clause
    return index


def _risks(clauses):
    for clause in clauses:
        for pattern, message, suggestion in _RISKS:
            match = re.search(rf"\b(?:{pattern})\b", clause.text, re.I)
            if match:
                yield _finding("risk", clause.source(match.start()), message, suggestion)


def _first_change(current, other):
    """Позиции первого различающегося слова в исходниках с разными пробелами."""
    def words(clause):
        heading = _HEADING.match(clause.text)
        return re.compile(r"\S+").finditer(clause.text, heading.end() if heading else 0)

    for new, old in zip_longest(words(current), words(other)):
        if not new or not old or new[0].casefold() != old[0].casefold():
            return (new.start() if new else len(current.text), old.start() if old else len(other.text))
    return 0, 0


def _differences(current, other):
    if current.body == other.body:
        return
    detailed = False
    new_pos, old_pos = _first_change(current, other)
    for kind, (_, message, suggestion) in _MARKERS.items():
        new, old = current.markers[kind], other.markers[kind]
        i = 0
        while i < min(len(new), len(old)) and new[i][0] == old[i][0]:
            i += 1
        if i < max(len(new), len(old)):
            detailed = True
            yield _finding(kind, current.source(new[i][1] if i < len(new) else new_pos), message, suggestion,
                           other.source(old[i][1] if i < len(old) else old_pos), level="warning")
    if not detailed:
        yield _finding("changed", current.source(new_pos), "Формулировки различаются.",
                       "Сопоставьте права, обязанности и условия исполнения.", other.source(old_pos))


def _compare(current, other, name, role):
    """Дополнения сверяются только по затронутым пунктам."""
    partial = role == "supplement" or (role == "base" and any(
        c and c.target and _AMEND.search(c.text) for c in current.values()))
    for number, clause in current.items():
        if clause is None:
            continue
        if partial and number == _UNNUMBERED and not clause.target and len(current) > 1:
            continue
        target = clause.target if partial and clause.target else number
        if target in other:
            if other[target]:
                yield from _differences(clause, other[target])
        elif partial:
            yield _finding("reference", clause.source(), f"В «{name}» не найден пункт {target}.",
                           "Проверьте ссылку и редакцию договора.")
        elif number != _UNNUMBERED:
            yield _finding("added", clause.source(), f"В «{name}» нет пункта с таким номером.",
                           "Проверьте добавление условия или изменение нумерации.")
    if not partial:
        for number, clause in other.items():
            if clause and number != _UNNUMBERED and number not in current:
                yield _finding("missing", clause.source(), "В проверяемом документе нет пункта с таким номером.",
                               "Проверьте, перенесено ли условие под другой номер или исключено.")


def analyze(documents: list[dict]) -> dict:
    """Сравнить один проверяемый документ с остальными материалами пакета."""
    candidate, = (d for d in documents if d["role"] == "candidate")
    findings, clauses, indexes, seen = [], [], [], {}
    limits = []
    for doc in [candidate, *(d for d in documents if d is not candidate)]:
        group, cut = _structure(doc, findings)
        clauses.extend(group)
        if cut:
            limits.append(_finding("limit", _source(doc, None, "", ""),
                                   "Превышен объём текста или число пунктов. Сравнение документа пропущено.",
                                   "Разделите документ на части и повторите сверку.", level="warning"))
        if doc.get("sha256") and doc["sha256"] in seen:
            findings.append(_finding("duplicate", _source(doc, None, "", ""), "Совпадает содержимое файлов.",
                                     "Проверьте выбор редакций.", seen[doc["sha256"]]))
            continue
        seen[doc.get("sha256")] = _source(doc, None, "", "")
        indexes.append((doc, _index(group, findings), cut))
        if doc["role"] in {"candidate", "supplement"}:
            findings.extend(_risks(group))
    _, current, incomplete = indexes[0]
    for doc, other, cut in indexes[1:]:
        if cut or incomplete or not current or not other:
            continue
        if doc["role"] == "supplement":
            findings.extend(_compare(other, current, candidate["name"], doc["role"]))
        else:
            findings.extend(_compare(current, other, doc["name"], doc["role"]))
    fields = list(islice(_fields(clauses), _MAX_FIELDS + 1))
    if len(fields) > _MAX_FIELDS or len(findings) + len(limits) > _MAX_FINDINGS:
        limits.append(_finding("limit", _source(candidate, None, "", ""), "Выведена только часть результатов.",
                               "Разделите пакет на части и повторите сверку.", level="warning"))
    findings = (limits + findings)[:_MAX_FINDINGS]
    return {
        "clauses": [p for c in clauses for p in c.parts],
        "findings": findings, "fields": fields[:_MAX_FIELDS], "truncated": bool(limits),
        "summary": f"Документов — {len(documents)}. Пунктов и фрагментов — {len(clauses)}. "
                   f"Замечаний для сверки — {len(findings)}." + (" Проверка неполная." if limits else ""),
    }
