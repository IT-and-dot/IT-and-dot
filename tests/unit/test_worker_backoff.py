from datetime import datetime, timezone
from email.message import Message
from subprocess import CompletedProcess
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

from src.llm.chat import ChatCompletions, ModelTemporarilyUnavailable
from src.models.processing_job import JobStatus, ProcessingJob
from src.repositories.processing_jobs import Attempt
from src.worker.main import run_attempt


class WorkerBackoff(TestCase):
    def test_rate_limit_preserves_provider_delay(self):
        headers = Message()
        headers["Retry-After"] = "75"
        headers["rate_limit_type"] = "max_parallel_requests"
        response = HTTPError("http://model.test", 429, "Too many requests", headers, None)
        with patch.dict("os.environ", {"LLM_BASE_URL": "http://model.test", "LLM_MODEL": "test"}):
            with patch("src.llm.chat.build_opener") as opener:
                opener.return_value.open.side_effect = response
                with self.assertLogs("src.llm.chat", level="WARNING") as logs:
                    with self.assertRaises(ModelTemporarilyUnavailable) as failure:
                        ChatCompletions().complete_json("Extract", "Example")
        self.assertEqual(failure.exception.retry_after, 75)
        self.assertTrue(failure.exception.pause_queue)
        self.assertIn("limit=max_parallel_requests, retry_after=75 seconds", logs.output[0])

    def test_worker_requeues_document_and_pauses_dispatch(self):
        job = ProcessingJob(status=JobStatus.running, attempt_count=1)
        started = datetime.now(timezone.utc)
        with patch("src.worker.main.subprocess.run", return_value=CompletedProcess([], 5, stdout=b"75\n")):
            with patch("src.worker.main.session_factory"), patch("src.worker.main.running_attempt", return_value=job):
                pause = run_attempt(Attempt(1, 1), 300, 3)
        self.assertEqual(pause, 75)
        self.assertEqual(job.status, JobStatus.queued)
        self.assertGreaterEqual((job.available_at - started).total_seconds(), 75)

    def test_gateway_timeout_requeues_job_without_pausing_dispatch(self):
        env = {"LLM_BASE_URL": "http://model.test", "LLM_MODEL": "test"}
        response = HTTPError("http://model.test", 504, "Gateway timeout", Message(), None)
        with patch.dict("os.environ", env), patch("src.llm.chat.build_opener") as opener:
            opener.return_value.open.side_effect = response
            with self.assertRaises(ModelTemporarilyUnavailable) as failure:
                ChatCompletions().complete_json("Extract", "Example")
        self.assertFalse(failure.exception.pause_queue)

        job = ProcessingJob(status=JobStatus.running, attempt_count=1)
        started = datetime.now(timezone.utc)
        process = CompletedProcess([], 6, stdout=b"60\n")
        with (
            patch("src.worker.main.subprocess.run", return_value=process),
            patch("src.worker.main.session_factory"),
            patch("src.worker.main.running_attempt", return_value=job),
        ):
            pause = run_attempt(Attempt(1, 1), 300, 3)
        self.assertEqual(pause, 0)
        self.assertEqual(job.status, JobStatus.queued)
        self.assertGreaterEqual((job.available_at - started).total_seconds(), 60)

    def test_temporary_outage_past_attempt_limit_remains_queued(self):
        for is_comparison in (False, True):
            with self.subTest(is_comparison=is_comparison):
                job = ProcessingJob(status=JobStatus.running, attempt_count=5)
                started = datetime.now(timezone.utc)
                with patch("src.worker.main.subprocess.run", return_value=CompletedProcess([], 5, stdout=b"60\n")):
                    with patch("src.worker.main.session_factory"), patch("src.worker.main.running_attempt", return_value=job):
                        pause = run_attempt(Attempt(1, 5, is_comparison=is_comparison), 300, 3)
                self.assertEqual(pause, 60)
                self.assertEqual(job.status, JobStatus.queued)
                self.assertIsNone(job.finished_at)
                self.assertGreaterEqual((job.available_at - started).total_seconds(), 120)

    def test_unreadable_document_is_reported_without_retry(self):
        job = ProcessingJob(status=JobStatus.running, attempt_count=1)
        with patch("src.worker.main.subprocess.run", return_value=CompletedProcess([], 2, stdout=b"")):
            with patch("src.worker.main.session_factory"), patch("src.worker.main.running_attempt", return_value=job):
                pause = run_attempt(Attempt(1, 1), 300, 3)
        self.assertEqual(pause, 0)
        self.assertEqual(job.status, JobStatus.failed)
        self.assertIsNotNone(job.finished_at)

    def test_deepseek_defaults_to_longer_wait_but_honors_hypothesis_deadline(self):
        env = {"LLM_BASE_URL": "https://ai.itmai.ru/v1", "LLM_MODEL": "deepseek-v4.1-flash"}
        with patch.dict("os.environ", env), patch("src.llm.chat.build_opener") as opener:
            request = opener.return_value.open
            request.return_value.__enter__.return_value.read.return_value = b'{"choices":[{"message":{"content":"{}"}}]}'
            client = ChatCompletions()
            client.complete_json("Extract", "Example")
            client.complete_json("Explain", "Example", timeout=12)
        self.assertEqual([call.kwargs["timeout"] for call in request.call_args_list], [120, 12])
