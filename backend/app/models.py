from datetime import datetime, timezone

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class PrecheckResult(BaseModel):
    ok: bool
    file_size: int
    sha256: str
    is_pdf: bool
    page_count: int | None = None
    encrypted: bool = False
    needs_password: bool = False
    error_code: str | None = None
    error_message: str | None = None


class DocumentRecord(BaseModel):
    id: str
    original_filename: str
    stored_path: str
    sha256: str
    file_size: int
    created_at: datetime = Field(default_factory=utc_now)


class AnalysisTask(BaseModel):
    id: str
    document_id: str
    status: str
    current_stage: str
    progress: float = 0.0
    created_at: datetime = Field(default_factory=utc_now)
