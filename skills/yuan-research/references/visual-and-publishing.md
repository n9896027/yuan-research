# Stage 5–7 · 三轨视觉工坊、杂志社论插图与出版级 PDF 规范

## 一、Track 1：咨询级丰富数据图表（12 类语义路由 + 四层排版铁律）

调用 `scripts/render_charts.py` 从 `03-charts-spec.json` 直接生成零依赖、高清可缩放的纯矢量 `<svg>`（严禁截图转低清位图嵌入 PDF）。

### 1. 基于 FT Visual Vocabulary 的选图路由表

| 数据关系 | `chart_type` 标识符 | 适用研报场景与制图纪律 |
| :--- | :--- | :--- |
| **规模 + 增速双轴趋势** | `combo_bar_line` | 市场规模/营收柱状图 + 同比增速折线 + **顶部自动绘制跨期 `CAGR` 跃迁拱桥** |
| **增减归因拆解** | `waterfall` | 营收/利润率变动拆解、成本构成叠加（自动区分期初/期末汇总柱与正负驱动柱） |
| **二维市场/利润池结构** | `marimekko` | **Mekko 不等宽矩阵图**：列宽映射各细分市场绝对规模，列内纵向分段映射竞争份额或利润池结构 |
| **单因子敏感性 / 正负双向对比** | `tornado` / `diverging_bar` | 围绕垂直 `Base Case`（或 `0%` 零轴）双向延展；单向正负条自动抑制零值侧冗余标签 |
| **全口径单单成本/UE 拆解** | `stacked_100_bar` | 横向 100%+ 堆叠成本条 + `100% 实收盈亏线` 虚线锚 + 多行自适应底部图例 |
| **多方法估值/多物理锚点对标** | `football_field` | DCF / 可比倍数 / 四物理锚点营收区间横向浮动条 + 校准中枢垂直锚线 |
| **感知定位 / 战略群组** | `quadrant_biplot` | 对应分析（CA）客观感知双标图或 2×2 战略群组气泡图（强制赋予四象限行动命名） |
| **多级资金/流量转化** | `sankey` | 营收→毛利→净利拆解流向、渠道流量漏斗分流（三次贝塞尔曲线等比带宽） |
| **竞争洗牌前后跃迁** | `slopegraph` | 两个关键年份间市占率、排名或单价的结构性升降对比 |
| **多序列分组趋势** | `small_multiples` | **超过 4 条曲线时严禁拧成一团麻花**，自动拆分为等比例网格，高亮当前序列、其余置浅灰作参照 |
| **二维情景/竞品评分矩阵** | `heatmap_matrix` | `WACC × g` 敏感性矩阵（自动加框高亮 Base Case）或多维竞品质量评分表。评分表设置 `"quality_scores": true`，每格使用 `8.5 / 10` 格式，DCF 使用原始数值 |
| **痛点重要性 vs 满意度** | `odi_opportunity` | JTBD / ODI 双点哑铃差距图（直观暴露“高重要、低满意”的黄金突破口） |
| **高管核心指标摘要带** | `kpi_strip` | 3–4 张顶层核心指标卡，内置同比变化徽章与纯矢量迷你趋势火花线（Sparkline） |

> **制图禁令**：分类数 `> 3` 或各扇区占比接近时**全面禁用饼图**（改用水平排序条形图或 `marimekko`）。

### 2. 图表四层排版铁律（内置于渲染引擎）
1. **Layer 1 · Action Title（观点主标题）**：左对齐加粗完整结论句，点明核心发现与量化幅度；
2. **Layer 2 · Subtitle（口径与单位副标题）**：注明指标全称、计价单位、币种、统计周期与样本量 `n`；
3. **Layer 3 · De-cluttered Canvas（去噪画布）**：无外框、无 3D 阴影、无垂直网格线，直接将数据数值标在柱顶/线尾，灰色承载参照系、单一主题强调色聚焦核心对象；
4. **Layer 4 · Source & Confidence Footnote（底注）**：左下角固定注明一手信源名称、估算方法说明与置信度等级。

