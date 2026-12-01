"""AI 适配层：供应商抽象 + 真实/Mock 实现 + 结果校验（contracts/ai-provider.md）。

对外 API：
- AIProvider(Protocol)        供应商接口（mode / triage()）
- RealProvider                urllib POST OpenAI 兼容端点，三类错误分类（FR-008）
- MockProvider                按 scenario/context 差异化输出，不发起网络请求（FR-010）
- validate_triage_result()    严格枚举校验（FR-006）
- create_provider()           工厂：AI_PROVIDER=real|mock 切换（宪法 III）

约束（宪法）：
- 不引入 SDK，仅标准库 urllib.request
- 不锁 AI 供应商；真实不可用时 Mock 兜底，界面必须标注「模拟研判」
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Final, Protocol

from .attack_map import normalize_techniques, suggest_for
from .enrichment import derive_enrichment, threat_intel_label

# ── 合法枚举（contracts/ai-provider.md §3）──
VALID_DISPOSITIONS: Final = ("suspicious", "benign_likely", "insufficient_evidence")
VALID_RISK_LEVELS: Final = ("HIGH", "MEDIUM", "LOW", "UNKNOWN")

DEFAULT_BASE_URL: Final = "https://api.openai.com/v1"
DEFAULT_MODEL: Final = ""  # 未指定时交由供应商默认
DEFAULT_TIMEOUT: Final = 30  # 秒

# Mock 映射置信度（R-304）：强特征场景 high，中等特征场景 medium（契约 §3 行为用例表）
MOCK_TECHNIQUE_CONFIDENCE: Final[dict[str, str]] = {
    "ssh_bruteforce": "high",
    "anomalous_login": "medium",
    "port_scan": "medium",
}


class AIError(Exception):
    """AI 调用失败（配置缺失 / 网络 / 超时 / 解析），携带 message（FR-008）。

    kind ∈ {"config", "network", "parse"}，供界面区分错误提示（contracts §6）。
    """

    def __init__(self, message: str, kind: str = "network") -> None:
        super().__init__(message)
        self.kind = kind


class AIValidationError(AIError):
    """AI 返回结果不符合 TriageResult Schema（FR-006），视为研判失败。"""

    def __init__(self, message: str) -> None:
        super().__init__(message, kind="parse")



class AIProvider(Protocol):
    """供应商抽象。mode ∈ {"real", "mock"}，triage() 返回符合 Schema 的 dict。"""

    mode: str

    def triage(self, alert: dict, messages: list[dict] | None = None) -> dict:
        """输入 Alert 字典，返回 TriageResult dict；失败抛 AIError/AIValidationError。

        messages 为可选参数：RealProvider 使用（System Prompt + 告警 JSON），
        MockProvider 忽略（纯差异化生成）。
        """


def _strip_json_fence(text: str) -> str:
    """剥离 Markdown ```json 围栏（供应商容错，contracts §5）。"""
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        # 去掉首行 ```json / ``` 与尾行 ```
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    return stripped


def _parse_content(content: str) -> dict:
    """解析模型输出为 dict：先按 JSON 解析，失败剥离围栏重试，仍失败抛 AIError。"""
    raw = content.strip()
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        raw = _strip_json_fence(raw)
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AIError("返回内容无法解析为 JSON") from exc
    if not isinstance(parsed, dict):
        raise AIError("返回内容不是 JSON 对象")
    return parsed


def _mock_attack_techniques(scenario: object) -> list[dict]:
    """Mock 按场景生成固定 ATT&CK 映射（契约 attack-map-normalize.md §3，FR-304）。

    映射来自内置目录（suggest_for），保证与真实模式同结构同字段；无映射场景返回 []。
    """
    confidence = MOCK_TECHNIQUE_CONFIDENCE.get(scenario if isinstance(scenario, str) else "")
    if confidence is None:
        return []
    return [
        {
            "technique_id": technique["technique_id"],
            "tactic": technique["tactic"],
            "name": technique["name"],
            "confidence": confidence,
            "description": technique["description"],
        }
        for technique in suggest_for(scenario)
    ]


def _context_evidence(enrichment: dict) -> list[str]:
    """由 enrichment 生成上下文派生证据条目（004 FR-408，可复现）。

    规则固定（同一 enrichment 必得同样条目），供 Mock 在攻击类场景注入：
    资产重要性 / 历史行为 / 威胁情报（unknown 时给中性说明，不伪造情报）。
    """
    items: list[str] = []
    importance = enrichment.get("asset_importance")
    if importance == "critical":
        items.append("目标资产为关键业务系统，需优先核查")
    elif importance == "important":
        items.append("目标资产为重要业务系统")

    activity = enrichment.get("historical_activity") or {}
    count = activity.get("count") or 0
    if count > 1:
        items.append("该来源近期 {} 次触发告警，行为具有持续性".format(count))

    threat = enrichment.get("threat_intel") or "unknown"
    if threat == "unknown":
        items.append("来源 IP 暂无已知威胁情报")
    else:
        items.append("来源 IP 为已知威胁来源（{}）".format(threat_intel_label(threat)))
    return items


