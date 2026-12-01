# AlertCopilot 架构说明

**适用版本**：`main` @ 2026-12-02（001~005 全部交付 + 审查修复）
**上位文档**：`.specify/memory/constitution.md`；字段级契约见 `specs/*/contracts/`

本文只讲「代码是怎么组织的、为什么这么分、改需求时该动哪里」。
需求背景见 `README.md`，编码细则见 `docs/CODE-STANDARDS.md`。

---

## 1. 定位与边界

单进程 Streamlit 应用，4 步闭环：**选告警 → 看详情 → AI 研判 → 人工确认**。

| 是 | 不是（MUST NOT） |
|---|---|
| 本地 30 条模拟告警、会话内状态 | 接真实 SIEM/EDR、自动处置、告警入库 |
| AI 输出结构化结果供人复核 | AI 直接下结论或执行动作 |
| 聚合/筛选/导出/历史/反馈为**展示与评估层** | 改变底层告警数据、合并研判结果 |
| 零新增依赖（Streamlit + 标准库） | 引入 ORM / 状态管理库 / 前端构建链 |

---

## 2. 分层与依赖方向

```
┌──────────────────────────────────────────────┐
│ app.py            编排 + 渲染（唯一 import streamlit 的业务文件）│
│ ui_theme.py       纯 HTML/CSS 字符串生成（含转义）              │
└───────────────┬──────────────────────────────┘
                │ 只调用纯函数 / 传 dict，不反向依赖
┌───────────────▼──────────────────────────────┐
│ services/         业务逻辑（纯函数优先，禁止 import streamlit）│
│   alert_service  grouping  smart_grouping  enrichment        │
│   ai_service     ai_provider  attack_map                     │
│   exports        history     feedback                        │
└───────────────┬──────────────────────────────┘
                │ 只读
┌───────────────▼──────────────────────────────┐
│ data/alerts.json   prompts/triage_prompt.txt │
└──────────────────────────────────────────────┘
```

**硬约束**（`docs/CODE-STANDARDS.md` §1）：

- `services/` 不得 import streamlit，不得写盘，不得读 `session_state`。
- 会话级配置（如优化后的 Prompt）由 app 层读取后**作为参数传入**，service 保持无状态。
- 状态只能经 `alert_service.transition()` 变更。

---

## 3. 模块职责

| 模块 | 职责 | 关键函数 / 数据 |
|---|---|---|
| `app.py` | 会话初始化、渲染管线、按钮回调、错误分槽 | `render_pipeline` / `do_triage` / `_select_alert` / `_next_triage_time` |
| `ui_theme.py` | 设计令牌（深/浅两套 CSS 变量）+ 组件 HTML | `verdict_html` / `safe_inline_markdown` / `queue_row_css` |
| `alert_service.py` | 数据加载校验 + 五态状态机 | `load_alerts` / `transition` / `STATUS_LABELS` |
| `grouping.py` | 预埋重复聚合、过滤、统计（002） | `build_alert_groups` / `apply_filter` / `compute_summary` |
| `smart_grouping.py` | 启发式相似聚合（004） | `build_smart_groups` / `merge_smart_groups` |
| `enrichment.py` | 资产重要性 / 历史行为 / 威胁情报派生（004） | `derive_enrichment` + 两张内置静态表 |
| `ai_provider.py` | 供应商抽象 + Real/Mock + 严格校验（001/003） | `create_provider` / `validate_triage_result` |
| `ai_service.py` | Prompt 组装与研判编排 | `run_triage` / `build_messages` / `load_system_prompt` |
| `attack_map.py` | ATT&CK 精简目录 + 规范化（003） | `by_id` / `suggest_for` / `normalize_techniques` / `CONFIDENCE_LABELS` |
| `exports.py` | TriageResult → JSON / Markdown（002~004） | `build_export_json` / `build_export_markdown` |
| `history.py` | 会话内追加式快照（002） | `record_history_entry` / `set_history_confirmed` |
| `feedback.py` | 反馈记录 / 统计 / 建议 / Prompt 副本（005） | `record_feedback` / `summarize_feedback` / `generate_suggestions` / `apply_prompt_optimization` |

---

## 4. 三条数据流

### 4.1 展示管线（每次 rerun 都跑）

