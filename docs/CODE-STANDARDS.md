# AlertCopilot 代码规范

**Version**: 1.0.0 | **生效日期**: 2026-12-02 | **基线**: `main@3a0a3b1`
**上位文档**: `.specify/memory/constitution.md` v1.1.0（冲突时以宪法为准）

本规范只写「本仓库已经形成、且值得继续遵守」的约定，以及「已经踩过坑、必须写死」的禁令。
不写通用编程常识，不写无法验证的口号。

---

## 0. 怎么用这份文档

| 角色 | 用法 |
|---|---|
| 写代码的人 | 提交前自查第 4/6/9 节（类型、Streamlit、测试） |
| Review 的人 | 配合 `docs/REVIEW-CHECKLIST.md` 逐项过 |
| 改规范的人 | 必须有真实事故或重复争论作为依据，并在文末「变更记录」留痕 |

**唯一硬性原则**：规范与宪法冲突 → 宪法赢；规范与 `specs/*/contracts/` 冲突 → 契约赢，然后回头改规范。

---

## 1. 分层与依赖方向

```
app.py / ui_theme.py          ← 展示层：唯一允许 import streamlit 的地方
        ↓
services/*.py                 ← 业务层：纯函数优先，禁止 import streamlit
        ↓
services/ai_provider.py       ← AI 适配层：Protocol + Real/Mock 双实现
        ↓
data/alerts.json、prompts/    ← 数据层：只读，不写盘
```

| 规则 | 说明 |
|---|---|
| 🔴 **services 层 MUST NOT import streamlit** | 当前 11 个 service 模块均无 streamlit 依赖（已核验）。这是单测能跑快、逻辑能复用的前提。 |
| 🔴 **services 层 MUST NOT 写盘** | 导出由 `st.download_button` 浏览器端完成；`feedback` 只返回字符串不改 `triage_prompt.txt`（F-8）。 |
| 🔴 **业务逻辑不得写在 app.py 的 if/else 里** | app.py 只做「取数据 → 调 service → 渲染」。判断规则出现在 `if` 里超过 3 行，就该下沉为 service 函数并补单测。 |
| 🟡 **app.py 单文件不超过 ~1100 行** | 当前 1084 行，已接近上限。新增界面区块优先抽到独立渲染函数或 `ui_theme`，不要继续线性堆叠。 |
| 🟡 **跨层传递用 dict（契约结构），不传 Streamlit 对象** | service 函数签名中出现 `st.`、`DeltaGenerator` 之类即视为越界。 |

**依赖注入而非全局读取**：`run_triage(alert, provider, all_alerts=None)` 由 app 层构造 provider
与会话级 Prompt 副本后传入，`ai_service` 保持无状态。新增「会话级配置」时沿用这个模式，
**不要让 service 层自己去读 `st.session_state`**。

---

## 2. 模块与函数契约

每个 service 模块的文件头 docstring 固定三段（现有模块已统一，照抄结构）：

```python
"""一句话职责（来源编号：spec/contracts）。

对外 API：
- func_name(args) -> 返回类型    说明

约束（spec 编号）：
- MUST / MUST NOT 条目
"""
```

- 🔴 新增**对外函数**必须进「对外 API」清单，否则视为隐藏接口。
- 🟡 私有辅助函数用 `_` 前缀，不写进 API 清单。
- 🟡 docstring 里引用契约时写**文件路径 + 章节号**（`contracts/feedback-record-stats.md §2`），
  便于 review 时核对；只写「按需求」等于没写。

**纯函数优先**：入参决定输出，不读全局、不读环境变量、不读时钟。
时钟依赖目前只有 `feedback.record_feedback` 的 `feedback_time`（已在 docstring 声明为例外）；
新增时间/随机依赖时，优先把值作为参数传入，测试再固定它。

**追加式而非原地修改**：`record_feedback` 返回 `[*existing, entry]` 新列表，`apply_filter` 返回新列表。
沿用此约定，避免调用方持有的引用被悄悄改掉。

---

## 3. 命名

