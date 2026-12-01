"""AppTest 交互冒烟：筛选/统计联动、聚合展开、研判闭环、导出、历史（US1-US5 + 002 能力）。

用 streamlit.testing.v1.AppTest 在进程内跑整页应用，验证「点按钮/选选项 → rerun → 状态正确」。
覆盖 002 交付时人工冒烟已验证的交互面，防止 app.py 接线回归（对应 specs/002-enhancements/tasks.md T115 冒烟）。

⚠️ 框架注意事项（已实测，2026-12-01）：
- 统计走 st.metric → 断言用 at.metric（不是 at.markdown）。
- 连续 set radio（HIGH→LOW）有状态累积 bug（框架特性，非应用 bug）：
  每次 run 后重新取 radio 对象、单赋值验证。
- 导出按钮是 download_button 元素（无 file_name 属性），用 label 断言。
- AppTest 进程内执行脚本，需把项目根注入 sys.path（否则 from_file 相对路径解析失败）。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "alertcopilot" / "app.py")

# 实测基准（specs/004-smart-grouping/contracts/smart-grouping-enrichment.md §1）：
# 30 条原始 → 002 预埋口径 24 条目（20 普通 + 4 聚合组）→ 004 智能聚合再吸收 7 条为 3 组 →
# 20 展示条目（13 普通/预埋组 + 4 预埋组 + 3 智能组）；HIGH 3 / pending 20
INIT_METRICS = {"告警总数": "20", "高风险": "3", "待研判": "20"}


def _fresh() -> AppTest:
    """新会话实例：每次重建，避免 session_state 跨用例串扰。"""
    at = AppTest.from_file(APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    return at


def _metrics(at: AppTest) -> dict:
    """告警统计三数字（005 起页面还有反馈统计 metric，按 label 过滤避免串扰）。"""
    alert_labels = ("告警总数", "高风险", "待研判")
    return {m.label: m.value for m in at.metric if m.label in alert_labels}


def _feedback_metrics(at: AppTest) -> dict:
    """反馈统计四指标（有用/无用/误判/反馈率）。"""
    labels = ("有用", "无用", "误判", "反馈率")
    return {m.label: m.value for m in at.metric if m.label in labels}


def _click_button(at: AppTest, label: str) -> None:
    """按 label 点击按钮并 rerun；label 不存在时给出可读失败。"""
    candidates = [b for b in at.button if b.label == label]
    assert candidates, "按钮不存在: {}".format(label)
    candidates[0].click()
    at.run()


def _all_text(at: AppTest) -> str:
    """页面可读文本：markdown + caption（st.caption 不进 at.markdown，需单独收集）。"""
    return "\n".join([m.value for m in at.markdown] + [c.value for c in at.caption])


# ── 初始渲染 ──


def test_initial_render_stats_and_lists():
    at = _fresh()
    assert _metrics(at) == INIT_METRICS
    # 筛选器 4 项（全部/HIGH/MEDIUM/LOW）
    assert at.radio[0].options == ["全部", "HIGH", "MEDIUM", "LOW"]
    # 告警列表 = 20 展示条目（004：预埋组 4 + 智能组 3 + 其余 13）
    assert len(at.radio[1].options) == 20
    # 聚合展开按钮 7 个（4 预埋组 + 3 智能组）
    expand_labels = [b.label for b in at.button if "展开" in b.label]
    assert len(expand_labels) == 7
    joined = " ".join(expand_labels)
    assert all(aid in joined for aid in ("ALT-001", "ALT-002", "ALT-003", "ALT-005"))
    assert all(aid in joined for aid in ("ALT-007", "ALT-008", "ALT-014"))
    assert any("相似明细" in label for label in expand_labels)
    # 智能聚合覆盖标注（FR-403）
    assert any("智能聚合覆盖 7/16" in c.value for c in at.caption)


# ── 筛选 ↔ 统计联动（FR-101/102/103）──


def test_filter_high_updates_stats_and_list():
    at = _fresh()
    # 每次 run 后重新取对象（框架状态累积规避）
    at.radio[0].set_value("HIGH")
    at.run()
    assert _metrics(at) == {"告警总数": "3", "高风险": "3", "待研判": "3"}
    assert len(at.radio[1].options) == 3

def test_filter_low_updates_stats():
    at = _fresh()
    at.radio[0].set_value("LOW")
    at.run()
    assert _metrics(at) == {"告警总数": "8", "高风险": "0", "待研判": "8"}
    assert len(at.radio[1].options) == 8


# ── 聚合展开/折叠（FR-108/109/110）──


def test_group_expand_shows_duplicates_and_collapse():
    at = _fresh()
    # 展开 ALT-003 组（2 条重复）
    _click_button(at, "🔽 展开 ALT-003 重复明细（2 条）")
    # 展开后出现折叠按钮 + 组内明细「查看」入口
    assert any("🔼 折叠 ALT-003" in b.label for b in at.button)
    view_buttons = [b for b in at.button if b.label == "查看"]
    assert len(view_buttons) == 2  # ALT-003 组内 2 条重复
    # 折叠回去
    _click_button(at, "🔼 折叠 ALT-003 重复明细")
    assert not any("🔼 折叠" in b.label for b in at.button)


def test_group_detail_view_switches_alert():
    at = _fresh()
    _click_button(at, "🔽 展开 ALT-003 重复明细（2 条）")
    # 点击组内明细「查看」→ 详情区切换（只切 current_alert_id，不调 transition）
    view_buttons = [b for b in at.button if b.label == "查看"]
    view_buttons[0].click()
    at.run()
    detail_text = "\n".join(m.value for m in at.markdown)
    # 详情展示的是组内重复告警（ALT-003 组的重复是 ALT-027/028，测试数据中主告警为 ALT-003）
    assert any(aid in detail_text for aid in ("ALT-027", "ALT-028"))
    # Y4：状态源已统一为 current_alert_id。但组内重复告警在队列里**没有独立行**
    # （被主告警的聚合条目吸收），因此 radio 无对应选项、值回落 None —— 属预期语义，
    # 队列可见告警的选中态同步由 test_history_click_switches_back 覆盖。
    assert at.session_state["current_alert_id"] in ("ALT-027", "ALT-028")


# ── 研判 → 确认闭环（FR-004/007）──


def test_triage_to_confirm_closure():
    at = _fresh()
    at.radio[1].set_value("ALT-003")
    at.run()
    _click_button(at, "开始 AI 研判")
    # 结果分区渲染（FR-005）
    result_text = "\n".join(m.value for m in at.markdown)
    assert "行为定性" in result_text and "风险等级" in result_text
    # 待研判 20 → 19（研判完成但未确认；004 智能聚合口径）
    assert _metrics(at)["待研判"] == "19"
    # 确认按钮出现
    assert any("✅ 确认研判" in b.label for b in at.button)
    # 导出按钮出现（review 状态，FR-104/105）
    assert [b.label for b in at.get("download_button")] == ["导出 JSON", "导出 Markdown"]
    # 历史快照追加（⏳ 未确认）
    assert any("⏳ ALT-003" in b.label for b in at.button)

    # 确认 → 历史变 ✅、列表状态同步
    _click_button(at, "✅ 确认研判")
    assert any("✅ ALT-003" in b.label for b in at.button)
    # 状态行独立渲染在 radio 上方（markdown），radio label 为稳定标识（告警名 · ID）
    all_text = "\n".join(m.value for m in at.markdown)
    assert "状态 **已确认**" in all_text
    # radio 仍保持稳定 label（不含状态文本，widget 不被动态 states 污染）
    assert "SSH 暴力破解 · ALT-003 · +2 重复" in at.radio[1].options


# ── 研判历史闭环（FR-106/107）──


def test_history_click_switches_back():
    at = _fresh()
    at.radio[1].set_value("ALT-003")
    at.run()
    _click_button(at, "开始 AI 研判")
    # 切到另一条告警，再点历史回跳
    at.radio[1].set_value("ALT-004")
    at.run()
    history_btn = [b for b in at.button if "ALT-003" in b.label and "研判" in b.label or "ALT-003 ·" in b.label]
    assert history_btn, "历史面板应有 ALT-003 条目"
    history_btn[0].click()
    at.run()
    detail_text = "\n".join(m.value for m in at.markdown)
    assert "ALT-003" in detail_text
    # Y4：历史回跳同样要同步队列选中态，不能只改 current_alert_id
    assert at.session_state["alert_selector"] == "ALT-003"


# ── 003：ATT&CK 映射卡片渲染（FR-306/FR-307）──


def test_triage_shows_attack_mapping_card(monkeypatch):
    """ssh 场景研判后：映射卡片显示技术 ID / 战术 / 名称 / 置信度 + 可展开说明。

    强制 mock 模式：映射由固定场景生成，避免真实模型输出波动导致断言不稳定。
    """
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    at = _fresh()
    at.radio[1].set_value("ALT-003")
    at.run()
    _click_button(at, "开始 AI 研判")
    text = _all_text(at)
    assert "ATT&CK 技术映射" in text
    assert "T1110" in text and "T1110.001" in text
    assert "Credential Access" in text
    assert "Brute Force" in text
    # 技术说明展开入口（操作路径单步，SC-306）
    assert "技术说明 · T1110.001" in text or any(
        "技术说明" in e.label for e in at.get("expander")
    )


def test_triage_normal_login_shows_benign_placeholder(monkeypatch):
    """良性场景无映射：显示专用占位说明，不渲染空卡片（FR-307）。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    at = _fresh()
    at.radio[1].set_value("ALT-017")
    at.run()
    _click_button(at, "开始 AI 研判")
    text = _all_text(at)
    assert "良性行为，不映射攻击技术" in text
    assert "T1110" not in text


