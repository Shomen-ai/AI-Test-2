"""Проверки структуры, цитирования и сопоставления договоров без модели."""
import hashlib
import unittest

from app.modules.contracts.analysis import analyze


def document(role, *texts, name=None):
    text = "\n\n".join(texts)
    return {
        "name": name or f"{role}.pdf", "role": role,
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "pages": [{"page": n, "method": "text", "text": t, "review": False, "review_reasons": []}
                  for n, t in enumerate(texts, 1)],
        "markdown": text, "needs_review": False, "summary": {},
    }


class ContractAnalysisTest(unittest.TestCase):
    def test_exact_page_fragments_keep_number_across_page_break(self):
        doc = document("candidate", "1. Цена\r\n  1.1. Оплата до",
                       "20.12.2026 включительно.\n2) Отгрузка")
        rows = analyze([doc])["clauses"]
        self.assertEqual([(r["clause"], r["page"]) for r in rows],
                         [("1", 1), ("1.1", 1), ("1.1", 2), ("2", 2)])
        for row in rows:
            self.assertIn(row["quote"], doc["pages"][row["page"] - 1]["text"])
            self.assertTrue(row["quote"])
            self.assertEqual(row["document"], "candidate.pdf")

    def test_docx_preserves_unknown_page_and_review_reason(self):
        doc = document("candidate", "Оплата по счёту.", name="Договор.docx")
        doc["pages"][0].update(method="docx", page=None, review=True, review_reasons=["Сверьте таблицы."])
        doc["needs_review"] = True
        report = analyze([doc])
        self.assertIsNone(report["clauses"][0]["page"])
        issue, = report["findings"]
        self.assertIn("таблицы", issue["message"])
        self.assertIsNone(issue["page"])

    def test_low_quality_and_empty_pages_are_not_silently_discarded(self):
        doc = document("candidate", "1. Цена 5 ООО рублей", "")
        doc["pages"][0].update(method="ocr", review=True, numbers_differ=True,
                               review_reasons=["Числа различаются."])
        doc["needs_review"] = True
        issues = analyze([doc])["findings"]
        self.assertEqual([(f["kind"], f["page"]) for f in issues], [("ocr", 1), ("ocr", 2)])
        self.assertIn("Числа", issues[0]["message"])
        self.assertEqual(issues[1]["quote"], "")

    def test_subclauses_without_trailing_dot_and_changed_values_on_next_page(self):
        old = document("base", "3.10 Покупатель платит", "1 000,00 руб. за 5 рабочих дней.")
        new = document("candidate", "3.10 Покупатель не платит", "2 000,00 руб. за 5 календарных дней.")
        report = analyze([old, new])
        issues = {f["kind"]: f for f in report["findings"]}
        self.assertEqual(set(issues), {"negation", "amount", "deadline"})
        for kind, issue in issues.items():
            page = 1 if kind == "negation" else 2
            self.assertEqual(issue["clause"], "3.10")
            self.assertEqual(issue["page"], page)
            self.assertIn(issue["quote"], new["pages"][page - 1]["text"])
            self.assertEqual(issue["reference"]["page"], page)
            self.assertIn(issue["reference"]["quote"], old["pages"][page - 1]["text"])
            self.assertEqual(issue["reference"]["document"], "base.pdf")
            self.assertTrue(issue["suggestion"])

    def test_template_and_previous_are_compared_independently(self):
        old = document("previous", "1. Отгрузка до 02.03.2027.\n2. Склад")
        template = document("template", "1. Отгрузка до 03.03.2027.\n3. Расходы продавца")
        new = document("candidate", "1. Отгрузка до 03.03.2027.\n3. Расходы покупателя")
        issues = analyze([old, new, template])["findings"]
        self.assertCountEqual([(f["kind"], f["clause"]) for f in issues],
                              [("deadline", "1"), ("missing", "2"), ("added", "3"), ("changed", "3")])
        self.assertEqual(next(f for f in issues if f["kind"] == "changed")["reference"]["role"], "template")
        self.assertIn("Склад", next(f for f in issues if f["kind"] == "missing")["quote"])

    def test_equivalent_amounts_and_heading_style_are_not_amount_changes(self):
        old = document("base", "1) Цена 1 200,00 руб.")
        new = document("candidate", "1. Цена 1200 ₽")
        self.assertNotIn("amount", [f["kind"] for f in analyze([old, new])["findings"]])

    def test_same_document_and_repeated_numbers_are_flagged_without_arbitrary_match(self):
        old = document("base", "1. Цена 100 руб.\n1. Цена 200 руб.")
        new = document("candidate", "1. Цена 300 руб.")
        copy = document("previous", "1. Цена 300 руб.")
        issues = analyze([old, new, copy])["findings"]
        self.assertEqual([f["kind"] for f in issues], ["duplicate", "duplicate"])
        self.assertTrue(all(f.get("reference") for f in issues))

    def test_single_document_flags_repeated_text_and_reviewable_terms(self):
        doc = document("candidate", "1. Подписать акт приёмки.\n2. Подписать акт приёмки.\n"
                                    "3. Исполнитель вправе менять цену в одностороннем порядке.")
        issues = analyze([doc])["findings"]
        self.assertCountEqual([(i["kind"], i["clause"]) for i in issues], [("duplicate", "2"), ("risk", "3")])
        self.assertTrue(all(i["message"] and i["suggestion"] for i in issues))

    def test_fields_are_grounded_unverified_and_skip_payment_deadline(self):
        doc = document("candidate", "ДОГОВОР поставки № А-42/7 от 01.02.2026\n"
                                    "ИНН 1234567890, ИНН: 123456789012\n1. Оплатить до 10.02.2026.")
        fields = analyze([doc])["fields"]
        self.assertCountEqual([(f["kind"], f["value"]) for f in fields],
                              [("number", "А-42/7"), ("date", "01.02.2026"),
                               ("inn", "1234567890"), ("inn", "123456789012")])
        for item in fields:
            self.assertIn(item["value"], item["quote"])
            self.assertFalse(item["verified"])

    def test_supplements_use_the_referenced_number_instead_of_local_heading(self):
        new = document("candidate", "1. Предмет\n4.1 Цена 30 000 руб.")
        extra = document("supplement", "1. Пункт 4.1 изложить в редакции «Цена 35 000 руб.»")
        other = document("supplement", "1. Изменить пункт 7.3 договора.", name="Дополнение.pdf")
        issues = analyze([new, extra, other])["findings"]
        self.assertCountEqual([f["kind"] for f in issues], ["amount", "reference"])
        change = next(f for f in issues if f["kind"] == "amount")
        self.assertEqual({change["clause"], change["reference"]["clause"]}, {"1", "4.1"})
        self.assertIn("7.3", next(f for f in issues if f["kind"] == "reference")["message"])

    def test_candidate_amendment_does_not_remove_other_base_clauses(self):
        base = document("base", "1. Предмет\n2. Срок 5 дней.")
        new = document("candidate", "1. В п. 2 договора заменить срок на 10 дней.")
        issues = analyze([base, new])["findings"]
        self.assertEqual([f["kind"] for f in issues], ["deadline"])
        self.assertEqual(issues[0]["reference"]["clause"], "2")

    def test_large_documents_report_incomplete_coverage(self):
        doc = document("candidate", "\n".join(f"{n}. Срок 1 день" for n in range(1, 999)))
        result = analyze([doc])
        self.assertTrue(result["truncated"])
        self.assertIn("limit", [f["kind"] for f in result["findings"]])
        self.assertLess(len(result["clauses"]), 998)

    def test_amendment_with_matching_local_number_has_no_phantom_missing_clause(self):
        base = document("base", "1. Срок 3 дня.\n2. Предмет")
        new = document("candidate", "1. Пункт 1 договора изложить в редакции «Срок 2 дня».")
        self.assertEqual([f["kind"] for f in analyze([base, new])["findings"]], ["deadline"])

    def test_supplement_preamble_is_not_matched_to_a_contract_preamble(self):
        new = document("candidate", "Договор № 1 от 01.01.2026\n1. Предмет\n2. Срок 3 дня.")
        extra = document("supplement", "Допсоглашение от 05.02.2026\n1. Пункт 2. Срок 4 дня.")
        changes = analyze([new, extra])["findings"]
        self.assertEqual([f["kind"] for f in changes], ["deadline"])
        self.assertEqual(changes[0]["reference"]["clause"], "2")

    def test_quote_of_wording_change_shows_the_difference_in_a_long_clause(self):
        start = "2. " + "Общие условия. " * 50
        old = document("previous", start + "Доставка покупателем.")
        new = document("candidate", start + "Доставка продавцом.")
        issue, = analyze([new, old])["findings"]
        self.assertIn("продавцом", issue["quote"])
        self.assertIn("покупателем", issue["reference"]["quote"])

    def test_date_on_its_own_line_does_not_replace_a_subclause_number(self):
        new = document("candidate", "4.1.10 Услуга оказывается до\n15.05.2027 года.")
        row, = analyze([new])["clauses"]
        self.assertEqual(row["clause"], "4.1.10")

    def test_negation_moves_between_obligations_in_one_clause(self):
        old = document("base", "1. Не оплатить товар и принять груз.")
        new = document("candidate", "1. Оплатить товар и не принять груз.")
        issue, = analyze([new, old])["findings"]
        self.assertEqual(issue["kind"], "negation")

    def test_truncation_identifies_affected_document_and_prevents_false_removals(self):
        old = document("previous", "1. Услуги\n2. Порядок приёмки")
        new = document("candidate", "1. Услуги\n2. Порядок приёмки")
        extra = document("template", "1. Услуги" + " " * 200_000 + "\n2. Порядок приёмки")
        issues = analyze([old, new, extra])["findings"]
        self.assertIn(("limit", "template.pdf"), [(i["kind"], i["document"]) for i in issues])
        self.assertNotIn("missing", [i["kind"] for i in issues])

    def test_removed_amount_points_to_the_replacement_on_a_later_page(self):
        old = document("previous", "1. Цена", "10 000 руб.")
        new = document("candidate", "1. Цена", "По отдельному счёту.")
        issue, = analyze([new, old])["findings"]
        self.assertEqual(issue["kind"], "amount")
        self.assertEqual(issue["page"], 2)
        self.assertEqual(issue["reference"]["page"], 2)

    def test_low_confidence_word_anchors_ocr_review_on_affected_clause(self):
        doc = document("candidate", "1. " + "Общие условия. " * 50 + "\n2. Стоимость 5ОО рублей.")
        doc["pages"][0].update(method="ocr", review=True, words=[
            {"line": 2, "text": "5ОО", "review": True, "confidence": 40.0}
        ])
        issue, = analyze([doc])["findings"]
        self.assertEqual(issue["clause"], "2")
        self.assertIn("5ОО", issue["quote"])

    def test_field_and_finding_outputs_are_bounded_and_marked_incomplete(self):
        doc = document("candidate", "\n".join(f"{n}. Штраф {n} %. ИНН 1234567890" for n in range(1, 400)))
        report = analyze([doc])
        self.assertTrue(report["truncated"])
        self.assertEqual(report["findings"][0]["kind"], "limit")
        self.assertLess(len(report["fields"]), 399)
        self.assertLess(len(report["findings"]), 399)
