# Quickstart Validation: AlertCopilot 004 启发式相似度聚合 + 上下文丰富

Phase 1 输出：可执行的端到端验证场景。每条对应 spec 的 Acceptance Scenarios / SC。
验证记录表在实现完成前全部标 `⏳`。

## 前置条件

- 001 + 002 已交付（003 文档已写未实现，本阶段不依赖 003 代码）：`pip install -r requirements.txt`
  + `python scripts/generate_alerts.py` + `streamlit run alertcopilot/app.py`
- 实测基线：30 条告警，5 类场景；预埋 6 条 duplicate（4 预埋组）
- 智能聚合候选（SC-401）：`203.0.113.4`+port_scan 3 条（ALT-013/014/015）、
  `203.0.113.17`+anomalous_login 2 条（ALT-007/010）、`203.0.113.38`+anomalous_login 2 条（ALT-008/011）
- 上下文素材：5 个资产（10.0.0.1~5）、12 个 context 键、7 种 rule_name

## 验证场景

### VS-401 智能聚合动态识别（FR-401 / FR-403 / US1 / SC-401）

1. Mock 模式启动，列表出现智能聚合条目：「智能聚合 · 端口扫描 · +2 相似」（203.0.113.4 组）。
2. 展开智能组 → 明细显示 ALT-014/ALT-015（目标/时间/风险/状态），标注「智能聚合（启发式）」。
3. 预埋组（ALT-001/002/003/005 主告警的「+N 重复」）与智能组并存，来源标注不同。
4. normal_login 8 条不产生任何聚合（良性场景排除）。
5. 统计面板 `coverage` 或列表页脚显示「智能聚合覆盖 7 条」（可选标注）。

### VS-402 聚合判定正确性（FR-401/403 / SC-402）

1. 时间窗边界：构造差 61 分钟的同源同场景告警 → 不聚合（单测断言）。
2. 不同场景同源：同源 ssh_bruteforce + port_scan → 不聚合。
3. 预埋互斥：duplicate 告警不进入智能组（单测断言 SG-3）。
4. 确定性：`build_smart_groups` 相同输入两次调用结果一致（纯函数）。

### VS-403 上下文丰富喂给 AI（FR-406 / FR-407 / US2 / SC-403）

1. 对 ALT-001 研判：结果区证据出现「目标资产为关键业务系统」类条目。
2. 展开「上下文丰富」查看：asset_importance=critical、historical_activity（来源近 N 次告警）、
   threat_intel（已知或未知）。
3. Mock 模式与真实模式 enrichment 结构一致（同字段同值，宪法 III）。
4. 无威胁情报的来源 IP → 显示「暂无已知威胁情报」中性说明。

### VS-404 智能组交互不增深（FR-404 / FR-405 / SC-406）

1. 智能组条目与 002 预埋组同交互：展开 / 查看明细 / 折叠，全程 ≤2 步。
2. 组内明细「查看」入口切换 current_alert_id，可单独研判（不强制合并，FR-405）。
3. 展开态 rerun 持久（expanded_smart_groups session_state）。

### VS-405 导出与历史携带 enrichment（FR-409 / SC-404）

1. 对含 enrichment 的 review 告警：导出 JSON 含 `enrichment` 三字段，与界面同字段同值。
2. 导出 Markdown 含「上下文丰富」分区。
3. 历史快照携带 enrichment（可查看摘要）。
4. 旧结果（无 enrichment 字段）：导出/历史不报错（兼容）。

### VS-406 回归基线（SC-405）

1. `python -m pytest -q`：001+002 的 96 例全部通过（003 未实现不涉及），新增用例后总量 ≥130。
2. 既有 playwright e2e 断言保持通过（智能组/上下文不破坏既有 DOM 断言）。
3. `streamlit run app.py` 启动无异常，操作路径步数不增深。

## 验证记录表

| 场景 | 对应条目 | 结果 | 备注 |
|---|---|---|---|
| VS-401 | FR-401/403, SC-401 | ⏳ | |
| VS-402 | FR-401/403, SC-402 | ⏳ | |
| VS-403 | FR-406/407, SC-403 | ⏳ | |
| VS-404 | FR-404/405, SC-406 | ⏳ | |
| VS-405 | FR-409, SC-404 | ⏳ | |
| VS-406 | SC-405 | ⏳ | |

> 实现完成前全部 ⏳；实现后按行逐条验证并回填 ✅/❌（001/002/003 惯例）。
