# Research: AlertCopilot 002 P1 增强 + 重复告警聚合压缩

Phase 0 输出：resolve 技术决策。每条含 Decision / Rationale / Alternatives considered。
基线：001 已交付（42 pytest + 8 e2e 全绿），002 全部为纯增量，不改 001 状态机与 AI 链路。

## R-101 聚合实现：展示层派生 AlertGroup，数据零改动

- **Decision**: 新增纯函数 `build_alert_groups(alerts) -> list[AlertGroup]`（业务层），按
  `context.duplicate_of` 把重复告警分组到主告警之下；列表渲染时聚合条目计 1、可展开显示组内
  明细。`alerts.json`、`states`、`triage_results` 均不因聚合改变。
- **Rationale**: 宪法 v1.1.0 I 条把 002 聚合限定为「展示级」——不改底层数据、不合并研判、
  不接 SOAR。纯派生函数可单测（分组正确性、引用缺失防御），与 001 单选/研判逻辑完全解耦。
  实测 6 条 duplicate 的 `duplicate_of` 全部指向有效主告警（ALT-001←1、ALT-002←2、
  ALT-003←2、ALT-005←1），无需启发式相似度。
- **Alternatives considered**: 修改生成脚本把重复告警从数据中移除（破坏 001 数据契约
  alerts-data.md 的 30 条/6 duplicate 分布，且重复告警失去独立研判能力）；运行时启发式相似度
  聚合（复杂且与 PRD 12.3「后续迭代」撞车，宪法 I 明确不做）；数据库/图结构（过度设计）。

## R-102 过滤实现：展示层过滤函数 + session_state 记忆过滤条件

- **Decision**: `filter_alerts(alerts, severity_filter) -> list[dict]` 纯函数；过滤条件
  ∈ {全部, HIGH, MEDIUM, LOW} 存 session_state（键 `severity_filter`）。聚合条目按主告警
  severity 判定是否通过过滤（FR-111）。过滤不改变 `alerts` 本身。
- **Rationale**: Streamlit 每次交互 rerun，纯函数 + session_state 记忆条件最贴合其模型；
  与聚合派生顺序固定为「先聚合后过滤」：聚合条目继承主告警 severity，组内明细不单独过滤
  （spec Edge Cases 已定）。
- **Alternatives considered**: 运行时 `st.selectbox` 直接筛选（不记忆条件，rerun 后丢失）；
  服务端查询式过滤（无数据库，过度设计）。

## R-103 统计实现：每次渲染实时计算，口径=过滤后列表条目数

- **Decision**: `compute_summary(alerts, states, filter, groups) -> dict` 每次渲染实时计算
  三项：告警总数（过滤后列表条目数，聚合条目计 1）、高风险数（过滤后 severity=HIGH）、
  待研判数（过滤后 states=pending）。原始 30 条基线在页脚说明（FR-103）。
- **Rationale**: 001 的 `states` 已是单一事实源，统计随 states 实时派生即与研判/确认操作
  自动联动，无需额外事件。口径「过滤后条目数」与列表直觉一致（spec 决策）。
- **Alternatives considered**: 独立计数缓存（需要失效管理，Streamlit 无事件系统，易脏）；
  口径=原始 30 条（与列表视觉不符，spec 已否决）。

## R-104 导出实现：Streamlit download_button 生成文件内容，无服务端写盘

- **Decision**: 在结果区提供「导出 JSON」「导出 Markdown」两个 `st.download_button`；
  JSON 用 `json.dumps(result, ensure_ascii=False, indent=2)`，Markdown 手工格式化 TriageResult
  各字段；下载文件名 `ALT-XXX-triage.json/.md`。导出内容与界面展示同源（同一 TriageResult dict）。
- **Rationale**: 浏览器端直接生成下载内容，零新增依赖、零文件系统写入（沙箱友好、
  符合「不引入数据库/不写盘」基调）；内容与界面同源天然保证「导出=所见」（FR-104）。
