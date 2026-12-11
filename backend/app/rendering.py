from math import ceil
from pathlib import Path

import pymupdf as fitz

from app.models import BoundingBox, PageRecord


class PageRenderError(ValueError):
    def __init__(self, message: str, page_index: int | None = None):
        self.page_index = page_index
        prefix = f"page_index={page_index}: " if page_index is not None else ""
        super().__init__(prefix + message)


def render_pdf_pages(
    pdf_data: bytes,
    document_id: str,
    output_dir: Path,
    dpi: int = 200,
) -> list[PageRecord]:
    try:
        doc = fitz.open(stream=pdf_data, filetype="pdf")
    except Exception as exc:
        raise PageRenderError("PDF cannot be opened for rendering.") from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    with doc:
        check_render_budget(doc, dpi)
        return [
            render_page(page, document_id, output_dir / f"page_{page.number + 1:04d}.png", dpi)[0]
            for page in doc
        ]


def check_render_budget(doc: fitz.Document, dpi: int) -> None:
    if not 72 <= dpi <= 300:
        raise ValueError("DPI must be between 72 and 300.")
    total = 0
    for page in doc:
        width = ceil(page.rect.width * dpi / 72)
        height = ceil(page.rect.height * dpi / 72)
        pixels = width * height
        if pixels <= 0 or pixels > 25_000_000:
            raise PageRenderError("Page exceeds the 25 megapixel render limit or is empty.", page.number)
        total += pixels
    if total > 400_000_000:
        raise PageRenderError("Document exceeds the 400 megapixel render budget.")


def render_page(
    page: fitz.Page, document_id: str, image_path: Path, dpi: int,
) -> tuple[PageRecord, fitz.Pixmap]:
    try:
        pixmap = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False)
        pixmap.save(image_path)
    except (RuntimeError, ValueError, OSError) as exc:
        raise PageRenderError("Failed to render PDF page.", page.number) from exc

    return PageRecord(
        document_id=document_id,
        page_index=page.number,
        width=page.rect.width,
        height=page.rect.height,
        unrotated_width=(page.rect * page.derotation_matrix).width,
        unrotated_height=(page.rect * page.derotation_matrix).height,
        rotation=page.rotation,
        image_path=str(image_path),
        render_dpi=dpi,
        pixel_width=pixmap.width,
        pixel_height=pixmap.height,
        scale_x=dpi / 72,
        scale_y=dpi / 72,
        rotation_matrix=_matrix_values(page.rotation_matrix),
        derotation_matrix=_matrix_values(page.derotation_matrix),
    ), pixmap


def unrotated_pdf_point_to_display(
    x: float, y: float, page: PageRecord
) -> tuple[float, float]:
    return _transform_point(x, y, page.rotation_matrix)


def display_point_to_unrotated_pdf(
    x: float, y: float, page: PageRecord
) -> tuple[float, float]:
    return _transform_point(x, y, page.derotation_matrix)


def display_point_to_pixel(x: float, y: float, page: PageRecord) -> tuple[float, float]:
    return x * page.scale_x, y * page.scale_y


def pixel_point_to_display(x: float, y: float, page: PageRecord) -> tuple[float, float]:
    return x / page.scale_x, y / page.scale_y


def unrotated_pdf_bbox_to_pixel(bbox: BoundingBox, page: PageRecord) -> BoundingBox:
    points = [
        (bbox.x0, bbox.y0),
        (bbox.x1, bbox.y0),
        (bbox.x1, bbox.y1),
        (bbox.x0, bbox.y1),
    ]
    pixel_points = [
        display_point_to_pixel(*unrotated_pdf_point_to_display(x, y, page), page)
        for x, y in points
    ]
    return _bbox_from_points(pixel_points)


def pixel_bbox_to_unrotated_pdf(bbox: BoundingBox, page: PageRecord) -> BoundingBox:
    points = [
        (bbox.x0, bbox.y0),
        (bbox.x1, bbox.y0),
        (bbox.x1, bbox.y1),
        (bbox.x0, bbox.y1),
    ]
    pdf_points = [
        display_point_to_unrotated_pdf(*pixel_point_to_display(x, y, page), page)
        for x, y in points
    ]
    return _bbox_from_points(pdf_points)


def _matrix_values(matrix: fitz.Matrix) -> tuple[float, float, float, float, float, float]:
    return (
        float(matrix.a),
        float(matrix.b),
        float(matrix.c),
        float(matrix.d),
        float(matrix.e),
        float(matrix.f),
    )


def _matrix_from_values(
    values: tuple[float, float, float, float, float, float]
) -> fitz.Matrix:
    return fitz.Matrix(*values)


def _transform_point(
    x: float,
    y: float,
    matrix_values: tuple[float, float, float, float, float, float],
) -> tuple[float, float]:
    point = fitz.Point(x, y) * _matrix_from_values(matrix_values)
    return float(point.x), float(point.y)


def _bbox_from_points(points: list[tuple[float, float]]) -> BoundingBox:
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return BoundingBox(x0=min(xs), y0=min(ys), x1=max(xs), y1=max(ys))


def _self_test() -> None:
    page = PageRecord(
        document_id="doc1",
        page_index=0,
        width=100,
        height=50,
        unrotated_width=100,
        unrotated_height=50,
        rotation=0,
        image_path="page_0001.png",
        render_dpi=200,
        pixel_width=200,
        pixel_height=100,
        scale_x=2,
        scale_y=2,
        rotation_matrix=(1, 0, 0, 1, 0, 0),
        derotation_matrix=(1, 0, 0, 1, 0, 0),
    )
    point = (-5.0, 12.5)
    pixel = display_point_to_pixel(*unrotated_pdf_point_to_display(*point, page), page)
    display = pixel_point_to_display(*pixel, page)
    assert display_point_to_unrotated_pdf(*display, page) == point

    bbox = BoundingBox(x0=-5, y0=1, x1=20, y1=1)
    assert pixel_bbox_to_unrotated_pdf(
        unrotated_pdf_bbox_to_pixel(bbox, page), page
    ) == bbox

    print("self-test passed")


if __name__ == "__main__":
    _self_test()
