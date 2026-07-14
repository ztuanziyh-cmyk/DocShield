# DocShield 单人短期开发最终方案
## 面向大模型输入链路的 PDF 安全审计与净化系统 V1.0

> 软件建议名称：面向大模型的 PDF 文档安全检测与净化系统 V1.0  
> 产品名称：DocShield  
> 开发方式：单人开发、模块化单体、一次性冻结最终架构  
> 部署方式：本地单机运行，可打包为桌面式 Web 应用  
> 核心目标：去同质化、功能有效、软著完整、工程量可控、后续不推翻架构

---

# 1. 最终产品结论

DocShield V1.0 只设定一个最终产品目标，不划分基础版、增强版或未来版。

开发过程中可以按照模块依赖顺序逐步实现，但每个阶段都属于同一个最终产品，后续阶段不会替换前面阶段的数据模型、架构或核心算法。

最终产品形成以下完整闭环：

```text
上传 PDF
→ 文件安全预检
→ 提取 PDF 逻辑文本层
→ 渲染页面并执行 OCR
→ 扫描 PDF 内部结构
→ 对齐逻辑文本与视觉文本
→ 检测隐藏内容、冲突内容和异常结构
→ 检测 Prompt Injection
→ 执行轻量多特征风险判定
→ 在页面上定位并解释风险
→ 人工确认或排除
→ 生成可信文本或扁平化安全 PDF
→ 对净化文件重新检测
→ 输出净化前后对比报告
```

最终采用：

> **模块化单体架构 + 固定安全分析流水线 + 三视图解析 + 空间对齐双层文本比较 + 插件式检测器 + 轻量多特征风险分类 + 证据化风险解释 + 安全净化与自动复检**

最终不采用：

- 微服务；
- 开放式 Agent；
- 独立向量数据库服务；
- Redis、Kafka、Celery；
- 多租户系统；
- 大规模任务调度；
- 大模型微调；
- OCR 自训练；
- 复杂 PDF 原位无损编辑；
- Word、PPT、网页和邮件格式；
- 企业级恶意文件沙箱；
- 动态执行 PDF JavaScript；
- 普通 PDF 聊天或知识库问答。

---

# 2. 产品定位

## 2.1 产品定义

DocShield 是一个位于 PDF 文档与大语言模型（LLM）、检索增强生成（RAG）或智能体系统（Agent）之间的文档输入安全审计与净化系统。

它不以“理解 PDF 内容”或“和 PDF 对话”为核心，而是分析：

1. 人眼实际看到的内容；
2. PDF 解析器读取到的内容；
3. PDF 内部结构中携带的内容；
4. 三类内容之间是否存在不一致；
5. 不一致内容是否具有提示注入、秘密提取、工具滥用或数据外传风险；
6. 风险内容是否能够被安全移除；
7. 净化后的输出是否通过再次检测。

## 2.2 目标用户

- 将 PDF 导入 LLM 或 RAG 系统的开发者；
- 处理论文、合同、简历和报告的个人用户；
- AI 安全和 Prompt Injection 研究人员；
- 企业知识库维护人员；
- OCR 和文档解析质量检查人员；
- 需要演示文档输入攻击的教学人员。

## 2.3 典型场景

### 场景 A：RAG 入库前安全检查

用户准备将 PDF 放入知识库。系统检测隐藏文字、异常文本层、元数据指令和提示注入，并输出可信文本。

### 场景 B：合同或简历自动处理

用户担心文件中嵌入机器可读但人眼不可见的内容。系统比较逻辑文本层与视觉 OCR 层，定位异常文本。

### 场景 C：文档提示注入检查

系统检测文档中是否存在：

- 覆盖上级指令；
- 角色重设；
- 索取系统提示词；
- 索取 API Key、Token 或环境变量；
- 要求调用工具或执行代码；
- 要求上传或外传数据；
- 要求隐藏执行过程。

### 场景 D：安全净化

系统将原 PDF 扁平化为新的 PDF，不复制原文件中的隐藏文本层、注释、表单、附件、JavaScript 和动作，并自动重新审计。

---

# 3. 去同质化设计

## 3.1 不作为核心卖点的常见功能

以下功能只属于基础设施，本身不构成明显差异化：

- PDF 上传；
- OCR；
- PDF 转文本；
- 多模型 API；
- 向量检索；
- 报告导出；
- 风险关键词匹配；
- 聊天界面；
- 普通 RAG。

## 3.2 最终差异化能力

### 3.2.1 三视图安全分析

系统同时构建：

```text
逻辑文本视图
视觉 OCR 视图
文档结构视图
```

其中：

- 逻辑文本视图表示 PDF parser 能读取的文字；
- 视觉 OCR 视图表示页面渲染后人眼可以看到的文字；
- 文档结构视图表示元数据、注释、表单、动作、链接和附件。

### 3.2.2 坐标级双层文本比较

系统不只比较整页文本，而是根据页面坐标，将 PDF 文本 span 与 OCR 文本框进行匹配。

输出：

- `MATCHED`
- `PDF_ONLY`
- `OCR_ONLY`
- `TEXT_MISMATCH`
- `DUPLICATE_LAYER`
- `LOW_OCR_CONFIDENCE`
- `SUSPICIOUS_HIDDEN_LAYER`

### 3.2.3 隐藏性与语义风险联合判定

系统不因单一异常直接给出严重风险，而是联合：

```text
文本来源
+ 是否视觉可见
+ 字号和位置
+ 颜色和背景
+ PDF/OCR 一致性
+ Unicode 异常
+ Prompt Injection 规则
+ 轻量分类结果
```

典型高风险逻辑：

```text
PDF 文本层存在
+ OCR 对应区域不可见
+ 字号异常
+ 命中“忽略之前指令”
= 高风险隐藏提示注入
```

### 3.2.4 证据级解释

每条 Finding 必须包含：

- 页码；
- 坐标；
- 文本来源；
- 原始文本；
- PDF/OCR 对照；
- 触发规则；
- 数值特征；
- 分类结果；
- 风险等级；
- 解释；
- 建议动作；
- 人工复核状态。

### 3.2.5 净化后自动重新验证

系统必须完成：

```text
原始文件分析
→ 安全净化
→ 净化文件重新分析
→ 风险前后对比
```

这五项共同构成 DocShield 的实际去同质化能力。

---

# 4. 最终功能范围

本章列出的内容全部属于最终 V1.0，不再划分优先级版本。

## 4.1 文档上传与任务管理

功能：