- **Alternatives considered**: 服务端写临时文件再 serve（沙箱写盘风险 + 清理逻辑）；
  引入导出库（reportlab/pandas，完全不必要的重量）。

## R-105 研判历史：session_state 追加式记录 + 只读渲染

- **Decision**: 新增 session_state 键 `triage_history: list[dict]`（追加式，不覆盖）。
  每次 `triage_success` 后在 history 追加一条快照：alert_id、alert_name、event_time、
  disposition、risk_level、attack_type、summary、confirmed（当前是否已确认）、triage_time。
  历史面板只读渲染列表；点击历史条目把 `current_alert_id` 切换为该告警（复用现有详情/结果
  渲染），**不触发任何状态迁移**。
- **Rationale**: 「已确认」状态可能后于研判发生（review→confirmed），快照里存 `confirmed`
  布尔 + 每次 confirm 时同步更新该条目，保证历史面板的确认状态最新。追加式记录天然保留顺序。
- **Alternatives considered**: 从 `states` + `triage_results` 实时派生历史（结果 dict 无
  triage_time/alert_name 等展示字段，需 join，且「已确认」变更后历史自动变——无快照语义）；
  历史可删除/编辑（违反只读假设，spec 已定只读）。

## R-106 聚合展开态持久：session_state 字典记忆展开状态

- **Decision**: `expanded_groups: set[str]`（session_state，存主告警 alert_id）记忆哪些
  聚合组处于展开；「展开/折叠」按钮切换该组在 set 中的存在性。rerun 后保持（FR-109）。
- **Rationale**: Streamlit rerun 重建组件，无持久则每次交互聚合自动收起；set 最小且可单测
  （纯增删）。与 001 的 `current_alert_id` 模式一致（都在 session_state 记 UI 态）。
- **Alternatives considered**: `st.expander` 默认展开态（无法精确控制单组状态、跨 rerun 丢失）；
  每次都展开（信息过载，违背压缩目的）。

## R-107 依赖增量：零新增依赖（轻量工具库论证后否决）

- **Decision**: 002 全部用标准库 + Streamlit 既有能力实现（json / datetime / download_button /
  session_state），**不新增任何依赖**。
- **Rationale**: 用户允许「轻量工具库但需论证」；逐项论证后确认无必要——导出用标准库 json
  格式化足够；时间格式化用 datetime；无日期解析/计算需求（历史条目仅存 triage_time 展示）。
  宪法「零冗余依赖」基调保持。
- **Alternatives considered**: python-dateutil（历史时间只展示不计算，不需要）；pandas
  （统计用纯 Python 计数即可，30 条数据规模杀鸡用牛刀）；jinja2（Markdown 手工 f-string
  足够，多一个依赖换不来收益）。

## R-108 测试策略：pytest 单测为主，e2e 只补回归断言

- **Decision**: 新增单测覆盖：聚合分组（分组正确性/引用缺失防御/主告警无重复引用）、
  过滤（各等级条数/聚合条目跟随主告警/全部恢复）、统计（口径联动/状态变化后待研判数）、
  导出内容（JSON 可解析且字段=界面、MD 含全部字段、无结果无入口）、历史（追加顺序/
  确认同步/只读零迁移断言 states 不变）。既有 42 用例零改动保持全绿；playwright e2e 仅
  追加少量断言（聚合条目存在/统计数字可见），不重构既有 8 项断言。
- **Rationale**: 用户确认「pytest 单测为主」；002 新逻辑集中在纯函数（可单测），UI 交互
  风险低于 001（无网络依赖新路径）；既有 e2e 8 项覆盖主链路，追加断言防回归即可。
- **Alternatives considered**: 全量重写 e2e（既有 8 项全绿，重写是负资产）；只单测不 e2e
  （聚合/统计是 DOM 可见行为，轻量回归断言性价比高，保留）。
