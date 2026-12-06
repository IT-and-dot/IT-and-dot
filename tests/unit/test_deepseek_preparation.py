import json
from unittest import TestCase
from unittest.mock import Mock, patch

from src.llm.chat import ModelOutputTruncated, ModelTemporarilyUnavailable
from src.llm.claims import ClaimExtractor, ExtractedClaim
from src.models.fragment import FragmentKind
from src.models.processing_job import PreparationCheckpoint
from src.parser.fragments import Fragment, chunks
from src.repositories.processing_jobs import Attempt
from src.worker.prepare import extract_claims


class DeepSeekPreparation(TestCase):
    def setUp(self):
        heading = "## Только для версии A"
        text = heading + "\n" + " ".join(
            f"Проверка номер {index} выполняется перед началом эксплуатации оборудования."
            for index in range(24)
        )
        self.heading = heading
        self.fragment = Fragment(FragmentKind.text, text=text)
        self.parts = list(chunks(text, max_chars=650, fallback_overlap=80))
        self.checkpoint = PreparationCheckpoint(job_id=1, ordinal=2, fingerprint="sample", claims=[])
        self.extractor = Mock()
        self.extractor.chat.uses_organizer_deepseek = True

    def extract(self, attempt):
        return extract_claims(
            Mock(), Attempt(1, attempt), self.checkpoint, self.extractor, self.fragment.text, self.fragment,
        )

    @patch("src.worker.prepare.save_checkpoint")
    def test_truncation_splits_and_rate_limit_resumes_at_failed_part(self, save):
        first, second = [part[0] for part in self.parts[:2]]
        claim = ExtractedClaim(
            entity="фильтр", attribute="проверка", value=True, unit=None, modality=None,
            conditions="Для версии A", quote="перед началом эксплуатации оборудования.",
        )
        self.extractor.extract.side_effect = [
            ModelOutputTruncated(), [claim], ModelTemporarilyUnavailable("429", 60, pause_queue=True),
        ]
        with self.assertRaises(ModelTemporarilyUnavailable):
            self.extract(1)
        self.assertEqual(self.checkpoint.next_part, 2)
        self.assertEqual(self.extractor.extract.call_args_list[1].args, (first,))
        self.assertEqual(self.extractor.extract.call_args.kwargs, {"heading": self.heading})
        self.assertEqual(save.call_count, 2)

        self.extractor.extract.reset_mock(side_effect=True, return_value=True)
        self.extractor.extract.return_value = [claim]
        self.assertEqual(self.extract(2), [claim])
        self.assertEqual(self.extractor.extract.call_args_list[0].args, (second,))
        self.assertEqual(self.extractor.extract.call_count, len(self.parts) - 1)

    @patch("src.worker.prepare.save_checkpoint")
    def test_second_gateway_timeout_schedules_split_after_provider_delay(self, save):
        self.extractor.extract.side_effect = [ModelTemporarilyUnavailable("504", 60)] * 2
        for attempt, next_part in ((1, 0), (2, 1)):
            with self.assertRaises(ModelTemporarilyUnavailable):
                self.extract(attempt)
            self.assertEqual(self.checkpoint.next_part, next_part)
            self.assertEqual(self.extractor.extract.call_args.args, (self.fragment.text,))
        self.assertEqual(save.call_count, 2)

    @patch("src.worker.prepare.save_checkpoint")
    def test_rate_limit_on_full_fragment_does_not_schedule_split(self, save):
        self.extractor.extract.side_effect = ModelTemporarilyUnavailable("429", 60, pause_queue=True)
        with self.assertRaises(ModelTemporarilyUnavailable):
            self.extract(1)
        self.assertIsNone(self.checkpoint.next_part)
        save.assert_not_called()

    def test_deepseek_extraction_sends_limits_and_detects_truncated_reply(self):
        env = {"LLM_BASE_URL": "https://ai.itmai.ru/v1", "LLM_MODEL": "deepseek-v4.1-flash"}
        with patch.dict("os.environ", env), patch("src.llm.chat.build_opener") as opener:
            request = opener.return_value.open
            request.return_value.__enter__.return_value.read.return_value = (
                b'{"choices":[{"finish_reason":"length","message":{"content":"{"}}]}'
            )
            with self.assertRaises(ModelOutputTruncated):
                ClaimExtractor().extract("Проверить фильтр.")
            payload = json.loads(request.call_args.args[0].data)
            self.assertEqual(payload["reasoning_effort"], "none")
            self.assertEqual(payload["max_tokens"], 1800)
