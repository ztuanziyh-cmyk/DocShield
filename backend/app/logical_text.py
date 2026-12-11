import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf as fitz
from pydantic import ValidationError

from app.models import BoundingBox, TextElement


class LogicalTextError(ValueError):
    pass


def extract_logical_text(pdf_data: bytes, document_id: str) -> list[TextElement]:
    try:
        doc = fitz.open(stream=pdf_data, filetype="pdf")
    except Exception as exc:
        raise LogicalTextError("PDF cannot be opened for logical text extraction.") from exc

    elements: list[TextElement] = []
    sequence_index = 0
    try:
        for page_index in range(doc.page_count):
            try:
                rawdict = logical_spans(doc[page_index])
            except Exception as exc:
                raise LogicalTextError(f"Failed to extract logical text on page {page_index}.") from exc

            page_elements, sequence_index = text_elements_from_rawdict(
                rawdict=rawdict,
                document_id=document_id,
                page_index=page_index,
                sequence_start=sequence_index,
            )
            elements.extend(page_elements)
    finally:
        doc.close()

    return elements


def logical_spans(page: fitz.Page) -> dict:
    return page.get_text(
        "rawdict", clip=fitz.INFINITE_RECT(),
        flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES,
    )


def text_elements_from_rawdict(
    rawdict: dict,
    document_id: str,
    page_index: int,
    sequence_start: int = 0,
) -> tuple[list[TextElement], int]:
    elements: list[TextElement] = []
    sequence_index = sequence_start

    for block_index, block in enumerate(rawdict.get("blocks", [])):
        if block.get("type") != 0:
            continue

        for line_index, line in enumerate(block.get("lines", [])):
            line_direction = _pair_of_floats(line.get("dir"))
            for span_index, span in enumerate(line.get("spans", [])):
                chars = span.get("chars") or []
                if chars:
                    text = "".join(str(char.get("c", "")) for char in chars)
                else:
                    text = str(span.get("text", ""))

                if not text.strip():
                    continue

                bbox = _parse_bbox(span.get("bbox"))
                if bbox is None:
                    continue

                element = TextElement(
                    id=f"{document_id}:pdf_text:{sequence_index}",
                    document_id=document_id,
                    page_index=page_index,
                    text=text,
                    bbox=bbox,
                    font_name=span.get("font"),
                    font_size=_optional_float(span.get("size")),
                    color=_optional_int(span.get("color")),
                    flags=_optional_int(span.get("flags")),
                    sequence_index=sequence_index,
                    block_index=block_index,
                    line_index=line_index,
                    span_index=span_index,
                    line_direction=line_direction,
                )
                elements.append(element)
                sequence_index += 1

    return elements, sequence_index


def write_text_elements_jsonl(elements: list[TextElement], path: Path) -> None:
    with path.open("w", encoding="utf-8") as file:
        for element in elements:
            data = element.model_dump(mode="json")
            file.write(json.dumps(data, ensure_ascii=False) + "\n")


def read_text_elements_jsonl(path: Path) -> list[TextElement]:
    elements: list[TextElement] = []
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                elements.append(TextElement.model_validate_json(stripped))
            except ValidationError as exc:
                raise ValueError(f"Invalid TextElement JSONL on line {line_number}.") from exc
    return elements


def _parse_bbox(value: object) -> BoundingBox | None:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    if any(isinstance(item, bool) for item in value):
        return None

    try:
        x0, y0, x1, y1 = (float(item) for item in value)
    except (TypeError, ValueError):
        return None

    if any(math.isnan(item) or math.isinf(item) for item in (x0, y0, x1, y1)):
        return None

    if x1 < x0 or y1 < y0:
        return None

    return BoundingBox(x0=x0, y0=y0, x1=x1, y1=y1)


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _pair_of_floats(value: object) -> tuple[float, float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    try:
        return float(value[0]), float(value[1])
    except (TypeError, ValueError):
        return None


def _self_test() -> None:
    rawdict = {
        "blocks": [
            {"type": 1, "bbox": [0, 0, 10, 10]},
            {
                "type": 0,
                "lines": [
                    {
                        "dir": [1, 0],
                        "spans": [
                            {
                                "chars": [{"c": "H"}, {"c": "i"}],
                                "bbox": [1, 2, 9, 12],
                                "font": "Helvetica",
                                "size": 12,
                                "color": 0,
                                "flags": 0,
                            },
                            {"chars": [{"c": " "}], "bbox": [1, 2, 3, 4]},
                            {"chars": [{"c": "x"}], "bbox": [4, 4, 4, 5]},
                        ],
                    }
                ],
            },
        ]
    }
    elements, next_index = text_elements_from_rawdict(rawdict, "doc1", 0)
    assert len(elements) == 2
    assert elements[0].text == "Hi"
    assert elements[1].text == "x"
    assert elements[1].bbox.width == 0
    assert elements[0].sequence_index == 0
    assert elements[1].sequence_index == 1
    assert next_index == 2

    with TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "elements.jsonl"
        write_text_elements_jsonl(elements, path)
        assert read_text_elements_jsonl(path) == elements

    print("self-test passed")


if __name__ == "__main__":
    _self_test()
