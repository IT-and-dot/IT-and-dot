import logging
import os
import subprocess
import sys
import time

from sqlalchemy import text

from ..db import session_factory
from ..llm.chat import MODEL_RETRY_DELAY
from ..repositories.processing_jobs import (
    Attempt, fail_or_retry, postpone_for_model, recover, running_attempt, take_next,
)

from ..services.clickhouse import ClickHouse
from .analytics import publish_analytics

logger = logging.getLogger(__name__)
WORKER_LOCK = 617934001


def run_attempt(attempt: Attempt, timeout: int, max_attempts: int) -> int:
    module = "src.worker.compare" if attempt.is_comparison else "src.worker.prepare"
    action = "сравнение документов" if attempt.is_comparison else "подготовку документа"
    retry_after = 0
    pause_queue = False
    try:
        result = subprocess.run(
            [sys.executable, "-m", module, str(attempt.job_id), str(attempt.number)],
            timeout=timeout, check=False, stdout=subprocess.PIPE,
        )
        if result.returncode == 0:
            return 0
        if result.returncode == 3:
            message = "Для анализа текста настройте доступ к языковой модели."
            max_attempts = attempt.number
        elif result.returncode == 4 and attempt.is_comparison:
            message = "Этот запуск создан до перехода на языковую модель. Создайте новое сравнение."
            max_attempts = attempt.number
        elif result.returncode == 2 and not attempt.is_comparison:
            message = "Не удалось извлечь содержимое документа."
            max_attempts = attempt.number
        elif result.returncode in (5, 6):
            pause_queue = result.returncode == 5
            delay = result.stdout.strip()
            retry_after = max(1, int(delay)) if delay.isdigit() else MODEL_RETRY_DELAY
        else:
            message = f"Не удалось завершить {action}."
    except subprocess.TimeoutExpired:
        message = "Истекло время сравнения документов." if attempt.is_comparison else "Истекло время подготовки документа."

    with session_factory().begin() as session:
        job = running_attempt(session, attempt, lock=True)
        if job is not None:
            if retry_after:
                # Repeated failures back off for this job.
                extra_delay = min(300, MODEL_RETRY_DELAY * max(0, attempt.number - max_attempts))
                postpone_for_model(job, max(retry_after, extra_delay))
            else:
                fail_or_retry(job, message, max_attempts)
    return retry_after if pause_queue else 0


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    max_attempts = int(os.getenv("WORKER_MAX_ATTEMPTS", "3"))
    timeout = int(os.getenv("WORKER_TIMEOUT_SECONDS", "900"))
    if max_attempts < 1 or timeout < 1:
        raise ValueError("Worker timeout and attempt limit must be positive")

    factory = session_factory()
    clickhouse = ClickHouse()
    next_analytics_at = 0.0
    next_attempt_at = 0.0
    with factory.kw["bind"].connect() as lock:
        acquired = lock.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": WORKER_LOCK})
        lock.commit()
        if not acquired:
            logger.info("A worker is already running")
            return

        with factory.begin() as session:
            recover(session, max_attempts)
        while True:
            # Stop if the session holding the advisory lock has been lost.
            lock.execute(text("SELECT 1"))
            lock.commit()
            attempt = None
            if time.monotonic() >= next_attempt_at:
                with factory.begin() as session:
                    attempt = take_next(session, max_attempts)
            if clickhouse.url and time.monotonic() >= next_analytics_at:
                retry_after = publish_analytics(factory, clickhouse)
                next_analytics_at = time.monotonic() + retry_after
            if attempt is None:
                time.sleep(2)
            else:
                retry_after = run_attempt(attempt, timeout, max_attempts)
                next_attempt_at = time.monotonic() + retry_after


if __name__ == "__main__":
    main()
