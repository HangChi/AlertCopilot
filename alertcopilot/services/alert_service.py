"""告警数据加载、字段校验与处理状态机（data-model §1-§3）。

对外 API：
- load_alerts(data_path) -> list[dict]        加载并校验数据（FR-012）
- transition(current, action) -> str           状态机合法流转（FR-009）
- STATUS_LABELS / STATUS_ORDER                界面状态徽标展示
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Final, Literal

# ── 状态与动作（data-model §1.3 / §3）──
PENDING: Final = "pending"      # 待研判
ANALYZING: Final = "analyzing"  # 分析中
REVIEW: Final = "review"        # 待人工确认
CONFIRMED: Final = "confirmed"  # 已确认
FAILED: Final = "failed"        # 分析失败

# 合法迁移表（data-model §3）
_TRANSITIONS: Final = {
    PENDING: {("start_triage", ANALYZING)},
    ANALYZING: {("triage_success", REVIEW), ("triage_failed", FAILED)},
    REVIEW: {("confirm", CONFIRMED), ("start_triage", ANALYZING)},
    # confirm 幂等（FR-007）；start_triage 允许「已确认后重研」——新结果回到 review，
    # 确认状态不继承（历史旧快照仍保留 confirmed=True，见 history.set_history_confirmed）
    CONFIRMED: {("confirm", CONFIRMED), ("start_triage", ANALYZING)},
    FAILED: {("start_triage", ANALYZING)},  # 重试（FR-008）
}

VALID_SEVERITIES: Final = ("HIGH", "MEDIUM", "LOW")
VALID_SCENARIOS: Final = (
    "ssh_bruteforce",
    "anomalous_login",
    "port_scan",
    "normal_login",
    "duplicate",
)
REQUIRED_FIELDS: Final = (
    "alert_id",
    "alert_name",
    "event_time",
    "source_ip",
    "target_ip",
    "rule_name",
    "original_severity",
    "raw_log",
    "scenario",
)

STATUS_LABELS: Final = {
    PENDING: "待研判",
    ANALYZING: "分析中",
    REVIEW: "待人工确认",
    CONFIRMED: "已确认",
    FAILED: "分析失败",
}
STATUS_ORDER: Final = (PENDING, ANALYZING, REVIEW, CONFIRMED, FAILED)


class AlertDataError(Exception):
    """数据文件缺失/损坏/字段非法（FR-012）。"""


def _validate_alert(alert: dict) -> None:
    """逐条校验必填字段与枚举（data-model I-2 / I-4）。"""
    for field in REQUIRED_FIELDS:
        if field not in alert or alert[field] in (None, ""):
            raise AlertDataError("告警缺少必填字段: {}".format(field))
    if alert["original_severity"] not in VALID_SEVERITIES:
        raise AlertDataError(
            "告警 {} original_severity 非法: {}".format(alert["alert_id"], alert["original_severity"])
        )
    if alert["scenario"] not in VALID_SCENARIOS:
        raise AlertDataError(
            "告警 {} scenario 非法: {}".format(alert["alert_id"], alert["scenario"])
        )
    if not isinstance(alert.get("context", {}), dict):
        raise AlertDataError("告警 {} context 必须是对象".format(alert["alert_id"]))


def load_alerts(data_path: str | Path) -> list[dict]:
    """加载并校验 alerts.json（FR-012 / I-1 唯一性断言）。"""
    path = Path(data_path)
    if not path.exists():
        raise AlertDataError("数据文件不存在: {}".format(path))
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise AlertDataError("数据文件 JSON 解析失败: {}".format(exc)) from exc
    if not isinstance(payload, dict) or "alerts" not in payload:
        raise AlertDataError("数据文件缺少顶层 alerts 数组")
    alerts = payload["alerts"]
    if not isinstance(alerts, list) or not alerts:
        raise AlertDataError("数据文件 alerts 为空数组")

    seen: set[str] = set()
    for alert in alerts:
        if not isinstance(alert, dict):
            raise AlertDataError("alerts 中存在非对象条目")
        _validate_alert(alert)
        alert_id = alert["alert_id"]
        if alert_id in seen:  # I-1 唯一性断言
            raise AlertDataError("alert_id 重复: {}".format(alert_id))
        seen.add(alert_id)
    return alerts


def transition(current: str, action: str) -> str:
    """状态机合法流转；非法动作抛 ValueError（data-model §3）。"""
    allowed = {act for act, _next in _TRANSITIONS.get(current, set())}
    if action not in allowed:
        raise ValueError(
            "非法状态迁移: {} + {}（当前合法动作: {}）".format(
                current, action, ", ".join(sorted(allowed)) or "无"
            )
        )
    for act, nxt in _TRANSITIONS[current]:
        if act == action:
            return nxt
    raise ValueError("未匹配迁移: {} + {}".format(current, action))  # 理论不可达


def new_state_map(alert_ids: list[str]) -> dict[str, str]:
    """初始化全部告警为待研判。"""
    return {alert_id: PENDING for alert_id in alert_ids}
