"""研判历史：会话内追加式快照（data-model §1.2 / contracts/export-history.md §2）。

对外 API：
- record_history_entry(history, alert, result, triage_time) -> list   研判成功后追加（FR-106）
- set_history_confirmed(history, alert_id) -> list                    确认后同步最新条目（FR-106/H-2）

纯函数：输入列表、返回新列表，由 app.py 写回 session_state（与 001 state.py 风格一致）。
不变量：H-1 追加式（不覆盖/不删除/不重排）；H-2 confirmed 随 confirm 同步最新条目；
H-3 历史只读（界面操作不得直接改条目，confirmed 同步由状态机驱动）。
"""

from __future__ import annotations

from copy import deepcopy

SNAPSHOT_FIELDS = (
    "alert_id",
    "alert_name",
    "event_time",
    "disposition",
    "risk_level",
    "attack_type",
    "summary",
)


def record_history_entry(
    history: list[dict], alert: dict, result: dict, triage_time: str
) -> list[dict]:
    """研判成功后追加一条历史快照（契约 §2 表 1 + 003 §3.1）。

    快照字段：alert_id / alert_name / event_time / disposition / risk_level /
    attack_type / summary / confirmed=False / triage_time（YYYY-MM-DD HH:MM:SS）/
    attack_techniques（可选的映射只读快照，缺失时记 []，FR-308）。
    返回新列表；原列表不变（纯函数）。
    """
    entry = {field: alert.get(field) for field in SNAPSHOT_FIELDS}
    entry["disposition"] = result.get("disposition")
    entry["risk_level"] = result.get("risk_level")
    entry["attack_type"] = result.get("attack_type")
    entry["summary"] = result.get("summary")
    # 映射快照逐条复制，避免历史条目与结果 dict 共享可变引用（H-3 只读）
    entry["attack_techniques"] = [dict(item) for item in result.get("attack_techniques") or []]
    # 004：enrichment 为可选字段——存在才记录（旧结果无字段则不写，兼容 001/002/003 历史）
    if result.get("enrichment"):
        entry["enrichment"] = deepcopy(result["enrichment"])
    entry["confirmed"] = False
    entry["triage_time"] = triage_time
    return [*history, entry]


def set_history_confirmed(history: list[dict], alert_id: str) -> list[dict]:
    """确认成功后把该告警**最新**一条历史置 confirmed=True（H-2）。

    无匹配条目时原样返回（幂等，不报错）。只更新最新一条，保留历史快照语义
    （重复研判的旧记录 confirmed 状态不被追溯改写）。
    """
    for i in range(len(history) - 1, -1, -1):
        if history[i]["alert_id"] == alert_id:
            updated = [dict(entry) for entry in history]
            updated[i]["confirmed"] = True
            return updated
    return list(history)
