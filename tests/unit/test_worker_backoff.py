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
        response = HTTPError("http://model.test", 429, "Too many requests", headers, None)
        with patch.dict("os.environ", {"LLM_BASE_URL": "http://model.test", "LLM_MODEL": "test"}):
            with patch("src.llm.chat.build_opener") as opener:
                opener.return_value.open.side_effect = response
                with self.assertRaises(ModelTemporarilyUnavailable) as failure:
                    ChatCompletions().complete_json("Extract", "Example")
        self.assertEqual(failure.exception.retry_after, 75)

    def test_worker_requeues_document_and_pauses_dispatch(self):
        job = ProcessingJob(status=JobStatus.running, attempt_count=1)
        started = datetime.now(timezone.utc)
        with patch("src.worker.main.subprocess.run", return_value=CompletedProcess([], 5, stdout=b"75\n")):
            with patch("src.worker.main.session_factory"), patch("src.worker.main.running_attempt", return_value=job):
                pause = run_attempt(Attempt(1, 1), 300, 3)
        self.assertEqual(pause, 75)
        self.assertEqual(job.status, JobStatus.queued)
        self.assertGreaterEqual((job.available_at - started).total_seconds(), 75)
