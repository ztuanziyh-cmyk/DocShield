from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Callable

import pikepdf
import pymupdf

from app.detection import align_text, page_findings, similarities, structure_findings
from app.evidence import inspect_structure, text_and_paint
from app.ocr import RapidOCREngine, create_ocr_engine, ocr_page
from app.precheck import precheck_pdf
from app.rendering import check_render_budget, render_page


MAX_PDF_BYTES = 50 * 1024 * 1024
MAX_FLATTENED_BYTES = 250 * 1024 * 1024
DECISIONS = {"confirm", "dismiss", "exclude"}
Progress = Callable[[str, int, int], None]


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_pdf(path: Path, max_bytes: int = MAX_PDF_BYTES) -> bytes:
    with path.open("rb") as source:
        data = source.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"PDF exceeds the {max_bytes // (1024 * 1024)} MiB limit.")
    return data


def audit(
    source: Path, output: Path, dpi: int = 200, engine: RapidOCREngine | None = None,
    max_bytes: int = MAX_PDF_BYTES, *, data: bytes | None = None,
    progress: Progress | None = None,
) -> dict:
    if data is None:
        data = read_pdf(source, max_bytes)
    precheck = precheck_pdf(data, max_size=max_bytes)
    if not precheck.ok:
        raise ValueError(f"{precheck.error_code}: {precheck.error_message}")
    pages, findings, sizes = [], [], []
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        check_render_budget(pdf, dpi)
        for page in pdf:
            rect = page.rect * page.derotation_matrix
            sizes.append((rect.width, rect.height))
        structure = inspect_structure(data, sizes)
        output.mkdir(parents=True, exist_ok=False)
        (output / "pages").mkdir()
        if progress:
            progress("analysis", 0, len(pdf))
        if engine is None:
            engine = create_ocr_engine()
        for page in pdf:
            image = Path("pages") / f"page_{page.number + 1:04d}.png"
            record, pixmap = render_page(page, precheck.sha256[:16], output / image, dpi)
            logical, paint, image_backed = text_and_paint(page, record.document_id, pixmap, dpi)
            visual, _ = ocr_page(output / image, record, engine, page.number * 1_000_000)
            matches = align_text(logical, visual)
            findings.extend(page_findings(record, logical, paint, visual, image_backed, matches))
            page_info = record.model_dump(mode="json")
            page_info["image_path"] = image.as_posix()
            pages.append({
                **page_info,
                "image_backed": image_backed,
                "ocr_status": "recognized" if visual else "no_text_recognized",
                "logical": [element.model_dump(mode="json") for element in logical],
                "paint": [{**vars(span), "element": span.element.model_dump(mode="json")} for span in paint],
                "ocr": [element.model_dump(mode="json") for element in visual],
                "alignment": [asdict(match) for match in matches],
            })
            if progress:
                progress("analysis", page.number + 1, len(pdf))
    findings.extend(structure_findings(structure))
    findings.sort(key=lambda item: (item.page is None, item.page or 0, item.bbox or (0, 0, 0, 0), item.code))
    for index, finding in enumerate(findings, start=1):
        finding.id = f"F{index:04d}"
    report = {
        "version": 1,
        "source": {"name": source.name, "sha256": precheck.sha256, "bytes": len(data)},
        "coordinate_system": "Unrotated top-left PyMuPDF page points, with zero-based page_index/page.",
        "dpi": dpi,
        "ocr_engine": engine.details,
        "pages": pages,
        "structure": [asdict(item) for item in structure],
        "findings": [asdict(item) for item in findings],
    }
    output.joinpath("report.txt").write_text(readable_report(report), encoding="utf-8")
    write_json(output / "report.json", report)
    return report


def printable(text: str) -> str:
    return "".join(char if char.isprintable() else f"\\u{ord(char):04x}" for char in text)


