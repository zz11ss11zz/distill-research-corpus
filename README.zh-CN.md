<h1 align="center">科研资料蒸馏</h1>

<h3 align="center">多篇 PDF 并行提取 · 自动调度 · 原文证据可追溯</h3>

<p align="center">
  v1.0.4 支持从 SOFC 论文和补充材料自动提取 ASR、δ、Dchem、kchem、电导率等性质，按来源和条件核对测点。给出论文目录，即可按材料、性质和测试条件生成实验 JSON，缺少条件的结果保留待核。
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/%E4%BB%93%E5%BA%93-%E5%85%AC%E5%BC%80-405D50" alt="公开仓库" />
  <img src="https://img.shields.io/badge/%E7%89%88%E6%9C%AC-1.0.4-22795A" alt="版本 1.0.4" />
  <a href="https://github.com/zz11ss11zz/distill-research-corpus/actions/workflows/tests.yml"><img src="https://github.com/zz11ss11zz/distill-research-corpus/actions/workflows/tests.yml/badge.svg" alt="自动化测试状态" /></a>
  <img src="https://img.shields.io/badge/%E8%BE%93%E5%87%BA-%E5%8F%AF%E8%BF%BD%E6%BA%AF%20JSON-244652" alt="可追溯 JSON 输出" />
</p>

<p align="center">
  <a href="README.md">English</a> | <strong>中文</strong>
</p>

<p align="center">
  <a href="CHANGELOG.md">更新记录</a> ·
  <a href="#概述">概述</a> ·
  <a href="#架构">架构</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#并行提取与核验">并行提取</a> ·
  <a href="#接入自己的项目">项目配置</a> ·
  <a href="#输出与证据边界">证据边界</a> ·
  <a href="#开发与测试">开发与测试</a>
</p>

## 概述

面向科研资料库的本地优先提取引擎与 Codex Skill，使用**由各项目独立维护的材料配置**。

通用引擎负责读取文档和表格、按 SHA-256 去重、保留来源定位，并增量更新提取候选。各项目分别定义资料目录、材料识别规则、性质主题、单位、证据要求，以及已有正式数据集合的引用。

**[版本 1.0.4](VERSION)** 包含电池、合金和 SOFC 的合成测试数据。用于科研决策前，需要回查原文核验机器提取结果。交付包不包含真实论文、私有数据集、凭据或实际项目的主库指针。

若同一篇论文在表格中给值、在方法页给气氛，可通过已有核验记录将两处定位绑到具体样品和性质。样品标识、同一测量的别名和去重方法见[测量证据格式](references/measurement-evidence.md)。使用 SOFC 示例的项目可通过[筛选入口](examples/sofc/references/screening.md)读取原文补核记录，分别统计定量测量和定性结果。

## 架构

![科研资料提取架构](docs/architecture-zh.svg)

```text
通用核心（本仓库）
  scripts/                    提取、OCR、验证和缓存保留
  SKILL.md                    Codex 使用说明
  references/                 配置与输出约定
          |
          v
项目工作区
  config/research-corpus.json  材料体系、目录、识别规则和主库设置
  evidence-rules.md            科学证据验收要求
  .agents/skills/              可选的项目专属流程入口
  literature/                 获准处理的原始资料
  outputs/json/knowledge_distillation/  生成的结果
```

通用核心不预设项目目录名称或材料体系。SOFC 专用测量候选暂存工具位于 `examples/sofc/`，不属于全局通用提取核心。

## 环境要求

- Python 3.11 或更新版本；持续集成测试覆盖 3.11 和 3.12。
- 通过 `requirements.txt` 安装 `openpyxl`、`pypdf`、`pypdfium2` 和 `Pillow`。
- `PATH` 中可调用的 `rg`（ripgrep），用于枚举资料文件。隐藏文件和被忽略文件遵循 ripgrep 的默认行为，请使用明确、可见的资料目录。
- 扫描版 PDF 自动 OCR 需要 Windows PowerShell、Windows OCR 语言支持，以及 `PATH` 中可调用的 Poppler `pdftoppm`。OCR 是可选能力，跨平台测试样本未覆盖实际 OCR 执行。

## 快速开始

