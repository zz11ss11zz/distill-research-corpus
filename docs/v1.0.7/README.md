# SOFC 文献实验数据提取工具 · v1.0.7

从已获授权的论文中提取制备工艺和性能数据。两类结果保存在同一个 `experimental_results.json` 文件中。工艺提取默认开启，无需单独运行。

## 第一次使用

1. 下载 [v1.0.7 完整安装包](https://github.com/zz11ss11zz/distill-research-corpus/releases/download/v1.0.7/distill-research-corpus-v1.0.7.zip)，在可写目录完整解压。打开 [安装与使用说明 HTML 版](安装与使用说明.html) 复制命令，或查看 [PDF 版](安装与使用说明.pdf)。第 1 页介绍环境安装，第 2 页介绍单篇试跑。
2. 将一篇正文 PDF 放在 `papers/` 根目录，配套补充材料放在 `papers/SI/`。默认流程通过 Codex CLI 将正文逐页文本和图像发送给模型服务，可能消耗账户额度。按此方式归类的补充材料在本地处理。
3. 在解压后的 `SOFC-1.0.7` 文件夹打开 PowerShell，按说明运行。第 3 页介绍如何检查退出码、任务状态和正文数量。第 4 页介绍工艺，第 5 页用于排查问题。

## 用已有结果查看工艺

下面的命令只读取本地 JSON。将 `结果目录` 换成实际的时间目录名。若已在同一窗口执行说明书第 3 页的命令，可直接从第三行开始。

~~~powershell
$file = ".\results\结果目录\experimental_results.json"
$r = Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json
$r.summary.preparation_counts | Format-List
$r.preparation_steps | Group-Object stage | Format-Table Name, Count
$r.preparation_steps | Select-Object -First 1 | ConvertTo-Json -Depth 12
~~~

| 要查的内容 | JSON 位置 | 常见信息 |
|---|---|---|
| 材料合成 | `preparation_steps` 中的 `material_synthesis` | 前驱体、配比、络合剂、pH、干燥、预烧及煅烧制度 |
| 电极制备 | `preparation_steps` 中的 `electrode_fabrication` | 浆料组成、球磨、喷涂、沉积位置和电极层烧结 |
| 电池组装 | `preparation_steps` 中的 `cell_assembly` | 压片、流延、共压、共烧和集流体 |
| 测试制样或试样描述 | `test_preparation_steps` | 试样形状和尺寸、相容性试样、测试专用接触电极 |
| 用途待核 | `pending_preparation_steps` | 暂时无法确定制备用途的记录 |

**查同一工艺的全部记录。** 例如，查看电极制备时，在上面的命令后运行以下两行。要查材料合成或电池组装，替换引号中的阶段名。

~~~powershell
$steps = $r.preparation_steps | Where-Object { $_.stage -eq 'electrode_fabrication' }
$steps | ConvertTo-Json -Depth 12
~~~

## 核对工艺与性能

按 `source_path` 和 `sample` 分开不同论文、样品及对照组。在原文能确定顺序时，参考 `sequence`。用 `method`、`inputs` 和 `conditions` 查看操作、投入物和条件，按 `page` 和 `quote` 回到原文核对。缺少字段时查看 `missing_fields`。若出现 `source_quote`，请核对对应页的引文。

例如，粉体在 1000 °C 煅烧 5 h，喷涂后的电极层在 1000 °C 烧结 2 h。应按受热对象分开记录，另查性能测试温度。共用工艺可能按多个样品分别记录。步骤数、独立配方数和性能测点数应分别理解。

若某组为空，先核对文件分类和实验方法章节。自动提取可能遗漏信息，也可能保留尚未核实的候选。只有样品、批次、电池结构和测试条件均能对应时，才将工艺与具体性能结果关联。

更多字段说明见 [中文 README](../../README.zh-CN.md) 和 [English README](../../README.md)。其中直接调用 `scripts/` 的示例以程序子目录为起点。按本交付包安装时，请优先使用随附说明书中的路径。
