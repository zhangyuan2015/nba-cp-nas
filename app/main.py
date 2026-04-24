from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime
import logging

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import Base, engine, get_session
from app.models import Job, JobStatus
from app.schemas import JobCreateRequest, JobCreateResponse, JobLogsResponse, JobResponse
from app.worker import JobWorker


settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

worker = JobWorker(settings=settings)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    if settings.worker_enabled:
        worker.start()
    try:
        yield
    finally:
        worker.stop()


app = FastAPI(title=settings.app_name, lifespan=lifespan)


@app.get("/health")
def health_check(session: Session = Depends(get_session)) -> dict:
    session.execute(text("SELECT 1"))
    return {"ok": True, "worker_enabled": settings.worker_enabled}


@app.post("/jobs", response_model=JobCreateResponse)
def create_job(payload: JobCreateRequest, session: Session = Depends(get_session)) -> JobCreateResponse:
    job = Job(
        page_url=str(payload.page_url),
        status=JobStatus.queued,
        max_attempts=payload.max_attempts or settings.default_job_max_attempts,
        next_run_at=datetime.utcnow(),
    )
    session.add(job)
    session.commit()
    session.refresh(job)
    return JobCreateResponse(id=job.id, status=job.status, created_at=job.created_at)


@app.get("/jobs/{job_id}", response_model=JobResponse)
def get_job(job_id: int, session: Session = Depends(get_session)) -> JobResponse:
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return JobResponse.model_validate(job)


@app.get("/jobs/{job_id}/logs", response_model=JobLogsResponse)
def get_job_logs(job_id: int, session: Session = Depends(get_session)) -> JobLogsResponse:
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return JobLogsResponse(id=job.id, status=job.status, logs=job.log_text or "")
