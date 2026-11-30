# 流派透镜 C · 实证品牌研究与心智资产手册（`brand-equity`）

对标体系：**Ehrenberg-Bass 实证营销科学（Byron Sharp / Jenni Romaniuk）**、**Kantar BrandZ (MDS)**、**Keller CBBE**、**Greg Rowland 商业符号学** 与 **Interbrand (ISO 10668)**。
适用任务：品牌健康度审计、品牌焕新与升级定位、新品牌心智破局、竞品品牌资产对标、营销战役策略研究。

---

## 一、告别“玄学文案鉴赏”的五大实证模块

### 1. 品类入口点（CEPs）与心智可得性网络（Mental Availability）
消费者在购买瞬间并非先想品牌价值观，而是由具体情境触发记忆提取。子代理须从社媒问答、电商评论场景词与搜索联想词中按 **7W 框架** 提取 **Category Entry Points（品类入口点）**：
- **Why**（功能/情绪动机：如“熬夜后急救去黄”）
- **When**（时间节点：如“周五下班独酌”“换季敏感期”）
- **Where**（空间场景：如“高铁通勤途中”“露营无电环境”）
- **With whom**（同伴关系：如“送长辈体面伴手礼”“新手宝妈自用”）
- **While / With what**（伴随行为/搭配物：如“配冰美式解腻”）
- **How feeling**（当下身心状态：如“不想社交只想放空”）

调用 `quant_engine.py` 的 `brand_cep_metrics` 模块对 `Brand × CEP` 关联矩阵计算三大硬指标：
1. **Mental Market Share (`MMS`，心智份额)**：该品牌在全品类所有 CEP 联想总频次中的占比；
2. **Mental Penetration (`MPen`，心智渗透率)**：至少在 1 个 CEP 下能联想到该品牌的受众比例（衡量认知广度）；
3. **Network Size (`NS`，记忆网络厚度)**：认知该品牌的受众平均将其绑定的 CEP 数量（衡量心智韧性）。

### 2. 品牌资产三支柱审计（Kantar MDS + Keller CBBE）
从功能表现、情感共鸣与购买溢价权拆解品牌强弱：
- **Meaningful（有意义）**：是否真正满足核心功能需求并建立清晰的情感亲近感？
- **Different（差异化）**：是否拥有可被消费者感知的独特属性或品类领潮感？（注：区分“有价值的独特机制/体验”与“自嗨式伪差异口号”）
- **Salient（显著性）**：在核心购买触发点（CEP）出现时能否第一时间跃入脑海？
- **Distinctive Brand Assets（DBA 独特品牌识别资产审计）**：盘点品牌在遮住 Logo 后仍能被一眼认出的非文字资产（标志性色块、瓶型轮廓、声音钩子、版式符号、包装材质），评估其**独特性（Uniqueness）× 知名度（Fame）**。

### 3. 统计驱动的客观感知定位图（Correspondence Analysis Perceptual Map）
- **硬红线**：**严禁未经数据计算、凭主观印象随手画十字象限把目标品牌摆在右上角！严禁把公开口碑定性编码伪装成大样本问卷抽样！**
- **双轨标准流程**：
  1. **首选实证轨（`voc_corpus_coding`）**：将抓取到的真实电商评价/社媒评论保存为 JSON/CSV（含 `brand` 与 `text` 字段），定义 6–10 个核心品类属性词典 `attribute_lexicon`，调用 `quant_engine.py` 的 `voc_corpus_coding` 算子确定性统计文档共现频次、自动执行奇异值降维（SVD）并输出 `data_provenance: "empirical_voc_corpus"` 与真实样本量 `N`；
  2. **公开资料代理轨（`correspondence_ca` + `heuristic_proxy`）**：若无法批量获取原始评论表而基于行业白皮书与公开口碑做定性编码，必须显式保留 `data_provenance: "heuristic_proxy"`，并在图表底注与边界章节如实注明“公开口碑定性编码代理（非大样本随机抽样）”；
  3. 用 `quadrant_biplot` 图表绘制真实感知距离：距离越近说明心智绑定越强，远离拥挤簇且靠近高价值未满足属性的区域即为真实定位突围口。

### 4. 商业符号学三元演进（Commercial Semiotics: R-D-E）
解构该品类在包装视觉、广告叙事与文化隐喻上的代码变迁，找到“不落俗套又看得懂”的表达位置：
- **Residual Codes（残余怀旧码）**：上一代传统老牌沿用的过时视觉/话语（如传统保健品的金色礼盒、红绸缎、中老年专家背书）；
- **Dominant Codes（主流同质码）**：当前赛道 80% 玩家扎堆模仿的安全套路（如新消费护肤品清一色实验室滴管白瓶 + 成分浓度百分比大字）；
- **Emergent Codes（新兴破局码）**：从相邻高阶文化、户外机能、建筑美学或真实生活切片中涌现的新符号语言——品牌升级视觉与调性应锚定此处。

### 5. 搜索份额领先指标（Share of Search & ESoS）与商业转化桥接
- 依据 Les Binet 计量营销实证，采集主流平台（Google Trends / 百度指数 / 巨量算数 / 小红书/微信搜索热度比值）计算：
  - **Share of Search (`SoS`)** = `本品牌自然主动搜索量 ÷ 全核心竞品品牌搜索量总和`
  - **Excess Share of Search (`ESoS`)** = `SoS - 当前实际市场份额 (SOM)`
- **判断准则**：持续为正的 `ESoS` 往往领先未来 3–12 个月的市场份额增长；若曝光声量（SOV）极高但 `SoS` 停滞甚至 `ESoS < 0`，说明巨额投放沦为无效曝光，未能转化为真实心智拉动。

---

## 二、本流派红牌禁区
- 严禁把“做品牌”窄化为改一句押韵 Slogan 或请流量明星代言；
- 严禁违背双重危机定律（Double Jeopardy Law），幻想在不扩大物理铺货可得性（Physical Availability）和 CEP 心智广度的前提下，单靠“压榨小众私域狂热复购”实现规模跃迁。