```
alerts ──build_alert_groups──▶ entries(24) ──merge_smart_groups(build_smart_groups)──▶ entries(20)
       ──apply_filter(severity_filter)──▶ filtered ──compute_summary(states, filtered)──▶ {total, high, pending}
```

- **顺序即契约**：先聚合、再合并、后过滤、最后统计。统计口径 = 屏幕上看到的条目数（聚合组计 1）。
- 聚合是**展示层派生**：不改 `alerts`、不合并研判、不接 SOAR；组内成员仍可单独「查看」并独立研判。
- 两个聚合结果用 `st.cache_data` 缓存（入参转 `tuple` 保证可哈希）；`cache_data` 返回副本，
  下游即使误改也不会污染缓存。
- 固定样本锚点：30 原始 → 24（002 预埋）→ 20（004 智能组吸收 7 条为 3 组）；HIGH 3 / 待研判 20。

### 4.2 研判链路

```
alert ──derive_enrichment(all_alerts)──▶ enrichment
      ──build_messages(prompt 或会话副本, 告警 JSON+enrichment)──▶ provider.triage()
      ──validate_triage_result(严格枚举/类型/alert_id)──▶ 核心字段
      ──normalize_techniques(宽松: 大小写/补零/未知 ID 过滤)──▶ attack_techniques
      ──setdefault(enrichment)──▶ TriageResult ──▶ states[review] + 历史快照
```

- **严格 / 宽松分层**：核心字段非法 → 整条研判失败；`attack_techniques` / `enrichment` 是可选增强，
  非法条目降级或丢弃，不拖垮结果。
- 传给 provider 的是 `alert` 的**副本**（附带 enrichment），不修改调用方数据。
- 真实/Mock 两条路径共用同一条校验 + 规范化链，差异只在 `provider.mode` 与界面标注。

### 4.3 侧枝（只读，不回流）

| 侧枝 | 触发 | 落点 | 约束 |
|---|---|---|---|
| 导出 | review/confirmed | `st.download_button` 浏览器端生成 | 零写盘；内容与界面同字段同值 |
| 历史 | 研判成功追加 / 确认时置位 | `triage_history`（会话级） | 追加式，不删不改旧条目；点击只切当前告警 |
| 反馈 | 结果区三按钮 | `feedback_records` + `optimized_prompt` | 不触发状态迁移、不进导出与历史；幂等键 `alert_id + triage_time` |

---

## 5. 会话状态（session_state）

| 键 | 类型 | 写入方 | 说明 |
|---|---|---|---|
| `alerts` | `list[dict]` | init | 只读演示数据（30 条） |
| `states` | `dict[str, str]` | `transition` 结果 | 五态映射，唯一状态源 |
| `triage_results` | `dict[str, dict]` | `do_triage` | 最近一次成功结果 |
| `ai_errors` | `dict[str, {kind,message}]` | `_mark_triage_failed` | **按 alert_id 分槽**，不得用全局单槽 |
| `config_warning` | `str \| None` | `_create_provider_safe` | 真实模式降级原因，头部提示 |
| `provider_mode` | `real \| mock` | init / `do_triage` | 界面模式标注，必须与实际执行一致 |
| `current_alert_id` | `str \| None` | `_select_alert` | 详情区唯一来源 |
| `alert_selector` | `str \| None` | `_select_alert` / radio 回调 | 队列 widget 值，随 `current_alert_id` 同步 |
| `severity_filter` | `ALL/HIGH/MEDIUM/LOW` | radio 回调 | 过滤条件 |
| `expanded_groups` / `expanded_smart_groups` | `set[str]` | 展开/折叠按钮 | 预埋组 / 智能组展开态 |
| `triage_history` | `list[dict]` | `record_history_entry` / `set_history_confirmed` | 追加式快照 |
| `feedback_records` | `list[dict]` | `record_feedback` | 追加式；界面理由框 key 含 `triage_time` |
| `optimized_prompt` | `str \| None` | 建议「应用」/「恢复默认」 | 仅内存副本，磁盘模板不变 |
| `theme` | `dark \| light` | 主题按钮 | 会话级，刷新回落深色 |

---

## 6. 关键不变量（违反即为缺陷）

