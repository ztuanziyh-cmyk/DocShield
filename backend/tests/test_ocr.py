from pathlib import Path

import fitz

from app.logical_text import read_text_elements_jsonl, write_text_elements_jsonl
from app.models import BoundingBox, PageRecord, TextSource
from app.ocr import OCRPageError, ocr_document, ocr_page
from app.rendering import (
    display_point_to_pixel,
    pixel_point_to_display,
    render_pdf_pages,
    unrotated_pdf_point_to_display,
)


class FakeOCR:
    def __init__(self, result=None, error: Exception | None = None):
        self.result = result
        self.error = error
        self.calls = 0

    def predict(self, image_path: str, rotation: int = 0):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


class ListLike:
    def __init__(self, value):
        self.value = value

    def tolist(self):
        return self.value


def make_pdf(page_specs: list[tuple[float, float, int]]) -> bytes:
    doc = fitz.open()
    for width, height, rotation in page_specs:
        page = doc.new_page(width=width, height=height)
        page.set_rotation(rotation)
        page.insert_text((20, 40), "ocr", fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


def make_cropped_pdf(rotation: int) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=300, height=200)
    page.insert_text((80, 70), "crop", fontsize=12)
    page.set_cropbox(fitz.Rect(50, 25, 250, 175))
    page.set_rotation(rotation)
    data = doc.tobytes()
    doc.close()
    return data


def render_one_page(tmp_path: Path, rotation: int = 0) -> PageRecord:
    return render_pdf_pages(
        make_pdf([(200, 100, rotation)]),
        document_id="doc1",
        output_dir=tmp_path,
    )[0]


def polygon_from_pdf_bbox(bbox: BoundingBox, page: PageRecord) -> list[list[float]]:
    points = [
        (bbox.x0, bbox.y0),
        (bbox.x1, bbox.y0),
        (bbox.x1, bbox.y1),
        (bbox.x0, bbox.y1),
    ]
    pixel_points = []
    for x, y in points:
        display = unrotated_pdf_point_to_display(x, y, page)
        pixel_points.append(list(display_point_to_pixel(*display, page)))
    return pixel_points


def assert_close(value: float, expected: float, tolerance: float = 1e-5) -> None:
    assert abs(value - expected) <= tolerance


def assert_bbox_close(actual: BoundingBox, expected: BoundingBox) -> None:
    assert_close(actual.x0, expected.x0)
    assert_close(actual.y0, expected.y0)
    assert_close(actual.x1, expected.x1)
    assert_close(actual.y1, expected.y1)


def assert_polygon_roundtrip(element_polygon: list[tuple[float, float]], page: PageRecord) -> None:
    for x, y in element_polygon:
        display = unrotated_pdf_point_to_display(x, y, page)
        pixel = display_point_to_pixel(*display, page)
        restored_display = pixel_point_to_display(*pixel, page)
        assert_close(restored_display[0], display[0])
        assert_close(restored_display[1], display[1])


def ocr_result(items):
    return [
        {
            "rec_polys": [item[0] for item in items],
            "rec_texts": [item[1] for item in items],
            "rec_scores": [item[2] for item in items],
        }
    ]


def ocr_item(polygon, text="hello", confidence=0.9):
    return polygon, text, confidence


