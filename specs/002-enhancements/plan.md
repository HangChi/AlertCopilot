# Implementation Plan: AlertCopilot 002 P1 增强 + 重复告警聚合压缩

**Feature Branch**: `feat/enhancements-soc`
**Created**: 2026-12-01
**Status**: Proposed
**Input**: `specs/002-enhancements/spec.md`（Approved）+ `research.md`（R-101~R-108）+ `data-model.md` + `contracts/`×2 + `quickstart.md`

---

## 1. 目标

在 001 已交付的闭环（告警选择 → 详情 → AI 研判 → 人工确认，42 pytest + 8 e2e 全绿）之上，
增量交付 P1 增强能力 + 展示级重复告警聚合压缩：

| 能力 | FR 引用 | 交付形态 |
|---|---|---|
| 风险等级筛选 | FR-101~103 | 列表顶部筛选器 + 过滤后列表 |
| 顶部统计概览 | FR-102~103 | 总数/高风险/待研判 三数字 + 页脚基线说明 |
| 导出 JSON / Markdown | FR-104~105 | 结果区两个下载按钮 |
| 会话内研判历史 | FR-106~107 | 只读历史面板 + 点击回跳 |
| 重复告警聚合 | FR-108~112 | 列表折叠/展开 + 明细查看 |

**范围边界**：纯增量，不改 001 状态机、不改 `alerts.json`、不新增依赖（R-107 已论证零依赖）。

---

## 2. 代码变更方案

### 2.1 新增：`services/grouping.py`（聚合/过滤/统计纯函数）

按 contracts/grouping-filter-stats.md 落地：

| 函数 | 实现要点 | 对应契约 |
|---|---|---|
| `build_alert_groups(alerts) -> (entries, groups, invalid_duplicate_refs)` | 单遍扫描：`duplicate_of` 有效则挂到主告警组；无效/缺失/自引用/指向 duplicate 按普通条目 + 标记 `invalid_duplicate_refs`。返回**展示条目列表**（普通告警 + 聚合组）供列表渲染与过滤使用。返回结构含 groups 便于展开渲染。 | §1 行为用例表 + 不变量 G-1~G-4 |
| `apply_filter(entries, severity_filter) -> list` | `all` 全通过；等级过滤时普通条目按 `original_severity`、聚合条目按 `master.original_severity`。 | §2 行为用例表（HIGH→3 / MEDIUM→13 / LOW→8，聚合后口径） |
| `compute_summary(alerts, states, entries) -> {total, high, pending}` | 基于**过滤后 entries**：`total=len(entries)`（聚合计 1）、`high` 按条目 severity（聚合按 master）、`pending` 按 `states[master_id]`（组内重复不单独计数）。 | §3 行为用例表 |

> **实现细节**：`build_alert_groups` 返回三元组还是独立取 groups？——返回 `(entries, groups, invalid_duplicate_refs)`
> 三元组，`groups: dict[master_id -> AlertGroup]`。列表渲染遍历 `entries`（每个元素要么是 dict=普通告警，
> 要么是 `{"master": ...}` 聚合条目），展开明细从 `groups[master_id]` 取。纯函数、无 IO，可单测。

### 2.2 新增：`services/exports.py`（导出函数）

按 contracts/export-history.md §1 落地：

| 函数 | 实现要点 |
|---|---|
| `build_export_json(result) -> str` | `json.dumps(result, ensure_ascii=False, indent=2)`，8 字段全量。 |
| `build_export_markdown(result) -> str` | 手写 Markdown 分区（f-string）：alert_id / disposition / risk_level / attack_type / summary / evidence（逐项 `-` 列表）/ uncertainties（逐项）/ recommendations（逐项）。 |

### 2.3 新增：`services/history.py`（研判历史）

按 contracts/export-history.md §2 落地：

| 函数 | 实现要点 |
|---|---|
| `record_history_entry(history, alert, result, triage_time) -> list` | 追加快照 dict（append-only，H-1），返回新列表。字段：alert_id / alert_name / event_time / disposition / risk_level / attack_type / summary / confirmed=False / triage_time。 |
| `set_history_confirmed(history, alert_id) -> list` | 找到该 alert_id **最新**一条，置 confirmed=True（H-2），返回新列表。 |

> 保持纯函数风格（输入列表、返回新列表），由 app.py 负责写回 `session_state["triage_history"]`，
> 便于单测与 001 一致（001 的 state.py 已是此风格）。

### 2.4 修改：`app.py`（消费方接线）

- **会话键初始化**（§data-model 4）：`severity_filter="all"`、`expanded_groups=set()`、`triage_history=[]`。
- **渲染管线**（顺序即契约，contracts/grouping-filter-stats.md §判定顺序）：
  1. `entries, groups, invalid = build_alert_groups(alerts)`（每次 rerun 实时派生，30 条规模无性能顾虑）；
  2. `filtered = apply_filter(entries, severity_filter)`；
  3. `summary = compute_summary(alerts, states, filtered)`；
  4. 列表单选 `st.radio` options = 过滤后条目标识；聚合条目显示「主告警名 · master_id · +N 重复」，
     点击选中即选中主告警（复用 001 单选逻辑）。
