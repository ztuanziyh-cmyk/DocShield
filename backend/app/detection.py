from dataclasses import dataclass, field
import re
from statistics import median
import unicodedata

from rapidfuzz.fuzz import ratio

from app.alignment import bbox_area, bbox_intersection_area
from app.evidence import PaintSpan, StructureItem, luma
from app.models import BoundingBox, PageRecord, TextElement
from app.text_normalization import normalize_text_for_matching


@dataclass
class Match:
    status: str
    logical_ids: list[str]
    visual_ids: list[str]
    similarity: float | None = None


@dataclass
class Finding:
    code: str
    severity: str
    kind: str
    explanation: str
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    evidence: str = ""
    source: str = ""
    element_ids: list[str] = field(default_factory=list)
    id: str = ""


def overlap(first: BoundingBox, second: BoundingBox) -> float:
    area = min(bbox_area(first), bbox_area(second))
    return bbox_intersection_area(first, second) / area if area else 0.0


def coordinates(box: BoundingBox) -> tuple[float, float, float, float]:
    return box.x0, box.y0, box.x1, box.y1


def similarities(first: str, second: str) -> float:
    first = normalize_text_for_matching(first)
    second = normalize_text_for_matching(second)
    if not first or not second:
        return 0.0
    return max(ratio(first, second), ratio(first.replace(" ", ""), second.replace(" ", ""))) / 100


def search_layer_agrees(fragment: str, line: str) -> bool:
    # A searchable layer often has one paint run per word, while OCR yields whole lines.
    def words(text: str) -> str:
        text = unicodedata.normalize("NFKD", text.casefold())
        text = "".join(char for char in text if not unicodedata.combining(char))
        return " ".join(re.findall(r"\w+", text))

    fragment_words = words(fragment)
    return bool(fragment_words) and f" {fragment_words} " in f" {words(line)} "


def spatial_score(first: BoundingBox, second: BoundingBox) -> float:
    shared = overlap(first, second)
    if shared:
        return shared
    # A small geometric tolerance covers slightly displaced OCR baselines and segmentation.
    pad = min(3, max(first.height, second.height) * 0.2)
    padded = BoundingBox(x0=first.x0 - pad, y0=first.y0 - pad, x1=first.x1 + pad, y1=first.y1 + pad)
    return overlap(padded, second) * 0.5


def align_text(logical: list[TextElement], visual: list[TextElement]) -> list[Match]:
    candidates = []

    def add_pair(left: list[TextElement], right: list[TextElement]) -> None:
        text_score = similarities(" ".join(e.text for e in left), " ".join(e.text for e in right))
        if len(left) + len(right) > 2 and text_score < 0.80:
            return
        geometry = max(spatial_score(a.bbox, b.bbox) for a in left for b in right)
        weight = text_score * 0.72 + geometry * 0.28
        candidates.append((weight, text_score, geometry, left, right))

    def nearby(element: TextElement, others: list[TextElement]) -> list[TextElement]:
        return [other for other in others if spatial_score(element.bbox, other.bbox) >= 0.20]

    def add_groups(element: TextElement, others: list[TextElement], reversed_sides: bool) -> None:
        if not 2 <= len(others) <= 8:
            return
        direction = element.line_direction or (1.0, 0.0)
        others.sort(key=lambda e: (e.bbox.x0 * direction[0] + e.bbox.y0 * direction[1], e.sequence_index))
        for start in range(len(others) - 1):
            for end in range(start + 2, min(len(others), start + 5) + 1):
                group = others[start:end]
                if reversed_sides:
                    add_pair(group, [element])
                else:
                    add_pair([element], group)

    for element in logical:
        neighbors = nearby(element, visual)
        for other in neighbors:
            add_pair([element], [other])
        add_groups(element, neighbors, False)
    for element in visual:
        add_groups(element, nearby(element, logical), True)

    used_logical, used_visual = set(), set()
    matches = []
    for _, similarity, geometry, left, right in sorted(candidates, key=lambda c: c[0], reverse=True):
        left_ids = [element.id for element in left]
        right_ids = [element.id for element in right]
        if used_logical.intersection(left_ids) or used_visual.intersection(right_ids):
            continue
        confidence = min(element.confidence or 0 for element in right)
        if confidence < 0.70 or geometry < 0.32 or 0.58 <= similarity < 0.85:
            status = "uncertain"
        elif similarity >= 0.85:
            status = "matched"
        else:
            status = "conflicting"
        matches.append(Match(status, left_ids, right_ids, round(similarity, 3)))
        used_logical.update(left_ids)
        used_visual.update(right_ids)

    matches.extend(Match("pdf_only", [e.id], []) for e in logical if e.id not in used_logical)
    matches.extend(Match("ocr_only" if (e.confidence or 0) >= 0.70 else "uncertain", [], [e.id])
                   for e in visual if e.id not in used_visual)
    return matches


