"""feedback 单测（T501-T504）：记录 / 统计 / 建议生成 / Prompt 副本。

契约：specs/005-feedback-loop/contracts/feedback-record-stats.md §1~§4
"""

from __future__ import annotations

from pathlib import Path

import pytest

from alertcopilot.services.feedback import (
    FEEDBACK_TYPES,
    MAX_REASON_LEN,
    apply_prompt_optimization,
    generate_suggestions,
    record_feedback,
    summarize_feedback,
)

PROMPT_PATH = Path(__file__).resolve().parent.parent / "alertcopilot" / "prompts" / "triage_prompt.txt"


def _alert(alert_id: str = "ALT-001", scenario: str = "ssh_bruteforce") -> dict:
    return {
        "alert_id": alert_id,
        "alert_name": scenario,
        "scenario": scenario,
        "source_ip": "203.0.113.8",
        "target_ip": "10.0.0.1",
    }


def _result(**overrides) -> dict:
    base = {
        "alert_id": "ALT-001",
        "disposition": "suspicious",
        "risk_level": "HIGH",
        "attack_type": "SSH 暴力破解",
        "summary": "短时间多次认证失败，疑似暴力破解",
        "evidence": ["8 次失败"],
        "uncertainties": [],
        "recommendations": ["核查成功登录"],
    }
    base.update(overrides)
    return base


def _record(alert_id: str, feedback_type: str, scenario: str = "ssh_bruteforce", t: str = "2026-12-01 17:00:00") -> dict:
    return {
        "alert_id": alert_id,
        "alert_name": scenario,
        "scenario": scenario,
        "feedback_type": feedback_type,
        "reason": "",
        "feedback_time": t,
        "disposition": "suspicious",
        "risk_level": "HIGH",
        "summary": "s",
        "triage_time": t,
    }


# ── T501: record_feedback ──


def test_record_feedback_appends_with_snapshot():
    """追加记录：字段齐全含 AI 建议摘要快照（契约用例）。"""
    records = record_feedback([], _alert(), _result(), "2026-12-01 17:00:00", "useful", "结论准确")
    assert len(records) == 1
    record = records[0]
    assert record["alert_id"] == "ALT-001"
    assert record["feedback_type"] == "useful"
    assert record["reason"] == "结论准确"
    assert record["disposition"] == "suspicious"
    assert record["risk_level"] == "HIGH"
    assert record["summary"] == "短时间多次认证失败，疑似暴力破解"
    assert record["triage_time"] == "2026-12-01 17:00:00"
    assert record["scenario"] == "ssh_bruteforce"
    # feedback_time 为当前时间（YYYY-MM-DD HH:MM:SS）
    assert len(record["feedback_time"]) == 19 and record["feedback_time"][4] == "-"


def test_record_feedback_order():
    """追加顺序 [A, B]（反馈时间序，F-1）。"""
    records = record_feedback([], _alert("ALT-001"), _result(), "2026-12-01 17:00:00", "useful")
    records = record_feedback(records, _alert("ALT-002"), _result(), "2026-12-01 17:01:00", "useless")
    assert [r["alert_id"] for r in records] == ["ALT-001", "ALT-002"]


def test_record_feedback_idempotent():
    """幂等：同 alert_id + 同 triage_time 再提交原样返回（F-2）。"""
    records = record_feedback([], _alert(), _result(), "2026-12-01 17:00:00", "useful")
    again = record_feedback(records, _alert(), _result(), "2026-12-01 17:00:00", "misjudged", "改主意")
    assert len(again) == 1
    assert again[0]["feedback_type"] == "useful"  # 原记录不被覆盖


def test_record_feedback_new_triage_time_appends():
    """不同研判（新 triage_time）可各记一条（R-506 / H-1 先例）。"""
    records = record_feedback([], _alert(), _result(), "2026-12-01 17:00:00", "misjudged")
    records = record_feedback(records, _alert(), _result(), "2026-12-01 17:30:00", "useful")
    assert len(records) == 2
    assert [r["triage_time"] for r in records] == ["2026-12-01 17:00:00", "2026-12-01 17:30:00"]