| 对象 | 规则 | 现有示例 |
|---|---|---|
| 模块 | `snake_case`，名词或动名词 | `smart_grouping.py`、`enrichment.py` |
| 函数 | 动词开头，表达「做什么」 | `build_alert_groups` / `run_triage` / `validate_triage_result` / `normalize_techniques` / `summarize_feedback` |
| 常量 | `UPPER_SNAKE` + `Final` 注解，集中在模块顶部 | `VALID_DISPOSITIONS`、`MAX_REASON_LEN`、`QUEUE_PANE_HEIGHT` |
| 私有 | `_` 前缀 | `_strip_json_fence`、`_record_ref` |
| 中文展示文案 | 统一放 `*_LABELS` 映射，不散落在渲染代码里 | `STATUS_LABELS`、`FEEDBACK_LABELS`、`DISPOSITION_LABELS`、`FILTER_LABELS` |
| session_state 键 | `snake_case`，与常量/含义同名 | `feedback_records`、`optimized_prompt`、`expanded_smart_groups` |
| 布尔 | `is_/has_/can_/should_` 前缀 | `has_result`、`is_mock` |

🟡 **禁止用中文拼音或缩写命名**（`gaojing`、`tj_res`）。
🟡 **同义不同名视为缺陷**：同一概念在界面、导出、契约里必须用同一个 key 与同一个中文标签。
置信度展示名 `CONFIDENCE_LABELS` 2026-12-02 已合并到 `attack_map.py` 单一来源
（app / exports 均 import，`test_confidence_labels_single_source` 用 `is` 断言防再分叉）。

---

## 4. 类型与格式

| 规则 | 级别 | 说明 |
|---|---|---|
| `from __future__ import annotations` 置于每个模块首个 import 前 | 🔴 | 全仓库已 100% 遵守（含 tests / scripts），新文件必须跟上 |
| 公开函数标注全部参数与返回类型 | 🔴 | `def summarize_feedback(records: list[dict], triaged_count: int) -> dict:` |
| 用内置泛型，不 import `typing.List/Dict` | 🟡 | `list[dict]`、`dict[str, str]`、`tuple` |
| 适配层用 `Protocol` 而非 ABC | 🟡 | `AIProvider(Protocol)` 已定，不要改成继承式接口 |
| 类型表达「可为空」要显式 | 🟡 | `str \| None`，不要靠 docstring 补充 |
| 行宽 100 字符（新代码） | 🟡 | 现存 `attack_map.py` 有 158 字符长行（静态映射表），**已豁免**；不得新增超宽行 |
| 4 空格缩进 / 双引号 / 多行结构带尾随逗号 | 🟡 | 与现有代码一致 |
| 格式化工具 | 💭 | 尚未接入 ruff/black（仓库无 `pyproject.toml`）。建议见第 12 节，接入前靠人工。 |

---

## 5. 异常与降级

**分层异常，界面兜底**：

| 层 | 抛什么 | 谁接 |
|---|---|---|
| 数据加载 | `AlertDataError` | app.py 统一 `st.error` + 停止渲染 |
| AI 调用/解析 | `AIError(kind="config"/"network"/"parse")`、`AIValidationError` | app.py 分类提示 + 重试入口 |
| 枚举非法 | `ValueError`（附合法值列表） | service 直接抛出，不吞 |
| 脏数据（历史/反馈条目） | 跳过，不抛 | 宽松读取 |

```python
# 好：错误消息带合法取值，调用方能直接展示
raise ValueError("非法反馈类型: {}（合法: {}）".format(feedback_type, ", ".join(FEEDBACK_TYPES)))

# 坏：静默吞掉，界面显示"成功"
try:
    result = provider.triage(alert)
except Exception:
    result = {}
```

- 🔴 **禁止裸 `except:`**（当前为 0 处，保持）。禁止 `except Exception: pass`。
- 🔴 **禁止静默降级**：真实调用失败不得伪装成 Mock 成功（宪法 IV）。
- 🟡 **严格/宽松分层**是本项目反复用到的模式，新增解析逻辑照此办理：
  - **核心字段严格**：`disposition`、`risk_level` 非法 → 直接判研判失败；
  - **附挂字段宽松**：`attack_techniques` 非法条目丢弃、缺失补默认值，不拖垮整条结果。
