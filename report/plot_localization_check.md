# Bluesky 期中实验图表中文化修复记录

本轮修改了 `notebooks/01_*.ipynb` 至 `notebooks/11_*.ipynb` 的绘图初始化及对应绘图代码。统一字体和展示类别由 `plot_support.py` 提供，07 的交互图显示设置由 `plotly_support.py` 提供。新增 `tests/test_plot_support.py`，覆盖字体加载和渲染、缺字体提示及展示映射。机器字段、分组、阈值、模型标签、缓存及产物命名沿用原设计。

## 字体与显示

- macOS 项目环境实测选中 **PingFang SC（苹方简体）**，来源是系统 `PingFang.ttc` 的第 3 号字体面（从 0 编号），并验证了 Unicode 负号 U+2212。正常数学负号保持启用。
- 每个 Notebook 在初始化时核对字体实际可加载且包含所需字形。Windows 优先尝试微软雅黑，其他平台优先尝试 Noto Sans CJK SC 或思源黑体。若当前环境没有合适字体，安装其中一种并重启 Kernel 后再运行。项目中未加入字体文件。
- Plotly 使用浏览器端中文字体栈和原有离线资源。BERTopic 的英文主题词、主题编号、数值和图表交互保留。Plotly 自带工具栏提示仍使用默认语言。

## 图表清单

| Notebook | 文件 | 已调整的展示内容 |
| --- | --- | --- |
| 01 数据读取与预处理 | `cleaning_overview.png` | 研究阶段、正文长度分布和主题相关性，原图仍按第 99 百分位截尾绘制长度 |
| 02 舆论描述统计 | `descriptive_statistics.png` | 日发帖量、阶段日均发帖量、关键词覆盖、日期×小时热图及色条，原始检索词保留 |
| 03 异常账号识别 | `anomaly_behavior.png` | 模型 A 得分、活跃度区间箱线图、文本熵与重复率，数值区间保持绑定 |
| 04 协同传播行为检测 | `coordination_layers.png` | 各检测层及其图例、主窗口的综合候选事件和美国东部日期 |
| 05 协同统计验证 | `verification.png` | 匹配前后和平衡变量、M3/M4 零模型及观测值、空结果提示、窗口稳健性 |
| 06 社会网络分析 | `coordination_network.png` | 按加权度选出的节点图标题及中文字体，匿名节点 ID 保留 |
| 07 BERTopic 主题建模 | `topic_counts.png` | 主题编号、训练文档数及空图提示 |
| 07 BERTopic 主题建模 | `topic_word_chart.html` | 主题代表词及其权重、动态子图标题、轴和悬停说明 |
| 07 BERTopic 主题建模 | `topic_hierarchy.html` | 主题层次关系、距离与主题轴、悬停说明 |
| 07 BERTopic 主题建模 | `topic_distance.html` | 主题余弦相似度矩阵、主题轴、色条和悬停说明（文件名照旧） |
| 08 情感分析 | `sentiment_over_time.png` | 日期、情感类别和占比。保持原来按有标签帖子计算的口径 |
| 09 立场识别 | `stance_threshold_sensitivity.png`、`stance_by_phase.png` | 目标名称、支持与反对堆叠、研究阶段、平均占比及目标×立场图例 |
| 10 时间演化与互动表现 | `time_evolution.png` | 发帖量、阶段日均发帖量、每千帖协同事件数，区分候选事件、重复事件和高峰 |
| 10 时间演化与互动表现 | `sentiment_time.png`、`stance_target_{idx+1}.png` | 日期、情感和立场占比，按实际目标生成标题，未知和拒判按原类别口径呈现 |
| 10 时间演化与互动表现 | `community_phase_heatmap.png`、`engagement_shares.png` | 真实研究阶段、匿名社群、自然对数色条及各组已观测互动量占比 |
| 11 综合分析与结果汇总 | `case_community_networks.png`、`case_timeline.png`、`case_local_networks.png` | 案例标题、首次事件后的分钟数、协同事件说明及匿名账号标签 |

## 验收结果

- 最终抽看了 01 的清洗概览图和 09 的立场阈值图。两张图均在临时目录按 300 DPI 保存，中文正常显示，无缺字警告。01 按配置展示真实阶段并保留未知值，09 的两党柱段颜色一致。项目内联 PNG 和原保存方法的字体测试通过。
- 修改期间，11 份 Notebook 的格式和 137 个 Python 单元的语法检查通过，41 项既有测试和 3 项新增测试通过。合成图对照确认图表数据未因展示映射而变化。
- 用本机 BERTopic 的绘图函数和合成主题数据生成三份交互图。Chrome 中检查了标题、字体和悬停，三份图的数据数组保持一致。正式训练模型输出未做独立验证。

## 原有运行与继续方式

开工前的备份和 SHA-256 清单存放在项目外的临时目录 `bluesky-plot-localization-9m9_6h78`。检查开始时，`outputs/logs/01_manifest.json` 为 `running`，且没有已登记输出。项目当时没有其他正式或调试 manifest，`data/processed` 和 `data/cache` 中也没有文件。保留了 01 已保存的 Notebook 输出、执行编号、`arrow_csv.ParseOptions(newlines_in_values=True)` 和基于 Decimal 的可空整数解析。

新运行通过原有 `ctx.input()` 登记绘图模块指纹，保留现有源码和依赖校验。绘图代码一经修改，旧源码对应的 manifest 不能用于新版本产物校验。需生成正式 PNG 或供下游读取时，从 01 的初始化单元正式运行并完成该模块，再按依赖运行后续 Notebook。

若 01 原 Kernel 仍保有 `df`、`cfg` 与 `project`，且只想查看内联新图，可以确认 Jupyter 已加载新版文件，在现有 Kernel 单独执行：

```python
from plot_support import configure_plotting, display_label
configure_plotting(project_root=project)
```

然后只执行新版 `01-027` 的作图语句和 `plt.show()`，跳过 `ctx.figure(...)`。这样可以使用当前内存里的数据预览，不覆盖原 PNG 或改写旧清单。需要正式登记时再从 01 初始化运行。

04 的候选块和 05 的置换分片包含源码与输入指纹，正式运行会使用新键。07–09 的向量或推理分片如果输入内容、模型版本、环境及缓存参数仍匹配，可以按既有机制复用。07 的正常流程仍会拟合 BERTopic。本轮使用合成图验证，未运行正式数据、下载或重训模型，也未启动置换。