def test_record_feedback_empty_reason_allowed():
    record = record_feedback([], _alert(), _result(), "t1", "useful", "")[0]
    assert record["reason"] == ""


def test_record_feedback_reason_truncated():
    """理由超长截断到 200 字（契约 §1 参数约束）。"""
    record = record_feedback([], _alert(), _result(), "t1", "useful", "x" * 300)[0]
    assert len(record["reason"]) == MAX_REASON_LEN


@pytest.mark.parametrize("bad", ["foo", "", "USEFUL", None, 1])
def test_record_feedback_invalid_type_raises(bad):
    with pytest.raises(ValueError):
        record_feedback([], _alert(), _result(), "t1", bad)


def test_record_feedback_pure_function():
    """纯函数：原列表不被修改。"""
    records = [_record("ALT-001", "useful")]
    snapshot = [dict(records[0])]
    record_feedback(records, _alert("ALT-002"), _result(), "t2", "useless")
    assert records == snapshot


# ── T502: summarize_feedback ──


def test_summary_mixed_counts_and_rate():
    """三类型混合：1/1/1 + triaged_count=5 → total=3、rate=0.6（契约锚点）。"""
    records = [
        _record("ALT-001", "useful"),
        _record("ALT-002", "useless"),
        _record("ALT-003", "misjudged"),
    ]
    summary = summarize_feedback(records, 5)
    assert summary == {
        "useful": 1,
        "useless": 1,
        "misjudged": 1,
        "total": 3,
        "feedback_rate": 0.6,
    }


def test_summary_empty_records():
    summary = summarize_feedback([], 10)
    assert summary == {
        "useful": 0,
        "useless": 0,
        "misjudged": 0,
        "total": 0,
        "feedback_rate": 0.0,
    }


def test_summary_zero_division():
    """triaged_count=0 → rate=0.0，不崩溃。"""
    assert summarize_feedback([_record("ALT-001", "useful")], 0)["feedback_rate"] == 0.0


def test_summary_skips_dirty_records():
    """脏数据跳过：非法 feedback_type / 非 dict 条目不计入。"""
    records = [
        _record("ALT-001", "useful"),
        {"alert_id": "ALT-002", "feedback_type": "foo"},
        "junk",
        None,
        {"feedback_type": None},
    ]
    summary = summarize_feedback(records, 4)
    assert summary["total"] == 1
    assert summary["useful"] == 1


def test_summary_deterministic():
    records = [_record("ALT-001", "useful"), _record("ALT-002", "misjudged")]
    assert summarize_feedback(records, 4) == summarize_feedback(records, 4)


# ── T503: generate_suggestions ──


def test_suggestions_empty_when_no_feedback():
    assert generate_suggestions(summarize_feedback([], 0), []) == []


def test_suggestions_same_scenario_misjudged():
    """同场景误判 ≥2 → S-1 专项建议（trigger 含场景与计数，based_on 指向记录）。"""
    records = [
        _record("ALT-001", "misjudged", "ssh_bruteforce", "2026-12-01 17:00:00"),
        _record("ALT-002", "misjudged", "ssh_bruteforce", "2026-12-01 17:05:00"),
    ]
    suggestions = generate_suggestions(summarize_feedback(records, 5), records)
    assert len(suggestions) == 1
    suggestion = suggestions[0]
    assert suggestion["suggestion_id"] == "S-1"
    assert "ssh_bruteforce" in suggestion["trigger"]
    assert "2 次误判" in suggestion["trigger"]
    assert "判别规则" in suggestion["suggestion"]
    assert len(suggestion["based_on"]) == 2
    assert suggestion["based_on"][0].startswith("ALT-001@")


def test_suggestions_misjudged_different_scenarios_not_merged():
    """不同场景各 1 条误判 → 不达阈值，不生成。"""
    records = [
        _record("ALT-001", "misjudged", "ssh_bruteforce"),
        _record("ALT-002", "misjudged", "port_scan"),
    ]
    assert generate_suggestions(summarize_feedback(records, 4), records) == []


