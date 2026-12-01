# 变更记录

本项目按 Spec Kit 阶段增量交付，**未打 Git tag**，故以日期 + 特性编号记录。
提交粒度与完整历史见 `git log`；字段级契约变更记录在 `specs/*/`。

---

## 2026-12-02 — 代码审查与工程规范

### 新增文档

- `docs/CODE-STANDARDS.md`：分层/命名/类型/异常/Streamlit 专项/AI 合规/测试/提交规范 + 十条一票否决。
- `docs/REVIEW-CHECKLIST.md`：改动类型路由表、分区检查项、历史事故回归清单、Review 结论模板。
- `docs/ARCHITECTURE.md`：分层、模块职责、三条数据流、会话键、不变量、扩展点。
- `CHANGELOG.md`：本文件。

### 修复（审查发现，均补回归测试）

| 编号 | 问题 | 修法 | 提交 |
|---|---|---|---|
| R1 | 已确认告警点「重新研判」→ `ValueError` 整页崩溃 | 迁移表允许 `confirmed + start_triage`；新结果回 `review` 需重新确认，历史旧快照保留 ✅ | `835b0ab` |
| R2 | `verdict_html` 把模型输出的 `attack_type`/`summary` 原样拼进 HTML | 渲染层内部 `html.escape` + tone 白名单 | `a55d037` |
| Y5 | 模型文本经 `st.markdown` 可触发外部图片/链接加载 | 新增 `safe_inline_markdown()`：剥链接语法 + 转义 | `a55d037` |
| R3 | `AI_PROVIDER=real` 缺 Key → 启动 traceback | `_create_provider_safe()` 降级 Mock + 头部显式提示 | `5089c18` |
| Y1 | `ai_error` 全局单槽 → 错误跨告警误归属 | 改为 `ai_errors[alert_id]` | `5089c18` |
| Y2 | 重研失败后仍把旧结果当当前结论渲染 | 结果区改为 `state ∈ {review, confirmed}` 才渲染，失效时指向历史快照 | `5089c18` |
| Y3 | 未预期异常使状态永久卡在 `analyzing` | `_mark_triage_failed()` + `except Exception` 兜底 | `5089c18` |
| Y4 | 历史/组内「查看」后队列选中态与实际详情不一致 | 按钮改 `on_click` 回调，同步 `alert_selector` | `5089c18` |
| Y6 | 重研后反馈理由框预填上次文本 | key 加入 `triage_time` | `5089c18` |
| Y7 | 同秒「研判→反馈→重研」复用幂等键，新研判被判已反馈 | `_next_triage_time()`：同告警时间戳冲突时顺延 1 秒 | `0489f1b` |

### 重构（无行为变化）

- `compute_summary(states, entries)` 去掉未使用的 `alerts` 参数（契约 §1/§3、data-model S-1 同步）。
- `CONFIDENCE_LABELS` 合并到 `attack_map.py` 单一来源（app / exports 共用，加 `is` 断言）。
- 队列状态行 IP/等级/状态统一 `html.escape`。
- 撤回一条误判：`enrichment._same_origin` 的 `user_name` 分支**不是死代码**（有测试与契约支撑），仅补 docstring。

### 测试

- 281 → **295 passed**（新增 `test_ui_theme.py` 6 例；AppTest 19 → 25 例）。

### 仓库

- 删除已完全并入 `main` 的特性分支：`feat/003-attack-mapping`、`feat/004-smart-grouping`、`feat/005-feedback-loop`。

---

## 2026-12-01 — 界面重构（深色作战控制台）

从「可用」到「像产品」，控件语义、按钮文案、状态机、数据契约全部保持不变。

- `design/`：高保真可交互 HTML 原型 + `DESIGN-SPEC.md` 设计规范（`81d4807`）。
- 深色主题层 + 两栏工作台、队列行风险色条、研判结论卡（`ae11f6b`）。
- 三栏改**纵向工作流**，修复窄视口文本裁剪与布局失衡（`323ff45`）。
- 聚合展开态重做、研判结果区收敛（`3326ec8`）。
- 工具栏合并卡片、明暗主题**运行时切换**（`9a1b6d2`）；主题按钮移至右上角（`6bb80a3`）并对齐品牌条（`5a86ea6`）。
- 筛选器去掉随值变化的 `index`，单击即生效（`3a0a3b1`）。
- 已验证 760/860/1024/1240/1500 五档宽度无裁剪、无横向溢出。

---

## 2026-12-01 — 005 人工反馈闭环（`aa1d865`）

- 结果区反馈入口（有用/无用/误判 + ≤200 字理由），追加式记录，`alert_id + triage_time` 幂等。
- 实时统计：有用/无用/误判/反馈率（分母 = 已完成研判数）。
- 规则化 Prompt 优化建议（同场景误判 ≥2 / 无用 ≥2 / 有用 ≥3），会话内一键应用，**磁盘模板从不被修改**。
- 反馈不触发状态迁移、不进导出与历史。
- 测试 244 → **281 passed**。

## 2026-12-01 — 004 智能聚合 + 上下文丰富（`cfce287`）

- 启发式相似聚合：`source_ip` + `scenario` + 60 分钟时间窗，固定样本 3 组、吸收 7 条。
- 与 002 预埋组并存互斥（同一告警不双重归属）；组内成员仍可单独查看与研判。
- `enrichment` 三字段（资产重要性 / 历史行为 / 威胁情报）喂给 AI，导出与历史同步携带。
- 展示条目 24 → **20**；测试 203 → **244 passed**。

## 2026-12-01 — 003 ATT&CK 技术映射（`ef44d8e`）

- 内置 8 条精简 ATT&CK 目录；场景锚点（ssh → T1110/T1110.001、anomalous_login → T1078/T1078.001、port_scan → T1046）。
- 分层校验：核心字段严格，`attack_techniques` 宽松（缺失/非法/未知 ID 均降级为「未映射」）。
- ID 规范化（大小写 / 补零 / 空格）；Mock 与 Real 共用同一规范链。
- 界面映射卡片 + 技术说明展开；导出 Markdown 与历史快照同步。
- 测试 184 → **203 passed**。

## 2026-12-01 — 002 增强能力（`9a3bea5`）

- 风险等级筛选、顶部统计（总数/高风险/待研判）、JSON/Markdown 导出（零写盘）、会话内研判历史。
- 预埋重复告警聚合：6 条 duplicate 折叠为 4 组，30 → **24 展示条目**。
- 测试 42 → **80 passed**，e2e 12 项，AppTest 交互冒烟。

## 2026-12-01 — 001 核心闭环（`344a597`、`638c9ca`）

- 4 步闭环：选告警 → 详情 → AI 研判 → 人工确认；五态状态机。
- `AIProvider` 抽象 + Real（OpenAI 兼容）/ Mock 双实现；结构化结果严格校验。
- 30 条模拟告警（五类场景，固定种子可复现）；界面标注「模拟数据 / 模拟研判」。
- 真实模型链路实测通过（ssh → suspicious/HIGH·MEDIUM，normal_login → benign_likely/LOW）。
- 测试 42 例。
