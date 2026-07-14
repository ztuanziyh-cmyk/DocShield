from pathlib import Path

import fitz

from app.models import BoundingBox
from app.rendering import (
    display_point_to_pixel,
    display_point_to_unrotated_pdf,
    pixel_bbox_to_unrotated_pdf,
    pixel_point_to_display,
    render_pdf_pages,
    unrotated_pdf_bbox_to_pixel,
    unrotated_pdf_point_to_display,
)


def make_pdf(page_specs: list[tuple[float, float, int]]) -> bytes:
    doc = fitz.open()
    for width, height, rotation in page_specs:
        page = doc.new_page(width=width, height=height)
        page.set_rotation(rotation)
        page.insert_text((10, 20), "page", fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def assert_close(value: float, expected: float, tolerance: float = 1e-6) -> None:
    assert abs(value - expected) <= tolerance


def raw_text_bbox(pdf_data: bytes) -> BoundingBox:
    doc = fitz.open(stream=pdf_data, filetype="pdf")
    try:
        rawdict = doc[0].get_text("rawdict", sort=False)
        for block in rawdict.get("blocks", []):
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    text = "".join(char.get("c", "") for char in span.get("chars", []))
                    if text.strip():
                        x0, y0, x1, y1 = span["bbox"]
                        return BoundingBox(x0=x0, y0=y0, x1=x1, y1=y1)
    finally:
        doc.close()
    raise AssertionError("No text bbox found.")


def ink_bbox(path: Path) -> BoundingBox:
    pixmap = fitz.Pixmap(path)
    try:
        samples = pixmap.samples
        xs: list[int] = []
        ys: list[int] = []
        for y in range(pixmap.height):
            for x in range(pixmap.width):
                i = (y * pixmap.width + x) * pixmap.n
                if samples[i : i + 3] != b"\xff\xff\xff":
                    xs.append(x)
                    ys.append(y)
        if not xs:
            raise AssertionError("No rendered ink found.")
        return BoundingBox(x0=min(xs), y0=min(ys), x1=max(xs) + 1, y1=max(ys) + 1)
    finally:
        pixmap = None


def assert_bbox_close(
    actual: BoundingBox, expected: BoundingBox, tolerance: float = 1e-5
) -> None:
    assert_close(actual.x0, expected.x0, tolerance)
    assert_close(actual.y0, expected.y0, tolerance)
    assert_close(actual.x1, expected.x1, tolerance)
    assert_close(actual.y1, expected.y1, tolerance)


def assert_contains(inner: BoundingBox, outer: BoundingBox, tolerance: float = 12) -> None:
    assert outer.x0 <= inner.x0 + tolerance
    assert outer.y0 <= inner.y0 + tolerance
    assert outer.x1 >= inner.x1 - tolerance
    assert outer.y1 >= inner.y1 - tolerance


def test_single_page_render_creates_png(tmp_path: Path) -> None:
    records = render_pdf_pages(
        make_pdf([(72, 72, 0)]),
        document_id="doc1",
        output_dir=tmp_path,
    )

    assert len(records) == 1
    record = records[0]
    assert record.page_index == 0
    assert record.image_path == str(tmp_path / "page_0001.png")
    image_path = Path(record.image_path)
    assert image_path.exists()
    assert image_path.stat().st_size > 0
    assert image_path.read_bytes().startswith(b"\x89PNG")


def test_two_pages_and_different_page_sizes(tmp_path: Path) -> None:
    records = render_pdf_pages(
        make_pdf([(72, 72, 0), (144, 72, 0)]),
        document_id="doc1",
        output_dir=tmp_path,
    )

    assert [record.page_index for record in records] == [0, 1]
    assert [Path(record.image_path).name for record in records] == [
        "page_0001.png",
        "page_0002.png",
    ]
    assert records[0].width == 72
    assert records[0].height == 72
    assert records[1].width == 144
    assert records[1].height == 72
    assert records[1].unrotated_width == 144
    assert records[1].unrotated_height == 72


def test_200_dpi_image_size_is_reasonable(tmp_path: Path) -> None:
    records = render_pdf_pages(
        make_pdf([(144, 72, 0)]),
        document_id="doc1",
        output_dir=tmp_path,
        dpi=200,
    )
    record = records[0]

    assert abs(record.pixel_width - 400) <= 1
    assert abs(record.pixel_height - 200) <= 1
    assert_close(record.scale_x, record.pixel_width / record.width)
    assert_close(record.scale_y, record.pixel_height / record.height)


def test_point_roundtrip(tmp_path: Path) -> None:
    page = render_pdf_pages(make_pdf([(144, 72, 0)]), "doc1", tmp_path)[0]
    pdf_point = (23.25, 40.5)

    display_point = unrotated_pdf_point_to_display(*pdf_point, page)
    pixel_point = display_point_to_pixel(*display_point, page)
    restored_display = pixel_point_to_display(*pixel_point, page)
    restored = display_point_to_unrotated_pdf(*restored_display, page)

    assert_close(restored[0], pdf_point[0])
    assert_close(restored[1], pdf_point[1])


def test_bbox_roundtrip(tmp_path: Path) -> None:
    page = render_pdf_pages(make_pdf([(144, 72, 0)]), "doc1", tmp_path)[0]
    bbox = BoundingBox(x0=10, y0=5, x1=80, y1=40)

    restored = pixel_bbox_to_unrotated_pdf(
        unrotated_pdf_bbox_to_pixel(bbox, page), page
    )

    assert_close(restored.x0, bbox.x0)
    assert_close(restored.y0, bbox.y0)
    assert_close(restored.x1, bbox.x1)
    assert_close(restored.y1, bbox.y1)


def test_negative_and_off_page_coordinates_are_kept(tmp_path: Path) -> None:
    page = render_pdf_pages(make_pdf([(100, 100, 0)]), "doc1", tmp_path)[0]
    bbox = BoundingBox(x0=-10, y0=-5, x1=150, y1=130)

    pixel_bbox = unrotated_pdf_bbox_to_pixel(bbox, page)
    restored = pixel_bbox_to_unrotated_pdf(pixel_bbox, page)

    assert pixel_bbox.x0 < 0
    assert pixel_bbox.y0 < 0
    assert pixel_bbox.x1 > page.pixel_width
    assert pixel_bbox.y1 > page.pixel_height
    assert_close(restored.x0, bbox.x0)
    assert_close(restored.y1, bbox.y1)


def test_zero_width_and_zero_height_bbox_are_kept(tmp_path: Path) -> None:
    page = render_pdf_pages(make_pdf([(100, 100, 0)]), "doc1", tmp_path)[0]
    zero_width = BoundingBox(x0=10, y0=20, x1=10, y1=50)
    zero_height = BoundingBox(x0=10, y0=20, x1=50, y1=20)

    assert unrotated_pdf_bbox_to_pixel(zero_width, page).width == 0
    assert unrotated_pdf_bbox_to_pixel(zero_height, page).height == 0


def test_rotated_page_uses_display_coordinate_system(tmp_path: Path) -> None:
    records = render_pdf_pages(
        make_pdf([(200, 100, 90)]),
        document_id="doc1",
        output_dir=tmp_path,
        dpi=200,
    )
    record = records[0]

    assert record.rotation == 90
    assert record.width == 100
    assert record.height == 200
    assert record.unrotated_width == 200
    assert record.unrotated_height == 100
    assert abs(record.pixel_width - round(record.width * 200 / 72)) <= 1
    assert abs(record.pixel_height - round(record.height * 200 / 72)) <= 1

    point = (20.0, 120.0)
    display_point = unrotated_pdf_point_to_display(*point, record)
    pixel_point = display_point_to_pixel(*display_point, record)
    restored_display = pixel_point_to_display(*pixel_point, record)
    restored = display_point_to_unrotated_pdf(*restored_display, record)
    assert_close(restored[0], point[0])
    assert_close(restored[1], point[1])


def test_rotation_0_rawdict_bbox_roundtrip(tmp_path: Path) -> None:
    pdf_data = make_pdf([(200, 100, 0)])
    bbox = raw_text_bbox(pdf_data)
    record = render_pdf_pages(pdf_data, "doc1", tmp_path)[0]

    restored = pixel_bbox_to_unrotated_pdf(
        unrotated_pdf_bbox_to_pixel(bbox, record), record
    )

    assert_bbox_close(restored, bbox)


def test_rotation_90_rawdict_bbox_matches_rendered_ink(tmp_path: Path) -> None:
    pdf_data = make_pdf([(200, 100, 90)])
    bbox = raw_text_bbox(pdf_data)
    record = render_pdf_pages(pdf_data, "doc1", tmp_path)[0]

    pixel_bbox = unrotated_pdf_bbox_to_pixel(bbox, record)
    restored = pixel_bbox_to_unrotated_pdf(pixel_bbox, record)
    ink = ink_bbox(Path(record.image_path))

    assert_contains(ink, pixel_bbox)
    assert_bbox_close(restored, bbox)


def test_rotation_180_rawdict_bbox_roundtrip(tmp_path: Path) -> None:
    pdf_data = make_pdf([(200, 100, 180)])
    bbox = raw_text_bbox(pdf_data)
    record = render_pdf_pages(pdf_data, "doc1", tmp_path)[0]

    restored = pixel_bbox_to_unrotated_pdf(
        unrotated_pdf_bbox_to_pixel(bbox, record), record
    )

    assert_bbox_close(restored, bbox)


def test_rotation_270_rawdict_bbox_roundtrip(tmp_path: Path) -> None:
    pdf_data = make_pdf([(200, 100, 270)])
    bbox = raw_text_bbox(pdf_data)
    record = render_pdf_pages(pdf_data, "doc1", tmp_path)[0]

    restored = pixel_bbox_to_unrotated_pdf(
        unrotated_pdf_bbox_to_pixel(bbox, record), record
    )

    assert_bbox_close(restored, bbox)


def make_cropped_pdf(rotation: int) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=300, height=200)
    page.insert_text((80, 70), "crop", fontsize=12)
    page.set_cropbox(fitz.Rect(50, 25, 250, 175))
    page.set_rotation(rotation)
    data = doc.tobytes()
    doc.close()
    return data


