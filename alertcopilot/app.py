"""AlertCopilot 主应用：告警选择 → 详情 → AI 研判 → 人工确认（US1-US5）。

技术栈：Streamlit + 本地 JSON 模拟数据 + session_state（plan.md）。
数据契约：specs/001-soc-alert-triage/contracts/（alerts-data.md / ai-provider.md）。
"""

from __future__ import annotations

import json
from datetime import datetime

import streamlit as st

from alertcopilot.services.ai_provider import AIError, AIValidationError, create_provider
from alertcopilot.services.ai_service import load_system_prompt, run_triage
from alertcopilot.services.alert_service import (
    ANALYZING,
    CONFIRMED,
    FAILED,
    PENDING,
    REVIEW,
    STATUS_LABELS,
    AlertDataError,
    load_alerts,
    new_state_map,
    transition,
)
from alertcopilot.services.attack_map import by_id
from alertcopilot.services.enrichment import asset_importance_label, threat_intel_label
from alertcopilot.services.exports import (
    DISPOSITION_LABELS,
    build_export_json,
    build_export_markdown,
)
from alertcopilot.services.grouping import (
    VALID_FILTERS,
    apply_filter,
    build_alert_groups,
    compute_summary,
)
from alertcopilot.services.history import record_history_entry, set_history_confirmed
from alertcopilot.services.feedback import (
    FEEDBACK_LABELS,
    FEEDBACK_TYPES,
    apply_prompt_optimization,
    generate_suggestions,
    record_feedback,
    summarize_feedback,
)
from alertcopilot.services.smart_grouping import build_smart_groups, merge_smart_groups

DATA_PATH = "alertcopilot/data/alerts.json"
# 中国股市配色不适用；此处按 SOC 常规语义配色（红=风险，绿=良性）
RISK_COLORS = {"HIGH": "#d32f2f", "MEDIUM": "#f57c00", "LOW": "#2e7d32", "UNKNOWN": "#757575"}

# ATT&CK 映射置信度展示名（003 / R-304：模型自评，独立于 risk_level）
CONFIDENCE_LABELS = {"high": "高", "medium": "中", "low": "低"}

# 未映射占位说明（按场景区分，spec Edge Case / FR-307）
MAPPING_PLACEHOLDERS = {
    "normal_login": "良性行为，不映射攻击技术。",
    "duplicate": "重复告警不单独映射技术——请参考聚合组主告警的映射结果。",
}
MAPPING_PLACEHOLDER_DEFAULT = "未匹配到已知 ATT&CK 技术。"

# 筛选器展示名（与 VALID_FILTERS 一一对应，FR-101）
FILTER_LABELS = {"all": "全部", "HIGH": "HIGH", "MEDIUM": "MEDIUM", "LOW": "LOW"}

# 详情区字段顺序与展示名（US1 场景 2）
DETAIL_FIELDS = (
    ("alert_id", "告警 ID"),
    ("alert_name", "告警名称"),
    ("event_time", "事件时间"),
    ("source_ip", "来源 IP"),
    ("target_ip", "目标 IP"),
    ("asset_name", "资产名"),
    ("rule_name", "触发规则"),
    ("original_severity", "原始风险等级"),
    ("scenario", "场景"),
)


# 聚合分组为展示层纯派生（数据在会话内不变），跨 rerun 缓存避免重复计算。
# st.cache_data 序列化经实测兼容 AlertGroup（__slots__ 类，pickle/deepcopy 均通过）。
# 注意：数据仅在 init_session_state 时加载一次，缓存键基于告警内容而非可变引用。
@st.cache_data(show_spinner=False)
def _cached_groups(alerts: tuple) -> tuple:
    """聚合分组缓存包装：入参转 tuple 保证可哈希；返回 (entries, groups, invalid)。"""
    entries, groups, invalid = build_alert_groups(list(alerts))
    return entries, groups, invalid


@st.cache_data(show_spinner=False)
def _cached_smart_groups(alerts: tuple) -> tuple:
    """启发式聚合缓存包装（004）：返回 (smart_groups, coverage)，纯函数可缓存。"""
    return build_smart_groups(list(alerts))