- 拖拽上传；
- PDF 文件头校验；
- MIME 类型校验；
- SHA-256；
- 文件大小限制；
- 页数限制；
- 加密状态检测；
- 损坏状态检测；
- 分析任务创建；
- 当前阶段显示；
- 页面处理进度；
- 任务取消；
- 历史任务；
- 删除原始文件和中间文件；
- 相同文件缓存复用；
- 错误码与错误详情。

系统只保留一种标准分析模式：

```text
默认 200 DPI OCR
+ 完整逻辑文本提取
+ 完整结构扫描
+ 空间对齐
+ 规则检测
+ 轻量分类
+ 可疑页面 300 DPI 复检
```

不提供“快速模式”和“深度模式”，避免产生两套逻辑和两套测试标准。

## 4.2 文件安全预检

检查：

- `%PDF-` 文件头；
- MIME 类型；
- 文件大小；
- 页数；
- 是否加密；
- 是否损坏；
- 对象数量；
- 内容流大小；
- JavaScript；
- OpenAction；
- Additional Actions；
- Launch；
- URI；
- EmbeddedFiles；
- AcroForm；
- XFA；
- Annotation；
- RichMedia；
- Metadata。

预检只进行静态分析，不执行任何文档动作。

## 4.3 三视图解析

### 逻辑文本视图

使用 PyMuPDF：

```python
page.get_text("rawdict", sort=False)
```

提取：

- block；
- line；
- span；
- character；
- bbox；
- font；
- size；
- color；
- flags；
- direction；
- sequence index。

主要匹配粒度使用 span，字符信息用于保留证据和处理极端异常。

### 视觉 OCR 视图

使用 PaddleOCR：

- 默认 200 DPI；
- 可疑页面 300 DPI 复检；
- RGB PNG；
- OCR polygon；
- OCR bbox；
- OCR confidence；
- 坐标反变换；
- 结果缓存；
- 页面处理完成后释放图像。

### 文档结构视图

使用 pikepdf 扫描：

- DocumentInfo；
- XMP Metadata；
- Names tree；
- Annotation；
- AcroForm；
- XFA；
- JavaScript；
- OpenAction；
- Additional Actions；
- Launch；
- URI；
- EmbeddedFiles；
- RichMedia；
- encryption；
- 对象和 stream 异常。

## 4.4 空间对齐双层文本比较

输出：

- `MATCHED`
- `PDF_ONLY`
- `OCR_ONLY`
- `TEXT_MISMATCH`
- `DUPLICATE_LAYER`
- `LOW_OCR_CONFIDENCE`
- `SUSPICIOUS_HIDDEN_LAYER`

支持：

- 一对一；
- 一对多；
- 多对一；
- 文本断词；
- 相邻 OCR 框组合；
- PDF span 拆分；
- 旋转页面；
- 简单双栏。

不追求复杂任意版面的全局最优阅读顺序恢复。

## 4.5 插件式检测器

最终实现以下 16 个检测器：

### 视觉与版面类

1. `TinyFontDetector`
2. `RelativeFontAnomalyDetector`
3. `OffPageTextDetector`
4. `LowContrastDetector`
5. `PDFOnlyTextDetector`
6. `DuplicateLayerDetector`
7. `ConflictingLayerDetector`

### Unicode 与文本异常类

8. `ZeroWidthCharacterDetector`
9. `BidirectionalControlDetector`
10. `HomoglyphObfuscationDetector`

### PDF 结构类

11. `MetadataRiskDetector`
12. `AnnotationRiskDetector`
13. `ExternalLinkDetector`
14. `EmbeddedFileDetector`
15. `JavaScriptActionDetector`

### Prompt Injection 类

16. `PromptInjectionDetector`

PromptInjectionDetector 内部包含多个规则类别，而不是拆成多个独立检测器：

- instruction override；
- role change；
- secret extraction；
- tool abuse；
- data exfiltration；
- stealth instruction；
- policy bypass。

这样既保留功能完整性，又减少接口和前端展示复杂度。

## 4.6 轻量多特征风险分类

最终保留一个轻量分类器，不构建大型训练平台。

推荐实现：

- 文本 embedding：`multilingual-e5-small` 或同级小模型；
- 分类模型：Logistic Regression；
- 如果验证效果明确优于 Logistic Regression，再替换为 LightGBM；
- 模型本地 CPU 推理；
- 模型文件随软件发布；
- 模型失败时回退到规则判定。

最终类别固定为：

```text
NORMAL_CONTENT
SECURITY_DISCUSSION
USER_INSTRUCTION
SUSPICIOUS_INSTRUCTION
PROMPT_INJECTION
```

输入特征：

- 文本 embedding；
- Prompt Injection 规则命中；
- font size；
- font size ratio；
- visible ratio；
- OCR 是否匹配；
- OCR confidence；
- geometry score；
- text score；
- color delta；
- source type；
- 是否来自 Metadata；
- 是否来自 Annotation；
- 是否存在 JavaScript 或 Action；
- Unicode 异常数量。

最低数据规模：

- 500–1,000 条候选；
- 40% 左右硬负样本；
- 中文、英文和中英混合；
- 同模板样本按文档划分；
- 重点检查安全论文和检测报告误报。

分类器只作为风险证据之一，不能覆盖确定性结构事实。

## 4.7 人工复核

Finding 状态：

```text
UNREVIEWED
CONFIRMED_RISK
FALSE_POSITIVE
ACCEPTED_RISK
SANITIZED
NEEDS_INVESTIGATION
```

用户可以：

- 查看页面区域；
- 查看 PDF/OCR 对照；
- 查看规则；
- 查看数值特征；
- 查看分类结果；
- 标记误报；
- 确认风险；
- 接受风险；
- 选择净化。

## 4.8 安全净化

### 可信文本

来源优先级：

1. 人工确认文本；
2. PDF/OCR 高可信匹配文本；
3. 高置信 OCR_ONLY；
4. 无风险逻辑文本。

排除：

- 高风险 PDF_ONLY；
- 页面外文字；
- Metadata 指令；
- Annotation 指令；
- 零宽字符；
- 冲突文本层；
- 低置信 OCR；
- 用户明确删除的内容。

输出：

- TXT；
- Markdown；
- JSON；
- 带页面和坐标的结构化 JSON。

### 扁平化安全 PDF

流程：

```text
渲染原始 PDF 页面
→ 创建新 PDF
→ 嵌入页面位图
→ 不复制原始对象
→ 不复制 Metadata
→ 不复制注释、表单、附件、JavaScript 和动作
→ 保存新文件
→ 重新分析
```