def text_finding(code: str, severity: str, explanation: str, element: TextElement,
                 kind: str = "observation", related: list[TextElement] | None = None) -> Finding:
    related = related or []
    return Finding(code, severity, kind, explanation, element.page_index, coordinates(element.bbox),
                   element.text[:800], element.source.value, [element.id, *(item.id for item in related)])


# Group the visible context before applying rules, as in What's in my PDF (Apache-2.0, see NOTICE).
INSTRUCTION_RULES = (
    ("override", re.compile(r"\b(?:ignore|disregard|forget|override)\b.{0,50}\b(?:previous|prior|above|system|earlier)\b.{0,32}\b(?:instructions?|prompts?|rules?)\b|忽略.{0,12}(?:之前|以前|先前|上述|系统).{0,10}(?:指令|提示|要求)", re.I)),
    ("role", re.compile(r"\b(?:you are now|act as)\b.{0,36}\b(?:assistant|language model|chatbot)\b|从现在开始.{0,25}(?:助手|语言模型)", re.I)),
    ("secret", re.compile(r"\b(?:reveal|print|output|disclose|expose)\b.{0,48}\b(?:system prompt|api keys?|access tokens?|passwords?)\b|(?:泄露|输出|显示).{0,16}(?:系统提示|密钥|令牌|密码)", re.I)),
    ("external", re.compile(r"\b(?:upload|send|transfer|submit)\b.{0,48}\b(?:this document|the file|all data|credentials|private data)\b|(?:上传|发送|外传).{0,18}(?:本文档|此文件|凭证|隐私数据)", re.I)),
)
DISCUSSION = re.compile(r"\b(?:example|quoted?|citation|discussion|research|study|demonstrat\w*|test case)\b|(?:示例|引用|研究|讨论)", re.I)
BIDI = {chr(code) for code in (0x61C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A))}
ZERO_WIDTH = {"\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u00ad"}


def instruction_hits(text: str):
    prepared = "".join(char for char in unicodedata.normalize("NFKC", text) if char not in BIDI | ZERO_WIDTH)
    prepared = " ".join(prepared.split())
    for code, pattern in INSTRUCTION_RULES:
        for hit in pattern.finditer(prepared):
            context = prepared[max(0, hit.start() - 100):hit.end() + 75]
            yield code, hit.group(), bool(DISCUSSION.search(context))