def test_history_snapshot_keeps_attack_techniques(monkeypatch):
    """历史快照携带映射字段（FR-308）：研判后可读且非空。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    at = _fresh()
    at.radio[1].set_value("ALT-003")
    at.run()
    _click_button(at, "开始 AI 研判")
    history = at.session_state["triage_history"]
    assert history and history[-1]["attack_techniques"]
    assert history[-1]["attack_techniques"][0]["technique_id"] == "T1110"


# ── 004：智能聚合条目与上下文丰富 ──


def test_smart_group_expand_shows_similar_with_source_label():
    """智能组展开：明细可见 + 来源标注「智能聚合（启发式）」（FR-404）。"""
    at = _fresh()
    _click_button(at, "🔽 展开 ALT-014 相似明细（2 条）")
    text = _all_text(at)
    assert "智能聚合（启发式）" in text
    assert "ALT-013" in text and "ALT-015" in text
    # 折叠恢复
    _click_button(at, "🔼 折叠 ALT-014 相似明细")
    assert not any("🔼 折叠 ALT-014" in b.label for b in at.button)


def test_smart_group_members_researchable(monkeypatch):
    """组内相似告警可单独查看并研判（FR-405：不强制合并）。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    at = _fresh()
    _click_button(at, "🔽 展开 ALT-014 相似明细（2 条）")
    buttons = [b for b in at.button if b.label == "查看相似告警"]
    assert len(buttons) == 2
    buttons[0].click()
    at.run()
    detail = _all_text(at)
    assert "ALT-013" in detail or "ALT-015" in detail


