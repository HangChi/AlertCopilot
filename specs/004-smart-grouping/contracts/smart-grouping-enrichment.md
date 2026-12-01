# Contract: 智能聚合 / 上下文丰富（派生层）

本契约定义 004 的启发式聚合与上下文丰富的函数契约。
**关注点**：消费方（app.py / ai_service.py / 单测）如何获得一致的智能组与 enrichment。

## 0. 判定顺序（与 002 契约协同）

```text
build_alert_groups(alerts)          ──▶ 预埋组 entries（002，不变）
build_smart_groups(alerts, 60)      ──▶ 智能组（004 新增，独立构建）
合并为展示条目：预埋组条目 + 智能组条目 + 普通条目
apply_filter(entries, severity_filter) ──▶ 过滤后条目（复用 002）
compute_summary(alerts, states, entries) ──▶ {total, high, pending}（复用 002）
```

**顺序契约**：预埋组与智能组**独立构建、互不干扰**（FR-402）；
任一告警至多出现在一组（预埋组或智能组，SG-3）；过滤/统计复用 002 逻辑。

## 1. build_smart_groups(alerts, window_min=60) -> (smart_groups, coverage)

输入：全部告警 + 时间窗（分钟）。输出：
- `smart_groups`：`list[SmartGroup]`（每组含 master / similar_alerts / similarity_reason / group_kind="heuristic"）；
- `coverage`：`{"grouped": int, "considered": int}`——被聚合进组的告警数 / 参与计算的攻击类告警数。

**参与计算的告警**（considered）：`scenario ∈ {ssh_bruteforce, anomalous_login, port_scan}`
且无预埋 `duplicate_of` 标记（FR-402，与预埋组互斥）。

**分组规则**（FR-401，R-401）：
1. 按 `(source_ip, scenario)` 分组；同组内再按时间窗内（≤ window_min）聚合；
2. 组内按 `target_ip` 重叠或 `ports` 重叠度排序，重叠度高者优先聚合；
3. master 选定：时间最早；并列时取 original_severity 最高；
4. `similarity_reason` 生成：`"同源 IP {ip}，{window} 分钟内，{scenario 中文}"`。

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| 同源同场景多目标 | 203.0.113.4 + port_scan（ALT-013/014/015，扫 3 目标） | 智能组 1 个：master=ALT-014（最早，15:40:36），similar=[ALT-013, ALT-015]，reason 含「端口扫描」 |
| 同源同场景 2 条 | 203.0.113.17 + anomalous_login（ALT-007/010） | 智能组 1 个：master=ALT-007，similar=[ALT-010] |
| 同源同场景 2 条 | 203.0.113.38 + anomalous_login（ALT-008/011） | 智能组 1 个：master=ALT-008，similar=[ALT-011] |
| 良性场景排除 | normal_login 8 条（来源各异） | 不产生智能组（considered 不含 normal_login） |
| 预埋互斥 | ALT-026（duplicate, dup_of ALT-002） | 不进入智能组（预埋组处理，SG-3） |
| 时间窗边界 | 构造差 61 分钟的同源同场景告警 | 不聚合（窗口 60，边界可单测） |
| 不同场景 | 同源 ssh_bruteforce + port_scan | 不聚合（scenario 维度，SG-2） |
| 全量样本 | 30 条 | 3 个智能组（203.0.113.4×3 / .17×2 / .38×2）；coverage = {grouped: 7, considered: 16} |

> 注：considered = 30 条中攻击类且无预埋标记 = 6 ssh + 5 anomalous + 5 port_scan = 16
> （6 条 duplicate 与 8 条 normal_login 不参与）；grouped = 3+2+2 = 7。
>
> **实现期修正（2026-12-01）**：本表原写「master=ALT-013（最早）」与数据不符——
> ALT-014 时间 15:40:36 早于 ALT-013 的 15:42:36，按「时间最早」规则 master 应为 **ALT-014**。
> 实现以规则为准（`test_port_scan_group_master_is_earliest` 断言 ALT-014），本表已更正。

## 2. derive_enrichment(alert, all_alerts) -> EnrichmentContext

输入：单条告警 + 全部告警。输出：三字段 enrichment dict（纯函数，E-1）。

| 字段 | 派生逻辑 |
|---|---|
| asset_importance | `asset_importance_map.get(target_ip, "normal")`；未覆盖附加标注「未配置重要性」 |
| historical_activity | 统计 `all_alerts` 中同 `source_ip`（或同 `user_name`）近 120 分钟内告警数 → `{"count": N, "scope_minutes": 120, "note": "来源近期 N 次告警"}` |
| threat_intel | `threat_intel_map.get(source_ip, "unknown")`；未覆盖返回 `"unknown"`（不伪造，FR-406） |

> **实现期补充（2026-12-01）**：为承载「未配置重要性」标注，enrichment 额外输出
> `asset_importance_note` 字段（配置命中时为 `""`，未覆盖时为 `"未配置重要性"`）；
> `historical_activity.note` 实际文案为「来源近期 N 次告警（120 分钟窗口）」（含「N 次」）。
> 计数口径：同来源优先（不排除 duplicate 告警，重复告警同样证明来源在活动）；
> `source_ip` 为空时退化按同 `user_name`；时间不可解析时退化为同来源全量计数。

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| 资产重要 | ALT-001（target 10.0.0.1，映射 critical） | `asset_importance == "critical"` |
| 资产普通 | ALT-018（target 10.0.0.5，映射 normal） | `asset_importance == "normal"` |
| 未覆盖资产 | 构造 target 10.0.0.99 | `asset_importance == "normal"` + 标注未配置 |
| 威胁已知 | 203.0.113.4（映射 known_bruteforce_src） | `threat_intel == "known_bruteforce_src"` |
| 威胁未知 | 203.0.113.99（无映射） | `threat_intel == "unknown"` |
| 历史行为 | ALT-001（同源 203.0.113.8 近 120 分钟 2 条） | `historical_activity.count >= 1` 且 note 含「2 次」 |
| 确定性 | 相同输入调用两次 | 输出完全一致（纯函数，E-1） |

## 3. 消费方约束

- `app.py`：列表渲染合并预埋组条目与智能组条目（智能组条目显示「智能聚合 · 主告警名 · +N 相似」，
  展开明细标注「智能聚合（启发式）」，FR-404）；`expanded_smart_groups` session_state 驱动展开（data-model §4）。
- `ai_service.py`：`build_user_message(alert, all_alerts)` 追加 `enrichment` 区块（FR-407）；
  纯函数签名变更对既有调用方透明（all_alerts 由 run_triage 传入）。
- MockProvider：按 derive_enrichment 规则生成同结构 enrichment，并在 evidence 固定注入
  上下文派生条目（FR-408，可复现）。
- 智能组内告警**不强制合并研判**：组内告警可单独选中研判（FR-405，复用 001 单选逻辑）。