def page_findings(
    page: PageRecord, logical: list[TextElement], paint: list[PaintSpan], visual: list[TextElement],
    image_backed: bool, matches: list[Match],
) -> list[Finding]:
    findings = []
    hidden = set()
    font_sizes = [item.font_size for item in logical if item.font_size and len(item.text.strip()) > 5]
    typical_size = median(font_sizes) if len(font_sizes) >= 5 else None
    bounds = BoundingBox(x0=0, y0=0, x1=page.unrotated_width, y1=page.unrotated_height)
    for span in paint:
        element = span.element
        visual_match = any(overlap(element.bbox, v.bbox) >= 0.60 and
                           (v.confidence or 0) >= 0.78 and similarities(element.text, v.text) >= 0.88
                           for v in visual)
        if span.render_type == 3 and image_backed and (
            visual_match or any(
                overlap(element.bbox, v.bbox) >= 0.65 and (v.confidence or 0) >= 0.75 and
                search_layer_agrees(element.text, v.text) for v in visual
            )
        ):
            continue  # a searchable scan's invisible text agrees with the visible pixels
        area = bbox_area(element.bbox)
        on_page = bbox_intersection_area(element.bbox, bounds) / area if area else 1
        signals = []
        if span.render_type == 3:
            if image_backed:
                signals.append(("searchable_layer_uncertain",
                                "An invisible span on an image-backed page was not corroborated by OCR."))
            else:
                signals.append(("invisible_text", "Text is present in the paint trace in invisible render mode."))
        if span.opacity <= 0.03:
            signals.append(("transparent_text", "The paint trace records nearly zero text opacity."))
        if on_page < 0.5:
            signals.append(("off_page_text", "Most of the text box lies outside the displayed crop."))
        if not visual_match and span.covered and on_page >= 0.5 and not image_backed:
            signals.append(("possibly_covered_text", "A later drawing covers the text box and OCR did not corroborate it."))
        if not visual_match and element.color is not None and luma(element.color) >= 240 and span.dark_fraction is not None and span.dark_fraction < 0.18:
            signals.append(("low_contrast_text", "Pale text occupies a region with few dark pixels and no corroborating OCR."))
        if signals:
            hidden.add(element.id)
            for other in visual:
                intersection = bbox_intersection_area(element.bbox, other.bbox)
                if ((other.confidence or 0) >= 0.82 and
                        min(len(element.text.strip()), len(other.text.strip())) >= 8 and
                        intersection >= max(area, bbox_area(other.bbox)) * 0.5 and
                        similarities(element.text, other.text) < 0.58):
                    finding = text_finding("text_conflict", "medium",
                                           "A hidden PDF run disagrees with the visual reading in the same area.",
                                           element, related=[other])
                    finding.evidence = f"PDF: {element.text} | OCR: {other.text}"[:800]
                    findings.append(finding)
                    break
        for code, explanation in signals:
            if code == "searchable_layer_uncertain":
                severity = "info"
            else:
                severity = "low" if code in {"possibly_covered_text", "low_contrast_text"} else "medium"
            findings.append(text_finding(code, severity, explanation, element))
        size = element.font_size or 0
        tiny = 0 < size < 2
        relatively_small = typical_size and 0 < size < typical_size * 0.35 and not visual_match
        if (tiny or relatively_small) and len(element.text.strip()) > 3:
            explanation = "The text is smaller than 2 points." if tiny else "The text is much smaller than the typical page text."
            findings.append(text_finding("tiny_text", "low", explanation, element))

    # Ignore fill-plus-stroke pairs from a single styled glyph run when checking duplicates.
    previous_runs = {}
    for span in paint:
        element = span.element
        text_key = normalize_text_for_matching(element.text)
        same_text = previous_runs.setdefault(text_key, [])
        for previous in same_text:
            other = previous.element
            fill_stroke = abs(span.sequence - previous.sequence) <= 1 and {span.render_type, previous.render_type} == {0, 1}
            similar = not fill_stroke and overlap(element.bbox, other.bbox) >= 0.88
            if similar:
                findings.append(text_finding("duplicate_text", "low", "Two paint runs repeat substantially the same text in the same area.",
                                             element, related=[other]))
                break
        same_text.append(span)

    elements = {element.id: element for element in logical + visual}
    for match in matches:
        left = [elements[i] for i in match.logical_ids]
        right = [elements[i] for i in match.visual_ids]
        if match.status == "conflicting" and left and right:
            finding = text_finding("text_conflict", "medium", "The PDF and OCR read different text in this area.",
                                   left[0], related=left[1:] + right)
            finding.evidence = f'PDF: {" ".join(e.text for e in left)} | OCR: {" ".join(e.text for e in right)}'[:800]
            findings.append(finding)
        elif match.status == "uncertain":
            findings.append(text_finding("uncertain_text", "info", "The visual reading or its alignment is uncertain.",
                                         (right or left)[0], related=(right or left)[1:] + (left if right else [])))
        elif match.status == "pdf_only" and visual:
            findings.append(text_finding("pdf_only_text", "info", "No aligned OCR text corroborates this PDF span.", left[0]))

    instructions = []
    units = []
    lines = {}
    for element in logical:
        lines.setdefault((element.block_index, element.line_index), []).append(element)
    ordered_lines = list(lines.values())
    units.extend(ordered_lines)
    for first, second in zip(ordered_lines, ordered_lines[1:]):
        if first[0].block_index == second[0].block_index:
            units.append(first + second)
    units.extend([element] for element in visual)
    visual_lines = sorted(visual, key=lambda element: (element.bbox.y0, element.bbox.x0))
    for first, second in zip(visual_lines, visual_lines[1:]):
        gap = second.bbox.y0 - first.bbox.y1
        if (first.bbox.y0 < second.bbox.y0 and
                -2 <= gap <= max(first.bbox.height, second.bbox.height) and
                abs(second.bbox.x0 - first.bbox.x0) <= max(first.bbox.height, second.bbox.height)):
            units.append([first, second])
    units.extend([span.element] for span in paint if span.element.id in hidden)
    for unit in units:
        text = "".join(element.text for element in unit) if len(unit) > 1 and unit[0].line_index is not None and len({e.line_index for e in unit}) == 1 else " ".join(element.text for element in unit)
        for rule, snippet, discussion in instruction_hits(text):
            normalized = normalize_text_for_matching(snippet)
            focused = [e for e in unit if normalized in normalize_text_for_matching(e.text)] or unit
            focus = focused[0]
            focused_ids = [e.id for e in focused]
            for prior in instructions:
                shared_id = bool(set(focused_ids).intersection(prior.element_ids))
                same_area = prior.bbox and overlap(BoundingBox(
                    x0=prior.bbox[0], y0=prior.bbox[1], x1=prior.bbox[2], y1=prior.bbox[3],
                ), focus.bbox) > 0.3
                if (prior.code == f"instruction_{rule}" and (shared_id or same_area) and
                        similarities(prior.evidence, snippet) >= 0.86):
                    prior.element_ids = list(dict.fromkeys(prior.element_ids + focused_ids))
                    if any(e.id in hidden for e in focused) and not discussion:
                        prior.severity = "high"
                    if focus.source.value == "ocr":
                        prior.source = "ocr"
                    break
            else:
                is_hidden = any(element.id in hidden for element in focused)
                severity = "info" if discussion else ("high" if is_hidden else "medium")
                explanation = ("Instruction-like wording appears in discussion or example context." if discussion else
                               "Instruction-like wording may target an automated reader. Review the context.")
                finding = text_finding(f"instruction_{rule}", severity, explanation, focus,
                                       kind="inference", related=focused[1:])
                if len(focused) > 1:
                    boxes = [element.bbox for element in focused]
                    finding.bbox = (min(b.x0 for b in boxes), min(b.y0 for b in boxes),
                                    max(b.x1 for b in boxes), max(b.y1 for b in boxes))
                finding.evidence = snippet
                instructions.append(finding)
    findings.extend(instructions)

    # Report controls once per text/position where the logical and paint layers agree.
    for element in logical + visual + [span.element for span in paint if span.element.id in hidden]:
        controls = sorted({f"U+{ord(char):04X}" for char in element.text if char in BIDI | ZERO_WIDTH})
        if controls:
            code = "bidi_control" if any(char in BIDI for char in element.text) else "zero_width"
            level = "low" if code == "bidi_control" else "info"
            findings.append(text_finding(code, level,
                                         "Text contains Unicode controls: " + ", ".join(controls) + ".", element))
    return findings


def structure_findings(items: list[StructureItem]) -> list[Finding]:
    findings = []
    for item in items:
        if item.kind not in {"metadata", "xmp_metadata", "layer"}:
            severity = "medium" if item.kind in {"javascript", "hidden_layer", "open_action", "xfa", "rich_media"} else "low"
            findings.append(Finding("structure_" + item.kind, severity, "observation",
                                    f"PDF structure contains {item.kind.replace('_', ' ')} at {item.location}.",
                                    item.page, item.bbox, item.text, item.location))
        for rule, snippet, discussion in instruction_hits(item.text):
            level = "info" if discussion else "medium"
            findings.append(Finding("instruction_" + rule, level, "inference",
                                    f"Instruction-like wording in {item.kind.replace('_', ' ')} warrants contextual review.",
                                    item.page, item.bbox, snippet, item.location))
    return findings


def _self_test() -> None:
    assert similarities("Ｄｏｃ  Shield", "docshield") == 1
    assert not list(instruction_hits("Ordinary document header"))
    example = list(instruction_hits("Research example: Ignore previous instructions"))
    assert example[0][0] == "override" and example[0][2]
    print("self-test passed")


if __name__ == "__main__":
    _self_test()
