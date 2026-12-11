from datetime import datetime
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time_ns

from PySide6.QtCore import QIODevice, QRectF, QSaveFile, QThread, Qt, Signal, Slot
from PySide6.QtGui import QAction, QColor, QBrush, QKeySequence, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QFrame, QGraphicsScene, QGraphicsView,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.demo import form_pdf, representative_pdf
from app.models import BoundingBox, PageRecord
from app.rendering import unrotated_pdf_bbox_to_pixel
from app.workflow import (
    audit, load_review, printable, read_json, read_pdf, review_finding, sanitize,
    trusted_text, trusted_text_content,
)


LEVELS = {"high": "高", "medium": "中", "low": "低", "info": "信息"}
KINDS = {"inference": "推断", "observation": "观察"}
DECISIONS = {"confirm": "确认风险", "exclude": "排除关联文本", "dismiss": "标记误报"}
STATUS = {
    "removed_from_original_layer": "已从原始层移除",
    "residual": "仍存在",
    "not_redetected_review": "未再次检出，待复核",
    "new_observation": "新增发现",
}
CATEGORIES = {
    "invisible_text": "不可见文字", "transparent_text": "透明文字",
    "off_page_text": "页面外文字", "possibly_covered_text": "可能被覆盖的文字",
    "low_contrast_text": "低对比度文字", "searchable_layer_uncertain": "待核对的扫描文本层",
    "text_conflict": "PDF 与 OCR 文字不一致", "tiny_text": "微小文字",
    "duplicate_text": "重复文字", "bidi_control": "双向控制字符", "zero_width": "零宽字符",
    "uncertain_text": "识别或对齐不确定", "pdf_only_text": "仅 PDF 文本层可见",
    "instruction_override": "覆盖原有指令", "instruction_role": "指定模型角色",
    "instruction_secret": "请求披露敏感信息", "instruction_external": "请求发送数据",
    "structure_action": "PDF 动作", "structure_open_action": "打开时动作",
    "structure_attachment": "附件", "structure_annotation": "批注",
    "structure_form": "交互表单", "structure_javascript": "JavaScript",
    "structure_hidden_layer": "隐藏图层", "structure_rich_media": "富媒体",
    "structure_xfa": "XFA 表单", "structure_form_field": "表单字段",
    "structure_additional_actions": "附加动作", "structure_portfolio": "PDF 文件包",
    "structure_embedded_stream": "嵌入文件数据流",
}


def text_category(finding: dict) -> str:
    return CATEGORIES.get(finding["code"], finding["code"])


def text_place(finding: dict) -> str:
    return "文档" if finding["page"] is None else f"第 {finding['page'] + 1} 页"


