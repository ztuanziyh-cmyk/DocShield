import math

import pytest
from pydantic import ValidationError

from app.alignment import (
    bbox_area,
    bbox_center,
    bbox_center_distance,
    bbox_intersection_area,
    bbox_iou,
    generate_overlapping_candidates,
    intersection_ratio,
    normalized_bbox_center_distance,
)
from app.models import AlignmentCandidate, BoundingBox, TextElement, TextSource


def pdf_element(
    element_id: str,
    bbox: BoundingBox,
    *,
    document_id: str,
    page_index: int,
    sequence_index: int,
) -> TextElement:
    return TextElement(
        id=element_id,
        document_id=document_id,
        page_index=page_index,
        source=TextSource.PDF_TEXT,
        text="PDF text",
        bbox=bbox,
        sequence_index=sequence_index,
    )


def ocr_element(
    element_id: str,
    bbox: BoundingBox,
    *,
    document_id: str,
    page_index: int,
    sequence_index: int,
) -> TextElement:
    return TextElement(
        id=element_id,
        document_id=document_id,
        page_index=page_index,
        source=TextSource.OCR,
        text="OCR text",
        bbox=bbox,
        sequence_index=sequence_index,
    )


def valid_candidate(**changes: object) -> AlignmentCandidate:
    values = {
        "id": "doc1:candidate:pdf1:ocr1",
        "document_id": "doc1",
        "page_index": 0,
        "pdf_element_id": "pdf1",
        "ocr_element_id": "ocr1",
        "intersection_area": 25.0,
        "iou": 0.25,
        "intersection_over_pdf": 0.5,
        "intersection_over_ocr": 0.5,
        "center_distance": 2.0,
        "normalized_center_distance": 0.2,
    }
    values.update(changes)
    return AlignmentCandidate(**values)


def box(x0: float, y0: float, x1: float, y1: float) -> BoundingBox:
    return BoundingBox(x0=x0, y0=y0, x1=x1, y1=y1)


def test_identical_bbox_metrics() -> None:
    bbox = box(0, 0, 10, 20)

    assert bbox_area(bbox) == 200
    assert bbox_intersection_area(bbox, bbox) == 200
    assert bbox_iou(bbox, bbox) == pytest.approx(1)
    assert intersection_ratio(bbox, bbox) == pytest.approx(1)
    assert bbox_center(bbox) == (5, 10)
    assert bbox_center_distance(bbox, bbox) == pytest.approx(0)
    assert normalized_bbox_center_distance(bbox, bbox) == pytest.approx(0)


def test_disjoint_bbox_metrics() -> None:
    first = box(0, 0, 10, 10)
    second = box(20, 20, 30, 30)

    assert bbox_intersection_area(first, second) == 0
    assert bbox_iou(first, second) == 0
    assert intersection_ratio(first, second) == 0
    assert intersection_ratio(second, first) == 0


@pytest.mark.parametrize(
    "second",
    [box(10, 0, 20, 10), box(10, 10, 20, 20)],
)
def test_touching_bbox_has_no_intersection(second: BoundingBox) -> None:
    assert bbox_intersection_area(box(0, 0, 10, 10), second) == 0


def test_partially_overlapping_bbox_metrics() -> None:
    first = box(0, 0, 10, 10)
    second = box(5, 0, 15, 5)

    assert bbox_intersection_area(first, second) == 25
    assert bbox_iou(first, second) == pytest.approx(25 / 125)
    assert intersection_ratio(first, second) == pytest.approx(0.25)
    assert intersection_ratio(second, first) == pytest.approx(0.5)


def test_contained_bbox_metrics() -> None:
    outer = box(0, 0, 10, 10)
    inner = box(2, 2, 6, 6)

    assert bbox_iou(outer, inner) == pytest.approx(0.16)
    assert intersection_ratio(outer, inner) == pytest.approx(0.16)
    assert intersection_ratio(inner, outer) == pytest.approx(1)


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (box(-10, -10, 0, 0), box(-5, -5, 5, 5), 25),
        (box(1000, 1000, 1100, 1100), box(1050, 1050, 1200, 1200), 2500),
    ],
)
def test_negative_and_page_outside_coordinates(
    first: BoundingBox, second: BoundingBox, expected: float
) -> None:
    assert bbox_intersection_area(first, second) == expected