- 🟡 捕获后必须做三件事之一：转译成领域异常、记入界面可见提示、或明确注释为何可忽略。

---

## 6. Streamlit 专项（本项目事故高发区）

这一节每条都对应真实故障，不是理论。

### 6.1 Widget key

```python
# 🔴 动态列表：key 必须含唯一序号或唯一 ID
key="history_{}_{}".format(idx, alert_id)   # 曾用 history_{alert_id}，重复研判同告警即 DuplicateWidgetID 崩溃
key="fb_{}_{}".format(alert_id, triage_time)
key="export_json_{}".format(alert_id)

# 🟡 固定区块：用语义化常量 key
key="severity_filter" / "theme_toggle" / "queue_pane"
```

规则：`for` 循环里创建的 widget，key **必须**由「循环索引 + 业务 ID」或「业务 ID + 时间戳」组成。
仅靠业务 ID 会在同一实体多次操作时撞车。

### 6.2 label 必须稳定

🔴 **不得为了样式而改 `st.radio` / `st.selectbox` 的 label 文本**。
曾用改 label 前缀的方式注入风险色块，导致 Streamlit 把控件识别为新组件、选中态丢失。
颜色/图标走 CSS 注入与容器 `:has()` 选择器，label 只放业务文本。

同理，筛选器**不要传随值变化的 `index=`** ——会话状态与控件状态会互相拉扯（`3a0a3b1` 修复的正是这个）。

### 6.3 HTML 与转义

```python
# 🔴 带 HTML 的 markdown 必须显式开启，且所有外部字符串必须 escape
st.markdown(
    '<span style="color:{}">{}</span>'.format(color, html.escape(alert_name)),
    unsafe_allow_html=True,
)
```

- 忘记 `unsafe_allow_html=True` → 标签按字面文本显示（002 遗留 bug）。
- 忘记 `html.escape` → 告警名/理由里的 `<` 破坏布局，属于注入面。当前 app.py 有 16 处 escape，新增保持。
- 可注入的**只有**来自 `ui_theme` 的颜色常量，不得把用户输入拼进 `style`。

### 6.4 主题与颜色

🔴 颜色**只经 CSS 变量**（`var(--high)` / `var(--med)` / `var(--low)`）或 `ui_theme.RISK_COLORS`，
**禁止在组件里内联 hex**。否则浅色主题下对比度失效（明暗双主题是同一套组件 + 两套变量）。
面板底色、边框、文字色同理，走 `_TOKENS` / `_LIGHT`。

### 6.5 缓存

```python
@st.cache_data(show_spinner=False)
def _cached_groups(alerts: tuple) -> tuple: ...
```

- 🟡 只缓存**纯派生**计算（分组、聚合），不缓存含副作用的逻辑。
- 🟡 入参必须可哈希 → 列表先转 `tuple`。
- 🔴 缓存键必须基于**内容**而非可变引用；不要在缓存函数里读 `session_state`。

### 6.6 状态机

🔴 告警状态只能经 `alert_service.transition()` 变更。
界面代码 MUST NOT 直接写 `st.session_state.states[id] = CONFIRMED`。
反馈、历史、导出均为**只读侧枝**：不得回流改状态、改结果、改统计口径（F-3 / R-507）。

### 6.7 状态与展示的一致性（2026-12-02 补，源自 Y1~Y6）

这四条都是「界面看起来对、实际在撒谎」的类型，比崩溃更难发现。

| 规则 | 反面案例 |
|---|---|
| 🔴 **取消类状态必须能自愈**：任何失败/异常后都要有可点的重试入口，不得把状态停在一个按钮被 disable 的死角 | 异常未被 `except` 覆盖 → 永久停在「研判中…」，只能刷新页面（Y3） |
| 🔴 **错误信息按实体隔离**：按 `alert_id` 存放，不用全局单槽 | A 告警的失败提示显示在 B 告警上（Y1） |
| 🔴 **结果渲染必须与状态门控同源**：`failed` 时不展示上一次的结果，导出/反馈也不展示 | 错误提示与旧结论同屏，导出按钮却消失（Y2） |
| 🔴 **改 widget 会话值只能走 `on_click` 回调**：在 `if st.button(...)` 分支里赋值会抛 `StreamlitAPIException` | 选中态双源、详情与高亮不一致（Y4） |

