<h1 align="center">科研资料蒸馏</h1>

<h3 align="center">多篇 PDF 并行提取 · 自动调度 · 原文证据可追溯</h3>

<p align="center">
  v1.0.7 支持从 SOFC 论文和补充材料自动提取 ASR、δ、Dchem、kchem、电导率等性质，按来源和条件核对测点。给出论文目录，即可按材料、性质和测试条件生成实验 JSON，缺少条件的结果保留待核。
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/%E4%BB%93%E5%BA%93-%E5%85%AC%E5%BC%80-405D50" alt="公开仓库" />
  <img src="https://img.shields.io/badge/%E7%89%88%E6%9C%AC-1.0.7-22795A" alt="版本 1.0.7" />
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
  <a href="#提取与核对制备工艺">制备工艺</a> ·
  <a href="#接入自己的项目">项目配置</a> ·
  <a href="#输出与证据边界">证据边界</a> ·
  <a href="#开发与测试">开发与测试</a>
</p>

## 概述

面向科研资料库的本地优先提取引擎与 Codex Skill，使用**由各项目独立维护的材料配置**。

通用引擎负责读取文档和表格、按 SHA-256 去重、保留来源定位，并增量更新提取候选。各项目分别定义资料目录、材料识别规则、性质主题、单位、证据要求，以及已有正式数据集合的引用。

**[版本 1.0.7](VERSION)** 包含电池、合金和 SOFC 的合成测试数据。用于科研决策前，需要回查原文核验机器提取结果。交付包不包含真实论文、私有数据集、凭据或实际项目的主库指针。

查看 `summary.by_comparison_status` 可区分机器核验通过 (`auto_verified`)、条件缺失 (`conditions_missing`)、同条件数值冲突候选 (`source_conflict`) 和具体的核验结果，如 `value_unmatched`（未能在引文中匹配数值）。汇总每条只计一次。逐条查看 `check_results` 可见全部核验结果，详细原因和缺失字段见 `review_reasons` 和 `missing_conditions`。机器核验不代表人工确认或跨论文可比。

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