def validate_triage_result(raw: dict, expected_alert_id: str) -> dict:
    """严格校验 TriageResult Schema（contracts §3），非法即抛 AIValidationError（FR-006）。

    校验通过后返回原 dict（alert_id 已确认等于触发告警，防模型伪造，I-3）。
    """
    if not isinstance(raw, dict):
        raise AIValidationError("结果必须是 JSON 对象")

    required_fields = {
        "alert_id", "disposition", "risk_level", "attack_type",
        "summary", "evidence", "uncertainties", "recommendations",
    }
    missing = sorted(required_fields - set(raw.keys()))
    if missing:
        raise AIValidationError("结果缺少必填字段: {}".format(", ".join(missing)))

    # alert_id 必须等于触发告警（I-3）
    if raw["alert_id"] != expected_alert_id:
        raise AIValidationError(
            "alert_id 不匹配: 期望 {} 实际 {}".format(expected_alert_id, raw["alert_id"])
        )

    if raw["disposition"] not in VALID_DISPOSITIONS:
        raise AIValidationError("disposition 非法: {}".format(raw["disposition"]))
    if raw["risk_level"] not in VALID_RISK_LEVELS:
        raise AIValidationError("risk_level 非法: {}".format(raw["risk_level"]))

    # 非空字符串字段
    for field in ("attack_type", "summary"):
        if not isinstance(raw[field], str) or not raw[field].strip():
            raise AIValidationError("{} 必须是非空字符串".format(field))

    # 列表字段：键存在、元素为非空字符串
    for field in ("evidence", "uncertainties", "recommendations"):
        value = raw[field]
        if not isinstance(value, list):
            raise AIValidationError("{} 必须是数组".format(field))
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise AIValidationError("{} 中存在非非空字符串元素".format(field))

    return raw