**自动提取 SOFC 原始实验性质**。适用于 ZIP 根目录以目标配方命名的论文。安装 `requirements-vision.txt` 后，运行 `python scripts/run_sofc_archive.py --archive papers.zip --output run`。默认双轮读取会向已配置的服务发送主论文，补充材料仅在本地处理。查看 [支持范围与复核步骤](references/automatic-properties.md)。

解压 `distill-research-corpus-v1.0.4.zip` 后进入 `distill-research-corpus` 目录。下列示例先建立环境并运行合成样本。正式论文目录默认使用 `--workers auto` 并行提取。

```sh
python -m venv .venv
# 使用当前终端的激活命令启用虚拟环境。
python -m pip install -r requirements.txt
python scripts/preflight_corpus.py --root examples/battery
python scripts/run_incremental_distillation.py --root examples/battery
```

激活虚拟环境时，PowerShell 使用 `.\.venv\Scripts\Activate.ps1`，Bash 使用 `source .venv/bin/activate`。

查看 `examples/battery/outputs/json/knowledge_distillation/manifest.json` 和 `evidence_facts.json`。再次运行同一命令即可验证增量复用。生成结果已列入 Git 忽略规则。

也可以运行另外两个合成示例：

```sh
python scripts/run_incremental_distillation.py --root examples/alloy
python scripts/run_incremental_distillation.py --root examples/sofc
```

## 批量读取实验 PDF

**默认已开启跨论文并行提取。** 一次提交整个目录，调度器分别安排 PDF 解析和实验阅读。多篇论文可以同时处理，单篇仍按物理页顺序阅读，最终按清单顺序汇总。只有一篇论文或资源紧张时，并发数可能为 1。

内置阅读器通过已登录的 Codex CLI 将分页文本和页面图像发送到所配置的服务。请确认论文允许这样处理。离线项目可将 `DISTILL_PDF_READER` 指向本地阅读器。将下面的目录换成自己的论文目录。

```powershell
python scripts/run_incremental_distillation.py --pdf-dir "D:\papers" --preset sofc
```

安装为 Skill 后，也可以直接向 Codex 提出请求。

> 使用 $distill-research-corpus 并行读取 D:\papers 下的 SOFC 阴极论文。自动安排并发，逐批复核，提取 17 项性质和制备工艺，保留样品、条件和原文页码，分开统计定量结果、定性结论及待核原因。

### 并行提取与核验

| 目标 | 在上述命令后追加的参数 |
|---|---|
| 自动并行，逐批复核 | 无，默认使用 `--workers auto --verification strict` |
| 最多同时处理 4 篇，只复核疑点 | `--workers 4 --verification balanced` |
| 串行排查问题 | `--workers 1` |
| 仅处理指定论文并隔离输出 | `--pdf-source-list subset.json --output outputs/pilot` |

指定清单时，将 `subset.json` 放在论文目录中，内容为相对路径数组，例如 `["a.pdf", "series/b.pdf"]`。同一输出目录只启动一次命令。运行后查看 `experimental_results.json` 中的 `scheduling.peak_in_flight`，大于 1 表示阅读阶段有多篇论文同时在处理。

文件夹入口和项目入口 `--root` 都默认使用 `--workers auto`。直接在终端运行时，脚本按待处理篇数、可用 CPU 和内存分别估算解析与阅读的并发上限。Codex 可用进程环境变量 `DISTILL_WORKER_LIMIT` 进一步限制本次并发。旧命令显式传入的正整数仍按固定上限执行。

自动模式下，连续成功阅读后逐步增加并发。每篇完成或失败时，若遇到限流、连接中断或超时，后续并发减半，最少保留一个任务。已启动的任务继续执行，缓存命中不触发提速。每篇按页序处理，结果按清单顺序汇总。`experimental_results.json` 的 `scheduling` 记录阅读阶段的初始并发、上限、在途任务峰值和调整原因。核验模式仅在启用实验 PDF 阅读时生效。

