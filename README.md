# AlertCopilot — AI 安全告警智能研判助手

面向 SOC 分析师的告警初步研判辅助工具（MVP Demo）。核心闭环：

**告警选择 → 详情查看 → AI 研判 → 人工确认**

AI 输出结构化、可逐项复核的结果（风险等级 / 行为定性 / 攻击类型 / 证据 / 信息缺口 / 建议），
人保留最终决策权——产品定位是「AI 辅助研判 + 人工确认」，AI 不替代人。

> ⚠️ 本项目所有告警均为**模拟数据**（`scripts/generate_alerts.py` 生成），仅用于演示与验证，
> 不代表真实环境告警分布或准确率。

![AlertCopilot 控制台（深色主题）](docs/images/console.png)

**告警队列 → 详情 → AI 研判 → 人工确认**，全流程单页纵向完成；风险等级用红/橙/绿语义色，
聚合条目带 `+N 重复` / `+N 相似` 标记。

## 快速开始

前置：Python 3.12+。

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. （可选）重新生成模拟告警数据
python scripts/generate_alerts.py      # 产物：alertcopilot/data/alerts.json

# 3. 启动
streamlit run alertcopilot/app.py
```

浏览器打开 http://localhost:8501 即可使用。

## 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 前端/运行时 | Streamlit 1.36+ | 单页交互应用，session_state 维护状态 |
| 数据 | 本地 `alertcopilot/data/alerts.json` | 30 条模拟告警，脚本生成入库 |
| AI 适配层 | 标准库 `urllib` | OpenAI 兼容 `/chat/completions`，**不引入 SDK** |
| 测试 | pytest | 295 个用例（`test_alert_service` 23 / `test_ai_provider` 42 / `test_ai_service` 14 / `test_grouping` 24 / `test_exports_history` 31 / `test_attack_map` 64 / `test_smart_grouping` 22 / `test_enrichment` 15 / `test_feedback` 29 / `test_ui_theme` 6 / AppTest 冒烟 25），覆盖数据/状态机/校验器/聚合/导出/历史/ATT&CK 映射/智能聚合/上下文丰富/反馈闭环/渲染层转义 |

## 界面（深色作战控制台）

界面层按 `design/DESIGN-SPEC.md` 的设计系统重做：深色底 + 风险语义配色，**纵向工作流**
（品牌条 → 工具栏（筛选 / 统计）→ 告警队列表 → 告警详情 → AI 研判 → 反馈 → 历史）。

> 为什么是纵向而非横向分栏：告警队列有 20 条（约 640px 高），而工作区在未选中告警时只有
> 一小段——左右并列会出现「一边很长、一边很短」的空洞。改为纵向后，队列用限高滚动容器
> 吃掉自身长度，工作区拿到整幅宽度，两者高度不再互相牵连。

- **告警队列表**：全宽一行一条，左「名称 · ID · 聚合标记」，右「IP · 等级 · 状态」，
  两列按 32px 同高逐行对齐；整表限高 360px、内部滚动，20 条告警不再把页面拖长。
  风险色条按选项序号生成 CSS 注入，**不改 `st.radio` 的 label 文本**（label 必须稳定，
  否则 Streamlit 会把 widget 识别为新组件并丢选中态——见 `app.py` 注释）。
- **研判结论卡**：定性 / 风险 / 攻击类型三格等分 + 风险色左边；证据 / 信息缺口 / 处置建议
  合成自适应网格（宽屏三列、窄屏堆叠），不是三个等高色块。
- **操作条常驻**在结果之上，研判完不必滚到页尾才能确认；按钮组限宽 560，避免整行大按钮。
- **明暗主题可运行时切换**：页面右上角按钮切换，会话级生效（刷新回落深色）。
  实现方式是同一套组件样式 + 两套 CSS 变量（`_TOKENS` / `_LIGHT`），风险色统一走
  `var(--high/--med/--low)` 而非内联 hex，否则浅色底上会失去对比度。
- 主题令牌与组件样式集中在 `alertcopilot/ui_theme.py`（零新增依赖，只注入 `<style>`）；
  Streamlit 原生控件底色由 `.streamlit/config.toml` 的 `[theme]` 指定（深色为默认）。
- 已验证 760 / 860 / 1024 / 1240 / 1500 五档宽度无文本裁剪、无横向溢出。

**研判结果**：结论卡（定性 / 风险 / 攻击类型）+ ATT&CK 映射 + 证据 / 信息缺口 / 处置建议三栏，
AI 输出与「人做最终确认」的边界在界面上是分开的。

![研判结论卡与 ATT&CK 映射](docs/images/verdict.png)

**浅色主题**：右上角一键切换，同一套组件 + 两套 CSS 变量，风险色在浅色底上仍保持对比度。

![浅色主题](docs/images/console-light.png)

> 设计原型（离线可交互 HTML，含设计规范）在 `design/`：`design/alertcopilot-console.html`。
> 重建原型数据：`python3 design/build.py`。

## 002 增强能力（筛选 / 统计 / 导出 / 历史 / 聚合）

在 001 核心闭环之上，002 增量交付展示层增强（不改状态机、不改数据、零新增依赖）：

| 能力 | 说明 |
|---|---|
| **风险等级筛选** | 列表顶部按 全部/HIGH/MEDIUM/LOW 过滤；过滤不改变告警数据与状态 |
| **顶部统计概览** | 告警总数 / 高风险 / 待研判三数字，随筛选与研判/确认实时联动；口径 = 过滤后列表条目数（聚合条目计 1），页脚说明原始 30 条基线 |
| **导出 JSON / Markdown** | review / confirmed 状态告警可下载 `{alert_id}-triage.json|md`（浏览器端生成，零写盘），内容与界面同字段同值 |
| **会话内研判历史** | 研判成功自动追加快照（ID/名称/定性/风险/确认状态）；点击条目回跳详情，零状态迁移 |
| **重复告警聚合** | 6 条 duplicate 折叠到主告警之下（ALT-001←1 / 002←2 / 003←2 / 005←1），列表 24 展示条目 = 20 普通 + 4 聚合；展开可见组内明细并可单独研判；展开态 rerun 持久 |

> 统计口径说明：6 条 duplicate（MEDIUM 4 + LOW 2）折叠后不再按自身 severity 单独占位，
> 因此过滤数字为聚合后口径——HIGH→3 / MEDIUM→13 / LOW→8（原始 30 条分布 17/10 仅存在于未聚合基线）。
> **004 起再叠加智能聚合**：18 个攻击类条目中的 7 条被启发式聚合为 3 组，展示条目 24 → 20
> （MEDIUM→9），详见下方 004 章节。

## 003 ATT&CK 技术映射

在 002 之上把自由文本 `attack_type` 升级为**可复核的标准技术映射**（MITRE ATT&CK），
分析师可据此核对模型判断是否符合安全知识体系（零新增依赖，目录为内置精简静态数据）：

| 能力 | 说明 |
|---|---|
| **映射卡片** | 结果区「攻击类型」下方展示 `技术 ID 徽章 · 战术 · 名称 · 置信度`；点击「技术说明」展开中文说明 + attack.mitre.org 官方链接（单步展开，不增深路径） |
| **场景锚点** | ssh_bruteforce → `T1110` + `T1110.001`（Credential Access）/ anomalous_login → `T1078` + `T1078.001` / port_scan → `T1046`；normal_login、duplicate 不硬映射，显示专用占位说明 |
| **分层校验** | 核心字段（disposition/risk_level 等）严格校验不变；`attack_techniques` 为**宽松可选字段**——缺失/非数组/未知 ID/非法 confidence 一律降级为「未映射」，绝不导致研判失败 |
| **ID 规范化** | `t1110` → `T1110`、`T1110.1` → `T1110.001`、`T 1110` → `T1110`；目录外 ID 过滤该条保留其余（部分映射） |
| **双模式一致** | Mock 按场景固定生成、Real 输出后经同一规范化链，两模式结构/字段/值一致，仅来源标注不同（宪法 III） |
| **导出与历史** | JSON 携带 `attack_techniques` 原字段；Markdown 新增「ATT&CK 技术映射」分区；历史快照同样记录映射（旧结果无字段时兼容为未映射） |

> 置信度（high/medium/low）是**模型对该技术匹配的把握**，与 `risk_level`（处置优先级）语义分离（宪法 II）。

## 004 智能聚合 + 上下文丰富

把「重复告警压缩」从预埋标记升级为**真正的启发式相似度聚合**，并把资产/历史/威胁情报作为
**增强输入喂给 AI**（零新增依赖，数据源为内置精简静态表）：

| 能力 | 说明 |
|---|---|
| **启发式聚合** | 按 `source_ip` + `scenario`（攻击类）+ 60 分钟时间窗动态识别相似告警并聚合；不再依赖预埋 `duplicate_of`。固定样本产生 3 个智能组（`203.0.113.4`+port_scan 3 条 / `.17` / `.38`+anomalous_login 各 2 条），覆盖 7/16 条攻击类告警 |
| **与预埋组并存** | 002 的 `duplicate_of` 聚合保持原样（4 组）；智能组独立构建、互不干扰，同一告警不会双重归属（SG-3） |
| **来源可区分** | 条目文案「智能聚合 · 告警名 · +N 相似」vs「+N 重复」；展开后明细标注「智能聚合（启发式）」+ 聚合依据（同源 IP / 时间窗 / 场景） |
| **不强制合并** | 组内相似告警可单独「查看」并独立研判（展示层语义，不改状态机） |
| **上下文丰富** | 研判前派生 `enrichment`：资产重要性（关键/重要/普通）、历史行为（同来源近 120 分钟告警数）、威胁情报（已知特征或「暂无已知威胁情报」），随告警 JSON 一起喂给 AI |
| **证据更具体** | Mock 模式在证据中固定注入上下文派生条目（如「目标资产为关键业务系统，需优先核查」「该来源近期 2 次触发告警」）；Real 模式由模型引用 enrichment 生成 |
| **导出与历史** | Markdown 新增「上下文丰富」分区；JSON 与历史快照携带 `enrichment`（旧结果无字段时兼容） |

> 统计口径（004 后）：展示条目 30 → **20**（002 预埋聚合 24 → 004 智能聚合再吸收 7 条为 3 组）；
> 高风险 3 / 待研判 20。页脚标注「智能聚合覆盖 7/16 条」。

## 005 人工反馈闭环

分析师可对已完成研判的结果打分，系统据此生成 **Prompt 优化建议**并在会话内一键应用——
演示「评估 → 沉淀 → 优化」完整闭环（零新增依赖，规则化生成、可解释）：

| 能力 | 说明 |
|---|---|
| **反馈入口** | 结果区「🗳️ 研判质量反馈」：三个类型按钮（👍 有用 / 👎 无用 / ⚠️ 误判）+ 可选理由（≤200 字）；仅 `review / confirmed` 且有结果时出现（复用导出出口原则） |
| **追加式记录** | 反馈记录含 `alert_id` / 场景 / 类型 / 理由 / 反馈时间 / AI 建议摘要快照；同一研判重复提交**幂等**（按 `alert_id + triage_time` 判别，重复研判可各记一条） |
| **实时统计** | 有用 / 无用 / 误判 / 反馈率（= 反馈总数 / 已完成研判数）随提交即时更新 |
| **优化建议** | 规则化生成：同场景误判 ≥2 → 专项判别建议（含场景、计数、依据记录）；无用 ≥2 → 输出精简建议；有用 ≥3 → 保持基线建议；未达阈值不生成，无反馈显空状态 |
| **会话级应用** | 点「应用」写入 `optimized_prompt` 会话副本，后续研判 System Prompt 即用副本；界面标注「会话级 Prompt 优化已应用（模拟，不影响磁盘模板）」，可一键「恢复默认 Prompt」，**磁盘 `triage_prompt.txt` 从不被修改**（单测断言） |
| **评估层隔离** | 反馈不触发状态迁移、不改研判结果 / 历史 / 统计口径，也**不写入导出文件与历史快照**（评估数据与交付物分离） |

> 反馈与优化副本均为**会话级**：重启应用即恢复默认（不跨会话持久化）。

## 运行模式

通过环境变量 `AI_PROVIDER` 切换（见 `.env.example`）：

| 模式 | 行为 |
|---|---|
| `mock`（默认，未设置时） | 不发起网络请求，按场景规则生成差异化结果；界面标注「模拟研判」 |
| `real` | 调用真实模型，需配置 `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` |

真实模式失败时按性质分两类处理，**绝不伪装成研判成功**（FR-008）：

| 失败类型 | 行为 |
|---|---|
| **配置缺失**（`real` 但无 Key） | 启动即降级为 Mock，页面顶部显式提示「真实模型配置不可用（原因），已自动降级为模拟研判」，模式胶囊同步为「模拟研判」；补齐环境变量后下一次研判即恢复 |
| **运行期失败**（网络 / 超时 / 返回非法） | 结果区给出分类错误提示（config / network / parse）+ 重试入口；状态置 `failed`，上一轮结论标记「已失效」并指向研判历史快照（不冒充当前结论） |

## 数据说明

- 来源：`scripts/generate_alerts.py` 生成，固定随机种子（42），可复现。
- 30 条告警，五类场景分布：ssh_bruteforce 6 / anomalous_login 5 / port_scan 5 /
  normal_login 8 / duplicate 6。
- IP 使用保留地址 `203.0.113.x` 与模拟内网 `10.x`，不含真实环境信息。
- 重新生成：修改脚本后重跑，`data/alerts.json` 会覆盖更新。

## 研判输出结构（TriageResult）

| 字段 | 取值 |
|---|---|
| disposition | suspicious / benign_likely / insufficient_evidence |
| risk_level | HIGH / MEDIUM / LOW / UNKNOWN |
| attack_type | 攻击类型（未知用「未知」） |
| summary | 结论摘要 |
| evidence | 直接证据列表（只放输入中实际存在的信息） |
| uncertainties | 信息缺口 / 推断（与证据分离） |
| recommendations | 处置建议（以核查、观察、人工审批为主） |
| attack_techniques | **可选**：ATT&CK 映射数组（technique_id / tactic / name / confidence / description），缺失按未映射处理 |
| enrichment | **可选**：上下文快照（asset_importance / historical_activity / threat_intel），缺失按无上下文处理 |

所有字段在渲染前经严格校验（枚举 + 类型 + alert_id 匹配），校验失败按研判失败处理（FR-006）。
`attack_techniques` 例外——它是宽松可选字段：非法条目被过滤/降级，不影响研判结果本身（003 R-301 分层）。

## 告警处理状态机

唯一入口是 `alert_service.transition(current, action)`，非法迁移直接抛 `ValueError`；
界面不得直接改 `states`。

| 当前 | 动作 | 下一状态 | 说明 |
|---|---|---|---|
| pending | start_triage | analyzing | 发起研判 |
| analyzing | triage_success | review | 通过校验，等待人工确认 |
| analyzing | triage_failed | failed | 调用/解析/校验失败 |
| review | confirm | confirmed | 人工确认 |
| review | start_triage | analyzing | 重新研判（新结果覆盖旧结果） |
| confirmed | confirm | confirmed | 幂等，无副作用（FR-007） |
| confirmed | start_triage | analyzing | 已确认后重研：结果回 `review` 需**重新确认**；历史旧快照保留 ✅ |
| failed | start_triage | analyzing | 失败重试（FR-008） |

> 重研不继承确认状态：新结论可能推翻原判断，沿用旧确认等于让未复核的结果自动生效。
> 任何未预期异常都会兜底置 `failed` 并给出提示，不会把状态卡在「研判中」。

## 测试

```bash
python -m pytest -q
# 295 passed（含 AppTest 交互冒烟 25 项）
```

### 浏览器端 e2e（playwright，可选）

覆盖 VS-02/03/04 真实模型链路 + 002 界面回归 + 003 映射分区 + 004 智能聚合/上下文 + 005 反馈入口/空状态
+ VS-05 场景 3 非法返回注入（29 + 可选追加断言）：
真实模型徽标 / 加载态 / 分区结果 / ATT&CK 映射分区 / 上下文丰富区块 / 反馈入口与面板空状态 /
无模拟标注 / 确认闭环 / 列表同步 / 顶部统计三数字 / 聚合徽标 / 筛选器选项 ≥4 /
聚合展开→明细→查看→折叠闭环 / 智能组条目与展开（+来源标注、与预埋组并存）；
可选 MOCK 链路追加「模拟研判」标注 + 映射固定值断言（ssh → T1110/T1110.001/Credential Access、
良性 → 占位说明）；可选 INJECT 链路追加
「非法返回 → parse 错误提示 → 不渲染结果 → 可重试」三项断言（VS-05 场景 3 自动化）。

前置：应用运行中且 `AI_PROVIDER=real`、`.env` 已配置真实模型密钥、本机已装 playwright 运行环境。

```bash
NODE_PATH=$HOME/.workbuddy/binaries/node/workspace/node_modules \
PLAYWRIGHT_BROWSERS_PATH=$HOME/Library/Caches/ms-playwright \
node scripts/e2e/triage_e2e.cjs
# 29/29 全绿（SUMMARY 全 ✓：含 003 映射、004 智能组/上下文、005 反馈入口与空状态、
#         筛选器单击即生效）

