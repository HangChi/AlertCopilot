"""exports / history 单测：导出 JSON/MD（T104）+ 历史追加/确认同步/只读（T106）。

覆盖 contracts/export-history.md §1/§2 行为用例表 + data-model H-1~H-3。
"""

from __future__ import annotations

import json

from alertcopilot.services.alert_service import load_alerts
from alertcopilot.services.exports import build_export_json, build_export_markdown
from alertcopilot.services.history import record_history_entry, set_history_confirmed

DATA_PATH = "alertcopilot/data/alerts.json"

# 合法 TriageResult（契约 §1 用例的 ALT-001）
RESULT_ALT001 = {
    "alert_id": "ALT-001",
    "disposition": "suspicious",
    "risk_level": "MEDIUM",
    "attack_type": "SSH 暴力破解",
    "summary": "来源 IP 在短时间窗口内多次认证失败，存在暴力破解迹象。",
    "evidence": ["failed_count=9", "来源 203.0.113.8"],
    "uncertainties": ["无法确认攻击者是否已成功登录"],
    "recommendations": ["封禁来源 IP", "启用双因素认证"],
}

TRIAGE_TIME = "2026-12-01 17:00:00"


def _alert(aid):
    for a in load_alerts(DATA_PATH):
        if a["alert_id"] == aid:
            return a
    raise AssertionError("告警不存在: " + aid)


# ── T104: build_export_json ──


def test_export_json_complete():
    """JSON 完整性：json.loads 成功，8 字段齐全，值与界面一致（契约用例）。"""
    text = build_export_json(RESULT_ALT001)
    parsed = json.loads(text)
    assert set(parsed.keys()) == {
        "alert_id",
        "disposition",
        "risk_level",
        "attack_type",
        "summary",
        "evidence",
        "uncertainties",
        "recommendations",
    }
    assert parsed["alert_id"] == "ALT-001"
    assert parsed["disposition"] == "suspicious"
    assert parsed["risk_level"] == "MEDIUM"
    assert parsed["evidence"] == RESULT_ALT001["evidence"]


def test_export_json_chinese_not_escaped():
    """JSON 中文不转义（ensure_ascii=False，契约用例）。"""
    text = build_export_json(RESULT_ALT001)
    assert "暴力破解" in text  # 直接含中文，非 \uXXXX


def test_export_json_pretty():
    text = build_export_json(RESULT_ALT001)
    assert '  "alert_id": "ALT-001"' in text  # indent=2


def test_export_json_does_not_mutate():
    original = json.dumps(RESULT_ALT001, ensure_ascii=False)
    build_export_json(RESULT_ALT001)
    assert json.dumps(RESULT_ALT001, ensure_ascii=False) == original  # 纯函数


# ── T104: build_export_markdown ──


def test_export_markdown_contains_all_fields():
    """MD 完整性：8 个字段的中文分区标题与对应值全含，列表字段逐项（契约用例）。"""
    text = build_export_markdown(RESULT_ALT001)
    # 8 个字段分区标题（与界面同源）
    for title in ("告警 ID", "行为定性", "风险等级", "攻击类型", "结论摘要",
                  "证据（直接可见）", "信息缺口 / 推断", "处置建议"):
        assert title in text
    assert "ALT-001" in text
    assert "可疑" in text  # disposition 标签
    assert "MEDIUM" in text
    assert "SSH 暴力破解" in text
    for item in RESULT_ALT001["evidence"]:
        assert "- {}".format(item) in text
    for item in RESULT_ALT001["uncertainties"]:
        assert "- {}".format(item) in text
    for item in RESULT_ALT001["recommendations"]:
        assert "- {}".format(item) in text


def test_export_markdown_empty_lists():
    """空列表字段显示（无）而不报错。"""
    result = dict(RESULT_ALT001, evidence=[], uncertainties=[], recommendations=[])
    text = build_export_markdown(result)
    assert "（无）" in text