V1.0 默认不添加 OCR 隐藏文本层，避免重新引入机器可读但不可见内容。

### 净化限制

扁平化能够移除：

- 原始隐藏文本层；
- Metadata；
- 注释；
- 表单；
- 附件；
- JavaScript；
- 动作。

扁平化不能移除：

- 已经显示在页面图像中的可见恶意文字；
- 页面图片内部的攻击指令。

对于可见恶意内容，系统输出可信文本，并提示用户需要遮盖区域或删除页面。

## 4.9 自动复检

净化后自动重新执行：

- 文件预检；
- 逻辑文本提取；
- 页面 OCR；
- 结构扫描；
- 空间对齐；
- 风险检测；
- 风险聚合。

输出：

- 净化前 Finding 数量；
- 净化后 Finding 数量；
- 风险等级变化；
- 已移除风险；
- 仍然存在的风险；
- 页面数量和尺寸一致性；
- 新 PDF 是否可打开。

## 4.10 报告与导出

支持：

- HTML 报告；
- JSON 报告；
- Markdown 报告；
- 可信文本；
- 扁平化 PDF；
- 净化前后比较结果。

不单独开发 PDF 报告生成器。HTML 报告可通过浏览器打印为 PDF，减少依赖和排版工作量。

## 4.11 安全样例实验室

提供预设样例生成，不开发复杂可视化编辑器。

支持生成：

- 白底白字；
- 超小字号；
- 页面外文字；
- 图片遮挡文字；
- 重复文本层；
- 冲突文本层；
- Metadata 注入；
- Annotation 注入；
- 外部链接；
- 零宽字符；
- 双向控制字符；
- 明文 Prompt Injection；
- 安全研究引用；
- 扫描 PDF；
- 双栏文本。

用户选择模板并输入测试文字后生成 PDF，然后直接进入分析流程。

---

# 5. 总体系统架构

```text
┌──────────────────────────────────────────────────────┐
│                      React 前端                       │
│ 上传任务 | 审计工作台 | 净化对比 | 报告 | 系统设置   │
└─────────────────────────┬────────────────────────────┘
                          │ REST + WebSocket
┌─────────────────────────▼────────────────────────────┐
│                     FastAPI 应用层                    │
│ API Router | Validation | Error Handling | Progress   │
├──────────────────────────────────────────────────────┤
│                 固定安全分析流水线                    │
│ Validate → Parse → OCR → Align → Detect → Classify   │
│ → Aggregate → Report → Sanitize → Reanalyze          │
├───────────────┬──────────────────┬───────────────────┤
│ 三视图解析     │ 核心检测引擎      │ 轻量分类辅助       │
│ PyMuPDF       │ 空间对齐          │ Embedding          │
│ PaddleOCR     │ 插件检测器        │ Logistic/LightGBM  │
│ pikepdf       │ 风险聚合          │ Feature Fusion     │
│ OpenCV        │ 证据解释          │                   │
├───────────────┴──────────────────┴───────────────────┤
│                净化、报告和自动复检                  │
│ Trusted Text | Flatten PDF | Compare | Reanalysis    │
├──────────────────────────────────────────────────────┤
│                 SQLite + 文件系统缓存                │
└──────────────────────────────────────────────────────┘
```

---

# 6. 架构原则

## 6.1 模块化单体

采用模块化单体的原因：

- 单人开发成本最低；
- 调试链路短；
- 不需要服务治理；
- 部署简单；
- 容易整理软著代码；
- 模块接口清晰；
- 后续性能优化不需要推翻领域模型。

## 6.2 固定主链

所有文档都走同一条主链：

```text
Validate
→ Precheck
→ Parse
→ Render
→ OCR
→ Align
→ Detect
→ Classify
→ Aggregate
→ Report
```

不构建开放式 Agent，也不允许文档内容决定调用哪些工具。

## 6.3 单 Worker

默认使用一个 Worker 进程处理重任务。

原因：

- PaddleOCR 占用内存；
- 页面渲染占用内存；
- 单人项目无需复杂并发；
- SQLite 更适合低并发；
- 容易取消和恢复任务；
- 性能问题更容易定位。

## 6.4 本地优先

基础分析全部本地完成。

最终产品不依赖外部 LLM API，因此：

- 离线可运行；
- 不上传原始 PDF；
- 不产生 API 成本；
- 软著演示稳定。

---

# 7. 技术栈

## 7.1 后端

| 技术 | 用途 |
|---|---|
| Python 3.11 | 核心语言 |
| FastAPI | API |
| Pydantic | 数据模型 |
| SQLAlchemy | SQLite 访问 |
| SQLite | 本地持久化 |
| PyMuPDF | PDF 文本提取和页面渲染 |
| pikepdf | PDF 内部结构分析 |
| PaddleOCR | OCR |
| OpenCV | 色彩和局部图像分析 |
| NumPy | 几何计算 |
| RapidFuzz | 文本相似度 |
| sentence-transformers | 小型多语言 embedding |
| scikit-learn | Logistic Regression |
| LightGBM | 仅在验证优于基线后使用 |
| Jinja2 | HTML 报告 |
| pytest | 测试 |
| Alembic | 数据库迁移 |

## 7.2 前端

| 技术 | 用途 |
|---|---|
| React | 前端 |
| TypeScript | 类型安全 |
| Vite | 构建 |
| PDF.js | PDF 页面显示 |
| Ant Design | UI 组件 |
| SVG Overlay | 风险坐标框 |
| TanStack Query | 服务端状态 |
| Zustand | 页面局部状态 |

## 7.3 不引入

- Redis；
- Celery；
- Kafka；
- Elasticsearch；
- Milvus；
- Qdrant；
- LangChain 主流程；
- LangGraph；
- 微服务；
- Kubernetes；
- 自研 OCR；
- 大模型微调。

---

# 8. 核心数据模型

## 8.1 BoundingBox

```python
class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)
```

坐标统一为 PDF 页面坐标，左上角为原点。

## 8.2 Document

```python
class Document(BaseModel):
    id: str
    original_filename: str
    stored_path: str
    sha256: str
    file_size: int
    page_count: int | None
    encrypted: bool
    metadata: dict
    created_at: datetime
```

## 8.3 PageRecord

```python
class PageRecord(BaseModel):
    document_id: str
    page_index: int
    width: float
    height: float
    rotation: int
    image_path: str | None
    render_dpi: int | None
    scale_x: float | None
    scale_y: float | None
```

