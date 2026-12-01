"""AI 研判编排：Prompt 组装 → provider.triage() → 校验 → 返回（contracts/ai-provider.md §5）。

对外 API：
- run_triage(alert, provider) -> dict   单条告警研判，成功返回校验通过的 TriageResult，失败抛 AIError 子类
- build_user_message(alert) -> str       组装 User 消息（结构化 JSON：必填字段 + context）
"""

from __future__ import annotations

import json
from pathlib import Path

from .ai_provider import AIProvider, validate_triage_result

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "triage_prompt.txt"

# User 消息只带契约规定的必填字段 + context（contracts §1 / alerts-data §字段约束）
_USER_FIELDS = (
    "alert_id",
    "alert_name",
    "event_time",
    "source_ip",
    "target_ip",
    "asset_name",
    "rule_name",
    "original_severity",
    "raw_log",
    "scenario",
)


def load_system_prompt() -> str:
    """读取 prompts/triage_prompt.txt 为 System Prompt；缺失视为配置类错误。"""
    try:
        return _PROMPT_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        from .ai_provider import AIError

        raise AIError("研判提示词模板缺失: {}".format(_PROMPT_PATH), kind="config") from exc


def build_user_message(alert: dict) -> str:
    """组装 User 消息：只含契约字段 + context，不含额外内容。"""
    payload = {field: alert[field] for field in _USER_FIELDS if field in alert}
    context = alert.get("context")
    if context:
        payload["context"] = context
    return json.dumps(payload, ensure_ascii=False, indent=2)


def run_triage(alert: dict, provider: AIProvider) -> dict:
    """单条告警研判全流程：组装 → 调用 → 严格校验。

    任何失败（配置/网络/解析/校验）向上抛 AIError 子类，由界面按 kind 分类提示（FR-008）。
    """
    system_prompt = load_system_prompt()
    # RealProvider 自行发送请求；MockProvider 忽略 system_prompt 直接差异化生成。
    result = provider.triage(alert)
    return validate_triage_result(result, expected_alert_id=alert["alert_id"])
