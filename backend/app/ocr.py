from hashlib import file_digest
from importlib.metadata import version
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from app.models import BoundingBox, PageRecord, TextElement, TextSource
from app.rendering import (
    display_point_to_unrotated_pdf,
    pixel_point_to_display,
)


class OCRPageError(ValueError):
    def __init__(self, message: str, page_index: int):
        self.page_index = page_index
        super().__init__(f"page_index={page_index}: {message}")


class RapidOCREngine:
    def __init__(self) -> None:
        import onnxruntime
        import rapidocr

        onnxruntime.disable_telemetry_events()
        models = Path(rapidocr.__file__).parent / "models"
        paths = {
            "Det": models / "PP-OCRv6_det_small.onnx",
            "Rec": models / "PP-OCRv6_rec_small.onnx",
        }
        if any(not path.is_file() for path in paths.values()):
            raise RuntimeError("The bundled RapidOCR models are missing. Reinstall from the lockfile.")

        self.details = {
            "engine": "RapidOCR",
            "version": version("rapidocr"),
            "onnxruntime": version("onnxruntime"),
            "models": {},
        }
        for path in paths.values():
            with path.open("rb") as model:
                self.details["models"][path.name] = file_digest(model, "sha256").hexdigest()
        options = {f"{stage}.model_path": str(path) for stage, path in paths.items()}
        options.update({"Global.use_cls": False, "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                        "EngineConfig.onnxruntime.inter_op_num_threads": 1})
        self.engine = rapidocr.RapidOCR(params=options)

    def predict(self, image_path: str, rotation: int = 0) -> list[dict]:
        import numpy as np
        from PIL import Image

        with Image.open(image_path) as image:
            pixels = np.asarray(image.convert("RGB"))
        result = self.engine(pixels)
        if rotation:
            corrected = self.engine(np.ascontiguousarray(np.rot90(pixels, rotation // 90)))
            if _recognition_score(corrected) > _recognition_score(result):
                height, width = pixels.shape[:2]
                polygons = []
                for box in corrected.boxes:
                    if rotation == 90:
                        polygons.append([(width - y, x) for x, y in box])
                    elif rotation == 180:
                        polygons.append([(width - x, height - y) for x, y in box])
                    else:
                        polygons.append([(y, height - x) for x, y in box])
                return [{"rec_polys": polygons, "rec_texts": corrected.txts, "rec_scores": corrected.scores}]
        if not result.txts:
            return []
        return [{"rec_polys": result.boxes, "rec_texts": result.txts, "rec_scores": result.scores}]


def _recognition_score(result: Any) -> float:
    if not result.txts:
        return 0.0
    return sum(len(text) * score**3 for text, score in zip(result.txts, result.scores))


def create_ocr_engine() -> RapidOCREngine:
    return RapidOCREngine()


def ocr_page(
    image_path: Path,
    page: PageRecord,
    ocr_engine: Any,
    sequence_start: int = 0,
) -> tuple[list[TextElement], int]:
    if not image_path.exists():
        raise OCRPageError("Page image does not exist.", page.page_index)

    try:
        result = ocr_engine.predict(str(image_path), rotation=page.rotation)
    except Exception as exc:
        raise OCRPageError("OCR failed.", page.page_index) from exc

    try:
        items = _normalize_ocr_result(result)
    except ValueError as exc:
        raise OCRPageError(str(exc), page.page_index) from exc
    elements: list[TextElement] = []
    sequence_index = sequence_start

    for polygon, text, confidence in items:
        if not text.strip():
            continue

        try:
            pdf_polygon = pixel_polygon_to_unrotated_pdf(polygon, page)
        except ValueError as exc:
            raise OCRPageError(str(exc), page.page_index) from exc

        bbox = _bbox_from_points(pdf_polygon)
        elements.append(
            TextElement(
                id=f"{page.document_id}:ocr:{sequence_index}",
                document_id=page.document_id,
                page_index=page.page_index,
                source=TextSource.OCR,
                text=text,
                bbox=bbox,
                polygon=pdf_polygon,
                confidence=confidence,
                sequence_index=sequence_index,
            )
        )
        sequence_index += 1

    return elements, sequence_index


def ocr_document(
    pages: list[PageRecord],
    ocr_engine: Any,
    sequence_start: int = 0,
) -> list[TextElement]:
    elements: list[TextElement] = []
    sequence_index = sequence_start

    for page in sorted(pages, key=lambda item: item.page_index):
        page_elements, sequence_index = ocr_page(
            Path(page.image_path),
            page,
            ocr_engine,
            sequence_index,
        )
        elements.extend(page_elements)

    return elements


def pixel_polygon_to_unrotated_pdf(
    polygon: Any,
    page: PageRecord,
) -> list[tuple[float, float]]:
    points = _parse_polygon(polygon)
    pdf_points: list[tuple[float, float]] = []
    for x, y in points:
        display_x, display_y = pixel_point_to_display(x, y, page)
        pdf_points.append(display_point_to_unrotated_pdf(display_x, display_y, page))
    return pdf_points


def _normalize_ocr_result(result: Any) -> list[tuple[Any, str, float | None]]:
    if not result:
        return []

    items: list[tuple[Any, str, float | None]] = []
    for page_result in result:
        rec_polys = _read_result_field(page_result, "rec_polys")
        rec_texts = _read_result_field(page_result, "rec_texts")
        rec_scores = _read_result_field(page_result, "rec_scores")
        if len(rec_polys) != len(rec_texts) or len(rec_texts) != len(rec_scores):
            raise ValueError("OCR result fields have inconsistent lengths.")

        for index in range(len(rec_texts)):
            try:
                confidence = float(rec_scores[index])
            except (TypeError, ValueError) as exc:
                raise ValueError("OCR confidence is not numeric.") from exc
            if not math.isfinite(confidence) or not 0 <= confidence <= 1:
                raise ValueError("OCR confidence is outside the range 0 to 1.")
            items.append((rec_polys[index], str(rec_texts[index]), confidence))
    return items


def _read_result_field(page_result: Any, key: str) -> Any:
    try:
        value = page_result[key]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"OCR result missing {key}.") from exc
    if value is None:
        raise ValueError(f"OCR result missing {key}.")
    return value


def _parse_polygon(value: Any) -> list[tuple[float, float]]:
    if hasattr(value, "tolist"):
        value = value.tolist()

    if not isinstance(value, (list, tuple)) or len(value) < 4:
        raise ValueError("Invalid OCR polygon.")

    points: list[tuple[float, float]] = []
    for point in value:
        if hasattr(point, "tolist"):
            point = point.tolist()
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError("Invalid OCR polygon point.")
        try:
            x = float(point[0])
            y = float(point[1])
        except (TypeError, ValueError) as exc:
            raise ValueError("OCR polygon contains non-numeric coordinates.") from exc
        if math.isnan(x) or math.isnan(y) or math.isinf(x) or math.isinf(y):
            raise ValueError("OCR polygon contains NaN or Inf.")
        points.append((x, y))

    return points


def _bbox_from_points(points: list[tuple[float, float]]) -> BoundingBox:
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return BoundingBox(x0=min(xs), y0=min(ys), x1=max(xs), y1=max(ys))


def _self_test() -> None:
    page = PageRecord(
        document_id="doc1",
        page_index=0,
        width=100,
        height=100,
        unrotated_width=100,
        unrotated_height=100,
        rotation=0,
        image_path="page_0001.png",
        render_dpi=200,
        pixel_width=200,
        pixel_height=200,
        scale_x=2,
        scale_y=2,
        rotation_matrix=(1, 0, 0, 1, 0, 0),
        derotation_matrix=(1, 0, 0, 1, 0, 0),
    )
    with TemporaryDirectory() as temp_dir:
        image_path = Path(temp_dir) / "page_0001.png"
        image_path.write_bytes(b"png")
        engine = _FakeEngine(
            [
                {
                    "rec_polys": [[[0, 0], [20, 0], [20, 10], [0, 10]]],
                    "rec_texts": ["Hi"],
                    "rec_scores": [0.9],
                }
            ]
        )
        elements, next_index = ocr_page(image_path, page, engine, 0)
        assert len(elements) == 1
        assert elements[0].text == "Hi"
        assert elements[0].source == TextSource.OCR
        assert elements[0].bbox.x1 == 10
        assert next_index == 1
    print("self-test passed")


class _FakeEngine:
    def __init__(self, result: Any):
        self.result = result

    def predict(self, image_path: str, rotation: int = 0) -> Any:
        return self.result


if __name__ == "__main__":
    _self_test()