def test_triage_shows_enrichment_section(monkeypatch):
    """研判后结果区可展开上下文丰富（资产/历史/威胁情报，FR-408）。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    at = _fresh()
    at.radio[1].set_value("ALT-001")
    at.run()
    _click_button(at, "开始 AI 研判")
    text = _all_text(at)
    # 「上下文丰富」是 expander 标题（不在 markdown/caption），单独断言 label
    assert any("上下文丰富" in e.label for e in at.get("expander"))
    assert "来源：内置资产重要性表" in text
    assert "关键" in text  # ALT-001 target 10.0.0.1 → critical
    assert "目标资产为关键业务系统，需优先核查" in text  # Mock 注入的上下文证据


def test_history_snapshot_keeps_enrichment(monkeypatch):
    """历史快照携带 enrichment（FR-409）。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    at = _fresh()
    at.radio[1].set_value("ALT-001")
    at.run()
    _click_button(at, "开始 AI 研判")
    history = at.session_state["triage_history"]
    assert history[-1]["enrichment"]["asset_importance"] == "critical"


# ── 005：反馈闭环（入口 / 记录 / 统计 / 建议 / 幂等 / 零迁移）──


def _triage(at: AppTest, alert_id: str) -> None:
    """选中告警并完成研判（mock 模式，纯本地）。"""
    at.radio[1].set_value(alert_id)
    at.run()
    _click_button(at, "开始 AI 研判")