@pytest.mark.parametrize("zero_box", [box(5, 0, 5, 10), box(0, 5, 10, 5)])
def test_zero_area_bbox_metrics_are_finite(zero_box: BoundingBox) -> None:
    other = box(0, 0, 10, 10)
    metrics = [
        bbox_area(zero_box),
        bbox_intersection_area(zero_box, other),
        bbox_iou(zero_box, other),
        intersection_ratio(zero_box, other),
        bbox_center_distance(zero_box, other),
        normalized_bbox_center_distance(zero_box, other),
    ]

    assert bbox_area(zero_box) == 0
    assert all(math.isfinite(metric) for metric in metrics)


def test_identical_zero_area_bbox_metrics() -> None:
    zero = box(3, 4, 3, 4)

    assert bbox_iou(zero, zero) == 0
    assert normalized_bbox_center_distance(zero, zero) == 0
    assert all(
        math.isfinite(metric)
        for metric in [bbox_iou(zero, zero), normalized_bbox_center_distance(zero, zero)]
    )


def test_different_zero_area_bbox_distance_is_finite() -> None:
    first = box(0, 0, 0, 0)
    second = box(10, 10, 10, 10)

    assert math.isfinite(normalized_bbox_center_distance(first, second))


def test_alignment_candidate_accepts_valid_metrics() -> None:
    candidate = valid_candidate()

    assert candidate.iou == 0.25


@pytest.mark.parametrize(
    "field", ["iou", "intersection_over_pdf", "intersection_over_ocr"]
)
@pytest.mark.parametrize("value", [-0.01, 1.01])
def test_alignment_candidate_rejects_ratio_out_of_range(
    field: str, value: float
) -> None:
    with pytest.raises(ValidationError):
        valid_candidate(**{field: value})


@pytest.mark.parametrize(
    "field",
    [
        "intersection_area",
        "iou",
        "intersection_over_pdf",
        "intersection_over_ocr",
        "center_distance",
        "normalized_center_distance",
    ],
)
@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_alignment_candidate_rejects_nonfinite_metrics(
    field: str, value: float
) -> None:
    with pytest.raises(ValidationError):
        valid_candidate(**{field: value})


@pytest.mark.parametrize(
    "field",
    [
        "intersection_area",
        "iou",
        "intersection_over_pdf",
        "intersection_over_ocr",
        "center_distance",
        "normalized_center_distance",
    ],
)
@pytest.mark.parametrize("value", [True, False])
def test_alignment_candidate_rejects_boolean_metrics(
    field: str, value: bool
) -> None:
    with pytest.raises(ValidationError):
        valid_candidate(**{field: value})


def test_alignment_candidate_rejects_negative_page_index() -> None:
    with pytest.raises(ValidationError):
        valid_candidate(page_index=-1)


def test_basic_overlapping_candidate() -> None:
    pdf = pdf_element(
        "pdf1", box(0, 0, 10, 10), document_id="doc1", page_index=0, sequence_index=0
    )
    ocr = ocr_element(
        "ocr1", box(5, 0, 15, 5), document_id="doc1", page_index=0, sequence_index=0
    )

    first = generate_overlapping_candidates([pdf], [ocr])
    second = generate_overlapping_candidates([pdf], [ocr])

    assert len(first) == 1
    assert first[0].id == "doc1:candidate:pdf1:ocr1"
    assert first[0].id == second[0].id
    assert first[0].pdf_element_id == "pdf1"
    assert first[0].ocr_element_id == "ocr1"
    assert first[0].intersection_area == 25
    assert all(
        math.isfinite(value)
        for value in [
            first[0].intersection_area,
            first[0].iou,
            first[0].intersection_over_pdf,
            first[0].intersection_over_ocr,
            first[0].center_distance,
            first[0].normalized_center_distance,
        ]
    )


