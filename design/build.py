"""构建 AlertCopilot 高保真界面原型（单文件 HTML）。

把真实告警数据 + Mock 研判结果注入 design/src/shell.html，
内联 app.css / app.js，输出 design/alertcopilot-console.html。

用法：python3 design/build.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from alertcopilot.services.ai_provider import MockProvider  # noqa: E402
from alertcopilot.services.ai_service import run_triage  # noqa: E402
from alertcopilot.services.alert_service import load_alerts  # noqa: E402
from alertcopilot.services.enrichment import (  # noqa: E402
    asset_importance_label,
    threat_intel_label,
)
from alertcopilot.services.feedback import FEEDBACK_LABELS  # noqa: E402
from alertcopilot.services.grouping import build_alert_groups  # noqa: E402
from alertcopilot.services.smart_grouping import (  # noqa: E402
    build_smart_groups,
    merge_smart_groups,
)

SRC = ROOT / "design" / "src"
OUT = ROOT / "design" / "alertcopilot-console.html"

SEED_TIME = "2026-12-01 21:58:04"


def build_entries(alerts: list[dict]) -> tuple[list[dict], dict]:
    """构造展示条目（与 app.py 同一条管线：预埋聚合 → 智能聚合 → 合并）。"""
    entries, groups, _invalid = build_alert_groups(alerts)
    smart, coverage = build_smart_groups(alerts)
    merged = merge_smart_groups(entries, smart)

    out: list[dict] = []
    for entry in merged:
        if "master" not in entry:
            out.append({
                "kind": "alert",
                "id": entry["alert_id"],
                "name": entry["alert_name"],
                "severity": entry["original_severity"],
                "source_ip": entry["source_ip"],
                "target_ip": entry["target_ip"],
                "event_time": entry["event_time"],
                "count": 0,
                "children": [],
            })
            continue

        master = entry["master"]
        heuristic = entry.get("group_kind") == "heuristic"
        if heuristic:
            kids = [
                {"id": a["alert_id"], "name": a["alert_name"]}
                for a in entry.get("similar_alerts", [])
            ]
        else:
            group = groups[master["alert_id"]]
            kids = [{"id": d["alert_id"], "name": d["alert_name"]} for d in group.duplicates]

        out.append({
            "kind": "heuristic" if heuristic else "prebuilt",
            "id": master["alert_id"],
            "name": master["alert_name"],
            "severity": master["original_severity"],
            "source_ip": master["source_ip"],
            "target_ip": master["target_ip"],
            "event_time": master["event_time"],
            "count": len(kids),
            "children": kids,
            "reason": entry.get("similarity_reason", "") if heuristic else "",
        })
    return out, coverage


def main() -> None:
    alerts = load_alerts(str(ROOT / "alertcopilot/data/alerts.json"))
    by_id = {a["alert_id"]: a for a in alerts}
    entries, coverage = build_entries(alerts)

    provider = MockProvider()
    results: dict[str, dict] = {}
    for alert in alerts:
        result = run_triage(alert, provider, alerts)
        result["triage_time"] = SEED_TIME
        results[alert["alert_id"]] = result

    # 预置状态：让原型开场即覆盖 review / confirmed / failed 三种关键态
    states = {a["alert_id"]: "pending" for a in alerts}
    states["ALT-002"] = "review"
    states["ALT-003"] = "review"
    states["ALT-014"] = "confirmed"
    states["ALT-005"] = "failed"

    seeded = {"ALT-002": results["ALT-002"], "ALT-003": results["ALT-003"], "ALT-014": results["ALT-014"]}

    history = [
        {
            "alert_id": aid,
            "name": by_id[aid]["alert_name"],
            "disposition": r["disposition"],
            "risk": r["risk_level"],
            "time": r["triage_time"],
            "confirmed": aid == "ALT-014",
        }
        for aid, r in seeded.items()
    ]

    def fb(aid: str, kind: str, reason: str) -> dict:
        r = results[aid]
        return {
            "alert_id": aid,
            "type": kind,
            "reason": reason,
            "disposition": r["disposition"],
            "risk": r["risk_level"],
            "time": r["triage_time"],
        }

    feedback = [
        fb("ALT-002", "misjudged", "来源 IP 属内部扫描器，非攻击流量"),
        fb("ALT-003", "misjudged", "已确认为运维批量登录，风险等级偏高"),
        fb("ALT-014", "useful", ""),
    ]

    # 场景断言：S-1 建议依赖两条同场景误判
    assert by_id["ALT-002"]["scenario"] == by_id["ALT-003"]["scenario"] == "ssh_bruteforce"

    threat_keys = {
        r["enrichment"]["threat_intel"]
        for r in results.values()
        if r.get("enrichment")
    }

    payload = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "alerts": by_id,
        "entries": entries,
        "results": results,
        "coverage": coverage,
        "labels": {
            "threat_intel": {k: threat_intel_label(k) for k in threat_keys},
            "asset_importance": {k: asset_importance_label(k) for k in ("critical", "important", "normal")},
            "feedback": FEEDBACK_LABELS,
        },
        "initial": {
            "selected": "ALT-003",
            "expanded": ["ALT-014"],
            "states": states,
            "results": seeded,
            "history": history,
            "feedback": feedback,
            "errors": {
                "ALT-005": {
                    "title": "AI 服务连接失败或超时",
                    "detail": "请求 /chat/completions 超时（30s）。请检查网络连通性与模型端点配置后重试；也可切换为模拟研判模式继续演示。",
                    "code": "network_error",
                }
            },
        },
    }

    css = (SRC / "app.css").read_text(encoding="utf-8")
    js = (SRC / "app.js").read_text(encoding="utf-8")
    shell = (SRC / "shell.html").read_text(encoding="utf-8")

    html = (
        shell.replace("/*__CSS__*/", css, 1)
        .replace("/*__DATA__*/", json.dumps(payload, ensure_ascii=False), 1)
        .replace("/*__JS__*/", js, 1)
    )
    OUT.write_text(html, encoding="utf-8")

    print(f"entries={len(entries)} coverage={coverage}")
    print(f"states review/confirmed/failed = "
          f"{sum(1 for v in states.values() if v == 'review')}/"
          f"{sum(1 for v in states.values() if v == 'confirmed')}/"
          f"{sum(1 for v in states.values() if v == 'failed')}")
    print(f"output -> {OUT} ({OUT.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