def readable_report(report: dict) -> str:
    summary = Counter(finding["severity"] for finding in report["findings"])
    lines = [
        f"DocShield audit of {printable(report['source']['name'])}",
        f"SHA-256 {report['source']['sha256']}",
        f"{len(report['pages'])} pages, OCR at {report['dpi']} DPI",
        ", ".join(f"{summary[level]} {level}" for level in ("high", "medium", "low", "info")) + " findings",
        "Observations describe document evidence. Inferences require contextual review.",
        "OCR can miss visible text. An empty findings list gives no safety guarantee.",
        "",
    ]
    for page in report["pages"]:
        index = page["page_index"] + 1
        matches = Counter(match["status"] for match in page["alignment"])
        alignment = ", ".join(f"{count} {status}" for status, count in matches.items()) or "no text pairs"
        lines.append(f"Page {index} — {len(page['logical'])} logical spans, {len(page['paint'])} paint runs, "
                     f"{len(page['ocr'])} OCR regions ({page['ocr_status']}); {alignment}")
    for finding in report["findings"]:
        where = "Document" if finding["page"] is None else f"Page {finding['page'] + 1}"
        position = f" at {tuple(round(n, 1) for n in finding['bbox'])}" if finding["bbox"] else ""
        lines.extend(["", f"{finding['id']}  {finding['severity'].upper()}  {finding['kind']}  {where}{position}",
                      printable(finding["explanation"])])
        if finding["evidence"]:
            lines.append(f"  Evidence {printable(finding['evidence'])}")
    return "\n".join(lines) + "\n"


def load_review(analysis: Path, report: dict) -> dict:
    path = analysis / "review.json"
    if path.exists():
        review = read_json(path)
        if review["sha256"] != report["source"]["sha256"]:
            raise ValueError("Review decisions refer to another document.")
        if set(review["decisions"]) - {finding["id"] for finding in report["findings"]}:
            raise ValueError("Review includes a finding absent from the analysis.")
        if any(item.get("decision") not in DECISIONS for item in review["decisions"].values()):
            raise ValueError("Review contains an unknown decision.")
        return review
    return {"sha256": report["source"]["sha256"], "decisions": {}}


def review_finding(analysis: Path, finding_id: str, decision: str, note: str = "") -> None:
    report = read_json(analysis / "report.json")
    if finding_id not in {finding["id"] for finding in report["findings"]}:
        raise ValueError(f"Unknown finding {finding_id}.")
    if decision not in DECISIONS:
        raise ValueError(f"Unknown review decision {decision}.")
    review = load_review(analysis, report)
    review["decisions"][finding_id] = {"decision": decision, "note": note}
    with NamedTemporaryFile(dir=analysis, delete=False) as file:
        temp = Path(file.name)
    try:
        write_json(temp, review)
        temp.replace(analysis / "review.json")
    finally:
        temp.unlink(missing_ok=True)


def trusted_text(report: dict, decisions: dict) -> list[dict]:
    omitted, dismissed = set(), set()
    reviewed_exclusions = {}
    for finding in report["findings"]:
        decision = decisions.get(finding["id"], {}).get("decision")
        if decision == "dismiss":
            dismissed.update(finding["element_ids"])
            continue
        if decision in {"confirm", "exclude"} and finding["bbox"] and finding["evidence"]:
            reviewed_exclusions.setdefault(finding["page"], []).append(
                (pymupdf.Rect(finding["bbox"]), finding["evidence"])
            )
        if decision in {"confirm", "exclude"} or (
            finding["severity"] in {"high", "medium"} and
            (finding["kind"] == "inference" or finding["code"] == "text_conflict")
        ):
            omitted.update(finding["element_ids"])
    selected = []
    annotations = [item for item in report["structure"] if item["bbox"] and
                   item["location"].endswith(("/FreeText", "/Widget", "/Stamp", "/Redact"))]
    for page in report["pages"]:
        status_by_id = {visual_id: match["status"] for match in page["alignment"] for visual_id in match["visual_ids"]}
        for item in sorted(page["ocr"], key=lambda e: reading_order(e, page)):
            status = status_by_id[item["id"]]
            confidence = item["confidence"]
            eligible = confidence >= 0.82 and (status in {"ocr_only", "matched"} or item["id"] in dismissed)
            box = element_box(item)
            annotation_text = any(
                annotation["page"] == page["page_index"] and
                (pymupdf.Rect(annotation["bbox"]) & box).get_area() >= box.get_area() * 0.5
                for annotation in annotations
            ) if box.get_area() else False
            explicitly_excluded = any(
                (area & box).get_area() >= box.get_area() * 0.5 and similarities(text, item["text"]) >= 0.85
                for area, text in reviewed_exclusions.get(page["page_index"], [])
            ) if box.get_area() else False
            if eligible and item["id"] not in omitted and not annotation_text and not explicitly_excluded:
                selected.append({
                    "page": page["page_index"], "text": item["text"], "source": "ocr",
                    "confidence": confidence, "bbox": item["bbox"], "element_id": item["id"],
                })
    return selected