@pytest.mark.parametrize(
    ("pdf_document", "pdf_page", "ocr_document", "ocr_page"),
    [("doc1", 0, "doc2", 0), ("doc1", 0, "doc1", 1)],
)
def test_different_group_does_not_generate_candidate(
    pdf_document: str, pdf_page: int, ocr_document: str, ocr_page: int
) -> None:
    bbox = box(0, 0, 10, 10)
    pdf = pdf_element(
        "pdf1", bbox, document_id=pdf_document, page_index=pdf_page, sequence_index=0
    )
    ocr = ocr_element(
        "ocr1", bbox, document_id=ocr_document, page_index=ocr_page, sequence_index=0
    )

    assert generate_overlapping_candidates([pdf], [ocr]) == []


@pytest.mark.parametrize(
    "ocr_bbox",
    [
        box(20, 20, 30, 30),
        box(10, 0, 20, 10),
        box(10, 10, 20, 20),
        box(5, 0, 5, 10),
        box(0, 5, 10, 5),
    ],
)
def test_nonpositive_intersection_does_not_generate_candidate(
    ocr_bbox: BoundingBox,
) -> None:
    pdf = pdf_element(
        "pdf1", box(0, 0, 10, 10), document_id="doc1", page_index=0, sequence_index=0
    )
    ocr = ocr_element(
        "ocr1", ocr_bbox, document_id="doc1", page_index=0, sequence_index=0
    )

    assert generate_overlapping_candidates([pdf], [ocr]) == []


def test_one_pdf_generates_candidates_for_multiple_ocr_elements() -> None:
    bbox = box(0, 0, 10, 10)
    pdf = pdf_element(
        "pdf1", bbox, document_id="doc1", page_index=0, sequence_index=0
    )
    ocr_elements = [
        ocr_element("ocr1", bbox, document_id="doc1", page_index=0, sequence_index=0),
        ocr_element("ocr2", bbox, document_id="doc1", page_index=0, sequence_index=1),
    ]

    assert len(generate_overlapping_candidates([pdf], ocr_elements)) == 2


def test_multiple_pdf_elements_generate_candidates_for_one_ocr() -> None:
    bbox = box(0, 0, 10, 10)
    pdf_elements = [
        pdf_element("pdf1", bbox, document_id="doc1", page_index=0, sequence_index=0),
        pdf_element("pdf2", bbox, document_id="doc1", page_index=0, sequence_index=1),
    ]
    ocr = ocr_element(
        "ocr1", bbox, document_id="doc1", page_index=0, sequence_index=0
    )

    assert len(generate_overlapping_candidates(pdf_elements, [ocr])) == 2


def test_multiple_documents_and_pages_stay_within_their_groups() -> None:
    bbox = box(0, 0, 10, 10)
    pdf_elements = [
        pdf_element("pdf-d1-p0", bbox, document_id="doc1", page_index=0, sequence_index=0),
        pdf_element("pdf-d1-p1", bbox, document_id="doc1", page_index=1, sequence_index=1),
        pdf_element("pdf-d2-p0", bbox, document_id="doc2", page_index=0, sequence_index=0),
    ]
    ocr_elements = [
        ocr_element("ocr-d1-p0", bbox, document_id="doc1", page_index=0, sequence_index=0),
        ocr_element("ocr-d1-p1", bbox, document_id="doc1", page_index=1, sequence_index=1),
        ocr_element("ocr-d2-p0", bbox, document_id="doc2", page_index=0, sequence_index=0),
    ]

    candidates = generate_overlapping_candidates(pdf_elements, ocr_elements)

    assert [(item.document_id, item.page_index) for item in candidates] == [
        ("doc1", 0),
        ("doc1", 1),
        ("doc2", 0),
    ]


def test_candidate_output_order_and_id_tiebreakers_are_stable() -> None:
    bbox = box(0, 0, 10, 10)
    pdf_elements = [
        pdf_element("pdf-b", bbox, document_id="doc1", page_index=0, sequence_index=0),
        pdf_element("pdf-a", bbox, document_id="doc1", page_index=0, sequence_index=0),
    ]
    ocr_elements = [
        ocr_element("ocr-b", bbox, document_id="doc1", page_index=0, sequence_index=0),
        ocr_element("ocr-a", bbox, document_id="doc1", page_index=0, sequence_index=0),
    ]

    candidates = generate_overlapping_candidates(pdf_elements, ocr_elements)

    assert [(item.pdf_element_id, item.ocr_element_id) for item in candidates] == [
        ("pdf-a", "ocr-a"),
        ("pdf-a", "ocr-b"),
        ("pdf-b", "ocr-a"),
        ("pdf-b", "ocr-b"),
    ]