def init_session_state() -> None:
    """初始化会话状态（T011）。数据加载失败时抛 AlertDataError 由页面统一提示（FR-012）。"""
    if "alerts" not in st.session_state:
        st.session_state.alerts = load_alerts(DATA_PATH)
    if "states" not in st.session_state:
        st.session_state.states = new_state_map([a["alert_id"] for a in st.session_state.alerts])
    if "triage_results" not in st.session_state:
        st.session_state.triage_results = {}
    if "current_alert_id" not in st.session_state:
        st.session_state.current_alert_id = None
    if "ai_error" not in st.session_state:
        st.session_state.ai_error = None
    if "provider_mode" not in st.session_state:
        st.session_state.provider_mode = create_provider().mode
    # 002 会话键（data-model §4）
    if "severity_filter" not in st.session_state:
        st.session_state.severity_filter = "all"
    if "expanded_groups" not in st.session_state:
        st.session_state.expanded_groups = set()
    if "triage_history" not in st.session_state:
        st.session_state.triage_history = []
    # 004 会话键（data-model §4）：智能组展开态（与 002 expanded_groups 并存）
    if "expanded_smart_groups" not in st.session_state:
        st.session_state.expanded_smart_groups = set()
    # 005 会话键（data-model §4）：反馈记录（追加式）+ 会话级优化 Prompt 副本
    if "feedback_records" not in st.session_state:
        st.session_state.feedback_records = []
    if "optimized_prompt" not in st.session_state:
        st.session_state.optimized_prompt = None


def current_alert() -> dict | None:
    for alert in st.session_state.alerts:
        if alert["alert_id"] == st.session_state.current_alert_id:
            return alert
    return None


# ── 渲染函数 ──


def render_header() -> None:
    st.title("🛡️ AlertCopilot — AI 安全告警智能研判")
    col_left, col_right = st.columns([3, 1])
    with col_left:
        st.caption(
            "面向 SOC 分析师的告警初步研判辅助工具：AI 输出结构化可复核结果，人保留最终决策。"
        )
    with col_right:
        mode = st.session_state.provider_mode
        label = "模拟研判" if mode == "mock" else "真实模型研判"
        st.markdown(f"**模式：`{label}`**")
    # 数据来源声明（FR-010）
    st.info("⚠️ 当前展示为 **模拟数据**（scripts/generate_alerts.py 生成），仅用于演示与验证。")


def render_stats(summary: dict) -> None:
    """顶部统计三数字（FR-102/103）：总数（过滤后条目）/ 高风险 / 待研判。"""
    cols = st.columns(3)
    cols[0].metric("告警总数", summary["total"])
    cols[1].metric("高风险", summary["high"])
    cols[2].metric("待研判", summary["pending"])


def render_filter() -> str:
    """风险等级筛选器（FR-101）；返回当前过滤条件。"""
    selected = st.radio(
        "按风险等级筛选：",
        options=list(VALID_FILTERS),
        format_func=lambda v: FILTER_LABELS[v],
        index=list(VALID_FILTERS).index(st.session_state.severity_filter),
        horizontal=True,
    )
    st.session_state.severity_filter = selected
    return selected


def _entry_label(entry: dict) -> str:
    """展示条目标识：智能组 / 预埋聚合组 / 普通告警（FR-404 / FR-108）。"""
    if entry.get("group_kind") == "heuristic":
        return "智能聚合 · {} · +{} 相似".format(
            entry["master"]["alert_name"], entry["similar_count"]
        )
    if "master" in entry:
        master = entry["master"]
        return "{} · {} · +{} 重复".format(
            master["alert_name"], master["alert_id"], entry["duplicate_count"]
        )
    return "{} · {}".format(entry["alert_name"], entry["alert_id"])


def _entry_alert_id(entry: dict) -> str:
    """展示条目标识对应的 alert_id（聚合条目取主告警 id，G-3 保证不重叠）。"""
    return entry["master"]["alert_id"] if "master" in entry else entry["alert_id"]