# 可选：追加 mock 模式断言（模拟研判标注 + 映射固定值，指向另一个 mock 实例）
MOCK_APP_URL=http://127.0.0.1:8603 \
node scripts/e2e/triage_e2e.cjs
# 32/32 全绿

# 可选：追加 VS-05 场景 3 非法返回注入断言（指向 MOCK_INJECT_INVALID=1 的 mock 实例）
# 启动：AI_PROVIDER=mock MOCK_INJECT_INVALID=1 streamlit run alertcopilot/app.py --server.port 8604
MOCK_APP_URL=http://127.0.0.1:8603 INJECT_APP_URL=http://127.0.0.1:8604 \
node scripts/e2e/triage_e2e.cjs
# 35/35 全绿
```

端口与浏览器路径可通过环境变量 `APP_URL` / `MOCK_APP_URL` / `INJECT_APP_URL` / `CHROME_EXEC` 覆盖；未设置 `CHROME_EXEC` 时脚本会自动从 ms-playwright 缓存探测 chrome-headless-shell，详见脚本头部注释。

## 工程规范与质量门禁

- **提交前**：`python -m pytest -q` 全绿（当前 295）；改了界面再跑一次 `streamlit run` 冒烟。
- **编码规范**：`docs/CODE-STANDARDS.md`，附录 A 是十条一票否决（services 层禁止 import streamlit、
  渲染前必须校验、动态 widget key 必须含唯一序号、组件内禁止内联 hex 等）。
- **Review**：按 `docs/REVIEW-CHECKLIST.md` 走，其中 §9「历史事故回归清单」逐条对照——
  那 6 条都是单测抓不到、点两下才暴露的问题。
- **架构与扩展**：`docs/ARCHITECTURE.md`（加场景 / 加 ATT&CK 技术 / 加反馈规则 / 换供应商分别动哪里）。
- **变更记录**：`CHANGELOG.md`。

## 目录结构

```
alertcopilot/
├── app.py                    # Streamlit 主应用（筛选/列表/详情/研判/确认/导出/历史/映射卡片；聚合结果跨 rerun 缓存）
├── ui_theme.py               # 界面主题层：设计令牌 + Streamlit DOM 覆盖样式 + 队列行色条 CSS 注入
├── services/
│   ├── alert_service.py      # 数据加载校验 + 五态状态机
│   ├── ai_provider.py        # AIProvider 抽象 + RealProvider + MockProvider + 校验器 + 非法注入钩子（VS-05）
│   ├── ai_service.py         # Prompt 组装 + run_triage 编排
│   ├── attack_map.py         # ATT&CK 精简目录 + by_id/suggest_for + 宽松规范化（003）
│   ├── smart_grouping.py     # 启发式相似度聚合 + 条目合并（004）
│   ├── enrichment.py         # 资产重要性/历史行为/威胁情报派生（004）
│   ├── feedback.py           # 反馈记录/统计/优化建议/会话级 Prompt 副本（005）
│   ├── grouping.py           # 聚合/过滤/统计纯函数（build_alert_groups/apply_filter/compute_summary）
│   ├── exports.py            # 导出纯函数（build_export_json / build_export_markdown，零写盘）
│   └── history.py            # 研判历史快照纯函数（record_history_entry / set_history_confirmed）
├── prompts/
│   └── triage_prompt.txt     # 研判 System Prompt（PRD 5.5 模板 + ATT&CK 映射输出指令）
└── data/
    └── alerts.json           # 模拟告警（生成产物）
