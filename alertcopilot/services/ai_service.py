"""AI 研判编排：Prompt 组装 → provider.triage() → 校验 → 返回（contracts/ai-provider.md §5）。

对外 API：
- run_triage(alert, provider, all_alerts=None) -> dict   单条告警研判，成功返回校验通过的 TriageResult
- build_user_message(alert, all_alerts=None) -> str      组装 User 消息（结构化 JSON + enrichment 区块）
- build_messages(alert, all_alerts=None) -> list[dict]   组装 [system, user] 完整消息

004：User 消息在告警字段后追加 `enrichment`（资产重要性/历史行为/威胁情报，FR-407），
由 `derive_enrichment` 纯函数派生；enrichment 为宽松可选增强输入，缺失不影响核心校验（R-405）。
"""

from __future__ import annotations

import json
from pathlib import Path

from .ai_provider import AIProvider, validate_triage_result
from .enrichment import derive_enrichment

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
    """读取 prompts/triage_prompt.txt 为 System Prompt（磁盘真源）；缺失视为配置类错误。"""
    try:
        return _PROMPT_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        from .ai_provider import AIError

        raise AIError("研判提示词模板缺失: {}".format(_PROMPT_PATH), kind="config") from exc


def build_user_message(alert: dict, all_alerts: list[dict] | None = None) -> str:
    """组装 User 消息：契约字段 + context + enrichment 区块（004 FR-407）。

    `all_alerts` 供历史行为统计（同来源近 120 分钟告警数）；缺省退化为仅当前告警。
    """
    payload = {field: alert[field] for field in _USER_FIELDS if field in alert}
    context = alert.get("context")
    if context:
        payload["context"] = context
    payload["enrichment"] = derive_enrichment(alert, all_alerts or [alert])
    return json.dumps(payload, ensure_ascii=False, indent=2)


def build_messages(
    alert: dict,
    all_alerts: list[dict] | None = None,
    optimized_prompt: str | None = None,
) -> list[dict]:
    """组装完整消息：[System Prompt, 告警结构化 JSON + enrichment]（contracts §5 + 004/005）。

    System Prompt 消费顺序（005 F-9 / R-503）：`optimized_prompt` 非空则用会话级副本，
    否则读磁盘模板（`load_system_prompt()`）——副本仅会话内生效，重启即恢复默认。
    """
    system_prompt = optimized_prompt if optimized_prompt else load_system_prompt()
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": build_user_message(alert, all_alerts)},
    ]


def run_triage(
    alert: dict,
    provider: AIProvider,
    all_alerts: list[dict] | None = None,
    optimized_prompt: str | None = None,
) -> dict:
    """单条告警研判全流程：派生 enrichment → 组装 → 调用 → 严格校验。

    - enrichment 由 `derive_enrichment` 派生，作为 provider 入参副本的一部分（Mock 用于注入
      上下文证据），并写入返回结果（`setdefault`：模型已自带该字段时不覆盖）。
    - `optimized_prompt` 为会话级 Prompt 副本（005）；为空则使用磁盘模板。
    - 任何失败（配置/网络/解析/校验）向上抛 AIError 子类，由界面按 kind 分类提示（FR-008）。
    """
    pool = list(all_alerts) if all_alerts else [alert]
    enrichment = derive_enrichment(alert, pool)
    # 传给 provider 的是副本：附带 enrichment 供 Mock 生成上下文证据，不修改调用方 alert
    provider_alert = dict(alert, enrichment=enrichment)
    result = provider.triage(
        provider_alert, messages=build_messages(alert, pool, optimized_prompt)
    )
    validated = validate_triage_result(result, expected_alert_id=alert["alert_id"])
    validated.setdefault("enrichment", enrichment)
    return validated