def render_pipeline() -> tuple[list, dict, dict]:
    """渲染管线（顺序即契约）+ 顶部统计（FR-102/103）。

    先预埋聚合 → 再启发式聚合 → 合并条目 → 过滤 → 统计（004 contracts §0）；
    返回 (filtered, groups, smart_coverage) 供列表/展开区/页脚消费。
    """
    alerts = st.session_state.alerts
    states = st.session_state.states
    entries, groups, invalid = _cached_groups(tuple(alerts))
    smart_groups, coverage = _cached_smart_groups(tuple(alerts))
    entries = merge_smart_groups(entries, list(smart_groups))
    severity_filter = render_filter()
    filtered = apply_filter(entries, severity_filter)
    summary = compute_summary(alerts, states, filtered)
    render_stats(summary)

    # 防御式提示（FR-112）：无效 duplicate_of 引用按普通告警展示并给出提示
    if invalid:
        st.caption(
            "⚠️ 存在无效的 duplicate_of 引用（已按普通告警展示）："
            + ", ".join(sorted(invalid))
        )
    return filtered, groups, coverage


def render_alert_list(filtered: list, groups: dict) -> None:
    st.subheader("📋 告警列表")
    alerts = st.session_state.alerts
    if not alerts:
        st.warning("无告警数据。")
        return
    states = st.session_state.states
    if not filtered:
        st.caption("当前筛选条件下无展示条目。")
        return

    items = []
    status_rows = []
    for entry in filtered:
        alert_id = _entry_alert_id(entry)
        state = states.get(alert_id, PENDING)
        severity = (
            entry["master"]["original_severity"]
            if "master" in entry
            else entry["original_severity"]
        )
        color = RISK_COLORS.get(severity, "#757575")
        state_label = STATUS_LABELS.get(state, state)
        # radio option：稳定纯文本 label（不依赖动态 states、无富文本）。
        # ⚠️ 2026-12-01 实测：format_func 若返回「含状态文本 + **/span 富文本」的动态 label，
        # 研判/确认后 states 变化会把 widget 识别为新组件 → DOM 选中态丢失、
        # 后续 rerun 把完整富文本 label 污染为 option value（on_change 收到非法值）→ 详情区丢失当前告警。
        # 故 widget 只承载稳定标识「告警名 · ID」，动态状态行独立渲染在 radio 上方。
        items.append((alert_id, _entry_label(entry)))
        status_rows.append(
            "{} · 来源 {} · 风险 <span style='color:{}'>{}</span> · 状态 **{}**".format(
                alert_id,
                entry["master"]["source_ip"] if "master" in entry else entry["source_ip"],
                color,
                severity,
                state_label,
            )
        )

    # 预构建 aid → label 映射：radio format_func 由 O(n) 线性查找降为 O(1) 字典查询
    labels_by_id = {aid: line for aid, line in items}

    # 动态状态行独立渲染（与 radio widget 解耦，widget 保持稳定）
    # 含 <span> 着色 → 必须 unsafe_allow_html=True（否则标签按字面文本展示，003 冒烟截图发现）
    if status_rows:
        st.markdown("\n\n".join(status_rows), unsafe_allow_html=True)

    # 告警选择器：固定 key + on_change 写入 current_alert_id。
    # 用回调而非渲染后赋值——否则历史回跳/组内「查看」按钮设置的 current_alert_id
    # 会在 rerun 时被 radio 的旧 widget 状态覆盖（修复 2026-12-01 AppTest 冒烟发现）。
    def _on_alert_selected() -> None:
        st.session_state.current_alert_id = st.session_state.alert_selector

    st.radio(
        "选择一条告警查看详情：",
        options=[item[0] for item in items],
        format_func=lambda i: labels_by_id[i],
        index=None,
        key="alert_selector",
        on_change=_on_alert_selected,
        label_visibility="collapsed",
    )

    # 聚合展开区（FR-109/110）：每个聚合条目下渲染展开/折叠按钮 + 组内明细
    render_group_expanders(filtered, groups)


def render_group_expanders(filtered: list, groups: dict) -> None:
    """聚合条目展开/折叠：预埋组（002 FR-109/110）+ 智能组（004 FR-404/405）。

    两路共用交互形态（展开/折叠 + 明细「查看」），仅来源标注与会话键不同：
    预埋组用 `expanded_groups`、标注「重复告警」；智能组用 `expanded_smart_groups`、标注「智能聚合（启发式）」。
    「查看」入口仅切换 current_alert_id，MUST NOT 调 transition（组内告警可单独研判）。
    """
    for entry in filtered:
        if "master" not in entry:
            continue
        if entry.get("group_kind") == "heuristic":
            _render_smart_group(entry)
        else:
            _render_prebuilt_group(entry, groups)