---

## 二、Track 2：代码驱动矢量机制图 + 统一网格图标库

1. **严禁文生图越界**：产业链上下游图谱、业务增长飞轮、技术分层架构、时间轴路线图，一律使用研报文档 Schema 内置的结构化矢量组件（`architecture_flow`、`value_chain`、`roadmap_timeline`、`callout_matrix`）渲染为原生 HTML/CSS Grid + SVG，确保 100% 文字清晰可选中、零拼写乱码。
2. **统一矢量图标体系（`assets/icons/icons.json`）**：
   - 全书仅使用内置精选的 `1.5px` 等宽几何线性矢量图标（对齐 Lucide / Phosphor 设计网格），颜色自动继承当前主题强调色或正文墨色；
   - **严禁在正式研报正文、表格、卡片标题中使用彩色 Emoji（🚀💡🔥📊）**。

---

## 三、Track 3：严格匹配业务场景的功能型与社论插图（左图右解高密度排版）

插图必须承担具体信息解释任务，拒绝无信息量的纯装饰大图：
- **版式首选 `figure_split_explainer`（左图右解紧凑构图）**：左侧 `42%–46%` 放置无文字高清场景/机理插图，右侧 `54%–58%` 紧贴排列 `①` `②` `③` 分步机制或正反场景批注——既彻底杜绝图内生字乱码，又避免单幅大图霸占半页导致分页留白。
- **四类场景插图原型**：
  1. **微观生化/物理作用机理图（`micro_mechanism`）**：左画植物原料/分子包合/精密结构剖面，右列三步反应与工程壁垒；
  2. **消费者痛点“正误双格对照画”（`contrast_comic`）**：左格刻画原方案使用障碍（如当面送除味礼盒长辈尴尬拒收），右格刻画重构后无感自然融入日常场景（浴室/阳台换新）；
  3. **去标签化产品瓶器与包装矩阵陈列图（`product_lineup`）**：真实空间光影下的主品瓶器、浓缩装、环保补充袋与旅行体验包家族工业设计渲染，直观传递品牌调性与规格卡位；
  4. **三联渠道转化分镜画（`channel_storyboard`）**：三格连续画面呈现“实验室实证慢直播 → 家庭熟人信任推荐 → 私域换季补充袋锁客”完整飞轮。

### 1. 四套视觉母版（选定一套后全篇统一）

| 母版 ID | 对标美学 | 适用题材 | 核心视觉语法词（Prompt Anchor） |
| :--- | :--- | :--- | :--- |
| `economist-print` | 《经济学人》智识版画风 | 宏观经济、金融投研、政策与商业博弈 | `bold editorial linocut and screenprint illustration, crisp ink linework, flat matte color blocks in deep crimson (#B91C1C), charcoal ink (#18181B) and warm cream paper (#F6F4EE), conceptual visual metaphor, high contrast, zero gradients` |
| `monocle-isometric` | 《Monocle》等距建筑/产线剖面风 | 供应链、智能硬件、零售渠道、出海物流、城市商业 | `clean mid-century architectural cutaway and isometric editorial illustration, precise geometric linework, muted terracotta, petrol blue, olive green on warm off-white archival paper, tactile print grain` |
| `newyorker-ink` | 《纽约客》钢笔淡彩纪实风 | 消费者研究、品牌心智、组织管理、医疗教育人文 | `expressive fountain-pen ink drawing with restrained muted watercolor wash, observational human moment in authentic workspace/retail setting, subtle paper tooth, understated wit` |
| `documentary-editorial` | 高克重杂志商业纪实摄影风 | 工业制造、能源矿产、前沿硬件实景、高端零售空间 | `authentic 35mm editorial documentary photography, natural directional window/industrial lighting, Kodak Portra muted color grading, shallow depth of field, candid real-world operation, non-staged` |