| 核验模式 | 行为 |
|---|---|
| `strict`（默认） | 每批先提取，再逐项回查原文。 |
| `balanced` | 首轮读完全部页面。数值存疑、图表、多样品、跨页证据、缺条件或疑似漏提时，内置阅读器复查相关页，按记录返回改动。页面不可读或改动无效时整批复核。未触发复核的内容仍可能漏提。 |
| `fast` | 仅初读和程序校验，供初筛使用。所有性质记录都保留待核标记。 |

内置阅读器每批最多 12 页。自定义阅读器以一篇为一批。`paper_runs` 记录各篇耗时、缓存命中以及新读批次的初读耗时、复核耗时和触发原因。切换核验模式会分别缓存，调整并发数可复用同模式的结果。

自动调度会在系统支持时重新检查可用内存和处理器负载。体积大、页数多或扫描页多的论文占用更多并发预算。在 `experimental_progress.json` 查看已完成篇数、失败数和并发变化。遇到超时、限流或临时断连会退避重试，最多重试两次。

失败后查看 `failed_sources` 和 `unfinished_sources`。用相同目录、配置和核验模式重跑，省略 `--full`。内置阅读器从已通过检查的页批继续，自定义阅读器按篇恢复。强制刷新会在实验阅读开始前让本次选中的旧缓存失效。上次完整结果另存为 `experimental_results.last_success.json`。交付前核对本次运行状态和结果均为 `complete`，且运行编号一致。

用 `DISTILL_READER_MODEL` 和 `DISTILL_READER_EFFORT` 指定内置阅读器使用的模型和推理强度。自定义阅读器背后的模型或服务默认版本变更时，更新 `DISTILL_READER_REVISION`。升级后首次运行会重新读取实验内容。仅调整并发数可复用缓存。

### 核对提取质量

即使引文确实出现在原文中，也要检查数值、单位、样品、上下界和温度是否对应。查看 `missing_conditions` 和 `review_reasons` 了解待核原因。复杂表格经过两轮阅读仍可能需要核验。`summary.review` 记录实际返回的词元用量和复核改动量。改动条数不能直接当作纠错条数。

```sh
python scripts/evaluate_extraction.py "D:/papers/outputs/json/knowledge_distillation/experimental_results.json" reference.json
```