def trusted_text_content(selected: list[dict]) -> str:
    lines = []
    current = None
    for item in selected:
        if item["page"] != current:
            current = item["page"]
            lines.append(f"--- Page {current + 1} ---")
        lines.append(printable(item["text"]))
    return "\n".join(lines) + "\n" if lines else ""


def element_box(element: dict) -> pymupdf.Rect:
    return pymupdf.Rect(*(element["bbox"][key] for key in ("x0", "y0", "x1", "y1")))


def reading_order(element: dict, page: dict) -> tuple[float, float]:
    box = element_box(element) * pymupdf.Matrix(*page["rotation_matrix"])
    return round(box.y0 / 4), box.x0


def rebuild_pdf(source: bytes, path: Path, dpi: int, progress: Progress | None = None) -> list[tuple[float, float]]:
    sizes = []
    with pymupdf.open(stream=source, filetype="pdf") as original, pymupdf.open() as rebuilt:
        check_render_budget(original, dpi)
        if progress:
            progress("flatten", 0, len(original))
        for page in original:
            # Discard annotations and widgets before rendering the fresh image.
            for widget in list(page.widgets()):
                page.delete_widget(widget)
            pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False, annots=False)
            width, height = page.rect.width, page.rect.height
            sizes.append((width, height))
            fresh = rebuilt.new_page(width=width, height=height)
            fresh.insert_image(fresh.rect, pixmap=pixmap, keep_proportion=False)
            if progress:
                progress("flatten", page.number + 1, len(original))
        rebuilt.save(path, deflate=True, garbage=4)
    return sizes


def verify_flattened(data: bytes, expected_sizes: list[tuple[float, float]]) -> dict:
    with pikepdf.Pdf.open(BytesIO(data)) as pdf:
        if pdf.is_encrypted or len(pdf.pages) != len(expected_sizes):
            raise ValueError("Rebuilt PDF is encrypted or has the wrong page count.")
        # Recent MuPDF versions add a producer dictionary to the fresh catalog.
        info = pdf.Root.get("/Info", pikepdf.Dictionary())
        if (set(pdf.Root.keys()) - {"/Type", "/Pages", "/Info"} or len(pdf.docinfo) or
                set(info.keys()) - {"/Producer"} or
                ("/Producer" in info and not str(info["/Producer"]).startswith("MuPDF "))):
            raise ValueError("Rebuilt PDF has unexpected document structures.")
        for index, (page, expected) in enumerate(zip(pdf.pages, expected_sizes), start=1):
            x0, y0, x1, y1 = map(float, page.mediabox)
            width, height = x1 - x0, y1 - y0
            if abs(width - expected[0]) > 0.02 or abs(height - expected[1]) > 0.02:
                raise ValueError(f"Rebuilt page {index} has unexpected dimensions.")
            if set(page.obj.keys()) - {"/Type", "/Parent", "/MediaBox", "/Resources", "/Contents", "/Rotate"}:
                raise ValueError(f"Rebuilt page {index} contains unexpected page entries.")
            if int(page.obj.get("/Rotate", 0)):
                raise ValueError(f"Rebuilt page {index} has unexpected rotation.")
            resources = page.obj["/Resources"]
            images = resources["/XObject"]
            instructions = pikepdf.parse_content_stream(page)
            operators = [str(instruction.operator) for instruction in instructions]
            if (set(resources.keys()) != {"/XObject"} or len(images) != 1 or
                    any(str(image.get("/Subtype")) != "/Image" for image in images.values()) or
                    operators != ["q", "cm", "Do", "Q"] or
                    list(map(str, instructions[2].operands)) != list(images.keys())):
                raise ValueError(f"Rebuilt page {index} is outside the single-image page format.")
        return {"verified": True, "pages": len(pdf.pages), "format": "single_image_per_page"}


def same_location(first: dict, second: dict, before: dict, after: dict) -> bool:
    page = first["page"]
    if page != second["page"]:
        return False
    if page is None or not first["bbox"] or not second["bbox"]:
        return True
    left = pymupdf.Rect(first["bbox"]) * pymupdf.Matrix(*before["pages"][page]["rotation_matrix"])
    right = pymupdf.Rect(second["bbox"]) * pymupdf.Matrix(*after["pages"][page]["rotation_matrix"])
    return (left & right).get_area() >= min(left.get_area(), right.get_area()) * 0.25