class RealProvider:
    """真实供应商：urllib POST OpenAI 兼容 /chat/completions（不引入 SDK）。"""

    mode = "real"

    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout: int = DEFAULT_TIMEOUT,
    ) -> None:
        if not api_key:
            raise AIError("未配置 LLM_API_KEY，请设置环境变量或切换到模拟研判模式", kind="config")
        if not base_url:
            raise AIError("未配置 LLM_BASE_URL，请设置环境变量或切换到模拟研判模式", kind="config")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def triage(self, alert: dict, messages: list[dict] | None = None) -> dict:
        """调用真实模型。异常统一归为 AIError（网络/超时/解析）或 AIValidationError。

        messages 由 ai_service 组装（System Prompt + 告警 JSON）；为空时退化为
        仅告警 JSON（向后兼容直调）。
        """
        if not messages:
            messages = [{"role": "user", "content": json.dumps(alert, ensure_ascii=False)}]
        payload = {
            "model": self.model or None,
            "messages": messages,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        if not payload["model"]:
            del payload["model"]  # 未指定时交由供应商默认

        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer {}".format(self.api_key),
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise AIError("AI 服务返回 HTTP {}: {}".format(exc.code, exc.reason)) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise AIError("AI 服务连接失败或超时，请重试: {}".format(exc)) from exc
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise AIError("AI 服务返回内容无法解析为 JSON") from exc

        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIError("AI 服务返回结构缺失 choices/message/content") from exc

        parsed = _parse_content(content)
        validated = validate_triage_result(parsed, expected_alert_id=alert["alert_id"])
        # 003 T309：映射字段宽松规范化（大小写/补零/未知 ID 过滤），不影响核心字段校验（R-301）
        if "attack_techniques" in validated:
            validated["attack_techniques"] = normalize_techniques(validated["attack_techniques"])
        return validated


class MockProvider:
    """模拟供应商：按 scenario/context 生成差异化结果（contracts §4），不发网络请求（FR-010）。

    inject_invalid=True 时注入非法枚举（VS-05 场景 3）——用于浏览器端 e2e 验证
    「严格校验拒绝非法返回、界面报 parse 错误且不渲染结果」（FR-006）。
    """

    mode = "mock"

    def __init__(self, inject_invalid: bool = False) -> None:
        self.inject_invalid = inject_invalid

    def triage(self, alert: dict, messages: list[dict] | None = None) -> dict:
        """模拟供应商：按 scenario/context 生成差异化结果（contracts §4），不发网络请求（FR-010）。

        messages 参数仅为保持与 RealProvider 接口一致，Mock 忽略其内容。
        inject_invalid=True 时返回非法 TriageResult（disposition/risk_level 越界），
        由 run_triage 的 validate_triage_result 严格校验拒绝（抛 AIValidationError，kind=parse）。
        """
        alert_id = alert["alert_id"]
        if self.inject_invalid:
            # VS-05 场景 3：构造非法返回（Mock 注入）→ 校验失败，不渲染未校验内容
            return {
                "alert_id": alert_id,
                "disposition": "not_a_real_disposition",
                "risk_level": "SEVERE",
                "attack_type": "",
                "summary": "",
                "evidence": ["x"],
                "uncertainties": ["y"],
                "recommendations": ["z"],
            }
        scenario = alert.get("scenario", "")
        # 004：上下文派生证据（enrichment 由 run_triage 附加到入参副本；直调时退化仅当前告警）
        enrichment = alert.get("enrichment") or derive_enrichment(alert, [alert])
        context_evidence = (
            _context_evidence(enrichment)
            if scenario in ("ssh_bruteforce", "anomalous_login", "port_scan")
            else []
        )
        context = alert.get("context") or {}
        raw_log = alert.get("raw_log")

        # raw_log 缺失（人工构造，FR-011/SC-005）→ 证据不足，直接返回
        if not raw_log:
            return {
                "alert_id": alert_id,
                "disposition": "insufficient_evidence",
                "risk_level": "UNKNOWN",
                "attack_type": "未知",
                "summary": "原始日志缺失，无法基于已有信息独立定性，建议人工核实原始告警来源。",
                "evidence": [],
                "uncertainties": [
                    "缺少原始日志，无法确认触发规则的具体命中内容",
                    "缺少上下文特征，无法评估行为偏离程度",
                ],
                "recommendations": [
                    "联系数据源确认日志缺失原因并补全后重新研判",
                    "人工查看原始告警与关联事件后再做处置",
                ],
                # 证据不足不硬映射攻击技术（spec Edge Case：不伪装成功）
                "attack_techniques": [],
            }

        if scenario == "ssh_bruteforce":
            failed_count = int(context.get("failed_count") or 0)
            high = failed_count >= 10
            return {
                "alert_id": alert_id,
                "disposition": "suspicious",
                "risk_level": "HIGH" if high else "MEDIUM",
                "attack_type": "SSH 暴力破解",
                "summary": (
                    "短时间内出现 {} 次 SSH 认证失败，明显偏离正常登录行为，"
                    "疑似针对 {} 的暴力破解尝试。".format(
                        failed_count, alert.get("target_ip", "目标主机")
                    )
                ),
                "evidence": [
                    "{} 分钟内累计 {} 次认证失败".format(
                        context.get("time_window_min", "?"), failed_count
                    ),
                    "失败用户名: {}".format(context.get("user_name", "未知")),
                    "源地址: {}".format(alert.get("source_ip", "未知")),
                ]
                + context_evidence,
                "uncertainties": [
                    "无法确认失败尝试是否已导致成功登录（无登录成功记录）",
                    "缺少源 IP 威胁情报，无法评估来源信誉",
                ],
                "recommendations": [
                    "核查目标主机是否有对应的成功登录记录",
                    "确认账号 {} 是否存在弱口令或泄露风险".format(context.get("user_name", "未知")),
                    "如为外网来源，建议限制 SSH 来源并启用登录限速",
                ],
                "attack_techniques": _mock_attack_techniques(scenario),
            }

        if scenario == "anomalous_login":
            return {
                "alert_id": alert_id,
                "disposition": "suspicious",
                "risk_level": "MEDIUM",
                "attack_type": "异常登录",
                "summary": "登录行为与历史基线不符（地点/设备/时间偏移），存在账号被盗用的可能。",
                "evidence": [
                    "登录地点与历史不一致: {}".format(context.get("geo", "未知")),
                    "登录设备与历史不一致: {}".format(context.get("device", "未知")),
                    "登录时间: {}（非历史活跃时段）".format(context.get("time_offset", "未知")),
                ]
                + context_evidence,
                "uncertainties": [
                    "无该用户历史登录基线，无法量化偏离程度",
                    "无法确认是否为用户本人临时异地/新设备登录",
                ],
                "recommendations": [
                    "联系用户核实是否为本人操作",
                    "结合登录后的行为（提权/批量读取）进一步判断",
                    "必要时启用二次验证并观察后续登录",
                ],
                "attack_techniques": _mock_attack_techniques(scenario),
            }

        if scenario == "port_scan":
            ports = context.get("ports") or []
            port_str = (
                ", ".join(str(p) for p in ports[:8]) + ("…" if len(ports) > 8 else "")
                if ports
                else "未知"
            )
            return {
                "alert_id": alert_id,
                "disposition": "suspicious",
                "risk_level": "MEDIUM",
                "attack_type": "端口扫描",
                "summary": "单一来源在短时间内探测多个目标端口，符合侦察阶段行为特征。",
                "evidence": [
                    "源地址: {}".format(alert.get("source_ip", "未知")),
                    "扫描端口范围: {}".format(port_str),
                    "时间窗: {} 分钟内".format(context.get("time_window_min", "未知")),
                ]
                + context_evidence,
                "uncertainties": [
                    "缺少目标资产清单，无法确认是否存在真实可利用的开放端口",
                    "无法判断扫描是否已转入利用阶段",
                ],
                "recommendations": [
                    "结合目标资产清单确认暴露面与修复状态",
                    "观察后续是否出现利用性告警（异常登录/命令执行）",
                    "对扫描源进行临时封禁需经人工审批",
                ],
                "attack_techniques": _mock_attack_techniques(scenario),
            }

        if scenario == "normal_login":
            return {
                "alert_id": alert_id,
                "disposition": "benign_likely",
                "risk_level": "LOW",
                "attack_type": "常规登录",
                "summary": "登录行为符合已知用户与设备的常规特征，暂未发现明显异常，倾向良性。",
                "evidence": [
                    "用户: {}（已知账号）".format(context.get("user_name", "未知")),
                    "来源设备: {}（历史已见）".format(context.get("device", "未知")),
                    "登录地点: {}（与历史一致）".format(context.get("geo", "未知")),
                ],
                "uncertainties": [
                    "模拟数据无用户历史基线，仅基于上下文特征判断",
                ],
                "recommendations": [
                    "无需立即处置，保持常规监控",
                    "如后续出现该账号异常行为再升级研判",
                ],
                # 良性场景：不硬映射攻击技术（spec Edge Case 决策，M-3）
                "attack_techniques": _mock_attack_techniques(scenario),
            }

        # duplicate：信息不足以独立定性，建议聚合参考
        return {
            "alert_id": alert_id,
            "disposition": "insufficient_evidence",
            "risk_level": "LOW",
            "attack_type": "重复告警",
            "summary": "该告警与已有事件高度重复，单独分析无法提供新的独立判断，建议聚合参考。",
            "evidence": [
                "与同来源/同目标的既有告警重复（rule: {}）".format(alert.get("rule_name", "未知")),
            ],
            "uncertainties": [
                "无法确认去重规则覆盖范围，可能仍有关联信息未被合并",
            ],
            "recommendations": [
                "按源/目标聚合后重新研判，避免重复告警干扰优先级",
                "如涉及新增信息（新端口/新失败次数）则单独升级研判",
            ],
            # 重复告警不单独映射技术（spec Edge Case）
            "attack_techniques": _mock_attack_techniques(scenario),
        }


def _load_dotenv() -> None:
    """轻量加载项目根 .env（标准库实现，不引入 python-dotenv）。

    仅填充尚未设置的键（已有环境变量优先），与常见 dotenv 行为一致。
    .env 已被 .gitignore 排除，不会提交真实密钥。
    """
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if not env_path.exists():
        return
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _parse_timeout_seconds(value: str | None, default: int = DEFAULT_TIMEOUT) -> int:
    """解析超时秒数；缺失/非法（非数字、非正数）回退默认值，不抛裸 ValueError。

    create_provider 的配置解析必须保持"配置错误 → AIError(kind='config')"契约，
    裸异常会导致 app 启动崩溃而非分类提示。
    """
    if value is None or not value.strip():
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def create_provider() -> AIProvider:
    """工厂：AI_PROVIDER=real → RealProvider（未配置 Key 抛 AIError）；mock/未设置 → MockProvider。

    优先读取已设置的环境变量；未设置时回落到项目根 .env（若存在）。
    """
    _load_dotenv()
    provider = os.environ.get("AI_PROVIDER", "").strip().lower()
    if provider == "real":
        return RealProvider(
            api_key=os.environ.get("LLM_API_KEY", "").strip(),
            base_url=os.environ.get("LLM_BASE_URL", "").strip() or DEFAULT_BASE_URL,
            model=os.environ.get("LLM_MODEL", "").strip(),
            timeout=_parse_timeout_seconds(os.environ.get("LLM_TIMEOUT_SECONDS")),
        )
    # mock：MOCK_INJECT_INVALID=1 时注入非法返回（VS-05 场景 3 演示/验证专用）
    inject_invalid = os.environ.get("MOCK_INJECT_INVALID", "").strip() in {"1", "true", "True"}
    return MockProvider(inject_invalid=inject_invalid)