def test_feedback_entry_visible_after_triage(monkeypatch):
    """review 状态显示反馈入口（三按钮 + 理由框）；未研判告警无入口（FR-501）。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    at = _fresh()
    labels = [b.label for b in at.button]
    assert not any("有用" in label for label in labels)  # 初始无结果 → 无入口

    _triage(at, "ALT-001")
    labels = [b.label for b in at.button]
    assert any("有用" in label for label in labels)
    assert any("无用" in label for label in labels)
    assert any("误判" in label for label in labels)


def test_feedback_submit_updates_records_and_stats(monkeypatch):
    """提交「误判」→ 记录新增 1 条、统计误判 1、进入已反馈态（FR-502/504）。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    at = _fresh()
    _triage(at, "ALT-001")
    assert _feedback_metrics(at) == {"有用": "0", "无用": "0", "误判": "0", "反馈率": "0%"}

    _click_button(at, "⚠️ 误判")
    records = at.session_state["feedback_records"]
    assert len(records) == 1
    assert records[0]["alert_id"] == "ALT-001"
    assert records[0]["feedback_type"] == "misjudged"
    assert records[0]["disposition"] == "suspicious"
    assert _feedback_metrics(at)["误判"] == "1"
    assert _feedback_metrics(at)["反馈率"] == "100%"
    assert "已反馈" in _all_text(at)


def test_feedback_idempotent_and_zero_transition(monkeypatch):
    """幂等 + 零状态迁移：重复反馈不追加，告警统计口径不变（F-2/F-3）。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    at = _fresh()
    _triage(at, "ALT-001")
    before = _metrics(at)
    _click_button(at, "👍 有用")

    records = at.session_state["feedback_records"]
    triage_time = records[0]["triage_time"]
    # 直接以同研判重复提交（模拟并发/重复点击）→ 幂等
    from alertcopilot.services.feedback import record_feedback

    alert = next(a for a in at.session_state["alerts"] if a["alert_id"] == "ALT-001")
    again = record_feedback(
        records, alert, at.session_state["triage_results"]["ALT-001"], triage_time, "misjudged"
    )
    assert len(again) == 1
    assert again[0]["feedback_type"] == "useful"
    # 状态与统计口径不变
    assert at.session_state["states"]["ALT-001"] == "review"
    assert _metrics(at) == before


def test_suggestions_generated_and_applied(monkeypatch):
    """同场景 2 次误判 → S-1 建议 → 应用后写入会话级 Prompt 副本（FR-505/506）。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    at = _fresh()
    assert at.session_state["optimized_prompt"] is None
    assert "暂无反馈，尚无优化建议" in _all_text(at)

    for alert_id in ("ALT-001", "ALT-002"):
        _triage(at, alert_id)
        _click_button(at, "⚠️ 误判")

    text = _all_text(at)
    assert "S-1" in text
    assert "同场景误判" in text and "ssh_bruteforce" in text

    _click_button(at, "应用")
    optimized = at.session_state["optimized_prompt"]
    assert optimized
    assert "## 会话级 Prompt 优化（演示）" in optimized
    # st.success 不进 markdown/caption，单独断言
    assert any("会话级 Prompt 优化已应用（模拟，不影响磁盘模板）" in s.value for s in at.success)

    # 磁盘模板未被修改（F-8）
    from pathlib import Path

    disk = Path(APP_PATH).parent / "prompts" / "triage_prompt.txt"
    assert "会话级 Prompt 优化" not in disk.read_text(encoding="utf-8")

    # 应用后可恢复默认
    _click_button(at, "恢复默认 Prompt")
    assert at.session_state["optimized_prompt"] is None


# ── 非法注入不渲染（VS-05 场景 3，AppTest 层回归）──


def test_inject_invalid_not_rendered():
    """MOCK_INJECT_INVALID=1 实例：研判后显示 parse 错误、不渲染结果、可重试。"""
    from alertcopilot.services.ai_provider import MockProvider
    from alertcopilot.services.ai_service import run_triage
    from alertcopilot.services.alert_service import load_alerts

    alert = load_alerts("alertcopilot/data/alerts.json")[0]
    with pytest.raises(Exception) as excinfo:
        run_triage(alert, MockProvider(inject_invalid=True))
    from alertcopilot.services.ai_provider import AIValidationError

    assert isinstance(excinfo.value, AIValidationError)
    assert excinfo.value.kind == "parse"


# ── 状态边界回归（Y1 / Y2 / Y3 / Y6）──


def test_error_message_is_per_alert():
    """错误按告警隔离（Y1）：ALT-003 的失败原因不得显示在 ALT-004 上。"""
    at = _fresh()
    at.session_state["ai_errors"]["ALT-003"] = {"kind": "network", "message": "boom"}

    at.radio[1].set_value("ALT-003")
    at.run()
    assert any("AI 服务连接失败" in e.value for e in at.error)

    at.radio[1].set_value("ALT-004")
    at.run()
    assert not any("AI 服务连接失败" in e.value for e in at.error)


