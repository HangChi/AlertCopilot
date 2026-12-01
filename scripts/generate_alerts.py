#!/usr/bin/env python3
"""生成 AlertCopilot 模拟告警数据（30 条，四类场景）。

数据来源声明：
本 Demo 的告警数据由本脚本自行生成，参考常见安全告警字段和演示场景构造，
未采集真实企业日志，也未连接真实网络设备。示例 IP 使用文档保留地址
（203.0.113.x，RFC 5737）或模拟内网地址（10.x）；所有用户、资产、日志和
事件均为虚构内容。

用法：python scripts/generate_alerts.py
产物：alertcopilot/data/alerts.json（字段契约见 specs/001-soc-alert-triage/contracts/alerts-data.md）
"""

from __future__ import annotations

import json
import random
import re
from datetime import datetime, timedelta
from pathlib import Path

# ── 固定随机种子：保证样本可复现（演示稳定性，宪法 IV）──
RANDOM_SEED = 42
ALERT_COUNT = 30

# ── 虚构资产与用户（仅演示用）──
ASSETS = ["业务服务器-01", "业务服务器-02", "办公终端-07", "数据库节点-01", "Web 前端-03"]
USERS = ["zhang.wei", "li.na", "wang.fang", "chen.jun", "admin_demo", "ops_robot"]
# 保留地址（RFC 5737）与模拟内网
PUBLIC_IPS = ["203.0.113.{}".format(i) for i in range(1, 40)]
INTERNAL_IPS = ["10.0.0.{}".format(i) for i in range(1, 30)]


def _iso_ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _pick(seq, rng: random.Random):
    return seq[rng.randrange(len(seq))]


def _make_ssh_bruteforce(rng: random.Random, base: datetime, idx: int) -> dict:
    src = _pick(PUBLIC_IPS, rng)
    dst = _pick(INTERNAL_IPS[:5], rng)  # 主要打业务服务器
    failed = rng.choice([12, 18, 25, 40, 60, 8])
    window = rng.choice([3, 5, 8, 15, 30])
    user = rng.choice(["root", "admin_demo", "zhang.wei"])
    return {
        "alert_id": "ALT-{:03d}".format(idx),
        "alert_name": "SSH 暴力破解",
        "event_time": _iso_ts(base - timedelta(minutes=rng.randint(2, 60))),
        "source_ip": src,
        "target_ip": dst,
        "asset_name": dst,
        "rule_name": "SSH Brute Force Detection",
        "original_severity": "HIGH" if failed >= 10 else "MEDIUM",
        "raw_log": "ssh: authentication failed for {} from {} (port 22)".format(user, src),
        "context": {
            "failed_count": failed,
            "time_window_min": window,
            "user_name": user,
        },
        "scenario": "ssh_bruteforce",
    }


def _make_anomalous_login(rng: random.Random, base: datetime, idx: int) -> dict:
    user = _pick(USERS, rng)
    src = _pick(PUBLIC_IPS[10:], rng)
    dst = _pick(INTERNAL_IPS[:5], rng)
    return {
        "alert_id": "ALT-{:03d}".format(idx),
        "alert_name": "异常登录",
        "event_time": _iso_ts(base - timedelta(minutes=rng.randint(2, 40))),
        "source_ip": src,
        "target_ip": dst,
        "asset_name": dst,
        "rule_name": "Anomalous Login Detection",
        "original_severity": "MEDIUM",
        "raw_log": "login: user {} authenticated from {} (unusual geo-location)".format(user, src),
        "context": {
            "user_name": user,
            "usual_geo": _pick(["上海", "南京", "北京"], rng),
            "login_geo": _pick(["海外", "未知", "其他地区"], rng),
            "device_new": rng.choice([True, False]),
        },
        "scenario": "anomalous_login",
    }


