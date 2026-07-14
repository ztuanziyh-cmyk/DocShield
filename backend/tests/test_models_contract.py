import json
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.logical_text import read_text_elements_jsonl, write_text_elements_jsonl
from app.models import BoundingBox, TextElement, TextSource


def make_text_element(
    *,
    source: TextSource = TextSource.PDF_TEXT,
    polygon: list[tuple[float, float]] | None = None,
    confidence: float | None = None,
) -> TextElement:
    return TextElement(
        id=f"doc1:{source.value}:0",
        document_id="doc1",
        page_index=0,
        source=source,
        text="DocShield",
        bbox=BoundingBox(x0=0, y0=1, x1=20, y1=10),
        polygon=polygon,
        confidence=confidence,
        sequence_index=0,
    )


@pytest.mark.parametrize(
    "bbox",
    [
        BoundingBox(x0=0, y0=0, x1=10, y1=20),
        BoundingBox(x0=-5, y0=-4, x1=10, y1=20),
        BoundingBox(x0=1000, y0=1000, x1=1100, y1=1200),
        BoundingBox(x0=5, y0=0, x1=5, y1=20),
        BoundingBox(x0=0, y0=5, x1=10, y1=5),
    ],
)
def test_bounding_box_accepts_valid_geometry(bbox: BoundingBox) -> None:
    assert bbox.x1 >= bbox.x0
    assert bbox.y1 >= bbox.y0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"x0": 2, "y0": 0, "x1": 1, "y1": 3},
        {"x0": 0, "y0": 2, "x1": 3, "y1": 1},
        {"x0": math.nan, "y0": 0, "x1": 3, "y1": 4},
        {"x0": 0, "y0": math.inf, "x1": 3, "y1": 4},
        {"x0": 0, "y0": 0, "x1": 3, "y1": -math.inf},
    ],
)
def test_bounding_box_rejects_invalid_geometry(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValidationError):
        BoundingBox(**kwargs)


@pytest.mark.parametrize("value", [True, False])
def test_bounding_box_rejects_boolean_coordinates(value: bool) -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x0=value, y0=0, x1=10, y1=10)


@pytest.mark.parametrize(
    "polygon",
    [
        None,
        [(0, 0), (10, 0), (10, 5), (0, 5)],
        [(0, 0), (10, 0), (12, 3), (10, 5), (0, 5)],
        [(-2, -1), (10, -1), (10, 5), (-2, 5)],
        [(1, 1), (1, 1), (1, 1), (1, 1)],
    ],
)
def test_text_element_polygon_accepts_valid_shapes(
    polygon: list[tuple[float, float]] | None,
) -> None:
    element = make_text_element(source=TextSource.OCR, polygon=polygon)
    assert element.polygon == polygon


@pytest.mark.parametrize(
    "polygon",
    [
        [(math.nan, 0), (1, 0), (1, 1), (0, 1)],
        [(math.inf, 0), (1, 0), (1, 1), (0, 1)],
        [(0, 0, 1), (1, 0), (1, 1), (0, 1)],
    ],
)
def test_text_element_polygon_rejects_invalid_points(polygon: object) -> None:
    with pytest.raises(ValidationError):
        make_text_element(source=TextSource.OCR, polygon=polygon)  # type: ignore[arg-type]


def test_text_element_polygon_rejects_boolean_coordinates() -> None:
    polygon = [(False, 0), (1, 0), (1, 1), (0, 1)]

    with pytest.raises(ValidationError):
        make_text_element(source=TextSource.OCR, polygon=polygon)


@pytest.mark.parametrize("confidence", [math.nan, math.inf, -math.inf])
def test_text_element_rejects_nonfinite_confidence(confidence: float) -> None:
    with pytest.raises(ValidationError):
        make_text_element(source=TextSource.OCR, confidence=confidence)


def test_mixed_pdf_and_ocr_text_elements_jsonl_roundtrip(tmp_path: Path) -> None:
    pdf_element = TextElement(
        id="doc1:pdf_text:0",
        document_id="doc1",
        page_index=0,
        source=TextSource.PDF_TEXT,
        text="PDF text",
        bbox=BoundingBox(x0=1, y0=2, x1=30, y1=12),
        polygon=None,
        confidence=None,
        font_name="Helvetica",
        font_size=12,
        color=0,
        flags=4,
        sequence_index=0,
        block_index=1,
        line_index=2,
        span_index=3,
        line_direction=(1.0, 0.0),
    )
    ocr_polygon = [(1.0, 2.0), (30.0, 2.0), (30.0, 12.0), (1.0, 12.0)]
    ocr_element = TextElement(
        id="doc1:ocr:1",
        document_id="doc1",
        page_index=0,
        source=TextSource.OCR,
        text="OCR text",
        bbox=BoundingBox(x0=1, y0=2, x1=30, y1=12),
        polygon=ocr_polygon,
        confidence=0.91,
        sequence_index=1,
    )

    path = tmp_path / "mixed.jsonl"
    write_text_elements_jsonl([pdf_element, ocr_element], path)
    restored = read_text_elements_jsonl(path)

    assert len(restored) == 2
    assert restored[0].source is TextSource.PDF_TEXT
    assert restored[1].source is TextSource.OCR
    assert restored[0].bbox == pdf_element.bbox
    assert restored[1].bbox == ocr_element.bbox
    assert restored[0].polygon is None
    assert restored[1].polygon == ocr_polygon
    assert restored[0].confidence is None
    assert restored[1].confidence == 0.91
    assert restored[0].font_name == "Helvetica"
    assert restored[0].font_size == 12
    assert restored[0].color == 0
    assert restored[0].flags == 4
    assert restored[0].block_index == 1
    assert restored[0].line_index == 2
    assert restored[0].span_index == 3
    assert restored[0].line_direction == (1.0, 0.0)
    assert restored[1].font_name is None
    assert restored[1].font_size is None
    assert restored[1].color is None
    assert restored[1].flags is None
    assert restored[1].block_index is None
    assert restored[1].line_index is None
    assert restored[1].span_index is None
    assert restored[1].line_direction is None


def test_jsonl_with_damaged_geometry_fails(tmp_path: Path) -> None:
    element = make_text_element()
    data = element.model_dump(mode="json")
    data["bbox"] = {"x0": 10, "y0": 0, "x1": 5, "y1": 10}
    path = tmp_path / "damaged_geometry.jsonl"
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid TextElement JSONL on line 1"):
        read_text_elements_jsonl(path)


def test_jsonl_with_boolean_bbox_fails(tmp_path: Path) -> None:
    data = make_text_element().model_dump(mode="json")
    data["bbox"]["x0"] = True
    path = tmp_path / "boolean_bbox.jsonl"
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid TextElement JSONL on line 1"):
        read_text_elements_jsonl(path)


def test_jsonl_with_damaged_polygon_fails(tmp_path: Path) -> None:
    element = make_text_element(
        source=TextSource.OCR,
        polygon=[(0, 0), (1, 0), (1, 1), (0, 1)],
    )
    data = element.model_dump(mode="json")
    data["polygon"][0][0] = False
    path = tmp_path / "damaged_polygon.jsonl"
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid TextElement JSONL on line 1"):
        read_text_elements_jsonl(path)
