"""上下文丰富：资产重要性 / 历史行为 / 威胁情报派生（004 / FR-406 / R-403 / R-408）。

对外 API：
- ASSET_IMPORTANCE_MAP    内置资产重要性表（5 个资产全覆盖，静态只读）
- THREAT_INTEL_MAP        内置威胁情报表（部分来源 IP，未覆盖→unknown）
- derive_enrichment(alert, all_alerts) -> dict   三字段派生（纯函数、确定性）

约束：
- 纯函数：相同输入必得相同输出，无 IO、无异常抛出（E-1 / E-3）
- 三字段恒存在，无数据用占位值（normal / count 0 / unknown），不伪造情报（E-2 / FR-406）
- enrichment 是「喂给 AI 的增强输入」：不改 alerts.json、不改 TriageResult 必填字段（data-model §5）
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Final

# 资产重要性：键为 target_ip，值为 critical / important / normal（5 个资产全覆盖，E-3）
ASSET_IMPORTANCE_MAP: Final[dict[str, str]] = {
    "10.0.0.1": "critical",
    "10.0.0.2": "important",
    "10.0.0.3": "important",
    "10.0.0.4": "normal",
    "10.0.0.5": "normal",
}

ASSET_IMPORTANCE_LABELS: Final[dict[str, str]] = {
    "critical": "关键",
    "important": "重要",
    "normal": "普通",
}

# 威胁情报：键为 source_ip，值为已知特征标识（未覆盖→"unknown"，不伪造）
THREAT_INTEL_MAP: Final[dict[str, str]] = {
    "203.0.113.4": "known_bruteforce_src",
    "203.0.113.8": "repeated_ssh_source",
    "203.0.113.17": "suspicious_login_source",
    "203.0.113.28": "repeated_ssh_source",
}

THREAT_INTEL_LABELS: Final[dict[str, str]] = {
    "known_bruteforce_src": "已知暴力破解来源",
    "repeated_ssh_source": "多次 SSH 失败来源",
    "suspicious_login_source": "可疑登录来源",
    "unknown": "暂无已知威胁情报",
}

HISTORY_WINDOW_MIN: Final = 120
_TIME_FORMAT: Final = "%Y-%m-%d %H:%M:%S"


def _parse_time(alert: dict) -> datetime | None:
    raw = alert.get("event_time")
    if not isinstance(raw, str):
        return None
    try:
        return datetime.strptime(raw.strip(), _TIME_FORMAT)
    except ValueError:
        return None


def _history_count(alert: dict, all_alerts: list[dict]) -> int:
    """统计近 HISTORY_WINDOW_MIN 分钟内同来源告警数（含自身，E-4）。

    - 主口径：同 `source_ip`；`source_ip` 缺失时退化为同 `context.user_name`
      （正常加载的告警必有 source_ip，此回退只服务手工构造/测试样本）
    - 与智能聚合独立：不排除 duplicate 告警（重复告警同样是「该来源在活动」的证据）
    - 时间不可解析时退化为「同来源全量计数」；全空时返回 1（自身）
    """
    anchor = _parse_time(alert)
    window = timedelta(minutes=HISTORY_WINDOW_MIN)
    source_ip = alert.get("source_ip") or ""
    user_name = (alert.get("context") or {}).get("user_name") or ""

    def _same_origin(candidate: dict) -> bool:
        if source_ip:
            return candidate.get("source_ip") == source_ip
        if user_name:
            return (candidate.get("context") or {}).get("user_name") == user_name
        return False

    count = 0
    for candidate in all_alerts or [alert]:
        if not _same_origin(candidate):
            continue
        stamp = _parse_time(candidate)
        if anchor is None or stamp is None or abs(stamp - anchor) <= window:
            count += 1
    return count or 1


def derive_enrichment(alert: dict, all_alerts: list[dict] | None = None) -> dict:
    """派生 enrichment 上下文（契约 §2）。

    返回：
    - asset_importance：critical / important / normal（未覆盖资产→normal + asset_importance_note 标注）
    - historical_activity：{count, scope_minutes, note}
    - threat_intel：已知特征标识或 "unknown"（不伪造，FR-406）
    """
    target_ip = str(alert.get("target_ip") or "")
    source_ip = str(alert.get("source_ip") or "")

    configured = target_ip in ASSET_IMPORTANCE_MAP
    asset_importance = ASSET_IMPORTANCE_MAP.get(target_ip, "normal")
    count = _history_count(alert, all_alerts or [alert])

    return {
        "asset_importance": asset_importance,
        "asset_importance_note": "" if configured else "未配置重要性",
        "historical_activity": {
            "count": count,
            "scope_minutes": HISTORY_WINDOW_MIN,
            "note": "来源近期 {} 次告警（{} 分钟窗口）".format(count, HISTORY_WINDOW_MIN),
        },
        "threat_intel": THREAT_INTEL_MAP.get(source_ip, "unknown"),
    }


def asset_importance_label(value: str) -> str:
    """资产重要性中文标签；未知值原样返回。"""
    return ASSET_IMPORTANCE_LABELS.get(value, value)


def threat_intel_label(value: str) -> str:
    """威胁情报中文标签；unknown → 中性说明（不伪造情报）。"""
    return THREAT_INTEL_LABELS.get(value, THREAT_INTEL_LABELS["unknown"])