def _render_detail_row(alert: dict, states: dict, prefix: str) -> None:
    """组内明细行（ID / 时间 / 来源 / 风险 / 状态）+ 可选的来源前缀。"""
    dup_state = states.get(alert["alert_id"], PENDING)
    severity = alert["original_severity"]
    color = RISK_COLORS.get(severity, "#757575")
    st.markdown(
        f"{prefix}**{alert['alert_name']}** · `{alert['alert_id']}` · {alert['event_time']} · "
        f"来源 {alert['source_ip']} · "
        f"风险 <span style='color:{color}'>{severity}</span> · "
        f"状态 **{STATUS_LABELS.get(dup_state, dup_state)}**",
        unsafe_allow_html=True,
    )


def _render_prebuilt_group(entry: dict, groups: dict) -> None:
    """预埋聚合组（002 行为不变）：组内明细为重复告警（duplicate_of 指向主告警）。"""
    states = st.session_state.states
    master_id = entry["master"]["alert_id"]
    group = groups[master_id]
    expanded = master_id in st.session_state.expanded_groups

    if expanded:
        if st.button(f"🔼 折叠 {master_id} 重复明细", key=f"collapse_{master_id}"):
            st.session_state.expanded_groups.discard(master_id)
            st.rerun()
        for dup in group.duplicates:
            _render_detail_row(dup, states, prefix="")
            if st.button("查看", key=f"view_dup_{dup['alert_id']}"):
                st.session_state.current_alert_id = dup["alert_id"]
                st.rerun()
    else:
        if st.button(
            f"🔽 展开 {master_id} 重复明细（{len(group.duplicates)} 条）",
            key=f"expand_{master_id}",
        ):
            st.session_state.expanded_groups.add(master_id)
            st.rerun()


def _render_smart_group(entry: dict) -> None:
    """智能聚合组（004）：明细标注「智能聚合（启发式）」，与预埋组来源区分（R-406）。"""
    states = st.session_state.states
    master_id = entry["master"]["alert_id"]
    similar = entry["similar_alerts"]
    expanded = master_id in st.session_state.expanded_smart_groups

    if expanded:
        if st.button(f"🔼 折叠 {master_id} 相似明细", key=f"collapse_smart_{master_id}"):
            st.session_state.expanded_smart_groups.discard(master_id)
            st.rerun()
        st.caption("🧠 智能聚合（启发式）：{}".format(entry.get("similarity_reason", "")))
        for alert in similar:
            _render_detail_row(alert, states, prefix="🧠 ")
            if st.button("查看相似告警", key=f"view_similar_{alert['alert_id']}"):
                st.session_state.current_alert_id = alert["alert_id"]
                st.rerun()
    else:
        if st.button(
            f"🔽 展开 {master_id} 相似明细（{len(similar)} 条）",
            key=f"expand_smart_{master_id}",
        ):
            st.session_state.expanded_smart_groups.add(master_id)
            st.rerun()


def render_detail() -> None:
    st.subheader("🔍 告警详情")
    alert = current_alert()
    if alert is None:
        st.caption("← 从左侧选择一条告警开始研判。")
        return

    for key, label in DETAIL_FIELDS:
        value = alert.get(key, "")
        st.markdown(f"**{label}**：`{value}`")

    raw_log = alert.get("raw_log", "")
    st.markdown("**原始日志**：")
    if len(raw_log) > 300:  # 过长截断展示，不静默丢弃（Edge Case / PRD 5.6）
        st.code(raw_log[:300] + "\n……（日志过长已截断）", language=None)
    else:
        st.code(raw_log or "（无原始日志）", language=None)

    context = alert.get("context")
    st.markdown("**上下文**：")
    if context:
        st.json(context)
    else:
        st.caption("（无上下文）")