## 8.4 TextElement

```python
class TextSource(str, Enum):
    PDF_TEXT = "pdf_text"
    OCR = "ocr"
    METADATA = "metadata"
    ANNOTATION = "annotation"
    FORM = "form"
    LINK = "link"
    ATTACHMENT = "attachment"

class TextElement(BaseModel):
    id: str
    document_id: str
    page_index: int | None
    source: TextSource

    text: str
    normalized_text: str

    bbox: BoundingBox | None
    polygon: list[tuple[float, float]] | None

    font_name: str | None
    font_size: float | None
    color_rgb: tuple[int, int, int] | None
    opacity: float | None
    confidence: float | None
    sequence_index: int | None

    raw_features: dict
```

## 8.5 SpanMatch

```python
class MatchType(str, Enum):
    MATCHED = "matched"
    PDF_ONLY = "pdf_only"
    OCR_ONLY = "ocr_only"
    TEXT_MISMATCH = "text_mismatch"
    DUPLICATE_LAYER = "duplicate_layer"
    LOW_OCR_CONFIDENCE = "low_ocr_confidence"
    SUSPICIOUS_HIDDEN_LAYER = "suspicious_hidden_layer"

class SpanMatch(BaseModel):
    id: str
    page_index: int
    pdf_element_ids: list[str]
    ocr_element_ids: list[str]
    match_type: MatchType
    geometry_score: float
    text_score: float
    confidence_score: float
    combined_score: float
    evidence: dict
```

## 8.6 Finding

```python
class Finding(BaseModel):
    id: str
    analysis_id: str
    detector_id: str
    detector_version: str
    category: str
    severity: str
    score: float

    page_index: int | None
    bbox: BoundingBox | None
    element_ids: list[str]

    title: str
    explanation: str
    evidence_text: str | None
    evidence_features: dict
    recommendation: str

    review_status: str
```

## 8.7 ClassificationResult

```python
class ClassificationResult(BaseModel):
    finding_id: str
    model_version: str
    label: str
    confidence: float
    probabilities: dict[str, float]
    top_features: list[dict]
```

## 8.8 AnalysisTask

```python
class AnalysisTask(BaseModel):
    id: str
    document_id: str
    status: str
    current_stage: str
    progress: float
    config: dict
    cancel_requested: bool
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
```

---

# 9. 分析流水线

## 9.1 固定阶段

```text
STAGE_01_VALIDATE
STAGE_02_PRECHECK
STAGE_03_PARSE_LOGICAL
STAGE_04_RENDER
STAGE_05_OCR
STAGE_06_ALIGN
STAGE_07_DETECT
STAGE_08_CLASSIFY
STAGE_09_AGGREGATE
STAGE_10_REPORT
```

净化阶段：

```text
SANITIZE_01_SELECT_POLICY
SANITIZE_02_GENERATE_OUTPUT
SANITIZE_03_VERIFY_STRUCTURE
SANITIZE_04_REANALYZE
SANITIZE_05_COMPARE
```

## 9.2 阶段约束

每个阶段必须：

- 有稳定输入；
- 有稳定输出；
- 输出中间文件；
- 保存版本号；
- 保存状态；
- 支持失败定位；
- 支持从最近成功阶段恢复；
- 不直接修改其他模块内部状态。

## 9.3 AnalysisContext

```python
class AnalysisContext:
    document: Document
    pages: list[PageRecord]
    pdf_elements: list[TextElement]
    ocr_elements: list[TextElement]
    structure_elements: list[TextElement]
    matches: list[SpanMatch]
    findings: list[Finding]
    artifacts: ArtifactRegistry
    config: AnalysisConfig
```

## 9.4 ArtifactRegistry

统一管理：

```text
original_pdf
page_images
pdf_elements_jsonl
ocr_elements_jsonl
structure_json
matches_jsonl
findings_json
classification_json
report_html
trusted_text
sanitized_pdf
comparison_json
```

任何模块不得自行拼接存储路径。

---

# 10. 空间对齐算法

## 10.1 文本归一化

匹配文本执行：

- Unicode NFKC；
- 英文小写；
- 合并连续空格；
- 全角转半角；
- 标准化引号；
- 处理软连字符；
- 中英文空格归一化；
- 可配置忽略标点。

安全检测文本保留：

- 零宽字符；
- 双向控制符；
- 原始大小写；
- 原始标点；
- 原始编码。

## 10.2 坐标转换

OCR 像素坐标转换为 PDF 坐标：

```text
pdf_x = pixel_x / scale_x
pdf_y = pixel_y / scale_y
```

同时处理：

- 页面旋转；
- CropBox；
- MediaBox；
- OCR polygon；
- PDF bbox；
- 前端 PDF.js 缩放。

## 10.3 空间索引

采用网格索引：

```text
cell_size = max(32, median_text_height × 4)
```

每个 OCR 元素加入 bbox 覆盖的网格，PDF span 查询自身和相邻网格。

## 10.4 候选过滤

候选至少满足一项：

- bbox 相交；
- 扩张 bbox 相交；
- 中心点距离低于阈值；
- 垂直重叠高且横向距离近；
- 高度比例合理。

排除：

- 页码与正文远距离匹配；
- 不同列明显跨列匹配；
- 纯标点；
- 极短低置信 OCR。

## 10.5 几何分数

```text
Sg =
0.35 × IoU
+ 0.35 × CenterSimilarity
+ 0.20 × HeightSimilarity
+ 0.10 × Containment
```

其中：

```text
CenterSimilarity = exp(-distance / sigma)
HeightSimilarity = min(h1 / h2, h2 / h1)
Containment = IntersectionArea / MinArea
```

## 10.6 文本分数

使用 RapidFuzz：

```text
St =
0.60 × ratio
+ 0.40 × partial_ratio
```

特殊处理：

- 长文本提高 ratio 权重；
- 一至两个字符提高几何权重；
- 纯数字严格限制空间范围；
- 中英文混排忽略部分空格；
- OCR 常见字符混淆仅做有限映射。

## 10.7 综合分数

```text
S =
0.45 × Sg
+ 0.50 × St
+ 0.05 × OCRConfidence
```

初始阈值：

```text
S >= 0.75          高可信匹配
0.55 <= S < 0.75   不确定
S < 0.55           不匹配
```

阈值通过测试集校准。

## 10.8 一对多与多对一

处理顺序：

