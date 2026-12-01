"""enrichment 单测（T404/T405）：derive_enrichment 行为用例表 + 静态数据源完整性。

契约：specs/004-smart-grouping/contracts/smart-grouping-enrichment.md §2 / data-model §1.2/§1.3
"""

from __future__ import annotations

from alertcopilot.services.alert_service import load_alerts
from alertcopilot.services.enrichment import (
    ASSET_IMPORTANCE_LABELS,
    ASSET_IMPORTANCE_MAP,
    HISTORY_WINDOW_MIN,
    THREAT_INTEL_MAP,
    asset_importance_label,
    derive_enrichment,
    threat_intel_label,
)

DATA_PATH = "alertcopilot/data/alerts.json"


def _alerts() -> list[dict]:
    return load_alerts(DATA_PATH)


def _by_id() -> dict[str, dict]:
    return {a["alert_id"]: a for a in load_alerts(DATA_PATH)}


def _fake_alert(**overrides) -> dict:
    base = {
        "alert_id": "ALT-X1",
        "scenario": "port_scan",
        "source_ip": "203.0.113.99",
        "target_ip": "10.0.0.1",
        "event_time": "2026-12-01 10:00:00",
        "original_severity": "MEDIUM",
        "context": {},
    }
    base.update(overrides)
    return base


# ── T404: derive_enrichment 行为用例表 ──


def test_asset_importance_critical():
    """资产重要：ALT-001 target 10.0.0.1 → critical。"""
    enrichment = derive_enrichment(_by_id()["ALT-001"], _alerts())
    assert enrichment["asset_importance"] == "critical"
    assert enrichment["asset_importance_note"] == ""


def test_asset_importance_normal():
    """资产普通：ALT-018 target 10.0.0.5 → normal。"""
    enrichment = derive_enrichment(_by_id()["ALT-018"], _alerts())
    assert enrichment["asset_importance"] == "normal"
    assert enrichment["asset_importance_note"] == ""


def test_asset_importance_uncovered_defaults_with_note():
    """未覆盖资产：10.0.0.99 → normal + 「未配置重要性」标注（降级不报错）。"""
    enrichment = derive_enrichment(_fake_alert(target_ip="10.0.0.99"), [])
    assert enrichment["asset_importance"] == "normal"
    assert enrichment["asset_importance_note"] == "未配置重要性"


def test_threat_intel_known():
    """威胁已知：203.0.113.4 → known_bruteforce_src（契约锚点）。"""
    enrichment = derive_enrichment(_by_id()["ALT-013"], _alerts())
    assert enrichment["threat_intel"] == "known_bruteforce_src"
    assert threat_intel_label(enrichment["threat_intel"]) == "已知暴力破解来源"


def test_threat_intel_unknown_neutral():
    """威胁未知：203.0.113.99 → unknown + 中性说明（不伪造情报，FR-406）。"""
    enrichment = derive_enrichment(_fake_alert(source_ip="203.0.113.99"), [])
    assert enrichment["threat_intel"] == "unknown"
    assert "暂无已知威胁情报" in threat_intel_label("unknown")


def test_historical_activity_counts_same_source():
    """历史行为：ALT-001 同源 203.0.113.8 近 120 分钟 2 条（含自身 + ALT-026）。"""
    enrichment = derive_enrichment(_by_id()["ALT-001"], _alerts())
    activity = enrichment["historical_activity"]
    assert activity["scope_minutes"] == HISTORY_WINDOW_MIN == 120
    assert activity["count"] == 2
    assert "2 次" in activity["note"]


def test_historical_activity_outside_window_excluded():
    """窗口外同源告警不计入（120 分钟窗口）。"""
    anchor = _fake_alert(alert_id="A", event_time="2026-12-01 10:00:00", source_ip="203.0.113.55")
    far = _fake_alert(alert_id="B", event_time="2026-12-01 12:01:00", source_ip="203.0.113.55")
    near = _fake_alert(alert_id="C", event_time="2026-12-01 11:30:00", source_ip="203.0.113.55")
    assert derive_enrichment(anchor, [anchor, far])["historical_activity"]["count"] == 1
    assert derive_enrichment(anchor, [anchor, near])["historical_activity"]["count"] == 2


def test_historical_activity_falls_back_to_user_name():
    """source_ip 缺失时按同 user_name 统计（契约「或同 user_name」）。"""
    anchor = _fake_alert(source_ip="", context={"user_name": "alice"})
    other = _fake_alert(alert_id="ALT-X2", source_ip="", context={"user_name": "alice"})
    stranger = _fake_alert(alert_id="ALT-X3", source_ip="", context={"user_name": "bob"})
    assert derive_enrichment(anchor, [anchor, other, stranger])["historical_activity"]["count"] == 2


def test_enrichment_three_fields_always_present():
    """E-2：三字段恒存在（无数据也返回占位值）。"""
    enrichment = derive_enrichment({"alert_id": "EMPTY"}, [])
    assert set(enrichment.keys()) >= {"asset_importance", "historical_activity", "threat_intel"}
    assert enrichment["asset_importance"] == "normal"
    assert enrichment["threat_intel"] == "unknown"
    assert enrichment["historical_activity"]["count"] == 1


def test_deterministic_and_pure():
    """E-1：相同输入两次输出完全一致；不修改入参。"""
    alerts = _alerts()
    alert = _by_id()["ALT-001"]
    first = derive_enrichment(alert, alerts)
    second = derive_enrichment(alert, alerts)
    assert first == second
    assert alert["target_ip"] == "10.0.0.1"


def test_all_sample_alerts_can_be_enriched():
    """SC-403：固定样本 30 条全部可派生 enrichment。"""
    alerts = _alerts()
    for alert in alerts:
        enrichment = derive_enrichment(alert, alerts)
        assert enrichment["asset_importance"] in {"critical", "important", "normal"}
        assert enrichment["historical_activity"]["count"] >= 1
        assert isinstance(enrichment["threat_intel"], str) and enrichment["threat_intel"]


# ── T405: 数据源静态表完整性（data-model §1.3 / E-3）──


def test_asset_map_covers_five_assets():
    assert set(ASSET_IMPORTANCE_MAP.keys()) == {
        "10.0.0.1",
        "10.0.0.2",
        "10.0.0.3",
        "10.0.0.4",
        "10.0.0.5",
    }
    assert set(ASSET_IMPORTANCE_MAP.values()) <= set(ASSET_IMPORTANCE_LABELS.keys())
    assert set(ASSET_IMPORTANCE_LABELS.keys()) == {"critical", "important", "normal"}


def test_asset_map_covers_all_sample_targets():
    """样本中出现的所有 target_ip 均在资产表内（SC-403：5 个资产全部有等级）。"""
    targets = {a["target_ip"] for a in _alerts()}
    assert targets <= set(ASSET_IMPORTANCE_MAP.keys())


def test_threat_intel_map_partial_coverage():
    """威胁情报表覆盖部分来源 IP（其余→unknown，不伪造）。"""
    sources = {a["source_ip"] for a in _alerts()}
    covered = sources & set(THREAT_INTEL_MAP.keys())
    assert covered, "至少覆盖一个样本来源 IP"
    assert len(covered) < len(sources), "刻意不全覆盖，未覆盖走 unknown 降级"


def test_label_helpers_fallback():
    """标签函数对未知值宽容（不抛异常）。"""
    assert asset_importance_label("weird") == "weird"
    assert threat_intel_label("weird") == "暂无已知威胁情报"