scripts/generate_alerts.py    # 数据生成脚本
scripts/e2e/triage_e2e.cjs    # playwright 端到端验证（29 主链路 + MOCK/INJECT 可选追加）
tests/                        # pytest 用例（295 个：数据/状态机/AI 校验/聚合/导出历史/ATT&CK/智能聚合/上下文/反馈/渲染转义/AppTest）
specs/001-soc-alert-triage/   # 001 特性文档（spec/plan/research/data-model/contracts/quickstart/tasks/checklists）
specs/002-enhancements/       # 002 特性文档（spec/plan/tasks/quickstart + 001 修订对照）
specs/003-attack-mapping/     # 003 特性文档（spec/research/data-model/contracts/quickstart/tasks/checklists）
specs/004-smart-grouping/     # 004 特性文档（spec/research/data-model/contracts/quickstart/tasks/checklists）
specs/005-feedback-loop/      # 005 特性文档（spec/research/data-model/contracts/quickstart/tasks/checklists）
docs/AlertCopilot_PRD.docx    # 项目必需文档（PRD 原始需求）
docs/ARCHITECTURE.md          # 架构说明：分层/数据流/会话键/不变量/扩展点
docs/CODE-STANDARDS.md        # 代码规范（含一票否决清单）
docs/REVIEW-CHECKLIST.md      # Review 检查清单（含历史事故回归）
docs/DEPLOYMENT.md            # 部署与多用户指南（systemd/Nginx/会话隔离/演进路径）
CHANGELOG.md                  # 版本变更记录
design/                       # 界面设计交付：高保真 HTML 原型 + 设计规范 + 原型构建脚本
.streamlit/config.toml        # Streamlit 基础配置（回环绑定/反代适配/深色主题令牌）
```

## 文档导航

本项目采用 GitHub Spec Kit 规范开发，**特性文档**（spec/plan/tasks 等）按工作流约定存放在 `specs/`，**项目必需文档**（PRD 等）存放在 `docs/`：

| 文档 | 内容 | 适用读者 |
|---|---|---|
| `specs/001-soc-alert-triage/spec.md` | 功能规格：5 用户故事、12 功能需求（FR）、6 验收标准（SC）、8 项边界情况 | 需求/评审 |
| `specs/001-soc-alert-triage/plan.md` | 技术方案 + 宪法合规检查 + 实现/验证状态 | 开发/架构 |
| `specs/001-soc-alert-triage/research.md` | 8 项技术决策（R-01~R-08）及备选方案取舍 | 开发/架构 |
| `specs/001-soc-alert-triage/data-model.md` | 实体字段、校验不变量、五态状态机、偏差清单 | 开发 |
| `specs/001-soc-alert-triage/contracts/alerts-data.md` | `alerts.json` 数据契约与样本分布 | 开发 |
| `specs/001-soc-alert-triage/contracts/ai-provider.md` | AI 适配层接口 + TriageResult Schema + Mock 差异化规则 | 开发 |
| `specs/001-soc-alert-triage/tasks.md` | 22 个实现任务 + 完成状态追溯表 | 项目管理 |
| `specs/001-soc-alert-triage/quickstart.md` | VS-01~VS-07 端到端验证场景与验证记录 | 验收/演示 |
| `specs/001-soc-alert-triage/checklists/requirements.md` | 规格质量自检清单 | 需求/评审 |
| `specs/002-enhancements/spec.md` | 002 功能规格：5 能力（筛选/统计/导出/历史/聚合）+ 12 新 FR + 6 SC | 需求/评审 |
| `specs/002-enhancements/plan.md` | 002 技术方案：纯函数分层 + 展示级聚合 + 零新增依赖 + 宪法修订 | 开发/架构 |
| `specs/002-enhancements/tasks.md` | 002 任务清单：5 Phase / 20 任务 + 完成状态追溯表 | 项目管理 |
| `specs/002-enhancements/quickstart.md` | VS-101~VS-106 端到端验证场景与验证记录 | 验收/演示 |
| `specs/003-attack-mapping/spec.md` | 003 功能规格：ATT&CK 映射（2 用户故事 + 9 FR + 6 SC + 边界情况） | 需求/评审 |
| `specs/003-attack-mapping/research.md` | 003 技术决策 R-301~R-308（分层校验/精简目录/双模式/规范化） | 开发/架构 |
| `specs/003-attack-mapping/data-model.md` | AttackTechnique / AttackMapping / AttackMapIndex 与 TriageResult 可选字段 | 开发 |
| `specs/003-attack-mapping/contracts/` | 目录查询与规范化契约 + 展示/导出/历史契约 | 开发 |
| `specs/003-attack-mapping/quickstart.md` | VS-301~VS-306 端到端验证场景与验证记录 | 验收/演示 |
| `specs/003-attack-mapping/tasks.md` | 003 任务清单：5 Phase / 19 任务（+ 实现期补充项） | 项目管理 |
| `specs/004-smart-grouping/spec.md` | 004 功能规格：2 用户故事 + 9 FR + 6 SC + 边界情况 | 需求/评审 |
| `specs/004-smart-grouping/research.md` | 004 技术决策 R-401~R-408（规则启发式/并存/内置数据源/宽松增强） | 开发/架构 |
| `specs/004-smart-grouping/data-model.md` | SmartGroup / EnrichmentContext / 数据源表 与 TriageResult 可选字段 | 开发 |
| `specs/004-smart-grouping/contracts/` | 智能聚合与上下文派生契约 + 展示/导出/历史契约 | 开发 |
| `specs/004-smart-grouping/quickstart.md` | VS-401~VS-406 端到端验证场景与验证记录 | 验收/演示 |
| `specs/004-smart-grouping/tasks.md` | 004 任务清单：5 Phase / 18 任务（+ 实现期补充项） | 项目管理 |
| `specs/005-feedback-loop/spec.md` | 005 功能规格：2 用户故事 + 9 FR + 6 SC + 边界情况 | 需求/评审 |
| `specs/005-feedback-loop/research.md` | 005 技术决策 R-501~R-508（会话级沉淀/规则化建议/会话副本/宽松增量） | 开发/架构 |
| `specs/005-feedback-loop/data-model.md` | FeedbackRecord / FeedbackSummary / PromptSuggestion / OptimizedPrompt | 开发 |
| `specs/005-feedback-loop/contracts/` | 反馈记录/统计/建议契约 + 展示/应用契约 | 开发 |
| `specs/005-feedback-loop/quickstart.md` | VS-501~VS-506 端到端验证场景与验证记录 | 验收/演示 |
| `specs/005-feedback-loop/tasks.md` | 005 任务清单：5 Phase / 19 任务（+ 实现期补充项） | 项目管理 |
| `docs/AlertCopilot_PRD.docx` | PRD 原始需求输入 | 需求 |
| `docs/DEPLOYMENT.md` | 部署与多用户指南：局域网/systemd/Nginx 反代/会话隔离/演进路径 | 运维/部署 |
| `docs/ARCHITECTURE.md` | 分层与模块职责、三条数据流、会话键、不变量、扩展点 | 开发/架构 |
| `docs/CODE-STANDARDS.md` | 编码规范：分层/命名/类型/异常/Streamlit 专项/AI 合规/测试/提交 + 十条一票否决 | 开发/评审 |
| `docs/REVIEW-CHECKLIST.md` | Review 清单：改动类型路由表、分区检查项、历史事故回归、结论模板 | 开发/评审 |
| `CHANGELOG.md` | 版本变更记录：001~005 交付、界面迭代、2026-12-02 审查修复 | 全员 |

另见 `docs/AlertCopilot_PRD.docx`（PRD 原始需求输入）。

## 开发过程说明

- **开发模式**：GitHub Spec Kit（specify → plan → tasks → implement 四阶段，每阶段一次提交）。
- **AI 编程工具使用记录**：本项目由 WorkBuddy（CodeBuddy）智能体在人类监督下实现——
  规划（spec/plan/tasks）与代码实现（services / app / tests）均由 AI 辅助完成，
  人类负责需求定义（PRD）、关键决策确认（技术栈 / 数据契约 / 002 范围）与最终验收。
- **实际投入时间**：共约 9 小时，按 PRD 11.2 拆分如下：
  - 需求与方案确认：约 80 分钟（范围锁定、PRD 基线、001~005 spec 与方案文档）
  - 模拟数据准备：约 20 分钟（字段设计、`generate_alerts.py` 生成与校验）
  - 核心产品开发：约 385 分钟（001 闭环约 150 + 002 筛选/统计/导出/历史/聚合约 90
    + 003 ATT&CK 映射约 60 + 004 智能聚合/上下文约 40 + 005 反馈闭环约 45）
  - 测试与优化：约 80 分钟（pytest 295 用例、playwright e2e 29~35 项、真实模型链路验证、关键 bug 修复）
  - 整理交付说明：约 30 分钟（README、验证记录表、文档核对回改）
  > 注：001 文档 + 实现约 4 小时，002 增量约 2 小时，003 增量约 1 小时，004 增量约 1 小时，
  > 005 增量约 1 小时；上表为按活动类别的大致归并。
- **未完成项**：
  1. VS-05 场景 3「非法返回注入」的浏览器端自动化已补齐（`INJECT_APP_URL` 链路，单测 + e2e 双覆盖）；
     002 聚合展开链路已补齐浏览器端 e2e（展开→明细→查看→折叠 6 项断言，本文件 §测试），
     AppTest 冒烟（`tests/test_app_smoke.py`）与浏览器 e2e 双覆盖。
  2. 部署/多用户场景已落地指南与基础配置（`docs/DEPLOYMENT.md` + `.streamlit/config.toml`）：
     会话级多用户隔离开箱即用；账号体系/跨会话共享历史为演进路径（§5.3），MVP 不涉及。
- **已知缺陷修复**（2026-12-01 e2e 捕获）：告警列表 radio 的 option label 曾依赖动态 `states` 并含富文本
  （`**`/`<span>`），研判/确认后 states 变化导致 widget 被识别为新组件 → DOM 选中态丢失、
  后续 rerun 把完整富文本 label 污染为 option value → 确认后详情区丢失当前告警。
  已修复：radio label 静态化（稳定标识「告警名 · ID」），状态行独立渲染在列表上方（`tests/test_app_smoke.py` 同步断言）。
  教训：**Streamlit widget 的 `format_func` 返回内容必须稳定且为纯文本**，动态状态/富文本应渲染在 widget 之外。
- **已知缺陷修复**（2026-12-01 003 冒烟截图捕获）：告警列表的状态行含 `<span>` 着色但 `st.markdown` 未开
  `unsafe_allow_html=True`，导致标签按字面文本显示（`风险 <span style='color:#f57c00'>MEDIUM</span>`）。
  已修复（`app.py` status_rows 渲染补 `unsafe_allow_html=True`），e2e「状态 已确认」断言回归通过。
- **真实模型接入**（2026-12-01 已验证）：配置 `.env` 中 `AI_PROVIDER=real` + `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`
  即可切换真实研判（OpenAI 兼容 `/chat/completions`，`response_format=json_object`）。
  已实测 ssh_bruteforce → suspicious/HIGH·MEDIUM、normal_login → benign_likely/LOW、
  anomalous_login/port_scan → suspicious/MEDIUM，证据/缺口/建议分区丰富；
  003 已实测真实模型按 Prompt 输出 `attack_techniques`（ALT-003 → `T1110.001` / Credential Access / high），
  经规范化后与 mock 展示结构一致；
  配置缺失/网络失败/返回非法时界面分类提示（FR-008），无密钥时自动回落 mock 并标注「模拟研判」。

## 许可

MIT — 见 [LICENSE](LICENSE)。仓库内告警数据均为模拟生成，不含任何真实环境信息。
