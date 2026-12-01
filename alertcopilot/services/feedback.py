"""人工反馈闭环：反馈记录 / 统计 / 优化建议 / 会话级 Prompt 副本（005 / R-501~R-508）。

对外 API：
- FEEDBACK_TYPES / FEEDBACK_LABELS    反馈类型枚举与中文标签
- record_feedback(records, alert, result, triage_time, feedback_type, reason="") -> list[dict]
- summarize_feedback(records, triaged_count) -> dict
- generate_suggestions(summary, records) -> list[dict]
- apply_prompt_optimization(base_prompt, suggestions) -> str

约束（spec 005）：
- 反馈是**评估层只读沉淀**：不触发状态迁移、不改研判结果/历史/统计口径（F-3）
- 全部纯函数（除 feedback_time 取当前时间）：相同输入必得相同输出，可单测（F-4/F-5）
- 宽松增量：脏数据跳过、不抛异常；MUST NOT 写盘（磁盘 triage_prompt.txt 不变，F-8）
"""

from __future__ import annotations

from datetime import datetime
from typing import Final

FEEDBACK_TYPES: Final = ("useful", "useless", "misjudged")
FEEDBACK_LABELS: Final[dict[str, str]] = {
    "useful": "有用",
    "useless": "无用",
    "misjudged": "误判",
}

MAX_REASON_LEN: Final = 200
_TIME_FORMAT: Final = "%Y-%m-%d %H:%M:%S"

# 建议生成阈值（R-502 演示级规则，SC-504 锚点：同场景误判 ≥2）
MISJUDGED_SCENARIO_THRESHOLD: Final = 2
USELESS_THRESHOLD: Final = 2
USEFUL_THRESHOLD: Final = 3

SCENARIO_LABELS: Final[dict[str, str]] = {
    "ssh_bruteforce": "SSH 暴力破解",
    "anomalous_login": "异常登录",
    "port_scan": "端口扫描",
    "normal_login": "常规登录",
    "duplicate": "重复告警",
}

OPTIMIZED_BLOCK_TITLE: Final = "## 会话级 Prompt 优化（演示）"
OPTIMIZED_BLOCK_NOTE: Final = (
    "（本节由分析师反馈自动生成，仅在本次会话生效；磁盘模板 triage_prompt.txt 未被修改。）"
)


def _normalize_reason(reason: object) -> str:
    """理由规范化：非字符串按空串，去空白，超长截断到 MAX_REASON_LEN。"""
    if not isinstance(reason, str):
        return ""
    return reason.strip()[:MAX_REASON_LEN]


def _record_ref(record: dict) -> str:
    """建议依据标识：`告警 ID@反馈时间`（契约 §1.3 based_on）。"""
    return "{}@{}".format(record.get("alert_id", ""), record.get("feedback_time", ""))


def record_feedback(
    records: list[dict],
    alert: dict,
    result: dict,
    triage_time: str,
    feedback_type: str,
    reason: str = "",
) -> list[dict]:
    """追加一条反馈记录（契约 §1）。

    - 幂等键 `alert_id + triage_time`：同一研判重复提交原样返回（F-2 / R-506）
    - 追加式：返回新列表，原列表不变（F-1）
    - 快照：disposition / risk_level / summary（AI 建议摘要）+ scenario（建议生成所需，T505 注记）
    - 非法 feedback_type 抛 ValueError（枚举严格）
    """
    if feedback_type not in FEEDBACK_TYPES:
        raise ValueError(
            "非法反馈类型: {}（合法: {}）".format(feedback_type, ", ".join(FEEDBACK_TYPES))
        )

    existing = list(records or [])
    alert_id = alert.get("alert_id", "")
    for record in existing:
        if not isinstance(record, dict):
            continue
        if record.get("alert_id") == alert_id and record.get("triage_time") == triage_time:
            return existing  # F-2 幂等

    entry = {
        "alert_id": alert_id,
        "alert_name": alert.get("alert_name", ""),
        "scenario": alert.get("scenario", ""),
        "feedback_type": feedback_type,
        "reason": _normalize_reason(reason),
        "feedback_time": datetime.now().strftime(_TIME_FORMAT),
        "disposition": result.get("disposition"),
        "risk_level": result.get("risk_level"),
        "summary": result.get("summary", ""),
        "triage_time": triage_time,
    }
    return [*existing, entry]


