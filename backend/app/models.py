from datetime import datetime, timezone
from enum import Enum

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


class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)


class TextSource(str, Enum):
    PDF_TEXT = "pdf_text"
    OCR = "ocr"


class TextElement(BaseModel):
    id: str
    document_id: str
    page_index: int
    source: TextSource = TextSource.PDF_TEXT
    text: str
    bbox: BoundingBox = Field(
        description="Uses unrotated PyMuPDF page coordinates."
    )
    polygon: list[tuple[float, float]] | None = None
    font_name: str | None = None
    font_size: float | None = None
    color: int | None = None
    flags: int | None = None
    confidence: float | None = None
    sequence_index: int
    block_index: int | None = None
    line_index: int | None = None
    span_index: int | None = None
    line_direction: tuple[float, float] | None = None


class PageRecord(BaseModel):
    document_id: str
    page_index: int
    width: float
    height: float
    unrotated_width: float
    unrotated_height: float
    rotation: int
    image_path: str
    render_dpi: int
    pixel_width: int
    pixel_height: int
    scale_x: float
    scale_y: float
    rotation_matrix: tuple[float, float, float, float, float, float]
    derotation_matrix: tuple[float, float, float, float, float, float]