def render_attack_mapping(result: dict, alert: dict | None) -> None:
    """ATT&CK 技术映射卡片（003 FR-306/FR-307）。

    有映射：每条渲染「技术 ID 徽章 · 战术 · 名称 · 置信度」+ 展开式技术说明与官方链接。
    无映射：按场景显示占位说明，不渲染空卡片（FR-307）。
    字段读取用 `result.get(...) or []`（兼容 001/002 旧结果，FR-302）。
    """
    st.markdown("**🎯 ATT&CK 技术映射**")
    techniques = result.get("attack_techniques") or []
    if not techniques:
        scenario = (alert or {}).get("scenario", "")
        st.caption(MAPPING_PLACEHOLDERS.get(scenario, MAPPING_PLACEHOLDER_DEFAULT))
        return

    for technique in techniques:
        technique_id = technique.get("technique_id", "")
        catalog = by_id(technique_id) or {}
        name = technique.get("name") or catalog.get("name", "")
        tactic = technique.get("tactic") or catalog.get("tactic", "")
        confidence = technique.get("confidence", "")
        st.markdown(
            "`{}` · **{}** · {} · 置信度 `{}`".format(
                technique_id, name, tactic, CONFIDENCE_LABELS.get(confidence, confidence)
            )
        )
        # 展开式单步查看说明（R-306 / SC-306：不新增页面，操作路径不增深）
        with st.expander("📖 技术说明 · {}".format(technique_id)):
            st.markdown(
                technique.get("description")
                or catalog.get("description")
                or "（暂无技术说明）"
            )
            if catalog.get("url"):
                st.markdown("官方参考：[{}]({})".format(catalog["url"], catalog["url"]))


def render_enrichment(result: dict) -> None:
    """上下文丰富展示（004 FR-408 / R-405）：展开式查看三类上下文来源，供分析师核对 AI 依据。

    无 enrichment（001/002/003 旧结果）时不渲染区块；threat_intel 为 unknown 时给中性说明。
    """
    enrichment = result.get("enrichment") or {}
    if not enrichment:
        return
    with st.expander("🧩 上下文丰富（资产 / 历史行为 / 威胁情报）"):
        importance = enrichment.get("asset_importance", "normal")
        note = enrichment.get("asset_importance_note") or ""
        st.markdown(
            "**资产重要性**：{}{}".format(
                asset_importance_label(importance), "（{}）".format(note) if note else ""
            )
        )
        activity = enrichment.get("historical_activity") or {}
        st.markdown("**历史行为**：{}".format(activity.get("note") or "无历史数据"))
        st.markdown(
            "**威胁情报**：{}".format(threat_intel_label(enrichment.get("threat_intel", "unknown")))
        )
        st.caption("来源：内置资产重要性表 / 告警历史实时统计 / 内置威胁情报表（演示数据）")


def render_export_buttons(alert_id: str, result: dict) -> None:
    """导出入口（FR-104/105）：JSON + Markdown 两个下载按钮，零写盘（浏览器端下载）。"""
    st.markdown("**📤 导出研判结果**")
    col1, col2 = st.columns(2)
    col1.download_button(
        "导出 JSON",
        data=build_export_json(result),
        file_name="{}-triage.json".format(alert_id),
        mime="application/json",
        key="export_json_{}".format(alert_id),
        use_container_width=True,
    )
    col2.download_button(
        "导出 Markdown",
        data=build_export_markdown(result),
        file_name="{}-triage.md".format(alert_id),
        mime="text/markdown",
        key="export_md_{}".format(alert_id),
        use_container_width=True,
    )


# ── 005 反馈闭环（评估层只读沉淀，不触发任何状态迁移）──


def _latest_triage_time(alert_id: str) -> str:
    """取该告警最近一次研判的研判时间（反馈幂等键，R-506）；无历史返回空串。"""
    for entry in reversed(st.session_state.triage_history):
        if entry.get("alert_id") == alert_id:
            return entry.get("triage_time", "") or ""
    return ""


def _feedback_for(alert_id: str, triage_time: str) -> dict | None:
    """查找该研判实例已有的反馈（同 alert_id + 同 triage_time）。"""
    for record in reversed(st.session_state.feedback_records):
        if not isinstance(record, dict):
            continue
        if record.get("alert_id") == alert_id and record.get("triage_time") == triage_time:
            return record
    return None


def _triaged_count() -> int:
    """已完成研判数（review/confirmed 且有结果）——反馈率分母，与入口判定同源。"""
    states = st.session_state.states
    results = st.session_state.triage_results
    return sum(
        1 for alert_id, state in states.items() if state in (REVIEW, CONFIRMED) and alert_id in results
    )