def summarize_feedback(records: list[dict], triaged_count: int) -> dict:
    """实时汇总反馈统计（契约 §2，F-4）。

    - 三类型计数（非法 feedback_type / 非 dict 条目跳过，R-504 宽松）
    - total = 三值之和
    - feedback_rate = total / triaged_count；triaged_count <= 0 → 0.0（不崩溃）
    """
    counts = {"useful": 0, "useless": 0, "misjudged": 0}
    for record in records or []:
        if not isinstance(record, dict):
            continue
        feedback_type = record.get("feedback_type")
        if feedback_type in counts:
            counts[feedback_type] += 1
    total = sum(counts.values())
    rate = (total / triaged_count) if isinstance(triaged_count, int) and triaged_count > 0 else 0.0
    return {
        "useful": counts["useful"],
        "useless": counts["useless"],
        "misjudged": counts["misjudged"],
        "total": total,
        "feedback_rate": rate,
    }


def generate_suggestions(summary: dict, records: list[dict]) -> list[dict]:
    """按反馈统计 + 场景维度规则化生成优化建议（契约 §3，F-5/F-6）。

    规则（按顺序生成，suggestion_id 依次 S-1、S-2…）：
    1. 同场景 `misjudged` ≥ 2 → 该场景专项判别建议（可多条，按场景分别生成）
    2. `useless` ≥ 2 → 输出格式/内容精简建议
    3. `useful` ≥ 3 → 保持当前策略建议
    未达阈值不生成；无反馈 → []（F-5）。
    """
    valid_records = [r for r in (records or []) if isinstance(r, dict)]
    suggestions: list[dict] = []

    def _next_id() -> str:
        return "S-{}".format(len(suggestions) + 1)

    # 规则 1：同场景误判专项建议
    by_scenario: dict[str, list[dict]] = {}
    for record in valid_records:
        if record.get("feedback_type") != "misjudged":
            continue
        scenario = record.get("scenario") or "未知场景"
        by_scenario.setdefault(scenario, []).append(record)

    for scenario, group in by_scenario.items():
        if len(group) < MISJUDGED_SCENARIO_THRESHOLD:
            continue
        label = SCENARIO_LABELS.get(scenario, scenario)
        suggestions.append(
            {
                "suggestion_id": _next_id(),
                "trigger": "同场景误判：{} 场景 {} 次误判".format(scenario, len(group)),
                "suggestion": (
                    "在 System Prompt 中补充「{}」的误报特征与判别规则"
                    "（结合失败次数/时间窗/目标资产重要性/威胁情报权重），"
                    "并对此场景要求更保守的 disposition。".format(label)
                ),
                "based_on": [_record_ref(record) for record in group],
            }
        )

    # 规则 2：无用反馈 → 精简建议
    useless_count = sum(1 for r in valid_records if r.get("feedback_type") == "useless")
    if useless_count >= USELESS_THRESHOLD:
        suggestions.append(
            {
                "suggestion_id": _next_id(),
                "trigger": "{} 次无用反馈（AI 结论未提供有效信息）".format(useless_count),
                "suggestion": (
                    "精简输出结构：summary 聚焦结论与关键依据，evidence 只保留可核查条目，"
                    "减少重复表述与模板化建议。"
                ),
                "based_on": [
                    _record_ref(r) for r in valid_records if r.get("feedback_type") == "useless"
                ],
            }
        )

    # 规则 3：有用反馈 → 保持建议
    useful_count = sum(1 for r in valid_records if r.get("feedback_type") == "useful")
    if useful_count >= USEFUL_THRESHOLD:
        suggestions.append(
            {
                "suggestion_id": _next_id(),
                "trigger": "{} 次有用反馈".format(useful_count),
                "suggestion": "维持当前研判策略与输出结构，作为后续变更的对照基线。",
                "based_on": [
                    _record_ref(r) for r in valid_records if r.get("feedback_type") == "useful"
                ],
            }
        )

    return suggestions


def apply_prompt_optimization(base_prompt: str, suggestions: list[dict]) -> str:
    """生成会话级 Prompt 副本（契约 §4，R-503）。

    - 空建议 → 原样返回（F-7 恒等，字符串相等）
    - 非空 → 以 base_prompt 开头，末尾追加「## 会话级 Prompt 优化（演示）」区块
    - 只返回字符串，MUST NOT 写盘（F-8：磁盘 triage_prompt.txt 不变）
    """
    if not suggestions:
        return base_prompt

    separator = "" if base_prompt.endswith("\n") else "\n"
    lines: list[str] = ["", OPTIMIZED_BLOCK_TITLE, "", OPTIMIZED_BLOCK_NOTE, ""]
    for suggestion in suggestions:
        lines.append(
            "- [{}] {}".format(
                suggestion.get("suggestion_id", ""), suggestion.get("suggestion", "")
            )
        )
        trigger = suggestion.get("trigger")
        if trigger:
            lines.append("  - 触发依据：{}".format(trigger))
    return base_prompt + separator + "\n".join(lines) + "\n"