def _make_port_scan(rng: random.Random, base: datetime, idx: int) -> dict:
    src = _pick(PUBLIC_IPS[:8], rng)
    dst = _pick(INTERNAL_IPS[:5], rng)
    ports = rng.sample([22, 80, 443, 3306, 3389, 6379, 8080], k=rng.randint(3, 6))
    return {
        "alert_id": "ALT-{:03d}".format(idx),
        "alert_name": "端口扫描",
        "event_time": _iso_ts(base - timedelta(minutes=rng.randint(1, 30))),
        "source_ip": src,
        "target_ip": dst,
        "asset_name": dst,
        "rule_name": "Port Scan Detection",
        "original_severity": "MEDIUM",
        "raw_log": "ids: TCP SYN scan detected from {} targeting ports {}".format(src, ",".join(map(str, ports))),
        "context": {
            "ports_scanned": ports,
            "syn_count": rng.randint(200, 2000),
            "time_window_min": rng.choice([1, 2, 5]),
        },
        "scenario": "port_scan",
    }


def _make_normal_login(rng: random.Random, base: datetime, idx: int) -> dict:
    user = _pick(USERS, rng)
    dst = _pick(INTERNAL_IPS[:5], rng)
    hour = rng.choice([9, 10, 14, 15, 16])
    return {
        "alert_id": "ALT-{:03d}".format(idx),
        "alert_name": "正常登录",
        "event_time": _iso_ts(base.replace(hour=hour, minute=rng.randint(0, 59))),
        "source_ip": _pick(INTERNAL_IPS[5:], rng),  # 内网办公 IP
        "target_ip": dst,
        "asset_name": dst,
        "rule_name": "Successful Login",
        "original_severity": "LOW",
        "raw_log": "login: user {} authenticated successfully from {} via SSO".format(user, dst),
        "context": {
            "user_name": user,
            "auth_method": "SSO",
            "device_known": True,
            "business_hour": True,
        },
        "scenario": "normal_login",
    }


def _make_duplicate(rng: random.Random, base: datetime, idx: int) -> dict:
    """同一事件被不同规则重复告警（演示重复场景，不实现自动聚合）。"""
    src = _pick(PUBLIC_IPS[:8], rng)
    dst = _pick(INTERNAL_IPS[:5], rng)
    user = _pick(USERS, rng)
    rule = rng.choice(["Web Login Bruteforce", "Account Password Spray", "SSH Bruteforce Variant"])
    return {
        "alert_id": "ALT-{:03d}".format(idx),
        "alert_name": "重复告警（{}）".format(rule),
        "event_time": _iso_ts(base - timedelta(minutes=rng.randint(1, 15))),
        "source_ip": src,
        "target_ip": dst,
        "asset_name": dst,
        "rule_name": rule,
        "original_severity": rng.choice(["MEDIUM", "LOW"]),
        "raw_log": "{}: repeated authentication failure for {} from {}".format(rule, user, src),
        "context": {
            "user_name": user,
            "duplicate_of": "ALT-{:03d}".format(rng.randint(1, 5)),  # 指向同场景告警
            "failed_count": rng.randint(3, 9),
        },
        "scenario": "duplicate",
    }


def main() -> None:
    rng = random.Random(RANDOM_SEED)
    now = datetime.now().replace(microsecond=0)

    alerts: list[dict] = []
    makers = [
        ("ssh_bruteforce", 6, _make_ssh_bruteforce),
        ("anomalous_login", 5, _make_anomalous_login),
        ("port_scan", 5, _make_port_scan),
        ("normal_login", 8, _make_normal_login),
        ("duplicate", 6, _make_duplicate),
    ]
    idx = 1
    for _scenario, count, maker in makers:
        for _ in range(count):
            alerts.append(maker(rng, now, idx))
            idx += 1

    # 唯一性断言（data-model I-1）：生成期即保证，加载期再断言
    ids = [a["alert_id"] for a in alerts]
    assert len(ids) == len(set(ids)), "alert_id 必须唯一"
    assert len(alerts) == ALERT_COUNT, "必须生成 {} 条".format(ALERT_COUNT)

    payload = {
        "version": 1,
        "generated_by": "scripts/generate_alerts.py",
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "data_source": "simulated",
        "alerts": alerts,
    }

    out = Path(__file__).resolve().parent.parent / "alertcopilot" / "data" / "alerts.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("已生成 {} 条模拟告警 → {}".format(len(alerts), out))


if __name__ == "__main__":
    main()