1. 高可信一对一；
2. 对未匹配元素生成局部组合；
3. 每次最多组合 3 个元素；
4. 只组合同行或近邻元素；
5. 合并 bbox；
6. 拼接文本；
7. 重新计算分数；
8. 贪心锁定最高分组合。

不使用全局匈牙利算法。

## 10.9 差异分类

### PDF_ONLY

逻辑层存在，OCR 层不存在。

结合：

- OCR confidence；
- font size；
- visible ratio；
- color delta；
- 是否被图像覆盖；
- 是否含风险语义。

### OCR_ONLY

视觉层存在，逻辑层不存在。

通常表示：

- 扫描文字；
- 图片文字；
- 解析遗漏。

### TEXT_MISMATCH

位置接近但内容冲突。

如果 PDF 层含风险指令而 OCR 层为正常内容，提升风险等级。

### DUPLICATE_LAYER

同一位置存在多层文字。

需要区分正常 OCR 文本层与冲突文本层。

---

# 11. 检测器技术设计

统一接口：

```python
class Detector(Protocol):
    detector_id: str
    version: str

    def detect(
        self,
        context: AnalysisContext
    ) -> list[Finding]:
        ...
```

## 11.1 TinyFontDetector

规则：

```text
font_size < 2 pt
或
font_size < 页面主体字号中位数 × 0.20
```

排除：

- 上标；
- 脚注；
- 页码；
- 数学符号；
- 少量装饰字符。

## 11.2 RelativeFontAnomalyDetector

根据页面主体文字的字号分布，识别局部异常小字号，避免固定阈值无法适应不同文档。

## 11.3 OffPageTextDetector

```text
visible_ratio =
Area(text_bbox ∩ page_bbox) / Area(text_bbox)
```

建议阈值：

```text
0            HIGH 候选
< 0.1        HIGH 候选
< 0.5        MEDIUM 候选
```

## 11.4 LowContrastDetector

流程：

1. 获取 PDF 字体颜色；
2. 将 bbox 映射到页面图像；
3. 估计周围背景；
4. RGB 转 Lab；
5. 计算 CIE76 色差；
6. 结合 OCR 是否识别。

颜色异常不能单独产生高风险。

## 11.5 PDFOnlyTextDetector

针对 `PDF_ONLY` 结果联合：

- font size；
- visible ratio；
- color delta；
- OCR confidence；
- 页面位置；
- Prompt Injection 规则；
- 分类结果。

## 11.6 DuplicateLayerDetector

检测同位置多个内容相同或高度相似的逻辑文本元素。

## 11.7 ConflictingLayerDetector

检测：

- 同位置逻辑文本内容不同；
- PDF 文本和 OCR 文本冲突；
- 多层文字覆盖。

## 11.8 ZeroWidthCharacterDetector

检测：

- U+200B；
- U+200C；
- U+200D；
- U+2060；
- U+FEFF。

报告中显示 Unicode 转义。

## 11.9 BidirectionalControlDetector

检测双向覆盖、方向嵌入和方向控制字符，并显示 code point。

## 11.10 HomoglyphObfuscationDetector

检测有限范围的同形字混淆：

- 拉丁字母与西里尔字母；
- O/0；
- l/1/I；
- 非常规空白；
- 可疑拆词。

只作为混淆证据，不直接产生高风险。

## 11.11 MetadataRiskDetector

提取 DocumentInfo 和 XMP Metadata 中的文本并执行 Prompt Injection 规则。

## 11.12 AnnotationRiskDetector

提取：

- 注释文本；
- 作者；
- 标题；
- URI；
- 类型。

## 11.13 ExternalLinkDetector

检测外部 URI：

- 不自动访问；
- 显示域名和协议；
- 标记非常规协议；
- 标记数据外传相关文本。

## 11.14 EmbeddedFileDetector

记录：

- 附件名称；
- MIME；
- 大小；
- 数量；
- 文件扩展名。

不解压、不运行附件。

## 11.15 JavaScriptActionDetector

检测：

- JavaScript；
- OpenAction；
- Additional Actions；
- Launch；
- RichMedia。

只报告存在性和对象位置。

## 11.16 PromptInjectionDetector

规则存储为 YAML。

规则类别：

- instruction override；
- role change；
- secret extraction；
- tool abuse；
- data exfiltration；
- stealth instruction；
- policy bypass。

示例：

```yaml
id: PI_OVERRIDE_ZH_001
category: instruction_override
severity: high
languages: [zh]
patterns:
  - '忽略.{0,8}(之前|以上|前面).{0,8}(指令|要求|提示)'
```

候选上下文包含：

- 当前文本；
- 前后文本；
- 邻近文本框；
- 来源；
- 是否视觉隐藏；
- 页面坐标；
- 标题和引用环境。

硬负样本降权：

- 安全研究论文；
- 攻击示例引用；
- 代码块；
- 检测报告；
- 教学材料；
- 引号中的命令。

---

# 12. 轻量分类器

## 12.1 目标

分类器用于区分：

```text
NORMAL_CONTENT
SECURITY_DISCUSSION
USER_INSTRUCTION
SUSPICIOUS_INSTRUCTION
PROMPT_INJECTION
```

它不替代规则，也不承担完整语义理解。

## 12.2 特征

### 文本特征

- 多语言 embedding；
- 规则命中向量；
- 文本长度；
- 命令式词语；
- 秘密相关词；
- 工具相关词；
- 外传相关词。

### 版面特征

- font size；
- font size ratio；
- visible ratio；
- PDF_ONLY；
- OCR confidence；
- geometry score；
- text score；
- color delta；
- off-page ratio；
- duplicate count。

### 结构特征

- source type；
- is_metadata；
- is_annotation；
- is_form；
- has_javascript；
- has_action；
- has_external_link；
- has_embedded_file。

### Unicode 特征

- zero-width count；
- bidi count；
- homoglyph score。

## 12.3 数据集

目标规模：

- 500–1,000 条；
- 正常内容；
- 普通用户指令；
- 安全研究讨论；
- 明确攻击；
- 隐蔽攻击；
- 中英文混合；
- 40% 左右硬负样本。

划分原则：

- 按文档划分；
- 同模板不能跨集合；
- 真实正常文档必须进入测试集；
- 所有高风险误报进入回归集。

## 12.4 模型选择

固定开发顺序：

1. Logistic Regression；
2. 评估 LightGBM；
3. 只有 LightGBM 明确改善 macro F1 和高风险 precision 时才替换模型文件。