使用独立核验的[参考记录](references/output-contract.md#reference-evaluation)逐条比对，定位未命中、疑似错配和额外结果。只有明确核完全部结果的论文与性质组合才计入精确率。用量完整时，可用 `--rates rates.json` 按自定单价估算费用。

成功后在输入目录下的 `outputs/json/knowledge_distillation/experimental_results.json` 读取结果。每条含样品、性质、结果、测试条件和物理页定位，缺条件的记录保留为 `needs_review`。其他材料体系使用 `--config <项目配置.json>` 提供性质清单。

比较阻抗时先核对量的物理意义和归一化口径。总极化电阻与单个拟合弧的电阻均可记录，各自保留分量说明。活化能、氧分压指数和晶面间距有各自的物理意义，默认入口核对其与目标性质的关系。电极烧制条件按样品和电池结构关联，保留制备页和结果页。归属不明的候选可在 `pending_scope` 查看，已排除候选及原因可在 `excluded_scope` 查看。

### SOFC 阴极预设的 17 项性质

各性质均按[原始测点工作流](references/original-properties.md)核对测点及作者补充材料。

实验 PDF 入口同时提取工艺，在 `experimental_results.json` 的 `preparation_steps` 中逐步记录样品、工艺阶段、方法、原料、条件、物理页码和原文片段。覆盖材料合成（前驱体配比、球磨、煅烧等）、电极制备（制浆、涂覆、烧结等）和电池装配。原文给出顺序时保留顺序，信息不全或原文片段未能匹配时标记待核。工艺步骤单列，不计入性质测量数。

长论文按物理页分批读取，每个步骤由记载该操作的页面登记。测试接线、显微观察前的切片等操作单列在 `test_preparation_steps`。如果原文只给出测试样条的形状或尺寸，该组用 `record_kind=test_specimen_description` 保存试样描述。用途无法确定的步骤保存在 `pending_preparation_steps`。核对引文时允许 PDF 连字、排版空白等差异，仍需匹配同一物理页。

对于测试结果引用的热处理条件，可通过 `preparation_evidence` 回查制备页和结果页。电极层烧结使用 `electrode_firing_*` 字段，整电池装配后的烧结使用 `assembly_firing_*` 字段。同一论文有多种配方或多次烧结时，样品或工序归属不清的关联保留待核。

使用 `--preset sofc` 时，每篇论文都会按下表逐项核查。项目可在 `evidence_rules.property_catalog.targets` 中指定性质和比较条件。[查看 SOFC 配置](examples/sofc/config/research-corpus.json)

| 性质 | 提取口径 | 默认比较条件 |
|---|---|---|
| 氧非化学计量 | 分开保留实测 δ 和氧含量 | 温度、气氛、方法 |
| 氧空位浓度 | 区分分数、数密度和摩尔浓度 | 温度、气氛、方法 |
| 晶格参数 | 原文晶轴和单位 | 温度、方法 |
| 晶体结构 | 空间群和晶体对称性 | 温度、方法 |
| 运行稳定性 | 老化、毒化、切换和恢复 | 温度、气氛、时间、负载 |
| 面积比电阻与极化电阻（ASR、Rp） | 保留整电池、单电极或拟合弧分量的口径；电阻比或变化率须能定位参与比较的两个电阻。 | 温度、气氛、电池构型、归一化口径 |
| 电导率 | 电导率及其比值，保留作者报告的总电导或电子电导等定义。 | 温度、气氛 |
| 峰值功率密度 | 完整电池的峰值功率密度及其比值。气氛须能关联到功率测试。 | 温度、功率测试气氛、电池构型 |
| 氧表面交换系数 | 交换系数及其比值，保留原文的系数定义。 | 温度、气氛 |
| 氧扩散系数 | 扩散系数及其比值，区分化学扩散和示踪扩散等口径。 | 温度、气氛 |
| 热膨胀系数（TEC） | 记录系数及其适用温区，包括取平均值的温区。 | 温度区间 |
| 氧离子电导率 | 仅在原文明确归属于氧离子传导时记录数值及其比值。单独报告的总电导归入电导率。 | 温度、气氛 |
| 孔隙率与孔隙形貌 | 记录孔隙分数、范围或显微观察到的定性形貌；二维选区结果保留选区范围。 | 材料层、测量或观察方法 |
| 抗铬性能 | 铬暴露后的实验响应、性能变化率、衰减速率或达到指定终点的时间。 | 温度、时长、气氛、铬源 |
| 抗 SO₂ 性能 | SO₂ 暴露后的实验响应、性能变化率、衰减速率或达到指定终点的时间。 | 温度、时长、气氛、SO₂ 暴露条件 |
| 热稳定性 | 能关联到加热、保温、热循环或长期运行的相、微结构或性能变化，包括转变温度、衰减速率、终点时间或循环数。仅有测试后显微形貌、无法确认热暴露归属时保留待核。 | 温度、时长、气氛、负载 |
| 与 YSZ 的高温兼容性 | 与氧化钇稳定氧化锆接触后的反应或新相、反应层厚度、反应相分数或反应起始温度。 | 温度、时长、接触材料与方式 |

每条实验结果保留材料或试件、测试条件、PDF 物理页码及原文依据。若原文给出对称电池的 Rp 和测试温度，却未说明是否除以二，结果仍保留在 `records`，并以 `comparison_status=needs_review` 标记归一化口径待核。

## 接入自己的项目

1. 参考示例，在项目内创建 `config/research-corpus.json`。
2. 在 `canonical_roots` 中设置相对于项目根目录、互不重叠的资料目录，只配置实际需要的类别。
3. 按目标材料体系定义化学式、数值／单位和性质主题的识别规则。示例规则仅用于演示，不是完整的化学式识别语法。
4. 编写项目专属证据要求，并测试正确匹配、易混淆内容和不应匹配的情况。
5. 先执行前置检查和目录预览，再运行增量提取：

```sh
python scripts/preflight_corpus.py --root /path/to/project
python scripts/distill_complete_knowledge_base.py --root /path/to/project --inventory-only
python scripts/run_incremental_distillation.py --root /path/to/project
```

将 `/path/to/project` 替换为实际项目路径。通过 `--config config/another-profile.json` 可以指定另一份相对于项目根目录的配置。不同资料库通常应使用不同的 `--output` 目录；只有在进行兼容的配置修订、并需要保留已有事实和处理记录时，才继续使用同一输出目录。

详细说明见[配置指南](references/project-profile.md)、[项目接入说明](docs/project-integration.md)和[输出约定](references/output-contract.md)（英文）。

## 作为 Codex Skill 使用

仓库根目录就是可安装的 Skill，包含 `SKILL.md`、`scripts/`、`references/` 和 `agents/`。可以使用 Codex 的 Skill 安装工具安装本仓库。各项目的材料配置和证据规则应保留在项目中，不要复制到全局安装目录。示例中的 `.agents/skills/material-corpus` 展示了简短的项目流程入口。

也可以不使用 Codex，直接运行 Python 脚本。建议在受版本控制的源码仓库中开发，完成测试后再更新已安装的 Skill。修改克隆仓库不会自动更新安装副本。

## 输出与证据边界

引擎生成清单、文件索引、去重映射、文档逐页文字、候选事实、数据集结构描述、表格转换结果，以及正式数据集合的哈希引用。PDF 页码和原文片段定位用于后续审计；文本文件的第 `1` 页表示其提取文本记录，并非真实 PDF 页码。

新增事实始终标为 `source_located_not_human_verified`。配置中的 `required_context` 和证据说明文件描述的是核验人员需要检查的条件；正则筛选不会自动证明这些条件已满足。已有核验记录和处理历史会被保留，但这不代表系统重新独立核验了它们。详见[证据模型与局限](docs/evidence-and-limitations.md)（英文）。

## 条件检查与结论证据绑定

正常提取会生成 `context_checks.json`。在项目配置中，为 `required_context` 添加可选的 `evidence_rules.context_patterns`，即可区分候选片段内已定位、未定位和未配置检测规则的条件。未定位只针对当前片段，不表示整篇论文未报告；匹配也不代表科学条件已经核验。旧配置无需修改即可继续运行。

对已获授权起草的下游结论，可绑定实际 `fact_id`、原文件哈希、页码／片段与原有核验状态，分别记录支持、反证、背景证据和来源冲突。推断与建议需要说明理由。工具验证引用与文件一致性，不自动核验结论或晋升机器候选。

先运行电池示例的提取，再执行：

```sh
python scripts/bind_research_conclusions.py --root examples/battery --input conclusions.example.json
python scripts/bind_research_conclusions.py --root examples/battery --input conclusions.example.json --validate-only
```

实际项目使用自己的结论 JSON。配置字段、状态、输入格式和过期检查见[条件与结论证据契约](references/context-and-conclusions.md)（英文）。

## 开发与测试

```sh
python -m pip install -r requirements-dev.txt
python -B -m unittest discover -s scripts -p "test_*.py" -v
python -B scripts/check_repository.py
```

GitHub Actions 会在 Windows 和 Ubuntu 上运行测试样本及仓库检查。分支、测试和审查约定见 [CONTRIBUTING.md](CONTRIBUTING.md)，版本变化见 [CHANGELOG.md](CHANGELOG.md)（英文）。

## 许可证

本项目采用 [MIT 许可证](LICENSE)。引入第三方代码时，请记录其许可证和来源。

## 可选的文献整理子 Skill

`skills/organize-literature/` 合并了 PDF 分类命名、去重及文献核验入库。单独复制该目录即可作为独立 Skill 使用；完整安装本仓库时，父 Skill 可在蒸馏前加载这个子 Skill，无需另装。两种安装方式择一，避免重复发现同一份能力。

默认保留源文件；默认生成项目 literature 下的 paper、patent、thesis 分类目录及literature-ledger.xlsx；旧入库适配器保留 CSV、Markdown、JSON 同步能力。已有项目台账、编号与蒸馏源目录优先，登记入库不等于科学核验。详见[文献整理入口](skills/organize-literature/SKILL.md)。

文献整理流程包括分类、查重、命名和登记。

[独立文献整理工具](https://github.com/zz11ss11zz/organize-literature) · [使用指南（英文）](skills/organize-literature/README.md)

SI 与正文一起归入 paper/，增加 SI 文件名前缀、保留附件原格式，并在总账中关联正文。