def test_export_markdown_does_not_mutate():
    original = json.dumps(RESULT_ALT001, ensure_ascii=False)
    build_export_markdown(RESULT_ALT001)
    assert json.dumps(RESULT_ALT001, ensure_ascii=False) == original


# ── T106: record_history_entry ──


def test_history_append_order():
    """追加顺序 [A, B]（契约用例）：按研判时间序。"""
    a = _alert("ALT-001")
    b = _alert("ALT-002")
    h1 = record_history_entry([], a, RESULT_ALT001, "2026-12-01 17:00:00")
    h2 = record_history_entry(
        h1,
        b,
        {
            "alert_id": "ALT-002",
            "disposition": "suspicious",
            "risk_level": "HIGH",
            "attack_type": "SSH 暴力破解",
            "summary": "s2",
            "evidence": [],
            "uncertainties": [],
            "recommendations": [],
        },
        "2026-12-01 17:01:00",
    )
    assert [e["alert_id"] for e in h2] == ["ALT-001", "ALT-002"]


def test_history_snapshot_fields():
    """快照字段完整：9 字段含 confirmed=False 与 triage_time（契约用例）。"""
    entry = record_history_entry([], _alert("ALT-001"), RESULT_ALT001, TRIAGE_TIME)[0]
    assert set(entry.keys()) == {
        "alert_id",
        "alert_name",
        "event_time",
        "disposition",
        "risk_level",
        "attack_type",
        "summary",
        "confirmed",
        "triage_time",
    }
    assert entry["confirmed"] is False
    assert entry["triage_time"] == TRIAGE_TIME
    assert entry["alert_name"] == "SSH 暴力破解"
    assert entry["disposition"] == "suspicious"
    assert entry["risk_level"] == "MEDIUM"


def test_history_duplicate_triage_appends():
    """重复研判追加第二条，不覆盖旧记录（H-1 契约用例）。"""
    h1 = record_history_entry([], _alert("ALT-001"), RESULT_ALT001, "2026-12-01 17:00:00")
    h2 = record_history_entry(h1, _alert("ALT-001"), RESULT_ALT001, "2026-12-01 17:05:00")
    assert len(h2) == 2
    assert [e["triage_time"] for e in h2] == ["2026-12-01 17:00:00", "2026-12-01 17:05:00"]


def test_history_pure_function():
    """纯函数：原列表不被修改。"""
    h = record_history_entry([], _alert("ALT-001"), RESULT_ALT001, TRIAGE_TIME)
    original = list(h)
    record_history_entry(h, _alert("ALT-002"), RESULT_ALT001, TRIAGE_TIME)
    assert h == original


# ── T106: set_history_confirmed ──


def test_set_history_confirmed_latest():
    """确认同步：A 最新一条 confirmed False→True（H-2 契约用例）。"""
    h1 = record_history_entry([], _alert("ALT-001"), RESULT_ALT001, "2026-12-01 17:00:00")
    h2 = record_history_entry(h1, _alert("ALT-002"), RESULT_ALT001, "2026-12-01 17:01:00")
    h3 = record_history_entry(h2, _alert("ALT-001"), RESULT_ALT001, "2026-12-01 17:05:00")
    updated = set_history_confirmed(h3, "ALT-001")
    confirmed_entries = [e for e in updated if e["alert_id"] == "ALT-001"]
    assert [e["confirmed"] for e in confirmed_entries] == [False, True]  # 只更新最新


def test_set_history_confirmed_no_match_idempotent():
    """无匹配条目：原样返回（幂等）。"""
    h = record_history_entry([], _alert("ALT-001"), RESULT_ALT001, TRIAGE_TIME)
    updated = set_history_confirmed(h, "ALT-999")
    assert updated == h


def test_set_history_confirmed_pure_function():
    """纯函数：原列表不被修改。"""
    h = record_history_entry([], _alert("ALT-001"), RESULT_ALT001, TRIAGE_TIME)
    set_history_confirmed(h, "ALT-001")
    assert h[0]["confirmed"] is False