另：**模型文本经 `st.markdown` 前必须过 `ui_theme.safe_inline_markdown()`**（剥链接/图片 + 转义 HTML）。
`st.markdown` 会解析 `![](url)` 并让浏览器主动加载外部图片——模型输出属不可信输入（Y5）。

---

## 7. AI 输出与安全合规

**渲染前必须走完三步**：`validate_triage_result()` → `normalize_techniques()` → 渲染。

- 🔴 **禁止直接渲染模型返回文本**。枚举值必须校验，字段必须齐备，否则按研判失败处理。
- 🔴 **Mock 必须标注**：`provider.mode == "mock"` 时界面显示「模拟研判」，数据区显示「模拟数据」（宪法 III）。
- 🔴 **密钥只从环境变量读**，不得硬编码、不得写入日志或导出文件；`.env` 已在 `.gitignore`。
- 🟡 **Prompt 与代码分离**：System Prompt 在 `alertcopilot/prompts/triage_prompt.txt`，
  会话级优化只在内存副本上追加，磁盘模板不变。新增模型字段时，**同步改 prompt 的 Schema 说明**——
  否则真实模式永远拿不到该字段（003 的 `attack_techniques` 就漏过一次）。
- 🟡 不得把真实企业日志/个人敏感信息拼进请求；示例 IP 只用 `203.0.113.x` 与 `10.x`。

---

## 8. 数据契约与文档同步

| 规则 | 级别 |
|---|---|
| `specs/*/contracts/` 是字段与行为的唯一真相 | 🔴 |
| 实现与契约不一致 → **先改契约再改代码**，提交信息注明 | 🔴 |
| 统计锚点数字变更（30/24/20 条、用例总数、分组数）必须同步 README + spec + 测试 | 🔴 |
| 契约里的示例若写错（如某个组 master 告警 ID），发现即回改，不要「代码跟着错的契约写」 | 🟡 |
| 新增 session_state 键要记入 spec 的 data-model | 🟡 |

现状提醒：README 写「295 个用例」，003/004/005 的 spec 各自记录了当时的数字。**改测试数量就顺手改 README**，
这是本项目最容易过期的一句话。

---

## 9. 测试规范

**分层策略**：纯函数用普通单测打满边界；界面用 AppTest 冒烟；真实模型链路只做人工/e2e 冒烟。

```python
# 🔴 命名：test_<被测行为>_<条件>_<预期>
def test_record_feedback_duplicate_triage_time_returns_same_list(): ...
def test_summarize_feedback_zero_triaged_count_returns_zero_rate(): ...
```

| 规则 | 级别 | 说明 |
|---|---|---|
| 新增 service 函数必须有单测 | 🔴 | 至少要覆盖：正常路径 + 空输入 + 非法输入 |
| 边界必测 | 🔴 | 空列表、脏条目（非 dict）、非法枚举、零除、超长截断、重复提交幂等 |
| AppTest 内强制 `AI_PROVIDER=mock` | 🔴 | `monkeypatch.setenv("AI_PROVIDER", "mock")`；否则 `.env` 为 real 时会真调模型，慢且不稳定 |
| AppTest 断言按 **label 过滤** `st.metric` | 🔴 | 新增 metric 会让「按位置/精确相等」的断言集体失败（005 踩过） |
| 折叠的 expander 内容取不到文本 | 🟡 | 空状态断言改用 expander 标题文本 |
| `st.caption` 不进 `at.markdown` | 🟡 | 需要单独收集 `at.caption` |
| 测试不得依赖网络、时钟、执行顺序 | 🔴 | 时钟一律显式传参或固定字符串 |
| 临时文件走 `tests/conftest.py` 的 `tmp_path` | 🟡 | 系统 `/var/folders` 在沙箱内会 EEXIST |
| 覆盖率不是目标 | 💭 | 目标是「关键路径 + 已知事故路径」都有断言；不为凑数写 `assert True` |

