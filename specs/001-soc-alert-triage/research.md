# Research: SOC 告警 AI 智能研判（AlertCopilot MVP）

Phase 0 输出：resolve 技术决策。每条含 Decision / Rationale / Alternatives considered。

## R-01 界面框架：Streamlit

- **Decision**: 使用 Streamlit 构建单页交互界面。
- **Rationale**: PRD 已锁定建议技术方案（Python + Streamlit）；单文件即可承载列表/详情/按钮/状态，4 小时预算内交付速度最快；本地 `streamlit run` 即可演示，无需前端构建链。
- **Alternatives considered**: Gradio（同为 Python 快速原型，但对「多区域分区展示 + 按钮状态机」的编排不如 Streamlit 直白）；纯 Flask + 手写 HTML/JS（可控性强但开发量远超预算）；React SPA（对单用户本地 demo 过度设计）。

## R-02 AI 调用方式：标准库 urllib.request + OpenAI 兼容接口

- **Decision**: AI 适配层用标准库 `urllib.request` 发起 HTTP POST，目标为 OpenAI 兼容的 `/chat/completions` 接口；`response_format: json_object`（如供应商支持）作为首选，不强制。
- **Rationale**: 避免引入 `openai`/`requests` 等依赖（沙箱/目标环境可能无网络安装条件），且 OpenAI 兼容接口是各厂商事实标准，适配层接口化后换供应商只需改 base_url/model/key。`AI_PROVIDER=real|mock` 环境变量切换，未配置真实服务时自动回退 Mock 并在界面标注「模拟研判」。
- **Alternatives considered**: 官方 openai SDK（更省事但多一个依赖 + 供应商锁定）；直接调 DeepSeek/腾讯混元专属 SDK（绑定具体厂商，违背宪法「供应商不锁定」）。

## R-03 结果校验：独立 Validator，严格枚举

- **Decision**: TriageResult 校验器独立成模块（services/ai_provider.py 内 `validate_triage_result`），校验：顶层字段齐全、disposition ∈ {suspicious, benign_likely, insufficient_evidence}、risk_level ∈ {HIGH, MEDIUM, LOW, UNKNOWN}、列表字段为 list[str]；任一不满足 → 判定研判失败。
- **Rationale**: PRD 5.3/5.6 明确「校验字段与枚举后再渲染，异常输出视为失败」；宪法 II 要求后端校验后才渲染。独立校验器使「枚举值非法按失败处理」可单测。
- **Alternatives considered**: 仅提示词约束模型输出（不可靠）；pydantic 模型校验（多一个依赖，收益有限，标准库 dict 校验足够）。

## R-04 状态管理：Streamlit session_state + 单例状态服务

- **Decision**: 告警处理状态与研判结果存放于 `st.session_state`（键：`alerts_state`、`triage_results`、`pending_alert_id`），由 `services/alert_service.py` 暴露纯函数式状态转换（`transition(current, action) -> next`），界面层负责读写 session_state。
- **Rationale**: 本地单会话演示无需数据库；状态机（待研判 → 分析中 → 待人工确认 → 已确认 / 分析失败）作为纯函数可单测，避免 Streamlit 重渲染导致的隐式状态丢失。
- **Alternatives considered**: SQLite/JSON 文件持久化（超出范围，宪法最小闭环优先）；全局变量（Streamlit 多会话会串，session_state 是官方正确姿势）。

## R-05 数据方案：脚本生成固定 JSON 样本并入库

- **Decision**: `scripts/generate_alerts.py` 生成 `data/alerts.json`（30 条，覆盖 SSH 暴力破解 6 / 异常登录 5 / 端口扫描 5 / 正常登录 8 / 重复相似告警 6；IP 使用文档保留地址 203.0.113.x 与模拟内网 10.x）。生成产物提交入库，保证演示可复现、样本固定。
- **Rationale**: PRD 6.1 建议 20–30 条固定样本；「脚本生成 + 产物入库」兼顾「说明生成方式」与「演示稳定性」（宪法 IV）；无需在运行时重新生成。
- **Alternatives considered**: 手写 JSON（30 条手写易错且无法说明生成规则）；运行时随机生成（演示不可复现，违反宪法 IV）。
- **落地注记（2026-12-01）**: 实际生成 30 条、alert_id 唯一、scenario/severity 分布与契约一致（见 data-model §1.1 与 contracts/alerts-data.md 样本分布）。

## R-06 测试策略：pytest 轻量单测 + 手动冒烟

- **Decision**: pytest 单测覆盖：告警数据加载与字段校验、状态机合法/非法流转、TriageResult 校验器（含枚举非法、缺字段）、MockProvider 输出格式。界面交互以 manual smoke（快速启动脚本 + 关键路径手点）验证。
- **Rationale**: 240 分钟预算下 UI 自动化测试（playwright 等）成本过高；核心风险集中在「数据正确性、状态流转、结果校验」三块，单测覆盖性价比最高。
- **Alternatives considered**: 完整 E2E（超预算）；不测试（违反质量门禁，不可接受）。
- **落地注记（2026-12-01）**: 单测最终 42 个全绿（tests/）；真实模型接入后，关键链路（加载态、分区结果、无「模拟研判」标注、确认后列表状态同步）另用 playwright 浏览器 e2e 验证通过（8/8），详见 quickstart.md 验证记录。

## R-07 错误处理边界

- **Decision**: 错误分三类给提示：配置缺失（未设 API Key/Base URL →「未配置 AI 服务，已切换模拟研判模式」）；网络/超时（urllib 异常 → 明确提示 + 重试按钮）；解析/校验失败（非法 JSON 或枚举 → 研判失败 + 重试）。超时 30 秒。
- **Rationale**: PRD 8.1 与宪法 III/IV 要求「失败可感知、不伪装成功、可重试」；三类划分让用户能区分「是配置问题还是模型问题还是输出问题」。
- **Alternatives considered**: 全部归一化为「研判失败」（信息量不足，无法指导重试方向）；静默回退 Mock（违反宪法 III 必须标注）。

## R-08 样本差异化策略

- **Decision**: 生成脚本内置四类样本模板，每类携带「预期研判关注点」注释；真实模型模式下不写死结果，仅保证输入特征区分明显（如 SSH 暴力破解有高失败次数 + 短时间窗；正常登录为已知用户/设备）；Mock 模式下结果按模板 + 输入特征生成，保证四类结果差异可见。
- **Rationale**: 满足 SC-005（可疑 vs 正常/证据不足的输出差异）；Mock 结果与输入特征联动，演示更真实，且不冒充真实模型（界面标注）。
- **Alternatives considered**: Mock 结果完全随机（无法保证差异演示）；Mock 结果与输入完全无关（说服力差）。