def test_cropbox_rotation_0_matches_rendered_ink_and_roundtrips(tmp_path: Path) -> None:
    pdf_data = make_cropped_pdf(0)
    bbox = raw_text_bbox(pdf_data)
    record = render_pdf_pages(pdf_data, "doc1", tmp_path)[0]

    pixel_bbox = unrotated_pdf_bbox_to_pixel(bbox, record)
    restored = pixel_bbox_to_unrotated_pdf(pixel_bbox, record)

    assert record.unrotated_width == 200
    assert record.unrotated_height == 150
    assert_contains(ink_bbox(Path(record.image_path)), pixel_bbox)
    assert_bbox_close(restored, bbox)


def test_cropbox_rotation_90_matches_rendered_ink_and_roundtrips(tmp_path: Path) -> None:
    pdf_data = make_cropped_pdf(90)
    bbox = raw_text_bbox(pdf_data)
    record = render_pdf_pages(pdf_data, "doc1", tmp_path)[0]

    pixel_bbox = unrotated_pdf_bbox_to_pixel(bbox, record)
    restored = pixel_bbox_to_unrotated_pdf(pixel_bbox, record)

    assert record.width == 150
    assert record.height == 200
    assert record.unrotated_width == 200
    assert record.unrotated_height == 150
    assert_contains(ink_bbox(Path(record.image_path)), pixel_bbox)
    assert_bbox_close(restored, bbox)


def test_bbox_rotation_uses_all_four_corners(tmp_path: Path) -> None:
    record = render_pdf_pages(make_pdf([(200, 100, 90)]), "doc1", tmp_path)[0]
    bbox = BoundingBox(x0=10, y0=20, x1=80, y1=50)

    actual = unrotated_pdf_bbox_to_pixel(bbox, record)
    pixel_corners = [
        display_point_to_pixel(*unrotated_pdf_point_to_display(10, 20, record), record),
        display_point_to_pixel(*unrotated_pdf_point_to_display(80, 20, record), record),
        display_point_to_pixel(*unrotated_pdf_point_to_display(80, 50, record), record),
        display_point_to_pixel(*unrotated_pdf_point_to_display(10, 50, record), record),
    ]
    expected = BoundingBox(
        x0=min(point[0] for point in pixel_corners),
        y0=min(point[1] for point in pixel_corners),
        x1=max(point[0] for point in pixel_corners),
        y1=max(point[1] for point in pixel_corners),
    )

    assert_bbox_close(actual, expected)