**回归测试的触发条件**：任何 🔴 级 review 问题修完后，若该路径此前无测试，**必须补一条**；
提交信息里写清「补测试 X」。

---

## 10. 提交与流程

```
<type>(<scope>): <中文简述>

type: feat | fix | docs | test | refactor | chore | style
scope: ui | grouping | provider | feedback | export | history | spec | design
```

- 🔴 一个 Spec Kit 阶段一次提交（spec / plan / tasks / implement 分开），提交信息含任务号（`T501`）。
- 🔴 未验证的功能不提交；提交前至少过 `pytest -q` 与一次 `streamlit run` 冒烟。
- 🟡 实现偏离上游文档时，同一提交内附文档回改，并在正文说明偏离原因。
- 🟡 修复类提交描述**现象 + 根因**，不只写「修复 bug」：

```
fix(ui): 筛选器单击即生效（去掉随值变化的 index 参数）

现象：选择 HIGH 后需点两次才切换。
根因：index 由 session_state 推导，与控件自身状态互相覆盖。
```

---

## 11. 依赖与复杂度

- 🔴 **零新增依赖是默认答案**。当前仅 `streamlit` + `pytest`，AI 调用用标准库 `urllib`。
- 🔴 引入任何新依赖必须在 plan 写 Rationale（宪法 Governance）：解决什么问题、为何标准库不行、体积/维护成本。
- 🟡 不引入 ORM、状态管理库、UI 组件库；不做「为将来可能的需求」的抽象。
- 🟡 单个函数超过 ~60 行考虑拆分；单个模块超过 ~500 行考虑按职责拆分（`ai_provider.py` 519 行已到边界）。

---

## 12. 可执行门禁（建议落地，当前未接入）

现状：无 `pyproject.toml`、无 pre-commit、无 CI。规范目前**完全靠人工 Review 执行**。
若要上工具，建议最小配置（先只约束**新增/改动行**，避免一次性重排整个仓库）：

```toml
# pyproject.toml（建议）
[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]      # B 抓裸 except / 可变默认参数，SIM 抓冗余分支
ignore = ["E501"]                                # 行宽交由 formatter，现存长行不阻塞

[tool.ruff.lint.per-file-ignores]
"tests/*" = ["B011"]                             # 允许 assert False 风格断言
```

```yaml
# .pre-commit-config.yaml（建议）
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.8.4
    hooks:
      - id: ruff          # 只检查，不自动 fix，避免顺手改到无关代码
      - id: ruff-format
```

额外建议两条自定义检查（可用简单脚本或 review 人肉）：

1. `grep -rn "import streamlit" alertcopilot/services/` 必须为空；
2. `grep -rn "unsafe_allow_html=True" alertcopilot/` 的每一处，同一调用里必须出现 `html.escape` 或 `ui_theme` 常量。

---

## 附录 A：禁止清单（Review 一票否决）

1. services 层 import streamlit 或直接读 `session_state`。
2. 裸 `except:` / `except Exception: pass` / 静默把失败当成功。
3. 直接渲染未校验的模型输出。
4. 硬编码密钥、把 `.env` 提交、把敏感日志拼进 Prompt。
5. 动态列表 widget key 不含唯一序号/ID。
6. 为样式修改 Streamlit 控件 label，或给筛选器传随值变化的 `index`。
7. 组件内联 hex 颜色（破坏浅色主题对比度）。
8. 未 `html.escape` 就把外部字符串拼进 `unsafe_allow_html` 的 HTML。
9. 在界面层直接改 `states[...]` 绕过 `transition()`。
10. 引入新依赖而没有 Rationale。

---

## 变更记录

| 版本 | 日期 | 变更 | 依据 |
|---|---|---|---|
| 1.0.0 | 2026-12-02 | 首版：分层/命名/类型/异常/Streamlit/AI 合规/测试/提交/门禁 | 宪法 v1.1.0 + `main@3a0a3b1` 实况核验 + 001~005 已发生故障复盘 |