### 2. “严格匹配报告场景”四步提示词构造法
可结合已安装的 `visual-prompt-library-local` 技能规范化生成提示词，默认路由至宿主内置 `imagegen` / `image-generator`：
1. **提取章节具体物理场景（Concrete Physical Grounding）**：禁止输入“人工智能赋能跨境电商增长”这类抽象口号；必须转译为该章节讨论的**真实作业现场与关键器物**（例：*“深圳自动化海外仓分拣线旁，清关货柜箱门半开，黄铜与碳钢传送辊道在清晨冷调天光下有序分流包裹”*）。
2. **固定比例与留白（Aspect Ratio & Negative Space）**：封面横图常用 `16:9` 或 `4:3`，章节扉页横幅用 `16:9` / `21:9`；构图留出 `30%–40%` 干净负空间保证版面清晰（标题永远通过外部 HTML 排版置于图框外）。
3. **硬锁零文字与反 AI 套路负向词（Mandatory Negative Constraints）**：
   ```text
   HARD CONSTRAINTS: Strictly NO text, NO letters, NO words, NO numbers, NO signage, NO charts or labels inside the image.
   AVOID: neon blue, cyberpunk, glowing brain, holographic screens, floating binary code, robotic hand touching human hand, glossy 3D plastic render, lens flare, stock photo smiling businesspeople shaking hands.
   ```
4. **`protectedRegion` 防裁切契约、画幅自适应与零内部提示词外泄**：
   - 每张插图在 `06-report-doc.json` 中声明 `composition: { "fit": "cover", "protectedRegion": { "x": 0.08, "y": 0.08, "width": 0.84, "height": 0.84 }, "intent": "..." }`；`1:1` 或 `4:3` 内页插图必须使用 `figure_split_explainer` 或紧邻正文/卡片触发双栏图文混排，方图不得置于通栏窄幅框内；
   - **严禁把 `Monocle Isometric`、`Zero Text`、`No letters` 等生图提示词填入 `caption` 或 `provenance_note`**（`validate_ledger.py` 会直接报错阻断）；
   - 插图生成后**必须调用 `read_file` 看图自检**：一旦发现画面内出现伪英文/汉字乱码、器械结构错误或颜色偏离母版，修正提示词后重新生成（最多 2 次）或切换为内置瑞士几何矢量图。

---

## 四、双母版排版与双遍 Chromium PDF 编译质检

### 1. 两套内置出版级母版
- **`a4-editorial`（A4 竖版 `210mm × 297mm`）**：对标《经济学人》特刊与高盛深度行研，采用瑞士多栏网格（页眉运行章节标、顶层要点导读框、双栏/通栏自适应正文、跨栏高清矢量图表、精致三线表与集中参考文献尾注）。
- **`16x9-consulting`（宽屏横版 `297mm × 167.06mm`）**：对标 McKinsey / BCG 投委会报告，严格实行 **“一页一 Action Title + 左论据右图表双栏栅格 + 底部 Takeaway 结论条”**。

### 2. 双遍分页编译与逐页视觉 QA（`scripts/build_and_verify_pdf.mjs`）
1. **Pass 1（无头预排与页码测量）**：启动本机 Chromium，加载生成的自包含 HTML，注入精确 `@page` 尺寸计算每个章节与图表的真实页码，自动回填目录（TOC）页码，并执行自动化版面体检：
   - 检查是否存在 `scrollWidth > clientWidth` 横向截断；
   - 检查是否存在未解码成功的 `<img>` 或空白 `<svg>`；
   - 检查标题是否孤留页尾（通过 CSS `break-after: avoid` 与容器 `break-inside: avoid` 双重加固）。
2. **Pass 2（正式打印与逐页巡检图输出）**：输出带原生 PDF 书签大纲的 `report.pdf`、离线单文件 `report.html`，并按真实分页切出各页高清预览与拼版总览图 `qa-contact-sheet.png`。
3. **人工级终审**：交付前必须用 `read_file` 打开 `qa-contact-sheet.png`（及重点跨页处单页图）核实版面节奏、字号层次与留白呼吸感。
