from unittest import TestCase
from unittest.mock import Mock

from src.llm.claims import ExtractedClaim
from src.models.fragment import DocumentFragment, FragmentKind
from src.parser.fragments import chunks
from src.parser.text import markdown_fragments, txt_fragments
from src.worker.prepare import PreparedFragment, persist_fragments


class TextFragmentsTest(TestCase):
    def test_markdown_keeps_heading_and_requirement_with_original_lines(self):
        text = "# Регламент\n\n## 2.1. Интервал\n\nПроверка — **12 месяцев**.\n\n## 3.1. Журнал\n\nХранить **90 дней**.\n"
        title, interval, journal = markdown_fragments(text.encode())
        self.assertEqual(interval.text, "## 2.1. Интервал\n\nПроверка — **12 месяцев**.")
        self.assertEqual((interval.section, interval.line_start, interval.line_end), ("2.1", 3, 5))
        self.assertEqual(journal.line_start, 7)
        self.assertTrue(all(fragment.text in text for fragment in (title, interval, journal)))

    def test_markdown_keeps_code_fence_inside_section(self):
        text = "## Условия\n\n```text\n# Пример\n```\n\nТребование.\n"
        [fragment] = markdown_fragments(text.encode())
        self.assertEqual(fragment.text, text.strip())

    def test_adjacent_sentences_share_context_and_keep_line_numbers(self):
        first = "В предыдущем разделе описана подготовка оборудования."
        requirement = "Фильтр заменяют каждые 12 месяцев."
        condition = "Это требование действует только при штатной эксплуатации."
        text = f"{first} {requirement}\n{condition}"
        left, right = chunks(text, max_chars=96)
        self.assertEqual(left, (f"{first} {requirement}", 1, 1, 0))
        self.assertEqual(right, (f"{requirement}\n{condition}", 1, 2, len(requirement)))

    def test_words_are_preserved_when_one_sentence_exceeds_the_limit(self):
        text = "длинный текст " * 400
        parts = list(chunks(text))
        self.assertGreater(len(parts), 1)
        self.assertGreater(parts[1][3], 0)
        self.assertTrue(all(len(part) <= 3200 and part in text for part, *_ in parts))
        self.assertEqual(sum(part[overlap:].count("текст") for part, _, _, overlap in parts), 400)

    def test_shared_claim_is_saved_once(self):
        quote = "Фильтр заменяют каждые 12 месяцев."
        claim = ExtractedClaim(entity="фильтр", attribute="интервал замены", value=12, unit=None, modality=None, conditions=None, quote=quote)
        condition = "Только при штатной эксплуатации."
        enriched = claim.model_copy(update={"conditions": condition})
        left = DocumentFragment(id=1, kind=FragmentKind.text, source_text="Подготовка завершена. " + quote)
        right = DocumentFragment(id=2, kind=FragmentKind.text, source_text=f"{quote} {condition}")
        session = Mock()
        persist_fragments(session, [PreparedFragment(left, [claim], 0), PreparedFragment(right, [enriched], len(quote))])
        self.assertEqual(session.add.call_count, 1)
        saved = session.add.call_args.args[0]
        self.assertEqual(saved.fragment_id, 2)
        self.assertEqual(saved.conditions, condition)