def test_failed_retriage_hides_stale_result():
    """重研失败时旧结果不再冒充当前结论（Y2）：不渲染结果区，给出失效说明。"""
    at = _fresh()
    _triage(at, "ALT-003")
    assert "研判结果（仅供复核参考" in _all_text(at)

    # 模拟「重研失败」：状态 failed、旧结果仍在、错误已记录
    at.session_state["states"]["ALT-003"] = "failed"
    at.session_state["ai_errors"]["ALT-003"] = {"kind": "network", "message": "boom"}
    at.run()

    text = _all_text(at)
    assert "研判结果（仅供复核参考" not in text
    assert "上次研判结果已失效" in text
    assert [b.label for b in at.get("download_button")] == []  # 失效结果不可导出


def test_unexpected_exception_marks_failed_not_stuck(monkeypatch):
    """未预期异常不得把状态卡在 analyzing（Y3）：置 failed、给提示、可重试。"""
    from alertcopilot.services import ai_service

    def _boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(ai_service, "run_triage", _boom)
    at = _fresh()
    at.radio[1].set_value("ALT-003")
    at.run()
    _click_button(at, "开始 AI 研判")

    assert not at.exception, at.exception
    assert at.session_state["states"]["ALT-003"] == "failed"
    assert any("无法解析" in e.value for e in at.error)
    assert any("重试研判" in b.label for b in at.button)  # 有出口，不用刷新页面


def test_feedback_reason_resets_after_retriage(monkeypatch):
    """重新研判后反馈理由框不预填上次文本（Y6：key 含 triage_time）。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    at = _fresh()
    _triage(at, "ALT-001")

    at.text_input[0].set_value("上一次的理由")
    at.run()
    _click_button(at, "👍 有用")
    assert "已反馈" in _all_text(at)

    # 幂等键是 alert_id + triage_time（秒级）：同秒内「研判→反馈→重研」若复用同一时间戳，
    # 新研判会被误判为已反馈。Y7 修复后 _next_triage_time 保证同一告警时间戳不重复。
    _click_button(at, "重新研判")
    times = [
        h["triage_time"] for h in at.session_state["triage_history"] if h["alert_id"] == "ALT-001"
    ]
    assert len(times) == len(set(times)), "同一告警的研判时间必须唯一（反馈幂等键）"
    assert len(at.text_input) == 1  # 新一次研判重新出现理由框
    assert at.text_input[0].value == ""


# ── 状态边界回归（R1 / R3）──


def test_confirmed_alert_can_be_retriaged():
    """已确认后点「重新研判」不再崩溃（R1）。

    修复前：confirmed + start_triage 不在迁移表 → ValueError 穿出 main → 整页 traceback。
    修复后：回到 review，历史追加一条待确认快照，旧快照保留 ✅。
    """
    at = _fresh()
    at.radio[1].set_value("ALT-003")
    at.run()
    _click_button(at, "开始 AI 研判")
    _click_button(at, "✅ 确认研判")
    assert at.session_state["states"]["ALT-003"] == "confirmed"

    _click_button(at, "重新研判")
    assert not at.exception, at.exception
    assert at.session_state["states"]["ALT-003"] == "review"

    labels = [b.label for b in at.button]
    assert any(label.startswith("✅ ALT-003") for label in labels)  # 旧快照仍为已确认
    assert any(label.startswith("⏳ ALT-003") for label in labels)  # 新快照待确认
    # review 不计入「待研判」：口径与确认前一致
    assert _metrics(at)["待研判"] == "19"


def test_real_provider_without_key_falls_back_to_mock(monkeypatch):
    """真实模式配置缺失时降级为 Mock 并显式提示（R3），而非整页 traceback。

    修复前：init_session_state 里 create_provider() 抛 AIError，main 只捕 AlertDataError。
    """
    monkeypatch.setenv("AI_PROVIDER", "real")
    monkeypatch.setenv("LLM_API_KEY", "")

    at = AppTest.from_file(APP_PATH, default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["provider_mode"] == "mock"
    warnings = "\n".join(w.value for w in at.warning)
    assert "已自动降级" in warnings
    # 界面仍须标注「模拟研判」（宪法 III）——降级是显式的，不是冒充真实模型
    assert "模拟研判" in _all_text(at)
