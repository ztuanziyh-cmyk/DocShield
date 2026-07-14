import math

from app.models import AlignmentCandidate, BoundingBox, TextElement, TextSource


EPSILON = 1e-9


def bbox_area(bbox: BoundingBox) -> float:
    return (bbox.x1 - bbox.x0) * (bbox.y1 - bbox.y0)


def bbox_intersection_area(first: BoundingBox, second: BoundingBox) -> float:
    width = max(0.0, min(first.x1, second.x1) - max(first.x0, second.x0))
    height = max(0.0, min(first.y1, second.y1) - max(first.y0, second.y0))
    return width * height


def bbox_iou(first: BoundingBox, second: BoundingBox) -> float:
    intersection = bbox_intersection_area(first, second)
    union = bbox_area(first) + bbox_area(second) - intersection
    return intersection / union if union > 0 else 0.0


def intersection_ratio(reference: BoundingBox, other: BoundingBox) -> float:
    reference_area = bbox_area(reference)
    if reference_area == 0:
        return 0.0
    return bbox_intersection_area(reference, other) / reference_area


def bbox_center(bbox: BoundingBox) -> tuple[float, float]:
    return (bbox.x0 + bbox.x1) / 2, (bbox.y0 + bbox.y1) / 2


def bbox_center_distance(first: BoundingBox, second: BoundingBox) -> float:
    first_x, first_y = bbox_center(first)
    second_x, second_y = bbox_center(second)
    return math.hypot(first_x - second_x, first_y - second_y)


def normalized_bbox_center_distance(
    first: BoundingBox, second: BoundingBox
) -> float:
    distance = bbox_center_distance(first, second)
    denominator = max(_bbox_diagonal(first), _bbox_diagonal(second), EPSILON)
    return distance / denominator


def generate_overlapping_candidates(
    pdf_elements: list[TextElement],
    ocr_elements: list[TextElement],
) -> list[AlignmentCandidate]:
    _validate_elements(pdf_elements, TextSource.PDF_TEXT, "PDF")
    _validate_elements(ocr_elements, TextSource.OCR, "OCR")

    pdf_groups: dict[tuple[str, int], list[TextElement]] = {}
    ocr_groups: dict[tuple[str, int], list[TextElement]] = {}
    for element in pdf_elements:
        pdf_groups.setdefault((element.document_id, element.page_index), []).append(element)
    for element in ocr_elements:
        ocr_groups.setdefault((element.document_id, element.page_index), []).append(element)

    candidates: list[tuple[tuple[str, int, int, str, int, str], AlignmentCandidate]] = []
    for group_key, page_pdf_elements in pdf_groups.items():
        for pdf_element in page_pdf_elements:
            for ocr_element in ocr_groups.get(group_key, []):
                intersection = bbox_intersection_area(
                    pdf_element.bbox, ocr_element.bbox
                )
                if intersection <= 0:
                    continue

                pdf_area = bbox_area(pdf_element.bbox)
                ocr_area = bbox_area(ocr_element.bbox)
                union = pdf_area + ocr_area - intersection
                center_distance = bbox_center_distance(
                    pdf_element.bbox, ocr_element.bbox
                )
                normalized_distance = normalized_bbox_center_distance(
                    pdf_element.bbox, ocr_element.bbox
                )
                candidate = AlignmentCandidate(
                    id=(
                        f"{pdf_element.document_id}:candidate:"
                        f"{pdf_element.id}:{ocr_element.id}"
                    ),
                    document_id=pdf_element.document_id,
                    page_index=pdf_element.page_index,
                    pdf_element_id=pdf_element.id,
                    ocr_element_id=ocr_element.id,
                    intersection_area=intersection,
                    iou=intersection / union if union > 0 else 0.0,
                    intersection_over_pdf=intersection / pdf_area,
                    intersection_over_ocr=intersection / ocr_area,
                    center_distance=center_distance,
                    normalized_center_distance=normalized_distance,
                )
                sort_key = (
                    pdf_element.document_id,
                    pdf_element.page_index,
                    pdf_element.sequence_index,
                    pdf_element.id,
                    ocr_element.sequence_index,
                    ocr_element.id,
                )
                candidates.append((sort_key, candidate))

    candidates.sort(key=lambda item: item[0])
    return [candidate for _, candidate in candidates]


def _bbox_diagonal(bbox: BoundingBox) -> float:
    return math.hypot(bbox.x1 - bbox.x0, bbox.y1 - bbox.y0)


def _validate_elements(
    elements: list[TextElement], expected_source: TextSource, side: str
) -> None:
    seen_ids: set[str] = set()
    for element in elements:
        if element.source != expected_source:
            raise ValueError(f"{side} input contains an element with the wrong source.")
        if element.id in seen_ids:
            raise ValueError(f"{side} input contains duplicate element ID: {element.id}.")
        seen_ids.add(element.id)


def _self_test() -> None:
    first = BoundingBox(x0=0, y0=0, x1=10, y1=10)
    second = BoundingBox(x0=20, y0=20, x1=30, y1=30)
    assert bbox_iou(first, first) == 1.0
    assert bbox_iou(first, second) == 0.0

    pdf = TextElement(
        id="doc1:pdf_text:0",
        document_id="doc1",
        page_index=0,
        source=TextSource.PDF_TEXT,
        text="PDF",
        bbox=first,
        sequence_index=0,
    )
    ocr = TextElement(
        id="doc1:ocr:0",
        document_id="doc1",
        page_index=0,
        source=TextSource.OCR,
        text="OCR",
        bbox=first,
        sequence_index=0,
    )
    assert len(generate_overlapping_candidates([pdf], [ocr])) == 1
    print("self-test passed")


if __name__ == "__main__":
    _self_test()