def render_feedback_entry(alert: dict, result: dict, triage_time: str) -> None:
    """结果区反馈入口（FR-501 / R-505）：三个类型按钮 + 可选理由（≤200 字）。

    已反馈的研判显示「已反馈」提示并禁用按钮（幂等可见化，US1-S4）。
    """
    alert_id = alert["alert_id"]
    st.markdown("**🗳️ 研判质量反馈**")
    existing = _feedback_for(alert_id, triage_time)
    if existing is not None:
        st.caption(
            "已反馈：{}（{}）—— 同一研判重复提交不会重复记录。".format(
                FEEDBACK_LABELS.get(existing.get("feedback_type"), "未知类型"),
                existing.get("feedback_time", ""),
            )
        )
        return

    reason = st.text_input(
        "反馈理由（可选，≤200 字）",
        key="fb_reason_{}".format(alert_id),
        max_chars=200,
        placeholder="例如：处置优先级过高，实际为误报",
    )
    labels = {"useful": "👍 有用", "useless": "👎 无用", "misjudged": "⚠️ 误判"}
    cols = st.columns(len(FEEDBACK_TYPES))
    for index, feedback_type in enumerate(FEEDBACK_TYPES):
        with cols[index]:
            if st.button(labels[feedback_type], key="fb_{}_{}".format(feedback_type, alert_id)):
                st.session_state.feedback_records = record_feedback(
                    st.session_state.feedback_records,
                    alert,
                    result,
                    triage_time,
                    feedback_type,
                    reason,
                )
                st.rerun()


def render_feedback_panel() -> None:
    """反馈统计 / 反馈记录 / 优化建议面板（FR-504/505/506/507）。

    统计与建议实时从 `feedback_records` 派生（纯函数）；无反馈时全部显示空状态、不报错。
    """
    st.subheader("📊 反馈与 Prompt 优化")
    records = st.session_state.feedback_records
    triaged_count = _triaged_count()
    summary = summarize_feedback(records, triaged_count)

    cols = st.columns(4)
    cols[0].metric("有用", summary["useful"])
    cols[1].metric("无用", summary["useless"])
    cols[2].metric("误判", summary["misjudged"])
    cols[3].metric("反馈率", "{:.0%}".format(summary["feedback_rate"]))
    st.caption("反馈率 = 反馈总数 / 已完成研判数（当前 {} 条研判）".format(triaged_count))

    with st.expander("📋 反馈记录（{} 条）".format(summary["total"])):
        if not records:
            st.caption("暂无反馈记录")
        else:
            for record in records:
                if not isinstance(record, dict):
                    st.caption("（存在一条格式异常的反馈记录，已跳过显示）")
                    continue
                label = FEEDBACK_LABELS.get(record.get("feedback_type"), "未知类型")
                st.markdown(
                    "`{}` · **{}** · {} · {} · {}".format(
                        record.get("alert_id", ""),
                        label,
                        record.get("disposition", ""),
                        record.get("risk_level", ""),
                        record.get("feedback_time", ""),
                    )
                )
                summary_text = (record.get("summary") or "").strip()
                if summary_text:
                    st.caption("AI 建议摘要：{}".format(summary_text[:80]))
                if record.get("reason"):
                    st.caption("理由：{}".format(record.get("reason")))

    st.markdown("**💡 Prompt 优化建议**")
    suggestions = generate_suggestions(summary, records)
    if not suggestions:
        st.caption("暂无反馈，尚无优化建议")
        return

    for suggestion in suggestions:
        st.markdown(
            "**{}** · {}".format(
                suggestion.get("suggestion_id", ""), suggestion.get("trigger", "")
            )
        )
        st.markdown(suggestion.get("suggestion", ""))
        based_on = suggestion.get("based_on") or []
        if based_on:
            st.caption("依据：{}".format("、".join(str(item) for item in based_on[:5])))
        if st.button("应用", key="apply_{}".format(suggestion.get("suggestion_id", ""))):
            # 会话级副本：磁盘模板不变（F-8 / 宪法 III）
            st.session_state.optimized_prompt = apply_prompt_optimization(
                load_system_prompt(), suggestions
            )
            st.rerun()

    if st.session_state.optimized_prompt:
        st.success("会话级 Prompt 优化已应用（模拟，不影响磁盘模板）")
        if st.button("恢复默认 Prompt", key="reset_optimized_prompt"):
            st.session_state.optimized_prompt = None
            st.rerun()


