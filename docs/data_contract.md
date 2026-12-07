# 数据合同

## 必需输入与时间范围

唯一必需的原始输入为 `data/raw/posts.csv`。其他采集导出文件不参与分析。`configs/experiment.json` 的 `post_fields` 给出全部 44 项采集字段。后续由 01 按表头核对。研究期为美国东部 2026-10-01 至 2026-11-15，含首尾。UTC 使用左闭右开区间 `[2026-10-01T04:00:00Z, 2026-11-16T05:00:00Z)`。UTC 分钟和小时键唯一，显示转换为 America/New_York 并保留偏移。

清洗的独立单位是 `post_uri`。布尔和非负计数字段转为可空类型，原始值与合法零值保持可区分。声明时间与索引时间的有符号延迟定义为索引时间减声明时间。账号使用 `author_did`。文本输入通过实际模型文本的哈希标识为 `text_id`，去重仅用于节省文本计算。主分析依据 `eligible_analysis`，正文推理另检查 `eligible_text`。累计互动数与实际观测的回复、引用、提及边分开。

## 产物与连接

| 写入模块 | 表 | 键及核心字段 |
| --- | --- | --- |
| 01 | posts_clean | post_uri，author_did，text_id，文本视图，UTC 时间、本地日期、phase 与各资格状态 |
| 01 | post_urls、post_hashtags、post_mentions、post_labels | post_uri 加标准化对象键，桥表连接后只按独立 URI 计数 |
| 01 | text_index、post_text_map | 唯一 text_id 与实际模型输入；URI 对文本和语种的映射 |
| 01 | account_profiles | 一行一个 author_did；最新观测帖的 Handle、显示名与来源帖 URI、时间，首个有效注册时间及观测帖统计 |
| 03 | account_features、account_anomaly_scores | author_did；model_a_score、model_b_score、top_anomaly 和状态 |
| 04 | coordination_events、coordination_event_posts | event_id；窗口、一级类别、检测子层、两个账号、对象键、最早 UTC 与确认锚点 UTC；成员桥表键 event_id、post_uri、role |
| 04 | coordination_edges、coordination_family_edges、coordination_combined_edges | 窗口和规范账号对；独立事件数和 passes_repeat_rule |
| 04 | coordination_combined_events、coordination_combined_event_posts、coordination_combined_evidence | 综合 event_id、window_seconds 与成员 URI。证据的 source_event_id 可追溯到原检测子层 |
| 06 | community_membership、network_nodes、interaction_edges | DID 与 community_id；互动端点及层；内部、外部和自环分开 |
| 07 | post_topics | post_uri；text_id、topic_id、topic_score、model_version 和 status |
| 08 | post_sentiment | post_uri；标签、三类概率、confidence、模型版本和 status |
| 09 | post_stance | post_uri、target_id；目标相关状态、假设证据、拒判及模型版本 |

内部核验 CSV 用 DID 关联公开账号资料，Handle 只用于展示。资料快照取最新的来源帖，时间是帖子创建时间。外部账号仅有 DID 时，Handle 和显示名留空。主窗口的重复协同明细保留事件、来源事件、对象键及规范帖子对，近重复和语义相似对象通过原帖证据说明。10 的高峰明细以 segment 连接，11 的案例以 case_id 连接，原帖正文和帖子层立场记录保留各自的粒度。CSV 使用公式注入防护，需要原始值时使用 Parquet 或原始主表。

表中名称指 `data/processed` 中同名 Parquet 文件或分区目录。处理状态及发布路径参见各 Notebook 的 manifest。逐日协同帖统计先按证据 URI 去重，事件数使用独立 event_id。立场连接先固定 target_id 或分目标计算。可选结果按可用性及覆盖率汇报，未知和空分母留空。

04 在最大窗口内生成真时间差，按规范账号对分桶，再逐窗口聚合。候选池保留阈值敏感性与置换所需的相似证据，同作者参与者由 05 按置换后作者重新判断。词法打分使用较早帖子所在 UTC 块及其右侧重叠区的局部 IDF，同一候选配对只负责打分一次。

各一级类别在独立的事件 ID 命名空间内合并。综合事件可以通过规范对象或帖子对连通多个子层事件组，前提是所有子层确认时刻均在最早确认时刻起的固定窗口内。综合锚点仍为最早确认时刻。最晚证据时刻单独保存。04 的 `coordination_layers.csv` 按检测层报告，`coordination_families.csv` 汇总各一级类别内去重后的事件与重复边。

一级类别和综合重复边中的同文对象，以非空的去 URL 规范正文标识。完整正文和去 URL 正文仍分别出现在原检测层和证据桥表中。结构化同链对象使用实际 URL 键。回复父帖和根帖使用 URI，同一 URI 合计为一个对象。回复目标账号使用 DID，该维度与具体帖子或线程分别记录。

综合事件的 `pair_count` 在单个事件内按规范帖子对去重。无法归入同一固定锚点窗口的事件可以保留共享的边界帖子对，最晚证据时刻可以晚于固定锚点窗口终点。证据行数保留检测来源造成的多行。计算某个窗口时长和账号对内的全局独立帖子对时，应对规范 `post_a,post_b` 再去重。

候选协同事件按指定窗口识别。重复协同事件进一步来自通过独立事件重复门槛的账号对。异常账号分为 `anomaly_top`、`scored_reference` 和 `unscored`。表现统计使用有效预测分母，同时按独立帖子或帖子 × 目标报告适用率及缺失状态。