def test_suggestions_useless_threshold():
    """无用 ≥2 → 精简建议（trigger 含计数）。"""
    records = [
        _record("ALT-001", "useless", "ssh_bruteforce"),
        _record("ALT-002", "useless", "port_scan"),
    ]
    suggestions = generate_suggestions(summarize_feedback(records, 4), records)
    assert len(suggestions) == 1
    assert "2 次无用反馈" in suggestions[0]["trigger"]
    assert "精简" in suggestions[0]["suggestion"]


def test_suggestions_useful_threshold():
    """有用 ≥3 → 保持建议。"""
    records = [_record("ALT-00{}".format(i), "useful") for i in range(1, 4)]
    suggestions = generate_suggestions(summarize_feedback(records, 6), records)
    assert len(suggestions) == 1
    assert "3 次有用反馈" in suggestions[0]["trigger"]
    assert "维持" in suggestions[0]["suggestion"]


def test_suggestions_below_thresholds_empty():
    """混合但各类型均未达阈值 → 空列表。"""
    records = [
        _record("ALT-001", "useful"),
        _record("ALT-002", "useless"),
        _record("ALT-003", "misjudged"),
    ]
    assert generate_suggestions(summarize_feedback(records, 5), records) == []


def test_suggestions_multiple_rules_ids_sequential():
    """多规则同时命中 → suggestion_id 顺序递增，互不覆盖（F-6）。"""
    records = [
        _record("ALT-001", "misjudged", "ssh_bruteforce"),
        _record("ALT-002", "misjudged", "ssh_bruteforce"),
        _record("ALT-003", "useless"),
        _record("ALT-004", "useless"),
        _record("ALT-005", "useful"),
        _record("ALT-006", "useful"),
        _record("ALT-007", "useful"),
    ]
    suggestions = generate_suggestions(summarize_feedback(records, 10), records)
    assert [s["suggestion_id"] for s in suggestions] == ["S-1", "S-2", "S-3"]


def test_suggestions_deterministic_and_dirty_safe():
    records = [_record("ALT-001", "misjudged"), _record("ALT-002", "misjudged"), "junk", None]
    first = generate_suggestions(summarize_feedback(records, 5), records)
    second = generate_suggestions(summarize_feedback(records, 5), records)
    assert first == second


# ── T504: apply_prompt_optimization ──


def test_apply_empty_suggestions_identity():
    """空建议 → 恒等返回（F-7）。"""
    base = "你是 SOC 助手。\n"
    assert apply_prompt_optimization(base, []) == base


def test_apply_appends_optimization_block():
    """非空建议 → 以 base_prompt 开头 + 末尾含优化区块与建议内容。"""
    base = "你是 SOC 助手。\n"
    suggestions = [
        {
            "suggestion_id": "S-1",
            "trigger": "同场景误判：ssh_bruteforce 场景 2 次误判",
            "suggestion": "补充 SSH 暴力破解的误报特征判别",
            "based_on": ["ALT-001@t1"],
        }
    ]
    optimized = apply_prompt_optimization(base, suggestions)
    assert optimized.startswith(base)
    assert optimized.rstrip().endswith("补充 SSH 暴力破解的误报特征判别") or "S-1" in optimized
    assert "## 会话级 Prompt 优化（演示）" in optimized
    assert "S-1" in optimized
    assert "磁盘模板" in optimized  # 模拟标注


def test_apply_does_not_touch_disk_prompt():
    """F-8：应用后磁盘 triage_prompt.txt 内容不变（宪法 III）。"""
    before = PROMPT_PATH.read_text(encoding="utf-8")
    apply_prompt_optimization(
        before,
        [{"suggestion_id": "S-1", "trigger": "t", "suggestion": "s", "based_on": []}],
    )
    assert PROMPT_PATH.read_text(encoding="utf-8") == before


# ── 枚举与标签完整性 ──


def test_feedback_types_enum():
    assert FEEDBACK_TYPES == ("useful", "useless", "misjudged")