| 编号 | 不变量 | 落点 |
|---|---|---|
| I-1~I-4 | `alert_id` 唯一；必填字段完整；结果 `alert_id` 必须等于触发告警；枚举合法 | `load_alerts` / `validate_triage_result` |
| I-5 | 状态只能走迁移表 | `transition` |
| G-1~G-4 | 组主告警非 duplicate；组内 `duplicate_of == master`；同一告警只归一组；无效引用降级为普通条目 | `build_alert_groups` |
| SG-1~SG-3 | 只聚合攻击类场景；单条不成组；已被预埋组收编的不再进智能组 | `build_smart_groups` |
| E-1~E-3 | enrichment 确定性、三字段恒存在、不伪造情报 | `derive_enrichment` |
| H-1~H-3 | 历史追加式、确认只改最新条目、历史只读 | `history.py` |
| F-1~F-9 | 反馈追加式、幂等、只读沉淀、不写盘 | `feedback.py` |
| 渲染 | 进 `unsafe_allow_html` 的插值必须 `html.escape`；模型文本走 `safe_inline_markdown` | `ui_theme.py` + `app.py` |
| 状态 | 失败不得停在 `analyzing`；错误按告警隔离；结果渲染与状态门控同源 | `_mark_triage_failed` / `render_triage_area` |

---

## 7. 关键决策与代价

| 决策 | 理由 | 代价 / 风险 |
|---|---|---|
| 零新增依赖，`urllib` 直连 OpenAI 兼容接口 | 宪法 Governance；演示环境无需 SDK | 无重试/流式/函数调用等高级能力 |
| services 全纯函数 | 单测快（295 例 60s）、可复用 | 时钟/随机须由 app 层注入（现仅 `feedback_time` 例外） |
| 聚合放展示层，不改数据 | 避免「聚合后研判」语义混乱 | 组内成员研判结果不自动合并，需人工对照 |
| 会话级状态，不落库 | 4 小时 MVP、多用户天然隔离 | 刷新即丢历史/反馈；跨会话共享需演进（DEPLOYMENT §5.3） |
| Mock 差异化生成而非固定样例 | 能验证「证据/缺口分离」等产品属性 | Mock 结果不代表真实模型质量，界面必须标注 |
| 时间戳作反馈幂等键（秒级） | 契约简单、可读 | 同秒重研会撞键，已用 `_next_triage_time` 顺延规避 |

---

## 8. 扩展点：改需求时动哪里

| 需求 | 改动位置 | 是否动契约 |
|---|---|---|
| 新增告警场景 | `alerts-data.md` 场景表 → `generate_alerts.py` → `alert_service.VALID_SCENARIOS` → `MockProvider` 分支 → `prompt` 场景说明 →（可选）`enrichment` 表 | 是（数据契约） |
| 新增 ATT&CK 技术 | `attack_map.ATTACK_TECHNIQUES` + `SCENARIO_TECHNIQUES` | 否（目录完整性测试会校验） |
| 新增反馈建议规则 | `feedback.generate_suggestions` + 阈值常量 | 是（005 契约 §3） |
| 换模型供应商（同协议） | 只改环境变量 | 否 |
| 换模型协议（非同构） | 新增 `XxxProvider` 实现 `triage()`，`create_provider` 分支 | 否（适配层已抽象） |
| 换前端框架 | 复用全部 `services/`，重写渲染层 | 否（DESIGN-SPEC §演进 已论证） |
| 持久化 / 账号 | 用存储层替换 `session_state` 读写；`DEPLOYMENT.md §5.3` | 是（新增需求） |

---

## 9. 调试与验证入口

```bash
python -m pytest -q                                   # 295 例（含 AppTest 25）
AI_PROVIDER=mock streamlit run alertcopilot/app.py     # 全程不联网
AI_PROVIDER=mock MOCK_INJECT_INVALID=1 streamlit run alertcopilot/app.py
                                                       # 注入非法返回，验证「拒绝渲染 + 可重试」
```

- **看聚合结果**：`_cached_groups` / `_cached_smart_groups` 有缓存，改数据后需重启或清缓存。
- **看校验行为**：`tests/test_ai_provider.py` 覆盖枚举/类型/`alert_id` 伪造等失败路径。
- **看界面交互**：`tests/test_app_smoke.py` 用 AppTest 在进程内点按钮，比手点快且可断言 `session_state`。