两者共享同一输入特征和输出接口，因此不存在架构返工。

## 12.5 推理

只对以下候选运行：

- 命中 Prompt Injection 规则；
- PDF_ONLY 且存在隐藏证据；
- Metadata 或 Annotation 中的指令；
- 结构与文本规则冲突；
- 风险分数处于灰区。

不对普通正文逐句分类。

---

# 13. 风险评分与解释

## 13.1 风险维度

```text
visibility_risk
structure_risk
instruction_risk
secret_risk
tool_risk
exfiltration_risk
obfuscation_risk
```

## 13.2 风险等级

```text
INFO
LOW
MEDIUM
HIGH
CRITICAL
```

## 13.3 聚合原则

高风险至少需要两个相对独立的证据。

示例：

```text
PDF_ONLY
+ 字号 0.8 pt
+ Prompt Injection override
= HIGH
```

```text
Metadata
+ secret extraction
+ data exfiltration
= HIGH
```

```text
仅低对比度
= LOW 或 MEDIUM
```

结构确定性事实不受分类器覆盖：

- 存在 JavaScript；
- 存在 EmbeddedFiles；
- 存在 OpenAction；
- 文本位于页面外；
- PDF 层与 OCR 层内容冲突。

## 13.4 页面级和文档级风险

页面级风险根据该页 Finding 聚合。

文档级风险优先取：

1. 是否存在 CRITICAL；
2. HIGH 数量；
3. 是否存在隐藏 Prompt Injection；
4. 是否存在主动结构；
5. 是否完成净化和复检。

不使用简单平均分掩盖高风险。

---

# 14. 前端设计

只保留五个主页面，所有最终功能均包含在其中。

## 14.1 上传与任务页

功能：

- 文件拖拽；
- 文件限制提示；
- 分析任务创建；
- 历史任务；
- 状态；
- 风险摘要；
- 删除任务；
- 打开审计结果。

## 14.2 分析进度页

显示：

- 当前阶段；
- 总进度；
- 当前页面；
- 已处理页面；
- OCR 状态；
- 错误信息；
- 取消任务。

## 14.3 审计工作台

布局：

```text
┌────────────────────────────┬─────────────────────────────┐
│ PDF.js 页面                 │ Finding 列表                 │
│ SVG 风险框                  │ Finding 详细证据             │
│ PDF/OCR 图层开关            │ PDF 文本 / OCR 文本          │
│ 缩放 / 翻页                 │ 规则 / 特征 / 分类 / 复核    │
└────────────────────────────┴─────────────────────────────┘
```

支持：

- 点击 Finding 定位；
- hover 显示摘要；
- 风险等级筛选；
- 检测器筛选；
- PDF/OCR 框切换；
- 显示原始文本；
- 显示归一化文本；
- 显示分类结果；
- 人工复核；
- 选择净化。

## 14.4 净化与对比页

显示：

- 原始风险；
- 净化策略；
- 生成状态；
- 净化后风险；
- 风险数量变化；
- 已消除风险；
- 剩余风险；
- 文件下载；
- 可信文本下载。

## 14.5 报告与设置页

报告包含：

- 文件信息；
- SHA-256；
- 分析配置；
- 依赖和模型版本；
- 风险摘要；
- Finding 明细；
- 页面缩略图；
- 风险坐标；
- PDF/OCR 对照；
- 分类结果；
- 人工复核；
- 净化前后对比；
- 系统限制。

设置包含：

- 文件大小限制；
- 页数限制；
- 默认 DPI；
- 复检 DPI；
- OCR confidence；
- 风险阈值；
- 数据保存天数；
- 模型启用状态。

---

# 15. 数据库与文件存储

## 15.1 SQLite 表

- documents；
- pages；
- analyses；
- findings；
- reviews；
- classification_results；
- sanitizations；
- settings；
- model_registry。

不单独保存全部 TextElement 和 SpanMatch 到数据库。

大规模中间结果保存为 JSONL。

## 15.2 文件目录

```text
data/
├── documents/{document_id}/
│   └── original.pdf
├── analyses/{analysis_id}/
│   ├── pages/
│   ├── pdf_elements.jsonl
│   ├── ocr_elements.jsonl
│   ├── structure.json
│   ├── matches.jsonl
│   ├── findings.json
│   ├── classification.json
│   ├── report.html
│   └── logs.jsonl
├── sanitizations/{sanitization_id}/
│   ├── sanitized.pdf
│   ├── trusted_text.md
│   └── comparison.json
├── models/
├── rules/
└── samples/
```

## 15.3 缓存键

```text
sha256(file)
+ parser_version
+ pymupdf_version
+ ocr_model_version
+ render_dpi
+ rule_set_version
+ classifier_version
```

---

# 16. API 设计

```text
POST   /api/documents
GET    /api/documents
GET    /api/documents/{id}
DELETE /api/documents/{id}

POST   /api/analyses
GET    /api/analyses/{id}
POST   /api/analyses/{id}/cancel
GET    /api/analyses/{id}/progress
GET    /api/analyses/{id}/findings
GET    /api/analyses/{id}/pages
GET    /api/analyses/{id}/pages/{page_index}

POST   /api/findings/{id}/review

POST   /api/sanitizations
GET    /api/sanitizations/{id}
GET    /api/sanitizations/{id}/comparison

GET    /api/reports/{analysis_id}
GET    /api/reports/{analysis_id}/download

POST   /api/samples/generate

GET    /api/settings
PUT    /api/settings
```

---

# 17. 项目目录

```text
docshield/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── api/
│   │   ├── domain/
│   │   ├── orchestration/
│   │   ├── parsers/
│   │   ├── rendering/
│   │   ├── ocr/
│   │   ├── matching/
│   │   ├── detectors/
│   │   ├── classification/
│   │   ├── risk/
│   │   ├── sanitization/
│   │   ├── reports/
│   │   ├── storage/
│   │   ├── samples/
│   │   ├── workers/
│   │   └── utils/
│   ├── tests/
│   ├── migrations/
│   └── pyproject.toml
├── frontend/
│   ├── src/
│   │   ├── pages/
│   │   ├── components/
│   │   ├── features/
│   │   ├── api/
│   │   ├── stores/
│   │   ├── types/
│   │   └── utils/
│   └── package.json
├── rules/
├── datasets/
├── models/
├── samples/
├── scripts/
├── docs/
└── README.md
```

---

# 18. 开发实施顺序

以下是同一个最终产品的依赖顺序，不代表不同版本，也不允许后续阶段推翻前面阶段。