- **顶部统计**：三数字 `st.metric`（总数/高风险/待研判）+ 页脚「样本基线 30 条」说明（FR-103）。
- **聚合展开**：聚合条目下渲染「展开/折叠」按钮，切换 `expanded_groups` set；展开后逐条渲染组内
  重复告警明细（alert_id/名称/时间/来源 IP/风险/状态），每条附「查看」入口切 `current_alert_id`（FR-110）。
- **导出入口**：`states[id] ∈ {review, confirmed}` 且有 `triage_results[id]` 时渲染
  `st.download_button`×2（JSON/MD，文件名 `{alert_id}-triage.json|md`）；否则不渲染（FR-105）。
- **历史面板**：`st.sidebar` 或列表下方渲染只读列表；点击条目 `current_alert_id = entry.alert_id`，
  **MUST NOT** 调 transition（FR-107）；空历史显示空状态提示。
- **研判成功钩子**：`triage_success` 后调用 `record_history_entry` 写回 session_state；
  `confirm` 成功后调用 `set_history_confirmed` 写回。

### 2.5 新增：`tests/test_grouping.py` / `tests/test_exports_history.py`

按 R-108 + 两份契约的行为用例表逐条落地；新增后总量 ≥50（SC-106 要求，001 基线 42）。

| 测试文件 | 覆盖 |
|---|---|
| `test_grouping.py` | 分组正确性（单重复/多重复组、主告警无重复不产组、全量样本 24 条目）、防御（引用缺失/自引用/指向重复→普通条目 + invalid_duplicate_refs 标记）、过滤（HIGH/MEDIUM/LOW 实测数字、聚合条目跟随主告警、all 恢复）、统计（初始 24/3/24、HIGH 3/3/3、研判后 pending 联动、确认后不变） |
| `test_exports_history.py` | 导出 JSON 完整性（json.loads 成功 + 8 字段）、中文不转义、MD 全字段、无结果不导出；历史追加顺序、重复研判追加不覆盖、确认同步、只读零迁移（单测断言 states 不变） |

### 2.6 修改：`scripts/e2e/triage_e2e.cjs`（追加回归断言）

仅追加 2~3 项轻量断言（不重构既有 8 项）：
- 顶部统计三数字可见（总数/高风险/待研判渲染成功）；
- 聚合条目「+N 重复」标识存在；
- 筛选器可选（HIGH/MEDIUM/LOW/all 选项存在）。

### 2.7 文件清单汇总

```
services/grouping.py        (新增)
services/exports.py         (新增)
services/history.py         (新增)
app.py                      (修改：渲染管线 + 会话键 + 导出/历史接线)
tests/test_grouping.py      (新增)
tests/test_exports_history.py (新增)
scripts/e2e/triage_e2e.cjs  (修改：追加断言)
```

---

## 3. Constitution Check（逐条核对宪法 v1.1.0）

| 原则 | 符合性 | 结论 / 说明 |
|---|---|---|
| I 最小闭环优先 | ✅ | 002 仅扩展展示层聚合与 P1 增强；`build_alert_groups` 不改 `alerts.json`、`states`、`triage_results`，无合并研判、无 SOAR/自动处置。聚合/过滤/统计/导出/历史均为只读派生，状态机零变更（data-model §3）。 |
| II AI 可复核 | ✅ | 不触碰 AI 链路：导出内容 = 既有校验过的 TriageResult 原样（同字段同值，FR-104）；历史快照取自校验过的结果；无新 AI 输出。 |
| III 真实与模拟明确区分 | ✅ | 沿用 001 的「模拟数据/模拟研判」标注机制，002 不新增任何模型调用；`provider_mode` 语义不变。 |
| IV 演示稳定性 | ✅ | 统计/列表联动实时派生无缓存（S-1）；失败路径沿用 001；聚合展开态 session_state 持久（FR-109）；操作路径不增深（筛选/展开/导出/历史点击均为单步）。 |
| V P1 增强能力（002） | ✅ | 筛选（FR-101）、统计（FR-102~103）、导出（FR-104~105）、历史（FR-106~107）逐条落地，均可在 spec.md FR 表追溯。 |
| 技术栈与架构约束 | ✅ | 零新增依赖（R-107）：标准库 json/datetime + Streamlit 既有能力；分层不变：新函数全部在业务逻辑层（services/），app.py 仅消费接线。 |
| 合规与安全边界 | ✅ | 无真实数据/密钥新增；导出文件名 `{alert_id}-triage.json|md` 来自受控标识符，无路径注入面（浏览器下载，无服务端写盘）。 |
| 开发工作流与质量门禁 | ✅ | 本 plan 提交后按 tasks.md 逐任务实现；每次实现提交附验证（pytest + 语法/冒烟）；SC-106 要求回归基线 42 全绿 + 总量 ≥50。 |
| Governance 复杂度论证 | ✅ | 见 §4 Complexity Tracking：全部用既有栈实现，无引入超「Streamlit + 标准库 + HTTP 客户端」之外的方案。 |