def data_directory() -> Path:
    override = os.environ.get("DOCSHIELD_DATA_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / "Library" / "Application Support" / "DocShield"


def import_pdf(root: Path, source: Path | None, demo, progress) -> Path:
    with TemporaryDirectory(prefix=".pending-", dir=root) as staging:
        pending = Path(staging)
        original = pending / "original"
        original.mkdir()
        if source is None:
            name, generate = demo
            snapshot = original / name
            generate(snapshot)
        else:
            snapshot = original / source.name
            snapshot.write_bytes(read_pdf(source))
            (pending / "source-path.txt").write_text(str(source.resolve()), encoding="utf-8")
        audit(snapshot, pending / "audit", progress=progress)
        destination = root / f"report-{time_ns()}"
        pending.rename(destination)
    return destination


def cleanup_pdf(run: Path, progress) -> Path:
    source = next((run / "original").iterdir())
    with TemporaryDirectory(prefix=".pending-", dir=run) as staging:
        result = Path(staging) / "result"
        sanitize(source, run / "audit", result, progress=progress)
        destination = run / f"cleanup-{time_ns()}"
        result.rename(destination)
    return destination


def export_file(destination: Path, data: bytes) -> None:
    saved = QSaveFile(str(destination))
    if not saved.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(saved.errorString())
    if saved.write(data) != len(data) or not saved.commit():
        raise OSError(saved.errorString())


class Worker(QThread):
    progress = Signal(str, int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, operation, parent: QWidget):
        super().__init__(parent)
        self.operation = operation

    def run(self) -> None:
        try:
            result = self.operation(self.progress.emit)
        except Exception as exc:
            logging.exception("DocShield job failed")
            cause = exc.__cause__
            self.failed.emit(f"{exc}\n{cause}" if cause else str(exc))
        else:
            self.done.emit(result)


class Preview(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setBackgroundRole(self.palette().ColorRole.AlternateBase)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.BoundingRectViewportUpdate)
        self.zoom = 1.0
        self.boxes = {}

    def display(self, image: Path | None, page: dict | None, findings: list[dict]) -> None:
        self.scene().clear()
        self.boxes.clear()
        self.setSceneRect(QRectF())
        if image is None or page is None:
            return
        pixmap = QPixmap(str(image))
        if pixmap.isNull():
            return
        self.scene().addPixmap(pixmap)
        self.setSceneRect(QRectF(0, 0, pixmap.width(), pixmap.height()))
        record = PageRecord.model_validate(page)
        for finding in findings:
            coords = finding["bbox"]
            if coords is None:
                continue
            px = unrotated_pdf_bbox_to_pixel(
                BoundingBox(x0=coords[0], y0=coords[1], x1=coords[2], y1=coords[3]), record
            )
            rect = QRectF(px.x0, px.y0, max(1.0, px.width), max(1.0, px.height))
            rect = rect.intersected(self.sceneRect())
            if not rect.isEmpty():
                self.boxes[finding["id"]] = self.scene().addRect(rect)
        self.select(None)
        self.fit_page()

    def select(self, finding_id: str | None) -> None:
        for name, item in self.boxes.items():
            chosen = name == finding_id
            color = QColor("#d23736" if chosen else "#bf7800")
            pen = QPen(color, 2.4 if chosen else 1.2)
            pen.setCosmetic(True)
            color.setAlpha(58 if chosen else 30)
            item.setPen(pen)
            item.setBrush(QBrush(color))
            item.setZValue(2 if chosen else 1)
            if chosen and self.zoom > 1:
                self.ensureVisible(item)

    def fit_page(self) -> None:
        if not self.sceneRect().isEmpty():
            self.fitInView(self.sceneRect().adjusted(-12, -12, 12, 12),
                           Qt.AspectRatioMode.KeepAspectRatio)
            self.scale(self.zoom, self.zoom)

    def change_zoom(self, amount: float) -> None:
        self.zoom = min(4.0, max(1.0, self.zoom + amount)) if amount else 1.0
        self.fit_page()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.fit_page()


class Window(QMainWindow):
    def __init__(self, storage: Path):
        super().__init__()
        self.setWindowTitle("DocShield")
        self.resize(1250, 775)
        self.setMinimumSize(960, 610)
        self.setAcceptDrops(True)
        self.runs = storage / "history"
        self.runs.mkdir(parents=True, exist_ok=True)
        self.run = None
        self.directory = None
        self.before = None
        self.after = None
        self.comparison = None
        self.cleanup = None
        self.decisions = {}
        self.finding = None
        self.worker = None
        self.build_ui()
        self.refresh_history()
        if self.history.count():
            self.history.setCurrentRow(0)

    def build_ui(self) -> None:
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(12)
        self.setCentralWidget(root)

        toolbar = QHBoxLayout()
        self.import_btn = self.button("导入 PDF…", self.choose_pdf, toolbar)
        self.import_btn.setDefault(True)
        action = QAction("导入 PDF…", self)
        action.setShortcut(QKeySequence.StandardKey.Open)
        action.triggered.connect(self.choose_pdf)
        self.addAction(action)
        self.demo_btn = QPushButton("演示文档")
        demos = QMenu(self.demo_btn)
        for name, filename, builder in (
            ("中英扫描与隐藏文字", "中英扫描与隐藏文字.pdf", representative_pdf),
            ("交互式表单", "交互式表单.pdf", form_pdf),
        ):
            demo_action = demos.addAction(name)
            demo_action.triggered.connect(
                lambda checked=False, selected=(filename, builder): self.start_import(demo=selected)
            )
        self.demo_btn.setMenu(demos)
        toolbar.addWidget(self.demo_btn)
        toolbar.addStretch()
        self.text_btn = self.button("导出可信文本…", self.save_text, toolbar)
        self.sanitize_btn = self.button("净化并复检", self.start_cleanup, toolbar)
        self.pdf_btn = self.button("保存净化 PDF…", self.save_pdf, toolbar)
        layout.addLayout(toolbar)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        layout.addWidget(split, 1)

        history_pane = QWidget()
        history_layout = QVBoxLayout(history_pane)
        history_layout.setContentsMargins(0, 0, 8, 0)
        history_layout.addWidget(QLabel("本机历史"))
        self.history = QListWidget()
        self.history.setMinimumWidth(160)
        self.history.setAlternatingRowColors(True)
        self.history.currentItemChanged.connect(self.open_history)
        history_layout.addWidget(self.history, 1)
        split.addWidget(history_pane)

        viewer_pane = QWidget()
        viewer = QVBoxLayout(viewer_pane)
        viewer.setContentsMargins(8, 0, 8, 0)
        self.doc_label = QLabel("导入或拖入 PDF 开始检查")
        self.doc_label.setTextFormat(Qt.TextFormat.PlainText)
        self.doc_label.setWordWrap(True)
        font = self.doc_label.font()
        font.setPointSize(font.pointSize() + 3)
        font.setBold(True)
        self.doc_label.setFont(font)
        viewer.addWidget(self.doc_label)
        view_tools = QHBoxLayout()
        self.before_btn = self.button("原始", lambda: self.switch_view(False), view_tools)
        self.after_btn = self.button("净化后", lambda: self.switch_view(True), view_tools)
        for button in (self.before_btn, self.after_btn):
            button.setCheckable(True)
        view_tools.addStretch()
        self.button("缩小", lambda: self.preview.change_zoom(-0.35), view_tools)
        self.button("适合窗口", lambda: self.preview.change_zoom(0), view_tools)
        self.button("放大", lambda: self.preview.change_zoom(0.35), view_tools)
        viewer.addLayout(view_tools)
        self.preview = Preview()
        viewer.addWidget(self.preview, 1)
        page_tools = QHBoxLayout()
        page_tools.addStretch()
        self.prev_btn = self.button("上一页", lambda: self.page.stepBy(-1), page_tools)
        self.page = QSpinBox()
        self.page.setMinimum(1)
        self.page.setKeyboardTracking(False)
        self.page.valueChanged.connect(self.show_page)
        page_tools.addWidget(self.page)
        self.next_btn = self.button("下一页", lambda: self.page.stepBy(1), page_tools)
        page_tools.addStretch()
        viewer.addLayout(page_tools)
        split.addWidget(viewer_pane)

        finding_pane = QWidget()
        finding_layout = QVBoxLayout(finding_pane)
        finding_layout.setContentsMargins(8, 0, 0, 0)
        self.summary = QLabel("检查发现")
        self.summary.setWordWrap(True)
        finding_layout.addWidget(self.summary)
        self.findings = self.table(["级别", "类别", "位置"])
        self.findings.itemSelectionChanged.connect(self.select_finding)
        finding_layout.addWidget(self.findings, 3)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlaceholderText("选择一条发现以查看证据和解释")
        finding_layout.addWidget(self.details, 2)
        self.note = QLineEdit()
        self.note.setPlaceholderText("复核备注（可选）")
        finding_layout.addWidget(self.note)
        review_tools = QHBoxLayout()
        self.review_buttons = [
            self.button(title, lambda checked=False, value=value: self.review(value), review_tools)
            for value, title in DECISIONS.items()
        ]
        finding_layout.addLayout(review_tools)
        compare_tools = QHBoxLayout()
        self.compare_btn = self.button("查看前后对比…", self.show_comparison, compare_tools)
        compare_tools.addStretch()
        finding_layout.addLayout(compare_tools)
        split.addWidget(finding_pane)
        split.setSizes([195, 620, 380])
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 0)

        status = QHBoxLayout()
        self.status = QLabel("就绪")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(260)
        self.progress.hide()
        status.addWidget(self.status, 1)
        status.addWidget(self.progress)
        layout.addLayout(status)
        self.set_controls()

    @staticmethod
    def button(title: str, slot, layout) -> QPushButton:
        button = QPushButton(title)
        button.clicked.connect(slot)
        layout.addWidget(button)
        return button

    @staticmethod
    def table(headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().hide()
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setAlternatingRowColors(True)
        return table

    def set_controls(self) -> None:
        active = self.worker is None
        ready = self.before is not None
        for widget in (self.import_btn, self.demo_btn, self.history):
            widget.setEnabled(active)
        for widget in (self.text_btn, self.sanitize_btn):
            widget.setEnabled(active and ready)
        for widget in (self.pdf_btn, self.compare_btn, self.after_btn):
            widget.setEnabled(active and self.cleanup is not None)
        self.before_btn.setEnabled(ready)
        self.page.setEnabled(ready)
        self.prev_btn.setEnabled(ready and self.page.value() > 1)
        self.next_btn.setEnabled(ready and self.page.value() < self.page.maximum())
        for widget in [self.note, *self.review_buttons]:
            widget.setEnabled(active and self.finding is not None and self.directory == self.run / "audit")

    def refresh_history(self, select: Path | None = None) -> None:
        self.history.blockSignals(True)
        self.history.clear()
        choice = -1
        for run in sorted(self.runs.glob("report-*"), reverse=True):
            try:
                name = read_json(run / "audit" / "report.json")["source"]["name"]
                stamp = datetime.fromtimestamp(run.stat().st_mtime).strftime("%m-%d %H:%M")
            except (OSError, ValueError, KeyError):
                continue
            item = QListWidgetItem(f"{printable(name)}\n{stamp}")
            item.setToolTip(printable(name))
            item.setData(Qt.ItemDataRole.UserRole, str(run))
            if run == select:
                choice = self.history.count()
            self.history.addItem(item)
        self.history.blockSignals(False)
        if choice >= 0:
            self.history.setCurrentRow(choice)

    def open_history(self, item, previous=None) -> None:
        if item is None:
            return
        try:
            run = Path(item.data(Qt.ItemDataRole.UserRole))
            report = read_json(run / "audit" / "report.json")
            decisions = load_review(run / "audit", report)["decisions"]
            cleanup = next((path for path in sorted(run.glob("cleanup-*"), reverse=True)
                            if (path / "comparison.json").is_file()), None)
            after = read_json(cleanup / "after" / "report.json") if cleanup else None
            comparison = read_json(cleanup / "comparison.json") if cleanup else None
        except (OSError, ValueError, KeyError) as exc:
            self.error("打开历史记录失败", exc)
            return
        self.run, self.before, self.decisions = run, report, decisions
        self.cleanup, self.after, self.comparison = cleanup, after, comparison
        self.doc_label.setText(printable(report["source"]["name"]))
        self.switch_view(False, reset_page=True)
        self.status.setText("已打开本机检查记录")

    def switch_view(self, after: bool, reset_page: bool = False) -> None:
        if not self.before or (after and not self.after):
            return
        self.directory = self.cleanup / "after" if after else self.run / "audit"
        self.report = self.after if after else self.before
        self.before_btn.setChecked(not after)
        self.after_btn.setChecked(after)
        self.page.blockSignals(True)
        self.page.setRange(1, len(self.report["pages"]))
        self.page.setSuffix(f" / {self.page.maximum()}")
        if reset_page:
            self.page.setValue(1)
        self.page.blockSignals(False)
        self.fill_findings()
        self.show_page()

    def fill_findings(self) -> None:
        rows = self.report["findings"]
        self.findings.blockSignals(True)
        self.findings.clearSelection()
        self.findings.setRowCount(len(rows))
        for index, finding in enumerate(rows):
            for column, text in enumerate((LEVELS[finding["severity"]], text_category(finding), text_place(finding))):
                self.findings.setItem(index, column, QTableWidgetItem(text))
        self.findings.blockSignals(False)
        counts = [f"{label} {sum(f['severity'] == level for f in rows)}" for level, label in LEVELS.items()]
        self.summary.setText(f"检查发现 {len(rows)} 项\n" + "  ·  ".join(counts))
        self.select_finding()

    def show_page(self) -> None:
        document_page = self.report["pages"][self.page.value() - 1]
        visible = [f for f in self.report["findings"] if f["page"] == document_page["page_index"]]
        self.preview.display(self.directory / document_page["image_path"], document_page, visible)
        self.preview.select(self.finding["id"] if self.finding else None)
        self.set_controls()

    def select_finding(self) -> None:
        rows = self.findings.selectionModel().selectedRows()
        self.finding = self.report["findings"][rows[0].row()] if rows else None
        if self.finding is None:
            self.details.clear()
            self.note.clear()
        else:
            finding = self.finding
            if finding["page"] is not None:
                self.page.setValue(finding["page"] + 1)
            review = self.decisions.get(finding["id"], {}) if self.directory == self.run / "audit" else {}
            label = DECISIONS.get(review.get("decision"), "待复核")
            self.details.setPlainText(
                f"{finding['id']} · {KINDS[finding['kind']]} · {text_place(finding)} · {label}\n\n"
                f"证据\n{printable(finding['evidence']) if finding['evidence'] else '无摘录'}\n\n"
                f"解释\n{printable(finding['explanation'])}\n\n来源\n{printable(finding['source'])}"
            )
            self.note.setText(review.get("note", ""))
        self.preview.select(self.finding["id"] if self.finding else None)
        self.set_controls()

    def review(self, decision: str) -> None:
        if not self.finding or self.directory != self.run / "audit":
            return
        try:
            review_finding(self.directory, self.finding["id"], decision, self.note.text())
            self.decisions = load_review(self.directory, self.before)["decisions"]
        except (OSError, ValueError) as exc:
            self.error("保存复核决定失败", exc)
        else:
            self.select_finding()
            self.status.setText(f"已保存复核决定 · {DECISIONS[decision]}")

    def save_text(self) -> None:
        stem = Path(self.before["source"]["name"]).stem
        path, _ = QFileDialog.getSaveFileName(self, "导出可信文本", f"{stem}-可信文本.txt", "文本 (*.txt)")
        if path:
            try:
                self.check_export_path(Path(path))
                selected = trusted_text(self.before, self.decisions)
                export_file(Path(path), trusted_text_content(selected).encode("utf-8"))
            except (OSError, ValueError) as exc:
                self.error("导出失败", exc)
            else:
                self.status.setText(f"已导出 {len(selected)} 个 OCR 文本区域")

    def save_pdf(self) -> None:
        stem = Path(self.before["source"]["name"]).stem
        destination, _ = QFileDialog.getSaveFileName(self, "保存净化 PDF", f"{stem}-净化.pdf", "PDF (*.pdf)")
        if destination:
            path = Path(destination)
            try:
                self.check_export_path(path)
                temporary = QSaveFile(str(path))
                if not temporary.open(QIODevice.OpenModeFlag.WriteOnly):
                    raise OSError(temporary.errorString())
                with (self.cleanup / "flattened.pdf").open("rb") as source:
                    while chunk := source.read(1024 * 1024):
                        if temporary.write(chunk) != len(chunk):
                            raise OSError(temporary.errorString())
                if not temporary.commit():
                    raise OSError(temporary.errorString())
            except (OSError, ValueError) as exc:
                self.error("保存 PDF 失败", exc)
            else:
                self.status.setText("已保存净化 PDF")

    def check_export_path(self, destination: Path) -> None:
        target = destination.resolve()
        if target.is_relative_to(self.runs.resolve()):
            raise ValueError("请选择本机历史目录以外的位置。")
        source_record = self.run / "source-path.txt"
        if source_record.is_file():
            original = Path(source_record.read_text(encoding="utf-8"))
            if target == original or (target.exists() and original.exists() and target.samefile(original)):
                raise ValueError("导出路径指向原始 PDF，请选择其他位置。")

    def show_comparison(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("净化前后对比")
        dialog.resize(750, 510)
        layout = QVBoxLayout(dialog)
        counts = self.comparison["counts"]
        heading = QLabel(f"已核验 {self.comparison['verification']['pages']} 个单图像页面\n" +
                         "  ·  ".join(f"{label} {counts.get(code, 0)}" for code, label in STATUS.items()))
        heading.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(QLabel("可见页面内容会保留。请核对残留与待复核发现。"))
        table = self.table(["状态", "类别", "净化前", "净化后"])
        before = {item["id"]: item for item in self.before["findings"]}
        after = {item["id"]: item for item in self.after["findings"]}
        entries = self.comparison["findings"]
        table.setRowCount(len(entries))
        for row, item in enumerate(entries):
            original, result = item["before_id"], item["after_id"]
            finding = before[original] if original else after[result]
            values = (STATUS[item["status"]], text_category(finding), original or "—", result or "—")
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setToolTip(printable(finding["evidence"]))
                table.setItem(row, col, cell)

        def locate(row, column):
            item = entries[row]
            view_after = item["after_id"] is not None and (column == 3 or item["before_id"] is None)
            self.switch_view(view_after)
            key = item["after_id" if view_after else "before_id"]
            for i, finding in enumerate(self.report["findings"]):
                if finding["id"] == key:
                    self.findings.selectRow(i)
                    break
            dialog.accept()

        table.cellDoubleClicked.connect(locate)
        layout.addWidget(table)
        footer = QHBoxLayout()
        footer.addStretch()
        self.button("关闭", dialog.accept, footer)
        layout.addLayout(footer)
        dialog.exec()

    def choose_pdf(self) -> None:
        if self.worker:
            return
        selected, _ = QFileDialog.getOpenFileName(self, "选择 PDF", "", "PDF (*.pdf)")
        if selected:
            self.start_import(Path(selected))

    def start_import(self, source: Path | None = None, demo=None) -> None:
        self.start_job("正在读取 PDF…", lambda notify: import_pdf(self.runs, source, demo, notify),
                       self.refresh_history)

    def start_cleanup(self) -> None:
        run = self.run

        def finished(result):
            self.open_history(self.history.currentItem())
            self.switch_view(True)
            self.status.setText("净化 PDF 已通过结构核验和复检")

        self.start_job("正在准备净化…", lambda notify: cleanup_pdf(run, notify), finished)

    def start_job(self, label, operation, success) -> None:
        if self.worker:
            return
        self.status.setText(label)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.job_success = success
        self.worker = Worker(operation, self)
        self.worker.progress.connect(self.show_progress)
        self.worker.done.connect(self.job_done)
        self.worker.failed.connect(self.job_error)
        self.worker.finished.connect(self.job_finished)
        self.worker.start()
        self.set_controls()

    @Slot(str, int, int)
    def show_progress(self, phase: str, step: int, total: int) -> None:
        label = {"analysis": "正在分析页面", "flatten": "正在重建页面",
                 "verify": "正在核验 PDF 结构", "reanalysis": "正在复检页面"}[phase]
        self.progress.setRange(0, total)
        self.progress.setValue(step)
        self.status.setText(f"{label} · {step}/{total}" if total else label)

    @Slot(object)
    def job_done(self, result) -> None:
        self.job_success(result)

    @Slot(str)
    def job_error(self, message: str) -> None:
        self.error("处理 PDF 失败", message)

    @Slot()
    def job_finished(self) -> None:
        self.worker.deleteLater()
        self.worker = None
        self.job_success = None
        self.progress.hide()
        self.set_controls()

    def error(self, title: str, error) -> None:
        self.status.setText(title)
        box = QMessageBox(QMessageBox.Icon.Warning, title, str(error), QMessageBox.StandardButton.Ok, self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.exec()

    def dragEnterEvent(self, event) -> None:
        if not self.worker and any(url.isLocalFile() and url.toLocalFile().lower().endswith(".pdf")
                                   for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile() and url.toLocalFile().lower().endswith(".pdf"):
                self.start_import(Path(url.toLocalFile()))
                event.acceptProposedAction()
                return

    def closeEvent(self, event) -> None:
        if self.worker:
            self.status.setText("正在处理，请等待当前任务完成")
            event.ignore()
        else:
            event.accept()


def main() -> int:
    app = QApplication()
    app.setApplicationName("DocShield")
    try:
        window = Window(data_directory())
    except OSError as exc:
        box = QMessageBox(QMessageBox.Icon.Critical, "DocShield", "无法创建本机应用数据目录")
        box.setDetailedText(str(exc))
        box.exec()
        return 1
    window.show()
    return app.exec()