**Windows 交付包** · [下载 v1.0.7 完整 ZIP](https://github.com/zz11ss11zz/distill-research-corpus/releases/download/v1.0.7/distill-research-corpus-v1.0.7.zip) · [快速入门](docs/v1.0.7/README.md) · [PDF 说明书](docs/v1.0.7/安装与使用说明.pdf) · [HTML 源文件](docs/v1.0.7/安装与使用说明.html)

使用交付包时，请在解压后的 `SOFC-1.0.7/` 目录打开 HTML 说明书复制命令，第 4 页介绍工艺查询。下面的命令以仓库根目录或包内的 `distill-research-corpus/` 程序子目录为起点。

1.0.7 在本地用唯一匹配的论文标题关联 PDF 和 Word 补充材料。请检查 `measurements.supplement_inventory` 中的归属和逐表状态。XPS 拟合峰面积与结合能保存在 `measurements.supporting_tables`。部分电导率和 ECR 图可按标记读数，保留坐标轴、像素和读图误差估计。请按 `linked_point_id` 核对同一数据在图和正文中的重合，避免重复计数。

ZIP 和文件夹共用同一条流程。正文保留论文原文件名并放在根目录，补充 PDF、XLSX、DOCX 放在 SI 子目录。无需提供目标配方。先确认文件分类和上传授权。内置阅读器通过已登录的 Codex CLI 发送正文分页文本和图片，补充材料仅在本地处理。可通过 DISTILL_PDF_READER 指定本地阅读器。

~~~powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-vision.txt
codex login status
~~~

下面两条命令任选一条。相对输出目录以 ZIP 所在目录或论文文件夹为基准。使用全新的输出目录，避免与旧结果混淆。

~~~powershell
python scripts/run_incremental_distillation.py --archive papers.zip --output run
python scripts/run_incremental_distillation.py --pdf-dir papers --output run
~~~

默认严格双轮提取，自动识别材料、处理图表和补充数据、关联重复证据并检查冲突。运行成功且 status 为 complete 后，只交付 run/experimental_results.json。旧 run_sofc_archive.py 也调用同一流程。旧版 --local-only 与 --validate-only 不再适用，历史归档复算请保留 1.0.4。

- records 保存主记录。coverage、pending_scope、excluded_scope 分别记录性质覆盖、范围待定和排除情况。
- measurements.scalar_observation_ids 索引全部标量。measurements.points 收录有来源的测点。用 observation_ids 关联原记录，两个数量不可相加。unlinked_point_ids 指向待核对是否重复的测点。
- measurements 中同时保留样品映射、图表证据、补充文件清单、拟合分量、活化能、冲突与待核事项。连续曲线、缺失图例、未知材料或复杂表格可能需要人工核查。不要把模型候选直接视为已核实事实。
- 子目录内的 PDF 和常见 SI 文件名默认作为补充材料。若正文位于子目录，用 --pdf-source-list 指定只含获授权正文相对路径的 JSON 数组。显式清单优先，未列入的 PDF 将跳过。不要将 SI 列入正文清单。
- 默认自动清理中间文件。如需断点复用，可在输出目录之外指定 --cache-dir 保存私有阅读缓存。缓存未命中仍会调用阅读器。

## 提取与核对制备工艺

使用 `--pdf-dir` 或 `--archive` 提取正文时，v1.0.7 同时查找作者实际报告的制备步骤。无需另加工艺参数或提供目标配方。即使没有对应性能数值，工艺也可单独保留。可在 `experimental_results.json` 中查看以下字段。

| 字段 | 内容 |
|---|---|
| `preparation_steps` | 通过 `stage` 区分材料合成 `material_synthesis`、电极制备 `electrode_fabrication` 和电池组装 `cell_assembly`。可包含前驱体配比、络合和 pH、干燥与煅烧、浆料配方、球磨、涂覆、流延、共压和烧结制度。 |
| `test_preparation_steps` | 表征专用制样、接触电极和试样尺寸。若 `record_kind` 为 `test_specimen_description`，仅有试样描述，不能据此推断制备方法。 |
| `pending_preparation_steps` | 工艺用途不明确或证据冲突的记录，需按原文判定。 |
| `summary.preparation_counts` | 各组记录数。共用流程可能按样品重复出现，不能用步骤数估算配方数或性能测点数。 |

在 PowerShell 中将第一行路径改为实际结果路径。以下命令仅查询现有文件，依次显示分组数量、阶段统计和第一条制备记录。

~~~powershell
$file = ".\run\experimental_results.json"
$r = Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json
$r.summary.preparation_counts | Format-List
$r.preparation_steps | Group-Object stage | Format-Table Name, Count
$r.preparation_steps | Select-Object -First 1 | ConvertTo-Json -Depth 12
~~~

先核对 `source_path` 和 `sample`，分开不同论文、样品、批次与对照组。若有 `sequence`，按同一工艺路线的步骤顺序整理。`method`、`inputs` 和 `conditions` 分别给出方法、投入物和条件。具体条件随原文而异，可包含受热对象、温度、保温时间、气氛或球磨转速。按 `page` 和 `quote` 回查原文。`preparation_fields_missing` 表示有字段待补或待核，详见 `missing_fields`。其中 `source_quote` 表示引文未自动匹配到该页。

例如，粉体煅烧 1000 °C、5 h，电极层烧结 1000 °C、2 h，应分两步记录。检查 `records[].conditions` 中实际给出的 `electrode_firing_temperature_C` 和 `electrode_firing_duration_h`，再核对样品、电池结构和测试温度。工艺与性能可能只有部分关联。组内为空时回查实验方法，不能据此断言作者未报告。

以下项目维护说明仅适用于 --root，单次文献提取无需建立项目。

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