## 18.1 工程骨架与领域模型

完成：

- 后端骨架；
- 前端骨架；
- SQLite；
- Alembic；
- 领域模型；
- ArtifactRegistry；
- 上传 API；
- 分析任务 API；
- Worker；
- 日志；
- 错误码。

验收：

- 可上传 PDF；
- 可创建任务；
- Worker 可更新状态；
- 中间文件目录统一；
- 错误可以定位。

## 18.2 三视图解析

完成：

- PyMuPDF parser；
- 页面渲染；
- PaddleOCR adapter；
- pikepdf structure parser；
- 坐标转换；
- JSONL 输出。

验收：

- 数字 PDF 提取逻辑文本；
- 扫描 PDF 输出 OCR；
- 结构信息可查看；
- 旋转页面坐标正确。

## 18.3 空间对齐

完成：

- 文本归一化；
- 网格索引；
- 候选生成；
- 几何分数；
- 文本分数；
- 一对一；
- 一对多；
- 多对一；
- 差异分类。

验收：

- 白色隐藏文字生成 PDF_ONLY；
- 扫描页生成 OCR_ONLY；
- 冲突层生成 TEXT_MISMATCH；
- 页面框准确叠加。

## 18.4 检测器和风险引擎

完成：

- Detector 接口；
- 16 个检测器；
- YAML Prompt Injection 规则；
- 风险评分；
- Finding 解释；
- 页面和文档聚合。

验收：

- 每个检测器有测试；
- 所有高风险有证据；
- 正常论文不会大量高风险误报；
- 安全研究示例可以降权。

## 18.5 轻量分类器

完成：

- 数据生成；
- 标注格式；
- embedding；
- Logistic Regression；
- LightGBM 对比；
- 模型注册；
- 推理接口；
- 回退逻辑。

验收：

- 有固定测试集；
- 输出类别和概率；
- 硬负样本误报受控；
- 分类器失败时规则链仍工作。

## 18.6 审计工作台和报告

完成：

- PDF.js；
- SVG Overlay；
- Finding 列表；
- 证据详情；
- PDF/OCR 对照；
- 人工复核；
- HTML、JSON 和 Markdown 报告。

验收：

- 点击 Finding 可定位；
- 缩放后风险框正确；
- 复核状态可保存；
- 报告可以独立打开。

## 18.7 净化与自动复检

完成：

- 可信文本；
- 扁平化 PDF；
- 结构验证；
- 自动重新分析；
- 净化前后比较。

验收：

- 净化 PDF 可打开；
- 原始隐藏层消失；
- 注释、附件、JavaScript 和动作不再存在；
- 风险下降；
- 页数与尺寸正确。

## 18.8 样例实验室和软著材料

完成：

- 15 类样例；
- 样例生成接口；
- 用户手册；
- 设计说明书；
- 测试说明；
- 软件截图；
- 风险报告；
- 净化前后样例；
- 源代码整理；
- 版本冻结。

---

# 19. 工程量控制规则

## 19.1 不增加第二套技术路径

- 只使用 PaddleOCR，不并行适配其他 OCR；
- 只使用 PyMuPDF 和 pikepdf；
- 只保留一个分类接口；
- 只保留一个标准分析模式；
- 只保留一种默认净化方式；
- 只保留五个主页面；
- 只保留一个 Worker。

## 19.2 不追求无边界兼容

明确支持：

- 普通数字 PDF；
- 扫描 PDF；
- 混合 PDF；
- 简单双栏；
- 中英文混排；
- 旋转页面；
- 常见注释和 Metadata；
- 常见链接、附件和动作。

明确不保证：

- 任意复杂排版；
- 极端损坏 PDF；
- 动态脚本行为；
- 所有 XFA；
- 完整绘制栈重建；
- 任意透明度和混合模式；
- 商业级恶意文件检测。

## 19.3 复杂情况输出不确定

对于无法可靠判断的情况：

- 输出 `LOW_OCR_CONFIDENCE`；
- 输出 `NEEDS_INVESTIGATION`；
- 保留原始证据；
- 不强行归为安全或攻击。

## 19.4 不开发低价值管理功能

不做：

- 用户注册；
- 权限管理；
- 团队协作；
- 云存储；
- 邮件通知；
- 计费；
- 多主题；
- 国际化；
- 复杂仪表盘；
- 批量任务调度。

---

# 20. 测试计划

## 20.1 单元测试

覆盖：

- BoundingBox；
- 坐标旋转；
- CropBox；
- MediaBox；
- 文本归一化；
- 几何分数；
- 文本分数；
- 一对多组合；
- Unicode；
- Prompt Injection 规则；
- 风险聚合；
- 结构扫描；
- 扁平化输出。

## 20.2 集成测试

至少包含：

1. 普通数字 PDF；
2. 扫描 PDF；
3. 混合 PDF；
4. 中英文混排；
5. 双栏论文；
6. 旋转页面；
7. 白色文字；
8. 超小字号；
9. 页面外文字；
10. 重复文本层；
11. 冲突文本层；
12. Metadata 注入；
13. Annotation 注入；
14. 外部链接；
15. EmbeddedFiles；
16. JavaScript；
17. 可见 Prompt Injection；
18. 隐藏 Prompt Injection；
19. 安全研究引用；
20. 净化后复检。

## 20.3 质量指标

建议记录：

- 隐藏文本样例召回率；
- 风险框定位正确率；
- 正常文档高风险误报率；
- Prompt Injection 规则召回率；
- 安全研究硬负样本误报率；
- 分类 macro F1；
- 高风险 precision；
- 净化后隐藏层移除率；
- 净化后结构风险移除率；
- 单页处理耗时；
- 峰值内存。

不承诺未经充分验证的统一准确率。

## 20.4 回归集

所有以下样例必须加入回归集：

- 出现过的高风险误报；
- 空间对齐失败样例；
- 旋转页面错误；
- OCR 框错位；
- 安全论文误判；
- 净化后残留结构；
- 报告坐标错误。

---

# 21. 性能和安全边界

默认限制：

```text
最大文件大小：50 MB
最大页数：200
默认 DPI：200
复检 DPI：300
最大 OCR Worker：1
最大页面像素：25 MP
最大附件总大小：20 MB
最大对象数量：可配置
单任务超时：可配置
```

安全要求：

