from datetime import datetime

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field

from app.models import JobStatus


class JobCreateRequest(BaseModel):
    page_url: AnyHttpUrl
    max_attempts: int | None = Field(default=None, ge=1, le=10)


class JobCreateResponse(BaseModel):
    id: int
    status: JobStatus
    created_at: datetime


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    page_url: str
    status: JobStatus
    title: str | None
    safe_title: str | None
    attempts: int
    max_attempts: int
    videos_total: int
    videos_success: int
    local_dir: str | None
    nas_target_dir: str | None
    error_text: str | None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

class JobLogsResponse(BaseModel):
    id: int
    status: JobStatus
    logs: str
