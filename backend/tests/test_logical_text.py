from pathlib import Path

import fitz

from app.logical_text import (
    extract_logical_text,
    read_text_elements_jsonl,
    text_elements_from_rawdict,
    write_text_elements_jsonl,
)


def make_text_pdf() -> bytes:
    doc = fitz.open()
    page0 = doc.new_page(width=220, height=160)
    page0.insert_text((30, 50), "Hello DocShield", fontsize=12, fontname="helv")

    page1 = doc.new_page(width=220, height=160)
    page1.insert_text((30, 50), "中文测试", fontsize=12, fontname="china-s")

    data = doc.tobytes()
    doc.close()
    return data


def make_empty_page_pdf() -> bytes:
    doc = fitz.open()
    doc.new_page(width=100, height=100)
    data = doc.tobytes()
    doc.close()
    return data


def make_image_only_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=100, height=100)
    pixmap = fitz.Pixmap(fitz.csRGB, (0, 0, 10, 10), 0)
    pixmap.clear_with(255)
    page.insert_image(fitz.Rect(10, 10, 30, 30), pixmap=pixmap)
    data = doc.tobytes()
    doc.close()
    return data


def make_blank_text_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=100, height=100)
    page.insert_text((20, 40), "   ", fontsize=12, fontname="helv")
    data = doc.tobytes()
    doc.close()
    return data


def test_extracts_two_page_chinese_and_english_text() -> None:
    elements = extract_logical_text(make_text_pdf(), document_id="doc1")

    assert [element.page_index for element in elements] == [0, 1]
    assert [element.text for element in elements] == ["Hello DocShield", "中文测试"]
    assert all(element.bbox.width > 0 for element in elements)
    assert all(element.bbox.height > 0 for element in elements)
    assert [element.sequence_index for element in elements] == [0, 1]
    assert elements[0].sequence_index < elements[1].sequence_index


def test_empty_page_produces_no_text_elements() -> None:
    elements = extract_logical_text(make_empty_page_pdf(), document_id="doc1")

    assert elements == []


def test_jsonl_roundtrip_preserves_text_elements(tmp_path: Path) -> None:
    elements = extract_logical_text(make_text_pdf(), document_id="doc1")
    path = tmp_path / "text_elements.jsonl"

    write_text_elements_jsonl(elements, path)
    restored = read_text_elements_jsonl(path)

    assert restored == elements
    assert "中文测试" in path.read_text(encoding="utf-8")


def test_image_block_is_not_text() -> None:
    elements = extract_logical_text(make_image_only_pdf(), document_id="doc1")

    assert elements == []


def test_blank_text_is_ignored() -> None:
    elements = extract_logical_text(make_blank_text_pdf(), document_id="doc1")

    assert elements == []


def make_rawdict_with_bbox(bbox: list[float]) -> dict:
    return {
        "blocks": [
            {
                "type": 0,
                "lines": [
                    {
                        "dir": [1, 0],
                        "spans": [
                            {
                                "chars": [{"c": "x"}],
                                "bbox": bbox,
                                "font": "Helvetica",
                                "size": 12,
                                "color": 0,
                                "flags": 0,
                            }
                        ],
                    }
                ],
            }
        ]
    }


def test_negative_bbox_is_kept() -> None:
    elements, _ = text_elements_from_rawdict(
        make_rawdict_with_bbox([-10, -5, 20, 10]), "doc1", 0
    )

    assert len(elements) == 1
    assert elements[0].bbox.x0 == -10
    assert elements[0].bbox.y0 == -5


def test_off_page_bbox_is_kept() -> None:
    elements, _ = text_elements_from_rawdict(
        make_rawdict_with_bbox([1000, 1000, 1050, 1020]), "doc1", 0
    )

    assert len(elements) == 1
    assert elements[0].bbox.x0 == 1000


def test_zero_width_bbox_is_kept() -> None:
    elements, _ = text_elements_from_rawdict(
        make_rawdict_with_bbox([10, 10, 10, 20]), "doc1", 0
    )

    assert len(elements) == 1
    assert elements[0].bbox.width == 0


def test_zero_height_bbox_is_kept() -> None:
    elements, _ = text_elements_from_rawdict(
        make_rawdict_with_bbox([10, 10, 20, 10]), "doc1", 0
    )

    assert len(elements) == 1
    assert elements[0].bbox.height == 0


def test_nan_bbox_is_rejected() -> None:
    elements, _ = text_elements_from_rawdict(
        make_rawdict_with_bbox([0, 0, float("nan"), 10]), "doc1", 0
    )

    assert elements == []


def test_inf_bbox_is_rejected() -> None:
    elements, _ = text_elements_from_rawdict(
        make_rawdict_with_bbox([0, 0, float("inf"), 10]), "doc1", 0
    )

    assert elements == []


def test_span_text_is_used_when_chars_are_missing() -> None:
    rawdict = {
        "blocks": [
            {
                "type": 0,
                "lines": [
                    {
                        "spans": [
                            {
                                "text": "fallback text",
                                "bbox": [0, 0, 10, 10],
                            }
                        ]
                    }
                ],
            }
        ]
    }

    elements, _ = text_elements_from_rawdict(rawdict, "doc1", 0)

    assert len(elements) == 1
    assert elements[0].text == "fallback text"


def test_damaged_jsonl_fails_loudly(tmp_path: Path) -> None:
    path = tmp_path / "broken.jsonl"
    path.write_text('{"id": "bad"}\n', encoding="utf-8")

    try:
        read_text_elements_jsonl(path)
        assert False
    except ValueError as exc:
        assert "line 1" in str(exc)