def compare_reports(before: dict, after: dict, verification: dict) -> dict:
    remaining = {finding["id"]: finding for finding in after["findings"]}
    entries = []
    # These findings describe original objects or invisible text operations that the verifier excludes.
    removed_codes = {"invisible_text", "transparent_text", "off_page_text", "duplicate_text", "searchable_layer_uncertain"}
    for finding in before["findings"]:
        code = finding["code"]
        candidates = [
            current for current in remaining.values()
            if code == current["code"] and same_location(finding, current, before, after) and
            (similarities(finding["evidence"], current["evidence"]) >= 0.83 or
             (not finding["evidence"] and not current["evidence"]))
        ]
        if candidates:
            current = max(candidates, key=lambda item: similarities(finding["evidence"], item["evidence"]))
            remaining.pop(current["id"])
            status, after_id = "residual", current["id"]
        elif code.startswith("structure_") or code in removed_codes:
            status, after_id = "removed_from_original_layer", None
        elif code.startswith("instruction_") and (finding["source"].startswith(("Info/", "Catalog/", "Page[", "Object ", "EmbeddedFiles"))):
            status, after_id = "removed_from_original_layer", None
        else:
            status, after_id = "not_redetected_review", None
        entries.append({"before_id": finding["id"], "after_id": after_id, "status": status, "code": code})
    entries.extend({"before_id": None, "after_id": current["id"], "status": "new_observation",
                    "code": current["code"]} for current in remaining.values())
    return {"verification": verification, "findings": entries,
            "counts": dict(Counter(entry["status"] for entry in entries))}


def sanitize(source: Path, analysis: Path, output: Path, *, progress: Progress | None = None) -> dict:
    before = read_json(analysis / "report.json")
    data = read_pdf(source)
    if sha256(data).hexdigest() != before["source"]["sha256"]:
        raise ValueError("The source PDF does not match the analysis SHA-256.")
    precheck = precheck_pdf(data, max_size=MAX_PDF_BYTES)
    if not precheck.ok:
        raise ValueError(f"{precheck.error_code}: {precheck.error_message}")
    review = load_review(analysis, before)
    output.mkdir(parents=True, exist_ok=False)
    selected = trusted_text(before, review["decisions"])
    scratch = output / "rebuilt.tmp.pdf"
    flattened = output / "flattened.pdf"
    try:
        sizes = rebuild_pdf(data, scratch, before["dpi"], progress)
        rebuilt = read_pdf(scratch, MAX_FLATTENED_BYTES)
        if progress:
            progress("verify", 0, 0)
        verification = verify_flattened(rebuilt, sizes)
        scratch.rename(flattened)
    finally:
        scratch.unlink(missing_ok=True)
    def report_reanalysis(phase: str, step: int, total: int) -> None:
        progress("reanalysis", step, total)

    after = audit(flattened, output / "after", before["dpi"], max_bytes=MAX_FLATTENED_BYTES, data=rebuilt,
                  progress=report_reanalysis if progress else None)
    comparison = compare_reports(before, after, verification)
    write_json(output / "review.json", review)
    write_json(output / "trusted-text.json", selected)
    (output / "trusted-text.txt").write_text(trusted_text_content(selected), encoding="utf-8")
    write_json(output / "comparison.json", comparison)
    before_by_id = {finding["id"]: finding for finding in before["findings"]}
    after_by_id = {finding["id"]: finding for finding in after["findings"]}
    lines = [
        "DocShield before-and-after comparison",
        f"Verified {verification['pages']} single-image pages with pikepdf.",
        "Flattening preserves visible page content. Review residual and unconfirmed findings.",
        f"Trusted text contains {len(selected)} OCR regions after review and filtering.",
        "",
    ]
    for item in comparison["findings"]:
        finding = before_by_id[item["before_id"]] if item["before_id"] else after_by_id[item["after_id"]]
        lines.append(f"{item['status'].replace('_', ' ')}  {item['code']}  "
                     f"{item['before_id'] or '—'} → {item['after_id'] or '—'}  {printable(finding['evidence'])}")
    (output / "comparison.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return comparison


def _self_test() -> None:
    assert printable("a\nb") == "a\\u000ab"
    assert compare_reports({"findings": []}, {"findings": []}, {"verified": True})["counts"] == {}
    print("self-test passed")


if __name__ == "__main__":
    _self_test()
