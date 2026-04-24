from __future__ import annotations

from datetime import datetime, timedelta
import logging
import threading

from sqlalchemy import select

from app.config import Settings
from app.db import SessionLocal
from app.models import Job, JobStatus
from app.services.aggregator import parse_aggregator_page
from app.services.downloader import DownloadSummary, download_weibo_urls, sanitize_title
from app.services.uploader import copy_to_nas_mount


logger = logging.getLogger(__name__)


class JobLogBuffer:
    def __init__(self, max_chars: int) -> None:
        self.max_chars = max_chars
        self.lines: list[str] = []
        self.char_count = 0

    def append(self, message: str) -> None:
        line = f"{datetime.utcnow().isoformat(timespec='seconds')} {message}"
        self.lines.append(line)
        self.char_count += len(line) + 1
        while self.char_count > self.max_chars and self.lines:
            removed = self.lines.pop(0)
            self.char_count -= len(removed) + 1

    def render(self) -> str:
        return "\n".join(self.lines)


class JobWorker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.settings.out_base.mkdir(parents=True, exist_ok=True)

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._run, name="job-worker", daemon=True)
        self.thread.start()
        logger.info("job worker started")

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)
        logger.info("job worker stopped")

    def _run(self) -> None:
        while not self.stop_event.is_set():
            try:
                self._requeue_stale_jobs()
                job_id = self._claim_next_job_id()
                if job_id is None:
                    self.stop_event.wait(self.settings.worker_poll_seconds)
                    continue
                self._process_job(job_id)
            except Exception:
                logger.exception("worker loop error")
                self.stop_event.wait(self.settings.worker_idle_seconds)

    def _claim_next_job_id(self) -> int | None:
        now = datetime.utcnow()
        with SessionLocal.begin() as session:
            statement = (
                select(Job)
                .where(
                    Job.status == JobStatus.queued,
                    Job.next_run_at <= now,
                )
                .order_by(Job.created_at, Job.id)
                .with_for_update()
                .limit(1)
            )
            job = session.execute(statement).scalar_one_or_none()
            if job is None:
                return None
            job.status = JobStatus.running
            job.attempts += 1
            job.started_at = now
            job.finished_at = None
            job.error_text = None
            job.updated_at = now
            return job.id

    def _requeue_stale_jobs(self) -> None:
        timeout = self.settings.job_running_timeout_seconds
        if timeout <= 0:
            return
        deadline = datetime.utcnow() - timedelta(seconds=timeout)
        requeued = 0
        with SessionLocal.begin() as session:
            stale_jobs = (
                session.execute(
                    select(Job).where(
                        Job.status == JobStatus.running,
                        Job.started_at.is_not(None),
                        Job.started_at < deadline,
                    )
                )
                .scalars()
                .all()
            )
            for job in stale_jobs:
                requeued += 1
                job.status = JobStatus.queued
                job.next_run_at = datetime.utcnow() + timedelta(seconds=30)
                job.error_text = "job timed out and was requeued"
                job.updated_at = datetime.utcnow()
        if requeued:
            logger.warning("requeued %s stale running jobs", requeued)

    def _process_job(self, job_id: int) -> None:
        with SessionLocal() as session:
            job = session.get(Job, job_id)
            if not job:
                return
            page_url = job.page_url
            current_attempt = job.attempts
            max_attempts = job.max_attempts

        log_buffer = JobLogBuffer(max_chars=self.settings.max_log_chars)

        def log(message: str) -> None:
            logger.info("job=%s %s", job_id, message)
            log_buffer.append(message)

        try:
            parsed = parse_aggregator_page(page_url)
            if not parsed.weibo_urls:
                raise RuntimeError("No weibo URLs found on page")

            safe_title = sanitize_title(parsed.title)
            local_dir = self.settings.out_base / f"{safe_title}-job{job_id}"
            local_dir.mkdir(parents=True, exist_ok=True)

            log(f"title: {parsed.title}")
            log(f"weibo links: {len(parsed.weibo_urls)}")
            if not self.settings.weibo_cookie_file.is_file():
                log(f"warning: cookie file not found: {self.settings.weibo_cookie_file}")

            summary = download_weibo_urls(
                urls=parsed.weibo_urls,
                destination=local_dir,
                settings=self.settings,
                log=log,
            )
            self._validate_downloads(summary)

            remote_subdir = f"{self.settings.nas_subdir}/{safe_title}-job{job_id}"
            target = copy_to_nas_mount(
                source_dir=local_dir,
                nas_mount_path=self.settings.nas_mount_path,
                remote_subdir=remote_subdir,
                log=log,
            )
            if summary.failed_urls:
                log("partial failure urls: " + ", ".join(summary.failed_urls))

            self._mark_job_success(
                job_id=job_id,
                title=parsed.title,
                safe_title=safe_title,
                local_dir=local_dir,
                nas_target=target,
                summary=summary,
                logs=log_buffer.render(),
            )
        except Exception as exc:
            log(f"job failed: {exc}")
            self._mark_job_failure(
                job_id=job_id,
                error=str(exc),
                logs=log_buffer.render(),
                current_attempt=current_attempt,
                max_attempts=max_attempts,
            )
            logger.exception("job=%s failed", job_id)

    @staticmethod
    def _validate_downloads(summary: DownloadSummary) -> None:
        if summary.total == 0:
            raise RuntimeError("No downloadable weibo links found")
        if summary.success == 0:
            raise RuntimeError("All weibo downloads failed")

    def _mark_job_success(
        self,
        job_id: int,
        title: str,
        safe_title: str,
        local_dir,
        nas_target,
        summary: DownloadSummary,
        logs: str,
    ) -> None:
        now = datetime.utcnow()
        with SessionLocal.begin() as session:
            job = session.get(Job, job_id)
            if not job:
                return
            job.status = JobStatus.success
            job.title = title
            job.safe_title = safe_title
            job.local_dir = str(local_dir)
            job.nas_target_dir = str(nas_target)
            job.videos_total = summary.total
            job.videos_success = summary.success
            if summary.failed_urls:
                job.error_text = f"{len(summary.failed_urls)} urls failed in this run"
            else:
                job.error_text = None
            job.log_text = self._merge_logs(job.log_text, logs)
            job.finished_at = now
            job.updated_at = now

    def _mark_job_failure(
        self,
        job_id: int,
        error: str,
        logs: str,
        current_attempt: int,
        max_attempts: int,
    ) -> None:
        now = datetime.utcnow()
        should_retry = current_attempt < max_attempts
        retry_delay_seconds = min(300, max(30, current_attempt * 30))
        with SessionLocal.begin() as session:
            job = session.get(Job, job_id)
            if not job:
                return
            job.status = JobStatus.queued if should_retry else JobStatus.failed
            job.error_text = error
            job.log_text = self._merge_logs(job.log_text, logs)
            job.updated_at = now
            if should_retry:
                job.next_run_at = now + timedelta(seconds=retry_delay_seconds)
                job.finished_at = None
            else:
                job.finished_at = now

    def _merge_logs(self, existing: str | None, latest: str) -> str:
        merged = latest if not existing else f"{existing}\n{latest}"
        if len(merged) <= self.settings.max_log_chars:
            return merged
        return merged[-self.settings.max_log_chars :]
