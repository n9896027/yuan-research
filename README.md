# Yuan-Research

[English](README.en.md) · [安装](#安装) · [确定性流水线](#确定性命令行流水线) · [验证与回归测试](#验证与回归测试) · [安全与隐私边界](SECURITY.md) · [完整技能入口](skills/yuan-research/SKILL.md)

面向 Claude Code、Codex、Cursor 与开放 Agent Skills 生态的**全维度深度调研、确定性商业精算与出版级研报生成技能**。

通用 AI Deep Research 擅长长文检索汇总，但在真实买方尽调与商业立项中常暴露四类短板：轻信企业公关通稿而未穿透工商与产线底账；由大模型心算财务与市场规模导致前后矛盾；用泛泛文字替代多维数据图表；导出排版松散且充斥模板套话。`yuan-research` 将**多波次异构取证规则**与**零外部依赖的 Python 3 标准库精算、制图与校对工具链**结合，交付带可点击信源热区、原生顶层书签与印刷级版式的正式研究报告（`report.pdf` + 单文件离线 `report.html`）。

![全口径多渠道单笔订单 UE 矢量图表示例](docs/assets/ue-showcase.svg)

## 核心能力与非目标

### 已实现能力（v1.2.0）

- **七道质量与安全硬门**：覆盖凭据零触碰与外部不可信文本隔离，20 秒静默预扫与低压力反问，不受 4 路限制的多波次异构子代理侦查与红队证伪；同时执行零心算确定性总账（`02-ledger.json`）与引用 URL 实时存活性核验（防 SSRF），联动 [`yuan-writing`](https://github.com/n9896027/yuan-writing) 保真修订，并通过三轨视觉隔离与双遍无头 Chromium 编译完成逐页视觉巡检。
- **六大专业研报流派透镜（按需渐进加载，按任务选择参考资料）**：
  - [`commercial-forensics-dd`](skills/yuan-research/references/playbooks/commercial-forensics-dd.md)：非上市企业股权与实缴穿透、公关叙事漂移对账表，含税 BOM 与法规风险审计，附立项前 `DD-01 ~ DD-10` 一票否决熔断工单；
  - [`market-entry`](skills/yuan-research/references/playbooks/market-entry.md)：TAM/SAM/SOM 三轨三角配平，本土渠道全口径单笔有效订单 UE（含退货摊销、超首重快递与达人纯佣），以及 JTBD/ODI 机会分；
  - [`brand-equity`](skills/yuan-research/references/playbooks/brand-equity.md)：Ehrenberg-Bass 7W 品类入口点（MMS / MPen / NS）、搜索溢价 ESoS，支持原始评论词频共现自动编码与奇异值分解对应分析（CA 感知双标图）；
  - [`financial-modeling`](skills/yuan-research/references/playbooks/financial-modeling.md)：36 个月分阶段模拟损益表（P&L）与首期实缴安全垫（Tranche Gate），配合 FCFF/DCF 估值与 `WACC × g` 双向敏感性矩阵；
  - [`consulting-strategy`](skills/yuan-research/references/playbooks/consulting-strategy.md) 与 [`tech-architecture`](skills/yuan-research/references/playbooks/tech-architecture.md)：涵盖 SCQA 与 MECE 价值树、Bain 利润池，以及 STORM 多视角技术选型与 3 年 TCO 测算。
- **零外部依赖本地精算与制图引擎（Python 3.9+ 标准库）**：
  - [`quant_engine.py`](skills/yuan-research/scripts/quant_engine.py)：内置 **11 类确定性算子**，涵盖多物理锚点反推（`multi_anchor_triangulation`）、全口径单笔订单 UE（`channel_order_ue`）与 36 月滚动 P&L（`rolling_pnl_tranche`），同时覆盖市场三轨配平、DCF 敏感性、ODI 机会分、CEP 心智指标及评论语料 CA 对应分析（`voc_corpus_coding`）；
  - [`render_charts.py`](skills/yuan-research/scripts/render_charts.py)：生成 **14 类纯矢量 `<svg>` 图表**，内置 Heckbert Nice-Number 坐标轴取整与柱顶折线防碰撞排斥，支持单向条零值抑制、散点 14 向最小重叠排布及多行自适应图例；
  - [`validate_ledger.py`](skills/yuan-research/scripts/validate_ledger.py)：核验单一证据总账，并发检测外部信源 `HTTP 404/DNS` 死链（内置内网与回环 IP SSRF 拦截），阻断生图提示词外泄至图注并强制定性编码代理披露，最后调用 `yuan-writing`（或内置严格数值比对器）执行改后零漂移校验；
  - [`assemble_html.py`](skills/yuan-research/scripts/assemble_html.py) + [`build_and_verify_pdf.mjs`](skills/yuan-research/scripts/build_and_verify_pdf.mjs)：支持 `a4-bento-dense`（一章一页 A4 高密度决策看板）、`a4-editorial`（杂志多栏流式深读特刊）与 `16x9-consulting`（宽屏投委会演示稿）三套母版，以及 6 套出版级色板。

### 验算与审校

质量评分、盲审和研报审校统一采用 **10 分制**，保留一位小数，格式为 `8.5 / 10`。分值范围为 `0.0 / 10` 至 `10.0 / 10`。在报告或账本中可使用 `quality_score`、`blind_review_score`、`review_score` 字符串。未评审时省略该字段。评分需附证据和扣分原因，不能代替数据与安全检查。信源分级、ODI 机会值和财务比率保留各自的定义。

外发前可用 `python3 skills/yuan-research/scripts/validate_ledger.py --prompt prompt.txt` 在本地检查提示词。离线验收使用 `--offline`，保留静态 URL 和敏感信息检查，跳过 DNS 与网络请求。详见[安全边界](SECURITY.md)。

### 明确非目标（Non-Goals）

- **不替代持牌审计、法律尽调或投资建议**：对未上市企业的物理锚点反推与模拟 P&L 属于公开证据链下的商业测算，实际出资前仍须执行报告列出的增值税完税申报表、工商内档与 CMA 实验室盲测核验。
- **不将定性编码伪装为大样本统计抽样**：当对应分析（CA）输入来自公开口碑定性编码而非原始评论大样本语料（`voc_corpus_coding`）或随机抽样问卷时，引擎强制标记 `heuristic_proxy` 并要求在正文与图注如实披露。
- **不绕过付费数据库登录墙或反爬验证**：绝不破解付费商业终端、CAPTCHA 或访问未授权私有接口；公开渠道缺失的数据统一列入「数据缺口与待查册边界」。

## 系统要求与产物边界

| 运行阶段 | 跨平台支持 | 本地依赖要求 |
| :--- | :--- | :--- |
| 精算建模、14 类 SVG 制图、总账校验、单文件 `report.html` 组装 | macOS / Linux / Windows | **Python 3.9+**（仅标准库，零 `pip` 依赖） |
| 双遍目录页码回填编译 `report.pdf` + 逐页高清巡检拼图 `qa-contact-sheet.png` | macOS（PDFKit 巡检） | **Node.js 18+**（零 `npm` 依赖）、本机 Chrome/Chromium、macOS `swift` |

> 本仓库为纯源码与文档形态的 Agent Skill 包（无预编译二进制发行物）。

## 安装

### 通用安装（Skills CLI：Claude Code / Codex / Cursor / Antigravity 等）

```bash
npx skills add n9896027/yuan-research -g
```

建议同步安装配套保真修订技能 [`yuan-writing`](https://github.com/n9896027/yuan-writing) 以启用完整句法扫描与改写对账：

```bash
npx skills add n9896027/yuan-writing -g
```

### Claude Code 插件安装

```text
/plugin marketplace add n9896027/yuan-research
/plugin install yuan-research@yuan-research
```

### 手动克隆安装（Codex / 本地技能目录）

```bash
git clone https://github.com/n9896027/yuan-research.git
cp -R yuan-research/skills/yuan-research "${CODEX_HOME:-$HOME/.codex}/skills/"
```

## 确定性命令行流水线

```bash
SKILL_DIR="skills/yuan-research"

# 1. 初始化研报工作区（默认 a4-bento-dense 一章一页高密度看板）
python3 "$SKILL_DIR/scripts/init_workspace.py" \
  --dir ./my-report --title "目标企业商业穿透尽调与单单UE精算" \
  --layout a4-bento-dense --theme botanical-emerald

# 2. 运行确定性量化精算引擎
python3 "$SKILL_DIR/scripts/quant_engine.py" \
  --input ./my-report/01-quant-inputs.json \
  --out ./my-report/02-quant-outputs.json

# 3. 批量生成零碰撞纯矢量 SVG 图表
python3 "$SKILL_DIR/scripts/render_charts.py" \
  --spec ./my-report/03-charts-spec.json \
  --theme botanical-emerald --out-dir ./my-report/assets/charts

# 4. 证据总账、改后零漂移与外部 URL 实时存活性核验（离线环境加 --offline）
python3 "$SKILL_DIR/scripts/validate_ledger.py" \
  --ledger ./my-report/02-ledger.json \
  --draft ./my-report/04-draft.md \
  --polished ./my-report/05-polished.md \
  --report-spec ./my-report/06-report-doc.json

# 5. 双遍编译单文件 HTML + 出版级 PDF + 逐页视觉巡检图（macOS + Chromium）
node "$SKILL_DIR/scripts/build_and_verify_pdf.mjs" \
  --doc ./my-report/06-report-doc.json \
  --out-dir ./my-report/dist
```

## 验证与回归测试

无需联网或安装第三方包，直接运行全套单元测试、仓库安全/路径脱敏检查与端到端合成流水线自检：

```bash
python3 -W error -m unittest discover -s tests -v
python3 -W error scripts/check_repository.py
python3 -W error skills/yuan-research/evals/run_self_test.py
```

## 隐私、安全与开源许可

- **零遥测与会话隔离**：所有脚本仅读写命令行显式传入的工作区路径；`validate_ledger.py` 仅在未指定 `--offline` 时向总账或参考文献登记的公开 `http(s)` 引用链接发起只读探活请求（自动拦截回环与私有网段 IP）；无头 Chromium 通过匿名管道与独立临时目录运行，绝不触碰用户既有浏览器窗口或登录态。
- 本项目基于 [MIT License](LICENSE) 开源，安全策略与漏洞私密上报路径见 [SECURITY.md](SECURITY.md)，版本演进见 [CHANGELOG.md](CHANGELOG.md)。