def test_candidate_output_order_uses_sequence_before_id() -> None:
    bbox = box(0, 0, 10, 10)
    pdf_elements = [
        pdf_element("pdf-a", bbox, document_id="doc1", page_index=0, sequence_index=2),
        pdf_element("pdf-z", bbox, document_id="doc1", page_index=0, sequence_index=1),
    ]
    ocr_elements = [
        ocr_element("ocr-a", bbox, document_id="doc1", page_index=0, sequence_index=2),
        ocr_element("ocr-z", bbox, document_id="doc1", page_index=0, sequence_index=1),
    ]

    candidates = generate_overlapping_candidates(pdf_elements, ocr_elements)

    assert [(item.pdf_element_id, item.ocr_element_id) for item in candidates] == [
        ("pdf-z", "ocr-z"),
        ("pdf-z", "ocr-a"),
        ("pdf-a", "ocr-z"),
        ("pdf-a", "ocr-a"),
    ]


@pytest.mark.parametrize("pdf_count,ocr_count", [(0, 1), (1, 0), (0, 0)])
def test_empty_input_returns_empty(pdf_count: int, ocr_count: int) -> None:
    bbox = box(0, 0, 10, 10)
    pdf_elements = (
        [pdf_element("pdf1", bbox, document_id="doc1", page_index=0, sequence_index=0)]
        if pdf_count
        else []
    )
    ocr_elements = (
        [ocr_element("ocr1", bbox, document_id="doc1", page_index=0, sequence_index=0)]
        if ocr_count
        else []
    )

    assert generate_overlapping_candidates(pdf_elements, ocr_elements) == []


def test_pdf_input_with_wrong_source_fails() -> None:
    wrong = ocr_element(
        "ocr1", box(0, 0, 10, 10), document_id="doc1", page_index=0, sequence_index=0
    )

    with pytest.raises(ValueError, match="PDF input"):
        generate_overlapping_candidates([wrong], [])


def test_ocr_input_with_wrong_source_fails() -> None:
    wrong = pdf_element(
        "pdf1", box(0, 0, 10, 10), document_id="doc1", page_index=0, sequence_index=0
    )

    with pytest.raises(ValueError, match="OCR input"):
        generate_overlapping_candidates([], [wrong])


@pytest.mark.parametrize("side", ["PDF", "OCR"])
def test_duplicate_element_id_fails(side: str) -> None:
    bbox = box(0, 0, 10, 10)
    if side == "PDF":
        duplicate = pdf_element(
            "same", bbox, document_id="doc1", page_index=0, sequence_index=0
        )
        pdf_elements, ocr_elements = [duplicate, duplicate.model_copy()], []
    else:
        duplicate = ocr_element(
            "same", bbox, document_id="doc1", page_index=0, sequence_index=0
        )
        pdf_elements, ocr_elements = [], [duplicate, duplicate.model_copy()]

    with pytest.raises(ValueError, match=f"{side} input.*duplicate"):
        generate_overlapping_candidates(pdf_elements, ocr_elements)


def test_candidate_generation_does_not_modify_inputs() -> None:
    bbox = box(0, 0, 10, 10)
    pdf = pdf_element(
        "pdf1", bbox, document_id="doc1", page_index=0, sequence_index=0
    )
    ocr = ocr_element(
        "ocr1", bbox, document_id="doc1", page_index=0, sequence_index=0
    )
    pdf_elements = [pdf]
    ocr_elements = [ocr]
    pdf_before = [element.model_dump() for element in pdf_elements]
    ocr_before = [element.model_dump() for element in ocr_elements]

    generate_overlapping_candidates(pdf_elements, ocr_elements)

    assert pdf_elements == [pdf]
    assert ocr_elements == [ocr]
    assert [element.model_dump() for element in pdf_elements] == pdf_before
    assert [element.model_dump() for element in ocr_elements] == ocr_before
