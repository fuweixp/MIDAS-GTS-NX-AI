# MIDAS GTS NX Skill

**面向 MIDAS GTS NX 的岩土有限元模型检查、网格优化与批量编辑工具集。**

复杂岩土模型重划网格后，节点编号、受载面和约束组可能随之变化。即使模型能够打开，也需要确认这些对象仍然指向预期部位。本项目将相关检查方法整理为 AI 智能体可读取的 Skill，并提供可独立运行的 Python 脚本，用于检查 GTS、FPN 文件，在支持的格式范围内生成修改后的模型副本。

[快速开始](#快速开始) · [功能范围](#功能范围) · [命令行使用](#命令行使用) · [使用 AI 智能体](#使用-ai-智能体) · [常见问题](#常见问题)

> 本项目为独立开发的辅助工具。脚本可离线运行，无需启动 MIDAS GTS NX。编辑器只覆盖部分文件布局，写出成功后仍需在兼容版本的 MIDAS GTS NX 中复核。项目不包含求解器，也不执行 GTS 与 FPN 之间的格式转换。

## v1.1.0 · TMS 曲面工具

[安装与完整示例](references/tms.md) · 支持 STEP 结构的 TMS 地形面、分层面、道路、边坡、平台和加载面。可从等高线、XYZ 点或已有单值曲面生成 B 样条，检查交线、共面面积和边界环，导出离线交互预览。预览减面不改变有限元网格。

可选模块需在虚拟环境安装额外依赖。以下命令使用已激活环境的解释器。

~~~sh
python -m pip install -r scripts/requirements-tms.txt
python -B -u scripts/tms_test.py
~~~

## 快速开始

首次使用只需 Python 和随包提供的合成自测，无需准备工程文件。下载并解压整个仓库，在同时包含 `SKILL.md` 和 `scripts/` 的目录打开终端。建议使用 Python 3.11 或 3.12，依赖为 NumPy 1.24 至 3.0 之前的版本。

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r scripts/requirements.txt
.\.venv\Scripts\python.exe -B scripts/selftest.py
.\.venv\Scripts\python.exe -B scripts/edit_test.py
```

如果系统没有 `py` 命令，可将第一行的 `py` 换为 `python`。

### macOS 或 Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r scripts/requirements.txt
.venv/bin/python -B scripts/selftest.py
.venv/bin/python -B scripts/edit_test.py
```

两项测试均应输出以 `PASS` 开头的消息。第一项检查读取与网格指标，第二项检查编辑、复读及异常拒绝。测试数据由程序在内存中生成。通过自测只说明当前环境能够运行这些样例。

下文用 `python` 表示安装了依赖的解释器。未激活虚拟环境时，请将其替换为上面的解释器路径。首次安装依赖可能需要联网。

## 功能范围

| 任务 | 脚本可执行的操作 | 需要另行确认的内容 |
| --- | --- | --- |
| GTS 读取与回写 | 定位未压缩数据池，解析变长连接表，按记录重组并复读 | 软件版本、未知对象及外部索引 |
| FPN 读取与编辑 | 逐行处理支持的逗号分隔卡片，核查节点、属性、材料和荷载引用 | 续行、坐标系、高阶单元及其他卡片 |
| 网格质量 | 统计四面体原始行列式符号、缺失引用、形状指标 Q 及其分位数 | 单元方向约定、近零体积、二面角和网格收敛性 |
| 局部减网 | 将符合条件、共享内部节点的四个线性四面体合为一个，可限定空间范围及操作次数 | 关键区分辨率、分区体积、结果误差与实际耗时 |
| 材料参数 | 修改 GTS 支持的弹性及界面参数，或按列修改 FPN 的 MISO 数值字段 | 本构模型、单位、列含义及共享材料影响范围 |
| 节点耦合 | 按指定键对合并坐标完全一致的节点，更新连接关系 | 界面是否应连续，是否存在滑移、张开或独立自由度 |
| 边界约束 | 修改已有 GTS 约束组的自由度和成员，修改 FPN 的 CONST 方向码 | 局部坐标系、侧面和底面覆盖、角点叠加及阶段激活 |
| 施工阶段 | 汇总 GTS 中已识别的阶段记录 | 各阶段启停、荷载继承与初始应力，脚本不自动重建阶段 |

**适用格式** 详见 [GTS 数据池说明](references/gts.md) 和 [FPN 卡片说明](references/fpn.md)。GTS 检查要求存在四节点四面体，可同时包含已识别的六节点界面。FPN 工具针对 `VER,2.0.0` 的简单逗号分隔子集。扩展名相同并不保证内部布局兼容。

## 命令行使用

### 1. 先检查输入文件

以下命令假设仓库的上级目录中有一个自建的 `private` 文件夹，内含经授权的模型副本。文件名均为占位符。两种格式任选其一即可。

```bash
python -B scripts/gts_audit.py "../private/input.gts"
python -B scripts/fpn_audit.py "../private/input.fpn" -o "../private/audit.json"
```

省略 `-o` 时在终端显示汇总，指定后新建 JSON 报告。已有同名报告不会被覆盖。

| 报告字段 | 如何判断 |
| --- | --- |
| `missing_node_cells` | 引用不完整的四面体数。这些单元未参与质量统计，应先修复引用 |
| `negative_raw`、`zero_raw` | 原始坐标下行列式为负或精确为零的数量。先核对节点顺序和坐标系 |
| `Q_min_p01_p05_p50` | 依次为最小值、第 1 百分位、第 5 百分位和中位数。Q 无法单独识别翻转 |
| `max_pair_gap_raw` | GTS 六节点界面按前三点与后三点配对的最大距离。先确认配对顺序 |
| `unparsed_cards`、`unparsed_continuations` | FPN 未处理的卡片和续行数量。需确认是否涉及待修改对象 |

未出现的可选字段表示本次没有相应统计。更多判读方法见[只读工具说明](references/tools.md)。

### 2. 编写修改清单

在仓库外创建 UTF-8 编码的 `plan.json`。最外层是数组，操作按顺序执行。建议首次只写一项，便于判断影响范围。

下例使用人为构造的材料键与数值，仅演示 GTS 清单语法。实际使用时应从模型取得原值，并根据经核实的材料依据确定新值。

```json
[
  {
    "action": "material",
    "id": 1,
    "field": "E",
    "old": 1,
    "value": 2
  }
]
```

在受支持的各向同性弹性记录中，修改弹性模量 `E` 或泊松比 `nu` 时，脚本核对并联动更新剪切模量 `G` 和侧限模量 `M`。界面参数 `Kn`、`Kt` 可分别修改。材料键可能由多个区域共享。

FPN 的材料操作使用 `column` 指定 MISO 数值列，不能照搬上述 GTS 清单。两种格式的完整样例见[编辑器与 JSON 计划](references/editor.md)。

| 操作名 | 使用前应准备的信息 |
| --- | --- |
| `reduce` | 操作次数上限 `limit`、新单元最低质量 `min_q`，可选范围 `box` |
| `couple` | `pairs` 中每对按保留节点、移除节点排列。仅用于已确认连续的界面 |
| `constraint` | GTS 的约束行号、原掩码和新掩码，或 FPN 的记录键、节点键和方向码 |
| `material` | 材料键、字段或列号、原值与新值 |

GTS 减网与节点合并要求明确核查外部编号引用和独立节点集，完成核查后方可在对应操作中设置 `references_reviewed` 为 `true`。不得为绕过报错直接设置该标记。

### 3. 先预览，再写出

```bash
python -B scripts/model_edit.py "../private/input.gts" "../private/plan.json"
python -B scripts/model_edit.py "../private/input.gts" "../private/plan.json" -o "../private/edited.gts"
python -B scripts/gts_audit.py "../private/edited.gts"
```

第一条命令在内存中执行编辑与复读，显示 `Preview`。第二条命令写入新文件，成功时显示 `Written`。第三条命令重新检查输出。FPN 使用同一编辑器，输入和输出均须使用 `.fpn`，复核时改用 `fpn_audit.py`。

> 预览只显示节点数和四面体数的变化。单独修改材料或约束时两项通常均为零，必须另查修改后的字段。输出路径应为全新文件，原件与备份应分开保存。

### 4. 在 MIDAS GTS NX 中验收

- 打开输出副本，核对模型树、材料、本构、分组、荷载面及施工阶段，另存后重新打开。
- 减网后检查分层边界、关键区域的局部剖面和质量分布。按相同工况比较位移、反力、迭代次数和用时。
- 耦合后检查两侧面片及共享节点，结合界面预期行为核对相对位移和传力。
- 修改约束后逐面检查漏选、多选和角点处有效自由度。发现异常时回到原始副本定位原因。

## 使用 AI 智能体

将包含 [SKILL.md](SKILL.md)、`references/` 与 `scripts/` 的目录整体提供给支持本地文件的智能体。若工具支持 Skill 目录，可按其安装方式将目录命名为 `midas-geotech-workflow`。仅支持文本对话的客户端可以解读手册和生成修改计划，实际执行需要本地 Python 环境。

可直接使用以下提示词。

> 请先阅读 SKILL.md，确认文件布局和工具支持范围。只读检查授权副本，并列出已验证的问题与尚未覆盖的内容。若计划进行局部减网，请列出需要锁定的界面、受载面和约束点，给出 JSON 计划并先预览。未经确认不要写出模型，不要更改施工阶段。

## 专题手册

- **文件处理** · [文件与转换](references/formats.md) · [GTS 二进制记录](references/gts.md) · [FPN 流式解析](references/fpn.md)
- **网格处理** · [几何与网格](references/geometry.md) · [渐变控制与质量回退](references/quality.md) · [引用迁移与约束同步](references/remap.md)
- **计算复核** · [连接与工况](references/procedure.md) · [求解诊断](references/diagnosis.md) · [异常定位](references/trouble.md) · [验收与分享](references/example.md)

手册还介绍尺寸场构造、局部优化和结果对照等方法。自动执行范围以本页功能表和编辑器支持的操作为准。

## 常见问题

**没有符合条件的减网区域怎么办？**  
检查指定范围内是否存在四个同属性四面体共享的内部节点，并确认候选区域未被保护。无法满足条件时，保留当前网格或在原生软件中重新分区。单元数减少并不保证求解提速。

**出现 Stopped 或 Audit stopped 怎么处理？**  
先核对版本、文件布局、清单原值和输出文件是否已存在。再检查未知引用、受保护节点和可用内存。GTS 编辑会在内存中保存多份数据。不要跳过校验强行写入。

**能把修改后的模型随仓库一起发布吗？**  
输出会保留输入中的原始资料。请将模型、计划、报告、日志、截图和缓存保存在仓库外。公开提交前核对暂存文件与提交历史。反馈问题时优先提供合成复现步骤、脚本名称、运行环境和已去除标识的错误信息。

## 验证范围与使用责任

随包自测覆盖合成数据的读取、编辑、异常拒绝和部分数值检查，未覆盖全部 MIDAS GTS NX 版本、模型布局或求解工况。工程应用应由具备相应专业能力的人员复核。使用第三方智能体前，请确认其数据处理方式符合资料保密要求。
