import os
from unittest import TestCase
from unittest.mock import patch
from urllib.error import URLError

from src.llm.hypotheses import HypothesisGenerator, Source

LEFT = Source("Проверку проводят каждые 12 месяцев.", "Проверку проводят каждые 12 месяцев.")
RIGHT = Source(
    "Проверку проводят каждые 18 месяцев.",
    "Проверку проводят каждые 18 месяцев. В программу обслуживания добавлен постоянный контроль.",
)


class GroundedHypotheses(TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"LLM_BASE_URL": "https://example.test/v1", "LLM_MODEL": "test"})
        self.addCleanup(env.stop)
        env.start()
        self.generator = HypothesisGenerator()

    def test_exact_basis_is_required(self):
        explanation = "Указаны разные интервалы."
        response = ('{"result":{"hypothesis":"Интервал мог измениться после пересмотра программы.",'
                    '"source":2,"quote":"В программу обслуживания добавлен постоянный контроль."}}')
        with patch("src.llm.chat.ChatCompletions.complete_json", return_value=response) as complete:
            hypothesis = self.generator.generate(explanation, (LEFT, RIGHT))
            self.assertIn("Основание в источнике № 2", hypothesis)
            self.assertIn("В программу обслуживания добавлен постоянный контроль.", hypothesis)
            complete.return_value = response.replace("постоянный", "ежедневный")
            self.assertIsNone(self.generator.generate(explanation, (LEFT, RIGHT)))
            complete.return_value = response.replace('"source":2', '"source":1')
            self.assertIsNone(self.generator.generate(explanation, (LEFT, RIGHT)))

    def test_plain_requirements_do_not_trigger_a_request(self):
        with patch("src.llm.chat.ChatCompletions.complete_json") as complete:
            right = Source(RIGHT.requirement, RIGHT.requirement)
            self.assertIsNone(self.generator.generate("Указаны разные интервалы.", (LEFT, right)))
            complete.assert_not_called()

    def test_nearby_text_can_support_a_hypothesis(self):
        basis = "Производитель обновил программу обслуживания."
        source = Source(RIGHT.requirement, RIGHT.requirement, (basis,))
        response = ('{"result":{"hypothesis":"Интервал мог измениться после обновления программы.",'
                    '"source":2,"quote":"' + basis + '"}}')
        with patch("src.llm.chat.ChatCompletions.complete_json", return_value=response):
            self.assertIn(basis, self.generator.generate("Указаны разные интервалы.", (LEFT, source)))

    def test_invalid_reply_does_not_disable_later_hypotheses(self):
        response = '{"result": null}'
        with patch("src.llm.chat.ChatCompletions.complete_json", side_effect=["", response]) as complete:
            self.assertIsNone(self.generator.generate("Указаны разные интервалы.", (LEFT, RIGHT)))
            self.assertTrue(self.generator.available)
            self.assertIsNone(self.generator.generate("Указаны разные интервалы.", (LEFT, RIGHT)))
            self.assertEqual(complete.call_count, 2)

    def test_provider_failure_does_not_prevent_results(self):
        with patch("src.llm.chat.ChatCompletions.complete_json", side_effect=URLError("unavailable")) as complete:
            self.assertIsNone(self.generator.generate("Указаны разные интервалы.", (LEFT, RIGHT)))
            self.assertFalse(self.generator.available)
            self.assertIsNone(self.generator.generate("Указаны разные интервалы.", (LEFT, RIGHT)))
            complete.assert_called_once()