def render_history_panel() -> None:
    """研判历史面板（FR-106/107）：只读快照列表，点击切换 current_alert_id，零状态迁移。"""
    st.subheader("🕓 研判历史")
    history = st.session_state.triage_history
    if not history:
        st.caption("本会话尚未完成研判——完成研判后记录将出现在这里。")
        return
    for idx, entry in enumerate(history):
        # 精简 label：emoji 前缀替代「已确认/待确认」长文本，保留核心字段
        confirmed = "✅" if entry.get("confirmed") else "⏳"
        disposition = DISPOSITION_LABELS.get(entry.get("disposition"), entry.get("disposition"))
        label = "{} {} · {} · {} · {} · {}".format(
            confirmed,
            entry["alert_id"],
            disposition,
            entry.get("risk_level"),
            entry.get("triage_time", ""),
            entry["alert_name"],
        )
        # key 带序号保证唯一（H-1 重复研判会追加同 alert_id 多条记录，纯 alert_id 会冲突）
        if st.button(label, key="history_{}_{}".format(idx, entry["alert_id"])):
            # FR-107：仅切换当前告警，MUST NOT 调 transition
            st.session_state.current_alert_id = entry["alert_id"]
            st.rerun()


def render_triage_area() -> None:
    st.subheader("🤖 AI 研判")
    alert = current_alert()
    if alert is None:
        st.caption("未选中告警，无法研判。")
        return

    alert_id = alert["alert_id"]
    state = st.session_state.states[alert_id]

    # 错误提示区（US4 / FR-008）——渲染在最上方，失败时不展示任何结果
    if st.session_state.ai_error is not None:
        error = st.session_state.ai_error
        if error.get("kind") == "config":
            st.error("未配置 AI 服务，请设置环境变量或切换到模拟研判模式。")
        elif error.get("kind") == "network":
            st.error("AI 服务连接失败或超时，请重试。")
        else:
            st.error("AI 返回内容无法解析或不符合格式，请重试。")

    # 已有结果（仅 review 状态展示，校验通过才渲染，FR-006）
    result = st.session_state.triage_results.get(alert_id)
    if result is not None:
        st.markdown("#### 研判结果（仅供复核参考，最终决策由分析师作出）")
        if st.session_state.provider_mode == "mock":
            st.caption("（模拟研判 — 由 MockProvider 生成，不代表真实模型输出）")

        disposition = result["disposition"]
        risk = result["risk_level"]
        color = RISK_COLORS.get(risk, "#757575")
        cols = st.columns(4)
        cols[0].markdown(f"**行为定性**：{DISPOSITION_LABELS.get(disposition, disposition)}")
        cols[1].markdown(f"**风险等级**：<span style='color:{color}'>{risk}</span>", unsafe_allow_html=True)
        cols[2].markdown(f"**攻击类型**：{result['attack_type']}")
        cols[3].markdown(f"**结论**：{result['summary']}")

        # 003：ATT&CK 映射卡片（有映射渲染徽章，未映射按场景占位）
        render_attack_mapping(result, alert)

        # 004：上下文丰富（资产 / 历史行为 / 威胁情报；无 enrichment 时不渲染）
        render_enrichment(result)

        with st.expander("📌 证据（直接可见）", expanded=True):
            for item in result["evidence"]:
                st.markdown(f"- {item}")
            if not result["evidence"]:
                st.caption("（无直接证据）")

        with st.expander("❓ 信息缺口 / 推断", expanded=True):
            for item in result["uncertainties"]:
                st.markdown(f"- {item}")
            if not result["uncertainties"]:
                st.caption("（无明显信息缺口）")

        with st.expander("💡 处置建议", expanded=True):
            for item in result["recommendations"]:
                st.markdown(f"- {item}")
            if not result["recommendations"]:
                st.caption("（无建议）")

        # 导出入口（FR-104/105）：仅 review/confirmed 且有结果时渲染下载按钮
        if state in (REVIEW, CONFIRMED):
            render_export_buttons(alert_id, result)
            # 005 反馈入口（复用同一出口原则，R-505）
            render_feedback_entry(alert, result, _latest_triage_time(alert_id))

    # 按钮区：研判 / 重试 / 确认
    analyzing = state == ANALYZING
    btn_col1, btn_col2 = st.columns([1, 1])

    with btn_col1:
        if analyzing:
            st.button("⏳ 研判中…", disabled=True)
        else:
            label = "重试研判" if state == FAILED else "开始 AI 研判"
            if st.button(label, key=f"triage_{alert_id}", use_container_width=True):
                # spinner 提供加载态（FR-004）；完成后 rerun 让结果用新状态渲染
                with st.spinner("AI 研判中，请稍候…"):
                    do_triage(alert)
                st.rerun()

    with btn_col2:
        if state == REVIEW:
            if st.button("✅ 确认研判", key=f"confirm_{alert_id}", use_container_width=True):
                confirm_triage(alert_id)
                st.rerun()
        elif state == CONFIRMED:
            st.success("已确认 — 该告警处置完成。")
        else:
            st.button("确认研判（需先完成研判）", disabled=True, use_container_width=True)


