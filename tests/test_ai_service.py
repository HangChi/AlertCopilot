"""ai_service 单测（T407）：enrichment 区块进入 User 消息 + run_triage 结果携带。

契约：specs/004-smart-grouping/contracts/smart-grouping-enrichment.md §2 / §3
"""

from __future__ import annotations

import json

from alertcopilot.services.ai_provider import MockProvider
from alertcopilot.services.ai_service import build_messages, build_user_message, run_triage
from alertcopilot.services.alert_service import load_alerts

DATA_PATH = "alertcopilot/data/alerts.json"


def _alerts() -> list[dict]:
    return load_alerts(DATA_PATH)


def _ssh_alert() -> dict:
    return next(a for a in _alerts() if a["alert_id"] == "ALT-001")


# ── build_user_message：enrichment 区块 ──


def test_user_message_contains_enrichment_block():
    """SC-403：User 消息含 enrichment 三字段。"""
    alerts = _alerts()
    payload = json.loads(build_user_message(_ssh_alert(), alerts))
    enrichment = payload["enrichment"]
    assert enrichment["asset_importance"] == "critical"
    assert enrichment["historical_activity"]["count"] == 2
    assert enrichment["threat_intel"] == "repeated_ssh_source"


def test_user_message_keeps_original_fields():
    """原有 001 契约字段与 context 不变（enrichment 是追加区块）。"""
    alert = _ssh_alert()
    payload = json.loads(build_user_message(alert, _alerts()))
    for field in ("alert_id", "raw_log", "scenario", "context"):
        assert field in payload
    assert payload["alert_id"] == alert["alert_id"]


def test_user_message_without_all_alerts_is_backward_compatible():
    """单参数调用兼容（all_alerts 缺省退化为仅当前告警）。"""
    alert = _ssh_alert()
    payload = json.loads(build_user_message(alert))
    assert payload["enrichment"]["historical_activity"]["count"] == 1
    assert payload["enrichment"]["asset_importance"] == "critical"


def test_user_message_does_not_mutate_alert():
    """纯函数：不向入参 alert 写入 enrichment 键。"""
    alert = _ssh_alert()
    build_user_message(alert, _alerts())
    assert "enrichment" not in alert


def test_build_messages_has_two_roles():
    messages = build_messages(_ssh_alert(), _alerts())
    assert [m["role"] for m in messages] == ["system", "user"]
    assert "enrichment" in json.loads(messages[1]["content"])


# ── run_triage：结果携带 enrichment + Mock 注入上下文证据 ──


def test_run_triage_result_carries_enrichment():
    alerts = _alerts()
    result = run_triage(_ssh_alert(), MockProvider(), alerts)
    assert result["enrichment"]["asset_importance"] == "critical"
    assert result["enrichment"]["historical_activity"]["count"] == 2


def test_run_triage_mock_injects_context_evidence():
    """FR-408：Mock 在 evidence 中固定注入上下文派生条目（可复现）。"""
    alerts = _alerts()
    first = run_triage(_ssh_alert(), MockProvider(), alerts)
    second = run_triage(_ssh_alert(), MockProvider(), alerts)
    context_items = [e for e in first["evidence"] if "上下文" in e or "目标资产" in e or "该来源近期" in e or "威胁" in e]
    assert context_items, first["evidence"]
    assert any("关键业务系统" in item for item in first["evidence"])
    assert any("2 次触发告警" in item for item in first["evidence"])
    assert first["evidence"] == second["evidence"]


def test_run_triage_mock_unknown_threat_neutral():
    """无威胁情报的来源 → 中性说明而非伪造情报。"""
    alerts = _alerts()
    target = next(a for a in alerts if a["source_ip"] not in {
        "203.0.113.4", "203.0.113.8", "203.0.113.17", "203.0.113.28"
    } and a["scenario"] in ("ssh_bruteforce", "anomalous_login", "port_scan"))
    result = run_triage(target, MockProvider(), alerts)
    assert any("暂无已知威胁情报" in item for item in result["evidence"])


def test_run_triage_benign_scenario_no_context_evidence():
    """良性场景不注入上下文证据（避免稀释良性判断）。"""
    alerts = _alerts()
    benign = next(a for a in alerts if a["scenario"] == "normal_login")
    result = run_triage(benign, MockProvider(), alerts)
    assert not any("目标资产为关键业务系统" in item for item in result["evidence"])
    assert result["enrichment"]["asset_importance"] in {"critical", "important", "normal"}


def test_run_triage_does_not_mutate_alert():
    """run_triage 传给 provider 的是副本：调用方 alert 不被写入 enrichment。"""
    alert = _ssh_alert()
    run_triage(alert, MockProvider(), _alerts())
    assert "enrichment" not in alert


# ── 005 T511: build_messages 消费 optimized_prompt（F-9 / R-503）──


def test_build_messages_uses_disk_prompt_by_default():
    """未应用优化 → System Prompt = 磁盘模板（既有行为不变）。"""
    from alertcopilot.services.ai_service import load_system_prompt

    messages = build_messages(_ssh_alert(), _alerts())
    assert messages[0]["content"] == load_system_prompt()
    assert "会话级 Prompt 优化" not in messages[0]["content"]


def test_build_messages_uses_optimized_prompt():
    """已应用优化 → System Prompt = 会话级副本（含优化区块）。"""
    from alertcopilot.services.feedback import apply_prompt_optimization
    from alertcopilot.services.ai_service import load_system_prompt

    optimized = apply_prompt_optimization(
        load_system_prompt(),
        [{"suggestion_id": "S-1", "trigger": "t", "suggestion": "补充判别规则", "based_on": []}],
    )
    messages = build_messages(_ssh_alert(), _alerts(), optimized)
    assert messages[0]["content"] == optimized
    assert "## 会话级 Prompt 优化（演示）" in messages[0]["content"]


def test_build_messages_empty_optimized_prompt_falls_back():
    """空字符串 / None → 回退磁盘模板（重启恢复默认，F-9）。"""
    from alertcopilot.services.ai_service import load_system_prompt

    assert build_messages(_ssh_alert(), None, "")[0]["content"] == load_system_prompt()
    assert build_messages(_ssh_alert(), None, None)[0]["content"] == load_system_prompt()


def test_run_triage_passes_optimized_prompt_to_provider():
    """run_triage 透传 optimized_prompt 给 provider（system 消息为副本）。"""
    captured: dict = {}

    class CaptureProvider:
        mode = "mock"

        def triage(self, alert, messages=None):
            captured["system"] = messages[0]["content"]
            return {
                "alert_id": alert["alert_id"],
                "disposition": "suspicious",
                "risk_level": "HIGH",
                "attack_type": "SSH 暴力破解",
                "summary": "s",
                "evidence": ["e"],
                "uncertainties": [],
                "recommendations": ["r"],
            }

    run_triage(_ssh_alert(), CaptureProvider(), _alerts(), "CUSTOM PROMPT")
    assert captured["system"] == "CUSTOM PROMPT"
