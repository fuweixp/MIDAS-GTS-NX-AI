# 跨平台只读工具

解压整个目录，保留 scripts 内各文件的相对位置。在包含 SKILL.md 的目录打开终端。建议使用 Python 3.11 或 3.12。Windows 若无 python 命令可改用 py，其他系统可改用 python3。已有兼容 NumPy 时跳过安装。安装依赖可能需要联网，工具运行本身无需联网，也无需启动 MIDAS。

~~~sh
python -m pip install -r scripts/requirements.txt
python -B scripts/selftest.py
python -B scripts/gts_audit.py "input.gts"
python -B scripts/fpn_audit.py "input.fpn" -o "report.json"
~~~

将示例文件名换成自己的输入路径。出现 PASS 表示合成测试通过。两个工具均支持省略 -o 直接显示汇总，指定时只新建 JSON，拒绝覆盖。退出码为零表示读取完成，仍需检查异常计数。非零时检查文件、布局、可用内存及输出位置。工具不上传、不改写模型、不生成模型副本。不要将私有输入、终端记录或报告放回分享包。报告含模型统计，需在本地保管。

## 判读

- GTS 仅读取手册所述未压缩布局，需含四节点四面体，允许同时包含已识别的六节点界面。完整文件需装入内存。max_pair_gap_raw 按前三点与后三点对应计算，先核实配对顺序。stage_inventory 仅汇总已识别的阶段记录。缺少可选字段时不输出对应检查项，不能当作通过。
- FPN 按行读取并在内存保存索引和连接表，仅适用于所述简单逗号卡片，不解析带引号的嵌套分隔、高阶连接和续行。unparsed_cards 和 unparsed_continuations 非零时须回查原卡。outside 表示超出当前卡片覆盖范围。unit_cards 只计数，未执行单位或坐标转换。
- missing_node_cells 为引用不完整的四面体数，这些单元不参加质量统计。negative_raw 和 zero_raw 分别为原始坐标下负行列式与精确零行列式计数。Q_min_p01_p05_p50 按最小值、百分之一、百分之五和中位数排列。Q 不判方向，检查近零体积时另按尺度设容差。
- 两个工具均为局部筛查。运行成功不能证明耦合、荷载面方向、材料本构、阶段激活或收敛正确。变更模型请按对应专题人工验证。