def do_triage(alert: dict) -> None:
    """触发研判：pending/FAILED/REVIEW → analyzing → 调用 → review / failed（FR-004/008）。
    按钮回调内同步执行，由 st.spinner 提供加载态；结果在同一轮 rerun 内渲染。"""
    alert_id = alert["alert_id"]
    state = st.session_state.states[alert_id]

    # 研判中防重复触发（FR-004）
    if state == ANALYZING:
        st.warning("研判进行中，请稍候。")
        return

    try:
        st.session_state.states[alert_id] = transition(state, "start_triage")
        provider = create_provider()
        # 004：传入全部告警供 enrichment 历史行为统计（同来源近期告警数）；
        # 005：传入会话级优化 Prompt 副本（未应用时为 None → 磁盘模板）
        result = run_triage(
            alert,
            provider,
            st.session_state.alerts,
            st.session_state.optimized_prompt,
        )
        st.session_state.triage_results[alert_id] = result
        st.session_state.states[alert_id] = transition(ANALYZING, "triage_success")
        st.session_state.ai_error = None
        # T114：研判成功钩子——追加历史快照（FR-106，H-1 追加式）
        st.session_state.triage_history = record_history_entry(
            st.session_state.triage_history,
            alert,
            result,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
    except (AIError, AIValidationError) as exc:
        st.session_state.states[alert_id] = transition(ANALYZING, "triage_failed")
        st.session_state.ai_error = {"kind": exc.kind, "message": str(exc)}
    except AlertDataError as exc:
        st.session_state.states[alert_id] = transition(ANALYZING, "triage_failed")
        st.session_state.ai_error = {"kind": "config", "message": str(exc)}


def confirm_triage(alert_id: str) -> None:
    """人工确认：仅 review 可用，已确认幂等（FR-007）。"""
    state = st.session_state.states[alert_id]
    if state not in (REVIEW, CONFIRMED):
        st.warning("仅当研判完成且处于待确认状态时可确认。")
        return
    st.session_state.states[alert_id] = transition(state, "confirm")
    st.session_state.ai_error = None
    # T114：确认钩子——同步历史最新条目 confirmed=True（FR-106/H-2）
    st.session_state.triage_history = set_history_confirmed(
        st.session_state.triage_history, alert_id
    )


def main() -> None:
    st.set_page_config(page_title="AlertCopilot — AI 告警研判", page_icon="🛡️", layout="wide")
    try:
        init_session_state()
    except AlertDataError as exc:
        st.error("⚠️ 数据文件缺失或损坏，无法启动：{}".format(exc))
        st.caption("请运行 `python3 scripts/generate_alerts.py` 重新生成数据后刷新页面。")
        st.stop()

    render_header()
    filtered, groups, coverage = render_pipeline()

    left, right = st.columns([1, 1.4])
    with left:
        render_alert_list(filtered, groups)
        render_detail()
    with right:
        render_triage_area()
        render_feedback_panel()
        render_history_panel()

    # 页脚：样本基线说明（FR-103）+ 智能聚合覆盖（004 FR-403）
    st.caption(
        "📊 统计口径：告警总数为过滤后列表条目数（聚合条目计 1）；当前样本基线为原始 30 条告警。"
        "智能聚合覆盖 {grouped}/{considered} 条（启发式，与预埋重复组并存）。".format(**coverage)
    )


if __name__ == "__main__":
    main()