**结论**：全部通过或 N/A，无违例登记。

---

## 4. Complexity Tracking

| 候选复杂度 | 是否引入 | Rationale（论证） |
|---|---|---|
| 第三方工具库（pandas/dateutil/jinja2） | ❌ 否 | R-107 逐项否决：统计纯 Python 计数、时间仅展示、Markdown f-string 足够；零新增依赖维持宪法基调。 |
| 服务端写盘导出 | ❌ 否 | R-104：Streamlit download_button 直接生成浏览器下载，无文件系统写入、无清理逻辑。 |
| 启发式相似度聚合 | ❌ 否 | R-101：依赖预埋 `duplicate_of`（实测 6/6 有效），相似度聚合属 PRD 12.3 后续迭代，宪法 I 明确不做。 |
| 数据库/持久化历史 | ❌ 否 | data-model §5：历史仅会话内 session_state，无跨会话需求。 |
| 新状态机状态/迁移 | ❌ 否 | data-model §3：五态与迁移表零变更，新行为挂既有迁移。 |
| e2e 全量重写 | ❌ 否 | R-108：既有 8 项断言全绿，仅追加回归断言，重写是负资产。 |

**结论**：零新增复杂度；全部能力用 001 既有栈（Streamlit + 标准库 + session_state）实现。

---

## 5. 依赖与配置变更

- **无**。`pyproject.toml` / `requirements.txt` 不变（R-107 零新增依赖）。
- 环境变量：无新增（导出/历史/聚合均不触网、不需要密钥）。

---

## 6. 测试与验证计划

| 层级 | 范围 | 通过标准 |
|---|---|---|
| 单测（新增 2 文件） | 聚合/过滤/统计/导出/历史 全部契约行为用例 | 新增用例全部通过；总量 ≥50（SC-106） |
| 回归（既有） | 001 的 42 pytest 用例 | 零改动零失败（SC-106） |
| e2e（追加断言） | 统计三数字可见 / 聚合条目存在 / 筛选器选项 | 既有 8 项 + 新断言全部通过 |
| 冒烟 | `streamlit run app.py` 启动无异常；手动过 VS-101~VS-106 | quickstart 验证记录表逐项填写 |

> 注意：e2e 需真实模型或 Mock 模式可切换（沿用 001 的 `AI_PROVIDER` 参数化），
> 002 不改变 001 已参数化的端口/浏览器路径。

---

## 7. 里程碑与提交计划（每阶段一次提交）

| 里程碑 | 内容 | 提交信息 |
|---|---|---|
| M1 | `services/grouping.py` + `tests/test_grouping.py`（聚合/过滤/统计，契约用例全绿） | `feat(grouping): 聚合/过滤/统计纯函数与单测（T101~T105）` |
| M2 | `services/exports.py` + `services/history.py` + `tests/test_exports_history.py` | `feat(export-history): 导出与历史纯函数与单测（T106~T110）` |
| M3 | `app.py` 接线（渲染管线/统计/筛选/展开/导出/历史面板/钩子） | `feat(app): 002 渲染管线与交互接线（T111~T116）` |
| M4 | e2e 追加断言 + 冒烟 + quickstart 验证记录表回填 | `test(e2e): 002 回归断言 + 冒烟通过（T117）` |
| M5 | 收尾：README 更新（002 能力/运行说明）、文档核对、合入 main | `docs(readme): 002 能力与运行说明 + 收尾` |

> 里程碑对应 tasks.md 的 Phase 分组；每个实现提交附带验证（§6 标准），偏离即回改上游文档。

---

## 8. 风险与缓解

| 风险 | 影响 | 缓解 |
|---|---|---|
| 聚合条目与 001 单选 `st.radio` 的结构冲突（radio value 需唯一） | 列表渲染错乱 | 展示条目标识用主告警 alert_id 作为 radio value；聚合条目与普通条目 ID 天然不重叠（G-3）；明细行不作单选 options（契约 §4 已定）。 |
| 展开明细「查看」入口与主告警选中互斥 | 交互困惑 | 明细行按钮直接设 `current_alert_id`（FR-110），不参与 radio；选主告警/选重复告警由用户显式决定。 |
| rerun 丢失展开态 | 聚合体验退化 | `expanded_groups` session_state 持久（R-106），按钮切换即增删 set。 |
| 历史条目多（重复研判）面板过长 | 可读性 | 历史面板仅展示「告警 ID/名称/定性/风险/确认状态」摘要列，详情靠点击回跳；长列表天然分页由 Streamlit 容器滚动承载（MVP 不额外做分页）。 |
| e2e 追加断言受 mock/真实模式影响 | 断言不稳定 | 断言仅针对静态可见元素（统计数字文本、聚合标识、筛选器选项），不依赖模型输出值。 |