def test_single_english_ocr_result(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    bbox = BoundingBox(x0=10, y0=20, x1=60, y1=35)
    engine = FakeOCR(ocr_result([ocr_item(polygon_from_pdf_bbox(bbox, page), "hello", 0.8)]))

    elements, next_index = ocr_page(Path(page.image_path), page, engine)

    assert engine.calls == 1
    assert len(elements) == 1
    assert elements[0].id == "doc1:ocr:0"
    assert elements[0].source == TextSource.OCR
    assert elements[0].text == "hello"
    assert elements[0].confidence == 0.8
    assert_bbox_close(elements[0].bbox, bbox)
    assert next_index == 1


def test_ndarray_like_polygon_is_supported(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    bbox = BoundingBox(x0=10, y0=20, x1=60, y1=35)
    polygon = ListLike(polygon_from_pdf_bbox(bbox, page))
    engine = FakeOCR(ocr_result([ocr_item(polygon, "hello", 0.8)]))

    elements, _ = ocr_page(Path(page.image_path), page, engine)

    assert_bbox_close(elements[0].bbox, bbox)


def test_multiple_ocr_results(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    first = BoundingBox(x0=10, y0=20, x1=60, y1=35)
    second = BoundingBox(x0=10, y0=45, x1=70, y1=60)
    engine = FakeOCR(
        ocr_result(
            [
                ocr_item(polygon_from_pdf_bbox(first, page), "first", 0.7),
                ocr_item(polygon_from_pdf_bbox(second, page), "second", 0.8),
            ]
        )
    )

    elements, next_index = ocr_page(Path(page.image_path), page, engine, 3)

    assert [element.text for element in elements] == ["first", "second"]
    assert [element.sequence_index for element in elements] == [3, 4]
    assert next_index == 5


def test_single_chinese_ocr_result(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    bbox = BoundingBox(x0=10, y0=20, x1=60, y1=35)
    engine = FakeOCR(ocr_result([ocr_item(polygon_from_pdf_bbox(bbox, page), "中文", 0.91)]))

    elements, _ = ocr_page(Path(page.image_path), page, engine)

    assert elements[0].text == "中文"
    assert elements[0].source == TextSource.OCR


def test_confidence_is_converted_to_float(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    polygon = polygon_from_pdf_bbox(BoundingBox(x0=1, y0=2, x1=3, y1=4), page)
    engine = FakeOCR(ocr_result([ocr_item(polygon, "plain text", "0.75")]))

    elements, _ = ocr_page(Path(page.image_path), page, engine)

    assert elements[0].confidence == 0.75


def test_blank_text_is_skipped(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    polygon = polygon_from_pdf_bbox(BoundingBox(x0=1, y0=2, x1=3, y1=4), page)
    engine = FakeOCR(ocr_result([ocr_item(polygon, "   ", 0.4)]))

    elements, next_index = ocr_page(Path(page.image_path), page, engine, 5)

    assert elements == []
    assert next_index == 5


def test_none_or_empty_ocr_result(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)

    assert ocr_page(Path(page.image_path), page, FakeOCR(None))[0] == []
    assert ocr_page(Path(page.image_path), page, FakeOCR([]))[0] == []


def test_invalid_polygon_raises_page_error(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    engine = FakeOCR(ocr_result([ocr_item([[1, 2], [3, 4]], "bad", 0.1)]))

    try:
        ocr_page(Path(page.image_path), page, engine)
        assert False
    except OCRPageError as exc:
        assert exc.page_index == page.page_index


def test_nan_and_inf_polygon_raise_page_error(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    bad_polygons = [
        [[0, 0], [float("nan"), 0], [1, 1], [0, 1]],
        [[0, 0], [float("inf"), 0], [1, 1], [0, 1]],
    ]

    for polygon in bad_polygons:
        try:
            ocr_page(Path(page.image_path), page, FakeOCR(ocr_result([ocr_item(polygon)])))
            assert False
        except OCRPageError as exc:
            assert exc.page_index == page.page_index


def test_rotation_0_pixel_polygon_to_unrotated_pdf(tmp_path: Path) -> None:
    page = render_one_page(tmp_path, rotation=0)
    bbox = BoundingBox(x0=10, y0=20, x1=60, y1=35)
    elements, _ = ocr_page(
        Path(page.image_path),
        page,
        FakeOCR(ocr_result([ocr_item(polygon_from_pdf_bbox(bbox, page))])),
    )

    assert_bbox_close(elements[0].bbox, bbox)


def test_rotation_90_pixel_polygon_to_unrotated_pdf(tmp_path: Path) -> None:
    page = render_one_page(tmp_path, rotation=90)
    bbox = BoundingBox(x0=10, y0=20, x1=60, y1=35)
    elements, _ = ocr_page(
        Path(page.image_path),
        page,
        FakeOCR(ocr_result([ocr_item(polygon_from_pdf_bbox(bbox, page))])),
    )

    assert_bbox_close(elements[0].bbox, bbox)


def test_rotation_180_pixel_polygon_to_unrotated_pdf(tmp_path: Path) -> None:
    page = render_one_page(tmp_path, rotation=180)
    bbox = BoundingBox(x0=10, y0=20, x1=60, y1=35)
    elements, _ = ocr_page(
        Path(page.image_path),
        page,
        FakeOCR(ocr_result([ocr_item(polygon_from_pdf_bbox(bbox, page))])),
    )

    assert_bbox_close(elements[0].bbox, bbox)


def test_rotation_270_pixel_polygon_to_unrotated_pdf(tmp_path: Path) -> None:
    page = render_one_page(tmp_path, rotation=270)
    bbox = BoundingBox(x0=10, y0=20, x1=60, y1=35)
    elements, _ = ocr_page(
        Path(page.image_path),
        page,
        FakeOCR(ocr_result([ocr_item(polygon_from_pdf_bbox(bbox, page))])),
    )

    assert_bbox_close(elements[0].bbox, bbox)


def test_nonzero_cropbox_pixel_polygon_to_unrotated_pdf(tmp_path: Path) -> None:
    page = render_pdf_pages(make_cropped_pdf(90), "doc1", tmp_path)[0]
    bbox = BoundingBox(x0=30, y0=32, x1=70, y1=49)
    elements, _ = ocr_page(
        Path(page.image_path),
        page,
        FakeOCR(ocr_result([ocr_item(polygon_from_pdf_bbox(bbox, page))])),
    )

    assert_bbox_close(elements[0].bbox, bbox)


def test_polygon_and_bbox_roundtrip_to_pixel(tmp_path: Path) -> None:
    page = render_one_page(tmp_path, rotation=90)
    bbox = BoundingBox(x0=10, y0=20, x1=60, y1=35)
    elements, _ = ocr_page(
        Path(page.image_path),
        page,
        FakeOCR(ocr_result([ocr_item(polygon_from_pdf_bbox(bbox, page))])),
    )

    assert_bbox_close(elements[0].bbox, bbox)
    assert elements[0].polygon is not None
    assert_polygon_roundtrip(elements[0].polygon, page)


def test_sequence_index_increases_across_pages(tmp_path: Path) -> None:
    pages = render_pdf_pages(
        make_pdf([(200, 100, 0), (200, 100, 0)]),
        document_id="doc1",
        output_dir=tmp_path,
    )
    bbox = BoundingBox(x0=10, y0=20, x1=60, y1=35)
    engine = FakeOCR(ocr_result([ocr_item(polygon_from_pdf_bbox(bbox, pages[0]))]))

    elements = ocr_document(pages, engine)

    assert [element.page_index for element in elements] == [0, 1]
    assert [element.sequence_index for element in elements] == [0, 1]
    assert [element.id for element in elements] == ["doc1:ocr:0", "doc1:ocr:1"]
    assert engine.calls == 2


def test_missing_image_path_raises_page_error(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    missing = tmp_path / "missing.png"

    try:
        ocr_page(missing, page, FakeOCR([]))
        assert False
    except OCRPageError as exc:
        assert exc.page_index == page.page_index


def test_ocr_engine_error_includes_page_index(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)

    try:
        ocr_page(Path(page.image_path), page, FakeOCR(error=RuntimeError("boom")))
        assert False
    except OCRPageError as exc:
        assert exc.page_index == page.page_index
        assert "OCR failed" in str(exc)


def test_ocr_text_elements_jsonl_roundtrip(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    bbox = BoundingBox(x0=10, y0=20, x1=60, y1=35)
    elements, _ = ocr_page(
        Path(page.image_path),
        page,
        FakeOCR(ocr_result([ocr_item(polygon_from_pdf_bbox(bbox, page), "中文", 0.95)])),
    )
    path = tmp_path / "ocr.jsonl"

    write_text_elements_jsonl(elements, path)
    restored = read_text_elements_jsonl(path)

    assert restored == elements
    assert "中文" in path.read_text(encoding="utf-8")


def test_missing_rec_polys_fails(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    engine = FakeOCR([{"rec_texts": ["x"], "rec_scores": [0.9]}])

    try:
        ocr_page(Path(page.image_path), page, engine)
        assert False
    except OCRPageError as exc:
        assert "missing rec_polys" in str(exc)


def test_missing_rec_texts_fails(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    engine = FakeOCR([{"rec_polys": [], "rec_scores": []}])

    try:
        ocr_page(Path(page.image_path), page, engine)
        assert False
    except OCRPageError as exc:
        assert "missing rec_texts" in str(exc)


def test_missing_rec_scores_fails(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    engine = FakeOCR([{"rec_polys": [], "rec_texts": []}])

    try:
        ocr_page(Path(page.image_path), page, engine)
        assert False
    except OCRPageError as exc:
        assert "missing rec_scores" in str(exc)


def test_inconsistent_result_lengths_fail(tmp_path: Path) -> None:
    page = render_one_page(tmp_path)
    polygon = polygon_from_pdf_bbox(BoundingBox(x0=1, y0=2, x1=3, y1=4), page)
    engine = FakeOCR(
        [{"rec_polys": [polygon], "rec_texts": ["x", "y"], "rec_scores": [0.9]}]
    )

    try:
        ocr_page(Path(page.image_path), page, engine)
        assert False
    except OCRPageError as exc:
        assert "inconsistent lengths" in str(exc)
