from datetime import datetime, timezone
from enum import Enum
import math

from pydantic import BaseModel, Field, field_validator, model_validator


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

    @field_validator("x0", "y0", "x1", "y1", mode="before")
    @classmethod
    def reject_boolean_coordinates(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("BoundingBox coordinates must be numeric.")
        return value

    @model_validator(mode="after")
    def validate_geometry(self) -> "BoundingBox":
        values = (self.x0, self.y0, self.x1, self.y1)
        if any(not math.isfinite(value) for value in values):
            raise ValueError("BoundingBox coordinates must be finite.")
        if self.x1 < self.x0:
            raise ValueError("BoundingBox x1 must be greater than or equal to x0.")
        if self.y1 < self.y0:
            raise ValueError("BoundingBox y1 must be greater than or equal to y0.")
        return self

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)


class TextSource(str, Enum):
    PDF_TEXT = "pdf_text"
    OCR = "ocr"
    PDF_PAINT = "pdf_paint"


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

    @field_validator("polygon", mode="before")
    @classmethod
    def reject_boolean_polygon_coordinates(cls, value: object) -> object:
        if isinstance(value, (list, tuple)):
            for point in value:
                if isinstance(point, (list, tuple)) and any(
                    isinstance(coordinate, bool) for coordinate in point
                ):
                    raise ValueError("TextElement polygon coordinates must be numeric.")
        return value

    @field_validator("polygon")
    @classmethod
    def validate_polygon(
        cls, value: list[tuple[float, float]] | None
    ) -> list[tuple[float, float]] | None:
        if value is None:
            return None
        for point in value:
            if len(point) != 2:
                raise ValueError("TextElement polygon points must be two-dimensional.")
            if any(not math.isfinite(coordinate) for coordinate in point):
                raise ValueError("TextElement polygon coordinates must be finite.")
        return value

    @field_validator("confidence")
    @classmethod
    def validate_confidence(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("TextElement confidence must be finite.")
        return value


class AlignmentCandidate(BaseModel):
    id: str
    document_id: str
    page_index: int = Field(ge=0)
    pdf_element_id: str
    ocr_element_id: str
    intersection_area: float = Field(ge=0, allow_inf_nan=False)
    iou: float = Field(ge=0, le=1, allow_inf_nan=False)
    intersection_over_pdf: float = Field(ge=0, le=1, allow_inf_nan=False)
    intersection_over_ocr: float = Field(ge=0, le=1, allow_inf_nan=False)
    center_distance: float = Field(ge=0, allow_inf_nan=False)
    normalized_center_distance: float = Field(ge=0, allow_inf_nan=False)

    @field_validator(
        "intersection_area",
        "iou",
        "intersection_over_pdf",
        "intersection_over_ocr",
        "center_distance",
        "normalized_center_distance",
        mode="before",
    )
    @classmethod
    def reject_boolean_metrics(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("AlignmentCandidate metrics must not be boolean.")
        return value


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
