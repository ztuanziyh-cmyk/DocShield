from dataclasses import dataclass
from io import BytesIO
import zlib

import pikepdf
import pymupdf

from app.logical_text import logical_spans, text_elements_from_rawdict
from app.models import BoundingBox, TextElement, TextSource


@dataclass
class PaintSpan:
    element: TextElement
    render_type: int
    opacity: float
    layer: str
    sequence: int
    covered: bool
    dark_fraction: float | None


@dataclass
class StructureItem:
    kind: str
    location: str
    text: str = ""
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None


def packed_color(components: tuple[float, ...]) -> int:
    if len(components) == 1:
        components = components * 3
    elif len(components) == 4:
        c, m, y, k = components
        components = tuple((1 - value) * (1 - k) for value in (c, m, y))
    if len(components) != 3:
        return 0
    r, g, b = (round(min(1, max(0, value)) * 255) for value in components)
    return (r << 16) | (g << 8) | b


def luma(color: int) -> float:
    # Adapted from What's in my PDF, detect.ts, under Apache-2.0. See NOTICE.
    r, g, b = (color >> 16) & 255, (color >> 8) & 255, color & 255
    return 0.299 * r + 0.587 * g + 0.114 * b


def dark_pixel_fraction(pixmap: pymupdf.Pixmap, box: pymupdf.Rect, zoom: float) -> float | None:
    # Sample the rendered run area, adapting What's in my PDF's background test.
    region = (box * zoom).irect & pymupdf.IRect(0, 0, pixmap.width, pixmap.height)
    if region.is_empty:
        return None
    stride_x = max(1, region.width // 30)
    stride_y = max(1, region.height // 12)
    samples = pixmap.samples_mv
    dark = total = 0
    for y in range(region.y0, region.y1, stride_y):
        for x in range(region.x0, region.x1, stride_x):
            offset = y * pixmap.stride + x * 3
            r, g, b = samples[offset:offset + 3]
            dark += 0.299 * r + 0.587 * g + 0.114 * b < 215
            total += 1
    return dark / total


def text_and_paint(
    page: pymupdf.Page, document_id: str, pixmap: pymupdf.Pixmap, dpi: int,
) -> tuple[list[TextElement], list[PaintSpan], bool]:
    prefix = f"{document_id}:p{page.number + 1}"
    logical, _ = text_elements_from_rawdict(logical_spans(page), prefix, page.number)
    for element in logical:
        element.document_id = document_id
    drawings = page.get_bboxlog()
    paint = []
    for index, span in enumerate(page.get_texttrace()):
        raw_text = "".join(chr(char[0]) if 0 <= char[0] <= 0x10FFFF else "�" for char in span["chars"])
        if not raw_text.strip():
            continue
        box = pymupdf.Rect(span["bbox"])
        area = box.get_area()
        sequence = span["seqno"]
        color = packed_color(span["color"])
        dark = None
        if luma(color) >= 240:
            dark = dark_pixel_fraction(pixmap, box * page.rotation_matrix, dpi / 72)
        covered = area > 0 and any(
            (pymupdf.Rect(bounds) & box).get_area() >= area * 0.94
            for kind, bounds in drawings[sequence + 1:]
            if kind in {"fill-image", "fill-path", "fill-shade"}
        )
        element = TextElement(
            id=f"{prefix}:paint:{index}", document_id=document_id, page_index=page.number,
            source=TextSource.PDF_PAINT, text=raw_text,
            bbox=BoundingBox(x0=box.x0, y0=box.y0, x1=box.x1, y1=box.y1),
            font_size=span["size"], font_name=span["font"], color=color, sequence_index=index,
            line_direction=span.get("dir"),
        )
        paint.append(PaintSpan(element, span["type"], span["opacity"], span.get("layer") or "",
                               sequence, covered, dark))
    bounds = page.rect * page.derotation_matrix
    image_backed = any(
        (pymupdf.Rect(image["bbox"]) & bounds).get_area() >= bounds.get_area() * 0.5
        for image in page.get_image_info()
    )
    return logical, paint, image_backed


ACTIONS = {
    "/JavaScript", "/Launch", "/URI", "/GoTo", "/GoToR", "/GoToE", "/SubmitForm",
    "/ImportData", "/Rendition", "/Movie", "/Sound", "/RichMediaExecute", "/Hide",
    "/Named", "/SetOCGState", "/ResetForm", "/Trans", "/Thread", "/GoTo3DView",
}


def annotation_box(raw_rect, cropbox, width: float, height: float):
    if len(raw_rect) != 4:
        return None
    x0, y0, x1, y1 = map(float, cropbox)
    sx, sy = width / (x1 - x0), height / (y1 - y0)
    ax, ay, bx, by = map(float, raw_rect)
    return ((min(ax, bx) - x0) * sx, (y1 - max(ay, by)) * sy,
            (max(ax, bx) - x0) * sx, (y1 - min(ay, by)) * sy)


def inspect_structure(
    pdf_bytes: bytes, page_sizes: list[tuple[float, float]],
) -> list[StructureItem]:
    findings: list[StructureItem] = []
    with pikepdf.Pdf.open(BytesIO(pdf_bytes)) as pdf:
        root = pdf.Root
        for key in ("/Title", "/Author", "/Subject", "/Keywords", "/Creator", "/Producer", "/CreationDate", "/ModDate"):
            if key in pdf.docinfo:
                findings.append(StructureItem("metadata", f"Info{key}", str(pdf.docinfo[key])[:4000]))
        for key, value in pdf.docinfo.items():
            if not any(item.location == f"Info{key}" for item in findings):
                findings.append(StructureItem("metadata", f"Info{key}", str(value)[:4000]))
        if "/Metadata" in root:
            metadata = root["/Metadata"]
            value = xml_excerpt(metadata)
            findings.append(StructureItem("xmp_metadata", "Catalog/Metadata", value))
        for key, kind in (("/AcroForm", "form"), ("/OpenAction", "open_action"),
                          ("/AA", "additional_actions"), ("/Collection", "portfolio")):
            if key in root:
                findings.append(StructureItem(kind, f"Catalog{key}"))
        if "/XFA" in root.get("/AcroForm", pikepdf.Dictionary()):
            findings.append(StructureItem("xfa", "Catalog/AcroForm/XFA"))
        for name, attachment in pdf.attachments.items():
            findings.append(StructureItem("attachment", "EmbeddedFiles", name[:1000]))
        names = root.get("/Names", pikepdf.Dictionary())
        if "/JavaScript" in names:
            findings.append(StructureItem("javascript", "Catalog/Names/JavaScript"))
        layers = root.get("/OCProperties", pikepdf.Dictionary())
        config = layers.get("/D", pikepdf.Dictionary())
        off = {layer.objgen for layer in config.get("/OFF", [])}
        on = {layer.objgen for layer in config.get("/ON", [])}
        all_off = str(config.get("/BaseState", "")) == "/OFF"
        for layer in layers.get("/OCGs", []):
            usage = layer.get("/Usage", pikepdf.Dictionary())
            view = usage.get("/View", pikepdf.Dictionary())
            hidden = layer.objgen in off or (all_off and layer.objgen not in on) or str(view.get("/ViewState", "")) == "/OFF"
            findings.append(StructureItem("hidden_layer" if hidden else "layer",
                                          "Catalog/OCProperties", str(layer.get("/Name", ""))[:1000]))

        seen_actions = set()
        inspected_objects = {root.objgen}
        for page_index, page in enumerate(pdf.pages):
            inspected_objects.add(page.obj.objgen)
            page_location = f"Page[{page_index + 1}]"
            for index, annot in enumerate(page.obj.get("/Annots", [])):
                inspected_objects.add(annot.objgen)
                location = f"{page_location}/Annots[{index}]"
                rect = annot.get("/Rect", [])
                box = annotation_box(rect, page.cropbox, *page_sizes[page_index])
                subtype = str(annot.get("/Subtype", ""))
                annotation_text = " ".join(str(annot.get(key, "")) for key in ("/Contents", "/T", "/V")).strip()
                kind = "rich_media" if subtype in {"/RichMedia", "/3D", "/Movie", "/Screen"} else "annotation"
                findings.append(StructureItem(kind, f"{location}{subtype}",
                                              annotation_text[:4000], page_index, box))
                for key in ("/A", "/AA"):
                    if key in annot:
                        inspect_actions(annot[key], location + key, findings, seen_actions, page_index, box)
            if "/AA" in page.obj:
                inspect_actions(page.obj["/AA"], page_location + "/AA", findings, seen_actions, page_index)
        for key in ("/OpenAction", "/AA"):
            if key in root:
                inspect_actions(root[key], "Catalog" + key, findings, seen_actions)
        for obj in pdf.objects:
            if not isinstance(obj, (pikepdf.Dictionary, pikepdf.Stream)):
                continue
            obj_type = str(obj.get("/Type", ""))
            if "/FT" in obj and ("/V" in obj or "/T" in obj) and obj.objgen not in inspected_objects:
                field_text = " ".join(str(obj.get(key, "")) for key in ("/T", "/V")).strip()
                findings.append(StructureItem("form_field", f"Object {obj.objgen[0]}/Field", field_text[:4000]))
            if obj_type == "/EmbeddedFile":
                findings.append(StructureItem("embedded_stream", f"Object {obj.objgen[0]}"))
            if obj.objgen not in inspected_objects:
                inspect_actions(obj, f"Object {obj.objgen[0]}", findings, seen_actions, direct_only=True)
    return findings


def xml_excerpt(metadata) -> str:
    if not isinstance(metadata, pikepdf.Stream) or int(metadata.get("/Length", 0)) > 250_000:
        return ""
    encoding = str(metadata.get("/Filter", ""))
    if encoding not in {"", "/FlateDecode"}:
        return ""
    data = metadata.read_raw_bytes()
    if encoding:
        try:
            data = zlib.decompressobj().decompress(data, 12_000)
        except zlib.error:
            return ""
    return data[:12_000].decode("utf-8", errors="replace")


def inspect_actions(obj, location, items, seen, page=None, bbox=None, depth=0, direct_only=False) -> None:
    if depth > 16:
        return
    if isinstance(obj, (pikepdf.Dictionary, pikepdf.Stream)):
        subtype = str(obj.get("/S", ""))
        if subtype in ACTIONS and (not obj.is_indirect or obj.objgen not in seen):
            if obj.is_indirect:
                seen.add(obj.objgen)
            target = obj.get("/URI", "") if subtype == "/URI" else ""
            items.append(StructureItem("action", f"{location}{subtype}", str(target)[:2000], page, bbox))
        children = ((key, value) for key, value in obj.items() if key not in {"/Parent", "/P"})
    elif isinstance(obj, pikepdf.Array):
        children = ((f"[{index}]", value) for index, value in enumerate(obj))
    else:
        return
    for key, child in children:
        if not isinstance(child, (pikepdf.Dictionary, pikepdf.Array)):
            continue
        if child.is_indirect and (direct_only or key not in {"/Next", "/A", "/AA"}):
            continue
        inspect_actions(child, location + key, items, seen, page, bbox, depth + 1, direct_only)


def _self_test() -> None:
    assert packed_color((0.0,)) == 0
    assert packed_color((0.0, 0.0, 0.0, 0.0)) == 0xFFFFFF
    assert annotation_box([10, 10, 20, 20], [0, 0, 100, 100], 100, 100) == (10, 80, 20, 90)
    print("self-test passed")


if __name__ == "__main__":
    _self_test()
