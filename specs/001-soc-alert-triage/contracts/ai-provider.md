# Contract: AI 适配层接口 + 研判结果 Schema

**属于**: specs/001-soc-alert-triage/contracts/ | **关联**: [data-model.md](../data-model.md) §1.2

本契约钉死 AI 适配层的对外接口与研判结果结构，实现阶段（`services/ai_provider.py` + `services/ai_service.py`）必须遵守。供应商与模型型号不锁定（宪法技术栈约束）。

## 1. AIProvider 接口

```python
class AIProvider(Protocol):
    mode: str  # "real" | "mock"

    def triage(self, alert: dict) -> dict:
        """输入：Alert 字典（含 alert_id/alert_name/event_time/source_ip/
        target_ip/asset_name/rule_name/original_severity/raw_log/context/scenario）
        返回：符合 TriageResult schema 的 dict
        异常：AIError（配置缺失/网络/超时/解析失败统一归类，携带 message）
        """
```

- `RealProvider`：环境变量 `LLM_API_KEY`（必需）、`LLM_BASE_URL`（默认 OpenAI 兼容端点）、`LLM_MODEL`（默认由供应商决定）、`LLM_TIMEOUT_SECONDS`（默认 30）。用标准库 urllib.request POST `/chat/completions`。
- `MockProvider`：根据输入 `scenario` + `context` 特征生成四类差异化结果（见下方 §4），**不发起网络请求**，界面必须标注「模拟研判」（FR-010）。

## 2. 工厂与模式切换

```python
def create_provider() -> AIProvider:
    """AI_PROVIDER=real → RealProvider（未配置 API Key 时抛 AIError 配置类错误，界面提示并建议切换 mock）
    AI_PROVIDER=mock / 未设置 → MockProvider"""
```

宪法 III 落点：`provider_mode` 注入 session_state，界面据此显示「真实模型研判」或「模拟研判」徽标。

## 3. TriageResult Schema（校验器 `validate_triage_result(raw: dict) -> dict`）

| 字段 | 类型 | 必填 | 校验 |
|---|---|---|---|
| alert_id | string | ✅ | 等于触发 alert_id（I-3） |
| disposition | string | ✅ | ∈ {suspicious, benign_likely, insufficient_evidence} |
| risk_level | string | ✅ | ∈ {HIGH, MEDIUM, LOW, UNKNOWN} |
| attack_type | string | ✅ | 非空（未知用 `"未知"`） |
| summary | string | ✅ | 非空 |
| evidence | list[str] | ✅ | 键存在，元素非空字符串 |
| uncertainties | list[str] | ✅ | 键存在，元素非空字符串（可空数组） |
| recommendations | list[str] | ✅ | 键存在，元素非空字符串（可空数组） |

- 顶层必须是 dict；缺任一必填字段 / 枚举非法 / 列表元素类型错 → `raise AIValidationError`（视为研判失败，FR-006）。
- 校验通过后返回原 dict（含 alert_id 回填，防止模型伪造）。

## 4. MockProvider 差异化输出规则

| 输入特征（scenario / context） | disposition | risk_level | 要点 |
|---|---|---|---|
| ssh_bruteforce 且 failed_count ≥ 10 | suspicious | HIGH | evidence=失败次数/时间窗；recommendations 含「核查是否有成功登录」 |
| ssh_bruteforce 且 failed_count < 10 | suspicious | MEDIUM | 同上，降级 |
| anomalous_login | suspicious | MEDIUM | evidence=登录地点/设备不一致；缺口=无历史基线 |
| port_scan | suspicious | MEDIUM | evidence=扫描端口范围；缺口=无目标资产清单 |
| normal_login | benign_likely | LOW | evidence=已知用户/设备；明确避免误判说明 |
| duplicate | insufficient_evidence | LOW | 说明信息不足以独立定性，建议聚合参考 |
| raw_log 缺失（人工构造） | insufficient_evidence | UNKNOWN | evidence 为空；uncertainties 列出缺失项（FR-011/SC-005） |

## 5. Prompt 组装（services/ai_service.py）

- 读取 `prompts/triage_prompt.txt` 为 System Prompt（PRD 5.5 模板），User 消息为结构化 JSON（Alert 必填字段 + context）。
- 请求体：`{"model": LLM_MODEL, "messages": [...], "temperature": 0.2, "response_format": {"type": "json_object"}}`（供应商不支持 `response_format` 时由适配层容错：解析时剥离 Markdown 代码块）。
- 输出解析：优先按 `choices[0].message.content` 取 JSON；失败则尝试剥离 ```json 围栏；仍失败 → `AIError("返回内容无法解析为 JSON")`。

## 6. 错误分类（FR-008）

| 情形 | 异常 | 界面提示 |
|---|---|---|
| 未配置 LLM_API_KEY / BASE_URL | `AIError(配置缺失)` | 「未配置 AI 服务，请设置环境变量或切换到模拟研判模式」 |
| 网络失败 / 超时（> LLM_TIMEOUT_SECONDS） | `AIError(网络/超时)` | 「AI 服务连接失败或超时，请重试」+ 重试按钮 |
| 返回非 JSON / JSON 非法 / 校验失败 | `AIValidationError` | 「AI 返回内容无法解析/不符合格式，请重试」+ 重试按钮 |

三类错误均不渲染任何成功结果，均提供重试入口（重新发起研判，状态 failed → analyzing）。