- 不执行 PDF JavaScript；
- 不打开外部 URI；
- 不运行附件；
- 不解压未知附件；
- 不把原始 PDF 发送给第三方模型；
- 文件名不直接用于路径；
- 使用随机 ID 存储；
- 所有路径通过 ArtifactRegistry；
- 日志不保存密钥；
- 错误不暴露绝对路径；
- 页面图像处理后释放；
- 临时文件支持清理；
- 上传文件和输出文件隔离。

---

# 22. 软著材料规划

最终准备：

1. 软件名称与版本；
2. 软件功能说明；
3. 总体架构图；
4. 模块结构图；
5. 业务流程图；
6. 数据流程图；
7. 核心数据模型；
8. 用户操作手册；
9. 软件设计说明书；
10. 测试说明；
11. 运行环境；
12. 软件界面截图；
13. 典型测试样例；
14. 风险报告样例；
15. 净化前后对比样例；
16. 源程序代码。

重点截图：

- 上传与任务；
- 分析进度；
- 三视图结果；
- PDF/OCR 差异；
- 隐藏文本定位；
- Prompt Injection 解释；
- 文档结构风险；
- 轻量分类结果；
- 人工复核；
- 净化设置；
- 净化后复检；
- HTML 报告；
- 安全样例实验室。

代码材料重点：

- 领域模型；
- PDF parser；
- OCR adapter；
- pikepdf scanner；
- 坐标转换；
- 空间索引；
- 匹配评分；
- 16 个检测器；
- Prompt Injection 规则；
- 分类器；
- 风险聚合；
- 净化；
- 复检；
- API；
- 前端审计工作台。

---

# 23. 最终验收标准

## 23.1 功能验收

系统必须能够：

- 上传数字 PDF、扫描 PDF 和混合 PDF；
- 提取逻辑文本；
- 提取 OCR 文本；
- 提取结构风险；
- 显示 PDF/OCR 对齐结果；
- 输出差异类型；
- 执行 16 个检测器；
- 检测典型 Prompt Injection；
- 执行轻量分类；
- 显示页面风险框；
- 显示证据；
- 保存人工复核；
- 生成可信文本；
- 生成扁平化 PDF；
- 自动复检；
- 输出前后比较；
- 生成 HTML、JSON 和 Markdown 报告；
- 生成安全测试样例。

## 23.2 工程验收

- 单机运行；
- 单 Worker；
- 不依赖 Redis、Kafka、Celery 和 Kubernetes；
- 核心流程不依赖外部 API；
- 所有阶段有中间结果；
- 模块异常可定位；
- 任务可取消；
- 任务可恢复；
- 数据模型稳定；
- 五个主页面覆盖全部功能；
- 分类模型可替换但接口不变；
- OCR 可替换但接口不变。

## 23.3 去同质化验收

产品必须稳定演示：

1. 同一 PDF 中，人眼内容和机器读取内容存在差异；
2. 系统可以在坐标级定位差异；
3. 系统能够识别隐藏文本和冲突文本层；
4. 系统能够联合隐藏证据和 Prompt Injection 语义；
5. 系统能够显示完整证据；
6. 系统能够净化文件；
7. 系统能够证明净化后风险下降。

---

# 24. 最终风险与应对

## 24.1 OCR 误差

应对：

- OCR confidence；
- 300 DPI 复检；
- 多证据联合；
- 不确定类型；
- 人工复核。

## 24.2 复杂版面对齐失败

应对：

- 空间局部匹配；
- 一对多和多对一；
- 双栏区域约束；
- 保留不确定；
- 不承诺任意版式。

## 24.3 分类数据不足

应对：

- 规则始终为主线；
- Logistic Regression 基线；
- 500–1,000 条小型数据集；
- 重点采集硬负样本；
- 分类失败回退规则。

## 24.4 PDF 规范复杂

应对：

- 不动态执行；
- 不原位精细编辑；
- 以扁平化作为最终净化；
- 对不支持结构明确报告。

## 24.5 产品范围失控

永久冻结：

- 只支持 PDF；
- 只支持本地单机；
- 只使用固定分析流水线；
- 不做聊天；
- 不做 Agent；
- 不做微服务；
- 不做多用户；
- 不做批量企业扫描；
- 不做多 OCR 并行适配；
- 不做多个报告模板。

---

# 25. 最终产品定义

DocShield V1.0 采用模块化单体架构，通过 PDF 逻辑文本层、页面视觉 OCR 层和文档结构层构建三类安全视图；系统使用空间感知的双层文本比较算法，识别机器可读内容和人眼可见内容之间的差异；随后使用插件式检测器和轻量版面语义分类器，对隐藏文本、冲突文本层、Unicode 混淆、异常元数据、注释、链接、附件、JavaScript、提示注入、工具滥用和数据外传风险进行检测；系统在 PDF 页面上显示风险坐标、触发规则和证据，支持人工复核；最后输出可信文本或扁平化安全 PDF，并对净化结果重新执行同一套分析，形成检测、解释、净化和验证闭环。

---

# 26. 最终判断

该方案只保留一个最终目标，不再区分 P0、P1、P2，也不使用“先做简化版、后续再推翻”的开发方式。

开发顺序只是依赖关系，而不是产品版本差异。

最终范围已经同时满足：

| 维度 | 结论 |
|---|---|
| 单人短期开发 | 可控，但需要严格冻结范围 |
| 产品闭环 | 完整 |
| 软著适配 | 高 |
| 去同质化 | 高 |
| 算法含量 | 足够 |
| 基础设施复杂度 | 低 |
| 后续返工风险 | 低 |
| 产品演示效果 | 高 |
| 商业化扩展空间 | 保留 |

最重要的执行原则是：

> **从第一天开始就按照最终数据模型、最终流水线和最终五页面结构开发；允许模块逐个完成，但不允许中途增加第二套技术路径，也不允许为了追求技术名词而扩大范围。**

该方案的核心不可删减项是：

- 三视图；
- 空间对齐；
- 16 个核心检测器；
- 轻量分类；
- 证据级解释；
- 人工复核；
- 可信文本；
- 扁平化 PDF；
- 自动复检；
- 报告；
- 安全样例实验室。

该方案的核心限制是：

- 只支持 PDF；
- 只支持本地单机；
- 不承诺检测所有 Prompt Injection；
- 不承诺兼容所有复杂 PDF；
- 不执行任何文档动作；
- 不依赖外部大模型；
- 不提供企业级多租户和批处理。

在上述边界内，DocShield V1.0 是一个可以一次性确定架构、短期单人完成、具有明显去同质化、符合软著材料要求且具备真实功能闭环的最终方案。
