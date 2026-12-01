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
    """快照字段完整：9 字段含 confirmed=False / triage_time / attack_techniques（003 追加）。"""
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
        "attack_techniques",
    }
    assert entry["confirmed"] is False
    assert entry["triage_time"] == TRIAGE_TIME
    assert entry["alert_name"] == "SSH 暴力破解"
    assert entry["disposition"] == "suspicious"
    assert entry["risk_level"] == "MEDIUM"
    # 无映射结果（001/002 旧结果）按空数组记录（R-307 兼容）
    assert entry["attack_techniques"] == []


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


# ── 003 T312/T313: 导出携带 ATT&CK 映射（contracts/attack-map-display-export-history.md §2）──

MAPPINGS = [
    {
        "technique_id": "T1110",
        "tactic": "Credential Access",
        "name": "Brute Force",
        "confidence": "high",
        "description": "反复尝试口令获取访问权限",
    },
    {
        "technique_id": "T1110.001",
        "tactic": "Credential Access",
        "name": "Password Guessing",
        "confidence": "high",
        "description": "逐个猜测弱口令",
    },
]
RESULT_WITH_MAPPING = dict(RESULT_ALT001, attack_techniques=MAPPINGS)


def test_export_json_includes_attack_techniques():
    """JSON 含映射：字段完整且与结果同值（契约 §2 用例表 + SC-304）。"""
    parsed = json.loads(build_export_json(RESULT_WITH_MAPPING))
    assert parsed["attack_techniques"] == MAPPINGS


def test_export_json_without_mapping_field_ok():
    """旧结果（无字段）导出成功且不补默认值（R-307 兼容）。"""
    parsed = json.loads(build_export_json(RESULT_ALT001))
    assert "attack_techniques" not in parsed


def test_export_markdown_has_attack_section():
    """MD 含映射：新增分区 + 每条技术明细（ID/战术/名称/置信度/说明）。"""
    text = build_export_markdown(RESULT_WITH_MAPPING)
    assert "## ATT&CK 技术映射" in text
    for mapping in MAPPINGS:
        assert mapping["technique_id"] in text
        assert mapping["name"] in text
        assert mapping["description"] in text
    assert "Credential Access" in text
    assert "置信度 高" in text


def test_export_markdown_without_mapping_shows_placeholder():
    """MD 无映射：分区显示占位说明（契约用例）。"""
    text = build_export_markdown(RESULT_ALT001)
    assert "## ATT&CK 技术映射" in text
    assert "未匹配到已知 ATT&CK 技术" in text


def test_export_markdown_empty_mapping_list_placeholder():
    """空数组（良性场景）同样占位，不渲染空列表。"""
    text = build_export_markdown(dict(RESULT_ALT001, attack_techniques=[]))
    assert "未匹配到已知 ATT&CK 技术" in text


def test_export_markdown_keeps_existing_sections():
    """既有 8 字段分区保持原样（向后兼容 002 导出格式）。"""
    text = build_export_markdown(RESULT_WITH_MAPPING)
    for title in ("告警 ID", "行为定性", "风险等级", "攻击类型", "结论摘要", "证据（直接可见）"):
        assert "## {}".format(title) in text


def test_history_snapshot_carries_attack_techniques():
    """历史快照携带映射（FR-308 / 契约 §3.1）。"""
    entry = record_history_entry([], _alert("ALT-001"), RESULT_WITH_MAPPING, TRIAGE_TIME)[0]
    assert entry["attack_techniques"] == MAPPINGS


def test_history_snapshot_mapping_is_copy():
    """快照中的映射为副本：修改结果 dict 不影响历史（H-3 只读）。"""
    result = dict(RESULT_ALT001, attack_techniques=[dict(MAPPINGS[0])])
    entry = record_history_entry([], _alert("ALT-001"), result, TRIAGE_TIME)[0]
    result["attack_techniques"][0]["name"] = "MUTATED"
    assert entry["attack_techniques"][0]["name"] == "Brute Force"


# ── 004 T412: 上下文丰富导出 / 历史（contracts/enrichment-display-export-history.md）──

ENRICHMENT = {
    "asset_importance": "critical",
    "asset_importance_note": "",
    "historical_activity": {
        "count": 2,
        "scope_minutes": 120,
        "note": "来源近期 2 次告警（120 分钟窗口）",
    },
    "threat_intel": "repeated_ssh_source",
}
RESULT_WITH_ENRICHMENT = dict(RESULT_ALT001, enrichment=ENRICHMENT)


def test_export_json_includes_enrichment():
    """JSON 含 enrichment：字段完整（FR-409 / SC-404）。"""
    parsed = json.loads(build_export_json(RESULT_WITH_ENRICHMENT))
    assert parsed["enrichment"] == ENRICHMENT


def test_export_json_without_enrichment_ok():
    """旧结果（无 enrichment）导出成功且不补默认值（兼容）。"""
    parsed = json.loads(build_export_json(RESULT_ALT001))
    assert "enrichment" not in parsed


def test_export_markdown_has_enrichment_section():
    """MD 含「上下文丰富」分区与三字段（中文标签）。"""
    text = build_export_markdown(RESULT_WITH_ENRICHMENT)
    assert "## 上下文丰富" in text
    assert "资产重要性：关键" in text
    assert "来源近期 2 次告警" in text
    assert "威胁情报：多次 SSH 失败来源" in text


def test_export_markdown_unknown_threat_neutral():
    """威胁情报 unknown → 中性说明（不伪造情报）。"""
    result = dict(
        RESULT_ALT001,
        enrichment=dict(ENRICHMENT, threat_intel="unknown", asset_importance_note="未配置重要性"),
    )
    text = build_export_markdown(result)
    assert "暂无已知威胁情报" in text
    assert "未配置重要性" in text


def test_export_markdown_without_enrichment_skips_section():
    """无 enrichment 时不渲染该分区（旧结果兼容，不报错）。"""
    text = build_export_markdown(RESULT_ALT001)
    assert "## 上下文丰富" not in text


def test_export_markdown_keeps_attack_section_with_enrichment():
    """003 的 ATT&CK 分区与 004 上下文分区并存。"""
    text = build_export_markdown(dict(RESULT_WITH_ENRICHMENT, attack_techniques=MAPPINGS))
    assert "## ATT&CK 技术映射" in text
    assert "## 上下文丰富" in text


def test_history_snapshot_carries_enrichment():
    """历史快照携带 enrichment（FR-409）。"""
    entry = record_history_entry([], _alert("ALT-001"), RESULT_WITH_ENRICHMENT, TRIAGE_TIME)[0]
    assert entry["enrichment"] == ENRICHMENT


def test_history_snapshot_enrichment_is_copy():
    """快照为深拷贝：修改结果 dict 的嵌套字段不影响历史（H-3 只读）。"""
    result = dict(RESULT_ALT001, enrichment=json.loads(json.dumps(ENRICHMENT)))
    entry = record_history_entry([], _alert("ALT-001"), result, TRIAGE_TIME)[0]
    result["enrichment"]["historical_activity"]["count"] = 99
    assert entry["enrichment"]["historical_activity"]["count"] == 2


def test_history_snapshot_without_enrichment_no_key():
    """旧结果无 enrichment → 快照不写该键（字段集合保持 003 口径）。"""
    entry = record_history_entry([], _alert("ALT-001"), RESULT_ALT001, TRIAGE_TIME)[0]
    assert "enrichment" not in entry
