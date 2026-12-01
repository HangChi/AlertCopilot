# Quickstart Validation: AlertCopilot 005 人工反馈闭环

Phase 1 输出：可执行的端到端验证场景。每条对应 spec 的 Acceptance Scenarios / SC。
验证记录表在实现完成前全部标 `⏳`。

## 前置条件

- 001 + 002 已交付；003/004 六件套已完成但尚未合入 main（本分支从 004 顺序拉取，交付时按 003→004→005 顺序合入）：
  `pip install -r requirements.txt` + `python scripts/generate_alerts.py` + `streamlit run alertcopilot/app.py`
- 实测基线：30 条告警，5 类场景；预埋 6 条 duplicate（4 预埋组）+ 004 智能聚合 3 组（7 条）
- 反馈样本锚点（SC-502）：对任意 3 条已完成研判的告警（如 ALT-001/ALT-002/ALT-003）各提交一条不同反馈
  （useful ×1 / useless ×1 / misjudged ×1）；同场景误判锚点（SC-504）：对 ssh_bruteforce 场景 2 条告警
  各提交「误判」反馈
- 已完成研判计数锚点：`triaged_count` = 会话内处于 review/confirmed 且有 TriageResult 的告警数
- 磁盘真源：`alertcopilot/services/triage_prompt.txt`（git 跟踪，MUST NOT 被修改）

## 验证场景

### VS-501 反馈入口正确性（FR-501 / US1-S1 / SC-501）

1. Mock 模式启动，对一条 review 状态的告警：结果区出现反馈入口——三个按钮（有用 / 无用 / 误判）+ 理由输入框。
2. confirmed 状态告警同样可见（确认不删除结果，FR-105 先例）。
3. pending 状态告警：无反馈入口（无建议可评）；failed 告警同样无入口。
4. 理由输入框为可选：≤200 字可提交，超长截断或禁用。

### VS-502 反馈记录与幂等（FR-502 / FR-503 / US1-S2/4 / SC-502）

1. 提交「误判」+ 理由「处置优先级过高，实际为误报」→ 反馈记录面板新增 1 条：
   alert_id / 类型徽标「误判」/ 理由 / 反馈时间 / AI 建议摘要快照（disposition + risk_level + summary）。
2. 同一研判再次提交（同告警同研判时间）→ 幂等：记录数不变（F-2）。
3. 重试后再研判（新 triage_time）再反馈 → 允许追加第二条（R-506，H-1 先例）。
4. 提交反馈后告警状态 / 研判结果 / 历史 / 统计口径全部不变（F-3，可单测断言 states 不变）。

### VS-503 反馈统计实时更新（FR-504 / SC-503）

1. 依次提交 useful / useless / misjudged 各 1 条（共 3 条），已完成研判 5 条：
   统计显示 有用 1 / 无用 1 / 误判 1 / 反馈率 60%。
2. 追加第 4 条反馈 → 总数 4 / 反馈率 80%（即时更新，纯函数实时派生）。
3. 空反馈：统计全 0 / 反馈率 0%（不报错，FR-507）。

### VS-504 优化建议生成与应用（FR-505 / FR-506 / US2-S1~S4 / SC-504 / SC-505）

1. 对 ssh_bruteforce 场景 2 条告警（如 ALT-001/ALT-002）各提交「误判」反馈 → 建议面板出现 1 条专项建议：
   suggestion_id=S-1、trigger 含「ssh_bruteforce 场景 2 次误判」、suggestion 含判别规则方向、based_on 指向两条记录。
2. 无反馈 / 未达阈值（1 useful + 1 useless + 1 misjudged）→ 建议面板空状态「暂无反馈，尚无优化建议」，不报错。
3. 点「应用」→ 界面标注「会话级 Prompt 优化已应用（模拟，不影响磁盘模板）」；按钮变已应用态。
4. 应用后发起新的研判 → 该研判使用优化后 Prompt（会话内生效）；磁盘 `triage_prompt.txt` 内容不变
   （单测断言文件未修改，F-8）。
5. 重启应用（新会话）→ 反馈记录与优化副本丢失，恢复默认（F-9，预期行为）。

### VS-505 导出 / 历史 / 研判链路兼容（FR-507 / FR-508 / SC-506）

1. 对含反馈的告警导出 JSON/MD → 内容与界面一致（同字段同值，FR-104 延续），**不含反馈字段**（R-507）。
2. 历史快照不含反馈字段；历史面板语义不变（H-1~H-3）。
3. 旧会话（无 `feedback_records` 键）→ 统计全 0、建议空状态、导出/历史不报错（FR-507 兼容）。
4. Mock 与 Real 模式：反馈入口 / 记录 / 统计 / 建议行为完全一致（R-508，宪法 III）。

### VS-506 回归基线（SC-506）

1. `python -m pytest -q`：001（42）+ 002（38）+ 004（约 34 新增）全部通过（003 未实现不涉及），
   新增用例后总量 ≥160。
2. 既有 playwright e2e 断言保持通过（反馈入口不破坏既有 DOM 断言）。
3. `streamlit run app.py` 启动无异常，操作路径步数不增深（宪法 IV）。

## 验证记录表

| 场景 | 对应条目 | 结果 | 备注 |
|---|---|---|---|
| VS-501 | FR-501/502, SC-501/502 | ✅ | 研判后结果区出现「🗳️ 研判质量反馈」+ 三按钮（👍 有用 / 👎 无用 / ⚠️ 误判）+ 理由框；pending 告警无入口；提交后记录含 alert_id/scenario/disposition/risk_level/summary 快照与 feedback_time（AppTest `test_feedback_entry_visible_after_triage` / `test_feedback_submit_updates_records_and_stats`） |
| VS-502 | FR-503, F-2 | ✅ | 重复反馈幂等（同 alert_id + 同 triage_time 原样返回；界面显示「已反馈」提示）；提交反馈后 states 仍为 review、告警统计口径不变（`test_feedback_idempotent_and_zero_transition`） |
| VS-503 | FR-504, SC-503 | ✅ | 统计四指标实时更新（误判 2 → 误判 2 / 反馈率 100%）；`summarize_feedback` 单测覆盖 1/1/1 + triaged=5 → total=3 / rate=0.6、空记录、零除、脏数据 |
| VS-504 | FR-505/506, SC-504/505 | ✅ | 两条 ALT-001/ALT-002 误判（同 ssh_bruteforce 场景）→ 出现 S-1「同场景误判：ssh_bruteforce 场景 2 次误判」+ 判别规则建议 + 依据记录；点「应用」后 `optimized_prompt` 写入、界面提示「会话级 Prompt 优化已应用（模拟，不影响磁盘模板）」、磁盘模板未变（`test_suggestions_generated_and_applied`）；「恢复默认 Prompt」可回退 |
| VS-505 | FR-507/508, R-507 | ✅ | 导出 JSON/MD 与历史快照**不含反馈字段**（exports/history 本阶段零改动，31 例导出/历史测试全绿）；无反馈时空状态显示、不报错 |
| VS-506 | SC-506 | ✅ | `pytest` 281 passed（≥160）；e2e 26/26 主链路全绿（含 005 两项新断言）、+MOCK 链路 29/29；`streamlit run` 启动无异常，反馈为结果区下方增量入口（不增深主路径） |

> 回填日期：2026-12-01。验证命令与说明见 `README.md` §测试。
