/* ============================================================
   AlertCopilot Triage Console — Prototype interactions
   状态机：pending → analyzing → review → confirmed (失败 → failed)
   ============================================================ */
(function () {
  'use strict';

  const D = window.__DATA__;
  const $ = (s, r) => (r || document).querySelector(s);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));

  const FILTERS = [
    { k: 'all', label: '全部' },
    { k: 'HIGH', label: 'HIGH' },
    { k: 'MEDIUM', label: 'MEDIUM' },
    { k: 'LOW', label: 'LOW' }
  ];

  const DISP = {
    suspicious: { zh: '疑似恶意', color: 'var(--warn)' },
    benign_likely: { zh: '可能良性', color: 'var(--low)' },
    insufficient_evidence: { zh: '证据不足', color: 'var(--unk)' }
  };

  const ST_LABEL = {
    pending: '待研判', analyzing: '研判中', review: '待确认', confirmed: '已确认', failed: '研判失败'
  };

  const RISK_PCT = { HIGH: 100, MEDIUM: 66, LOW: 36, UNKNOWN: 10 };
  const RISK_LEVEL = { HIGH: '3/3', MEDIUM: '2/3', LOW: '1/3', UNKNOWN: '—' };

  const S = {
    view: 'queue',
    filter: 'all',
    query: '',
    selected: D.initial.selected,
    expanded: new Set(D.initial.expanded || []),
    techOpen: new Set(),
    states: Object.assign({}, D.initial.states),
    results: Object.assign({}, D.initial.results),
    errors: Object.assign({}, D.initial.errors || {}),
    history: (D.initial.history || []).slice(),
    feedback: (D.initial.feedback || []).slice(),
    reason: {},
    optimized: false,
    step: 0,
    logOpen: new Set()
  };

  /* ── 基础工具 ── */
  const time = (t) => String(t || '').slice(11, 16) || '—';
  const stateOf = (id) => S.states[id] || 'pending';
  const alertOf = (id) => D.alerts[id];

  function entryFor(id) {
    const hit = D.entries.find((e) => e.id === id);
    if (hit) return hit;
    const a = D.alerts[id];
    if (!a) return null;
    return {
      kind: 'alert', id, name: a.alert_name, severity: a.original_severity,
      source_ip: a.source_ip, target_ip: a.target_ip, event_time: a.event_time, count: 0, children: []
    };
  }

  function filteredByQuery() {
    const q = S.query.trim().toLowerCase();
    if (!q) return D.entries;
    return D.entries.filter((e) => {
      const a = D.alerts[e.id] || {};
      return [e.id, e.name, a.source_ip, a.target_ip, a.rule_name, a.scenario, e.name]
        .filter(Boolean).some((v) => String(v).toLowerCase().includes(q));
    });
  }

  function visibleEntries() {
    const base = filteredByQuery();
    return S.filter === 'all' ? base : base.filter((e) => e.severity === S.filter);
  }

  function toast(msg) {
    const host = $('#toasts');
    while (host.children.length >= 2) host.firstElementChild.remove();
    const el = document.createElement('div');
    el.className = 'toast';
    el.innerHTML = '<svg class="ic"><use href="#i-check"/></svg>' + esc(msg);
    $('#toasts').appendChild(el);
    setTimeout(() => {
      el.style.transition = 'opacity .2s, transform .2s';
      el.style.opacity = '0';
      el.style.transform = 'translateY(6px)';
      setTimeout(() => el.remove(), 220);
    }, 2400);
  }

  /* ── 队列 ── */
  function rowHTML(e) {
    const sel = e.id === S.selected;
    const st = stateOf(e.id);
    const open = S.expanded.has(e.id);
    const kids = e.count && open ? e.children.map(childHTML).join('') : '';
    const badge = e.count
      ? `<span class="tag ${e.kind === 'heuristic' ? 'smart' : 'dup'}">+${e.count}</span>`
      : '';
    return `
      <div class="qrow s-${esc(e.severity)}" role="option" aria-selected="${sel}" data-act="select" data-id="${esc(e.id)}">
        <div class="qmain">
          <div class="qname"><span class="txt">${esc(e.name)}</span>${badge}</div>
          <div class="qmeta">
            <span>${esc(e.id)}</span><span class="dot">·</span>
            <span class="ip">${esc(e.source_ip)}</span><span class="dot">·</span>
            <span>${time(e.event_time)}</span>
          </div>
        </div>
        <div class="qright">
          <span class="st st-${st}">${ST_LABEL[st]}</span>
          ${e.count ? `<button class="expander" data-act="toggle" data-id="${esc(e.id)}" aria-expanded="${open}" aria-label="展开聚合明细">
            <svg class="ic"><use href="#i-chevron"/></svg></button>` : ''}
        </div>
        ${kids}
      </div>`;
  }

  function childHTML(c) {
    return `<div class="qchild">
      <span>${esc(c.id)}</span>
      <span class="nm">${esc(c.name)}</span>
      <button class="link-btn" data-act="view-child" data-id="${esc(c.id)}">查看</button>
    </div>`;
  }

  function renderQueue() {
    const base = filteredByQuery();
    const counts = { all: base.length, HIGH: 0, MEDIUM: 0, LOW: 0 };
    base.forEach((e) => { if (counts[e.severity] != null) counts[e.severity] += 1; });
    const vis = visibleEntries();

    $('#qcount').textContent = vis.length;
    const pending = vis.filter((e) => stateOf(e.id) === 'pending').length;
    const high = vis.filter((e) => e.severity === 'HIGH').length;
    $('#stats').innerHTML = `
      <div class="stat"><div class="stat-l">当前条目</div><div class="stat-v">${vis.length}</div></div>
      <div class="stat is-high"><div class="stat-l">高风险</div><div class="stat-v">${high}</div></div>
      <div class="stat is-pending"><div class="stat-l">待研判</div><div class="stat-v">${pending}</div></div>`;

    $('#filters').innerHTML = FILTERS.map((f) => `
      <button class="s-${f.k}" data-act="filter" data-f="${f.k}" aria-pressed="${S.filter === f.k}">
        ${f.label}<span class="n">${counts[f.k]}</span>
      </button>`).join('');

    const list = $('#qlist');
    const sc = list.scrollTop;
    list.innerHTML = vis.length
      ? vis.map(rowHTML).join('')
      : `<div class="qempty"><svg class="ic"><use href="#i-search"/></svg><div>没有匹配的告警</div>
         <div style="margin-top:4px;font-size:11.5px">试试清空搜索条件</div></div>`;
    list.scrollTop = sc;

    $('#qfoot').innerHTML =
      `统计口径：条目数按过滤后计算，聚合条目计 1 · 原始样本 30 条 · 智能聚合覆盖 ${D.coverage.grouped}/${D.coverage.considered} 条`;
  }

  /* ── 工作区头部 ── */
  function headHTML(e) {
    const a = alertOf(e.id);
    const st = stateOf(e.id);
    const confirmed = st === 'confirmed';

    let actions = `<span class="pill info" title="当前为模拟研判模式"><svg class="ic ic-sm"><use href="#i-spark"/></svg>模拟研判</span>`;
    if (st === 'analyzing') {
      actions += `<button class="btn" disabled><svg class="ic ic-sm"><use href="#i-reload"/></svg>研判中…</button>`;
    } else if (st === 'failed') {
      actions += `<button class="btn btn-primary" data-act="triage"><svg class="ic ic-sm"><use href="#i-reload"/></svg>重试研判</button>`;
    } else if (st === 'pending') {
      actions += `<button class="btn btn-primary" data-act="triage"><svg class="ic ic-sm"><use href="#i-spark"/></svg>开始 AI 研判</button>`;
    } else {
      actions += `<button class="btn btn-ghost" data-act="triage"><svg class="ic ic-sm"><use href="#i-reload"/></svg>重新研判</button>`;
      actions += confirmed
        ? `<button class="btn btn-ok" disabled><svg class="ic ic-sm"><use href="#i-check"/></svg>已确认</button>`
        : `<button class="btn btn-ok" data-act="confirm"><svg class="ic ic-sm"><use href="#i-check"/></svg>确认研判</button>`;
    }

    return `
      <div class="ws-head-main">
        <div class="ws-crumb">
          <span>告警队列</span><span class="sep">/</span>
          <span>${esc(e.id)}</span><span class="sep">/</span>
          <span>${esc(a.scenario)}</span>
        </div>
        <div class="ws-title-row">
          <span class="sev s-${esc(e.severity)} sev-lg">${esc(e.severity)}</span>
          <h2 class="ws-title">${esc(e.name)}</h2>
          <span class="st st-${st}">${ST_LABEL[st]}</span>
          ${e.count ? `<span class="tag ${e.kind === 'heuristic' ? 'smart' : 'dup'}">聚合 +${e.count}</span>` : ''}
        </div>
        <div class="ws-sub">
          <span>${esc(a.source_ip)} → ${esc(a.target_ip)}</span><span>·</span>
          <span>${esc(a.event_time)}</span><span>·</span>
          <span>${esc(a.rule_name)}</span>
        </div>
      </div>
      <div class="ws-actions">${actions}</div>`;
  }

  /* ── 告警摘要卡 ── */
  function kv(k, v) {
    return `<div class="kv-i"><div class="kv-k">${k}</div><div class="kv-v">${esc(v || '—')}</div></div>`;
  }

  function summaryCard(e) {
    const a = alertOf(e.id);
    const ctx = a.context || {};
    const chips = Object.entries(ctx)
      .map(([k, v]) => `<span class="chip">${esc(k)} <b>${esc(v)}</b></span>`).join('');
    const log = a.raw_log || '（无原始日志）';
    const long = log.length > 140;
    const open = S.logOpen.has(e.id);

    const groupNote = e.count ? `
      <div class="chips" style="margin-top:10px">
        <span class="chip"><b>${e.count}</b> 条同类告警已聚合</span>
        <span class="chip">${e.kind === 'heuristic' ? '启发式相似度' : '预埋重复引用'}</span>
        ${e.reason ? `<span class="chip">${esc(e.reason)}</span>` : ''}
      </div>` : '';

    return `
      <section class="card view-enter">
        <h3 class="card-h">
          <svg class="ic"><use href="#i-file"/></svg>告警原始信息
          <span class="grow"></span>
          <button class="iconbtn" data-act="copy" data-id="${esc(e.id)}" title="复制原始 JSON" aria-label="复制原始 JSON">
            <svg class="ic"><use href="#i-copy"/></svg></button>
        </h3>
        <div class="kv">
          ${kv('来源 IP', a.source_ip)}${kv('目标 IP', a.target_ip)}${kv('资产名', a.asset_name)}
          ${kv('触发规则', a.rule_name)}${kv('场景', a.scenario)}${kv('事件时间', a.event_time)}
        </div>
        <div class="logbox ${long && !open ? 'clip' : ''}" style="${open ? 'max-height:none' : ''}">${esc(log)}</div>
        ${long ? `<button class="link-btn" data-act="log-more" data-id="${esc(e.id)}" style="margin-top:4px">${open ? '收起日志' : '展开完整日志'}</button>` : ''}
        ${chips ? `<div class="chips">${chips}</div>` : ''}
        ${groupNote}
      </section>`;
  }

  /* ── 研判区 ── */
  function pendingCard() {
    return `
      <section class="card cta view-enter">
        <div class="ring"><svg class="ic"><use href="#i-spark"/></svg></div>
        <h3>尚未进行 AI 研判</h3>
        <p>AI 将输出行为定性、风险等级、攻击类型、证据、信息缺口与处置建议。<br>
           每一项都可逐项复核，最终决策仍由分析师作出。</p>
        <button class="btn btn-primary" data-act="triage">
          <svg class="ic ic-sm"><use href="#i-spark"/></svg>开始 AI 研判
        </button>
        <div class="hint">快捷键 <kbd class="k">Enter</kbd> 可直接触发</div>
      </section>`;
  }

  const STEPS = ['读取告警字段与原始日志', '关联资产重要性与威胁情报', '调用模型生成结构化研判', '校验枚举值并规范化 ATT&CK 映射'];

  function analyzingCard() {
    return `
      <section class="card view-enter">
        <h3 class="card-h"><svg class="ic"><use href="#i-spark"/></svg>AI 研判进行中</h3>
        <div class="skeleton"><i></i><i></i><i></i><i></i></div>
        <div class="steps">
          ${STEPS.map((s, i) => {
            const cls = i < S.step ? 'done' : i === S.step ? 'active' : '';
            const bul = i < S.step
              ? '<span class="bul"><svg class="ic"><use href="#i-check"/></svg></span>'
              : '<span class="bul"></span>';
            return `<div class="step ${cls}">${bul}${esc(s)}</div>`;
          }).join('')}
        </div>
      </section>`;
  }

  function failedCard(e) {
    const err = S.errors[e.id] || { title: 'AI 服务连接失败或超时', detail: '请检查网络与模型配置后重试。' };
    return `
      <section class="errbox view-enter">
        <div class="errbox-h"><svg class="ic"><use href="#i-alert"/></svg>${esc(err.title)}</div>
        <p>${esc(err.detail)}</p>
        <code>${esc(err.code || 'network_error')}</code>
        <div style="display:flex;gap:8px;margin-top:2px">
          <button class="btn btn-primary btn-sm" data-act="triage">
            <svg class="ic ic-sm"><use href="#i-reload"/></svg>重试研判</button>
          <button class="btn btn-sm" data-act="nav" data-view="feedback">查看反馈设置</button>
        </div>
      </section>`;
  }

  function verdictCard(e, r, st) {
    const sev = r.risk_level;
    const disp = DISP[r.disposition] || { zh: r.disposition, color: 'var(--text)' };
    const seg = RISK_PCT[sev] != null ? RISK_PCT[sev] : 10;
    const confirmed = st === 'confirmed';
    const delta = sev === e.severity
      ? `与原始等级一致（${esc(e.severity)}）`
      : `<span style="color:var(--text-2)">原始 ${esc(e.severity)}</span> → 复核 ${esc(sev)}`;

    return `
      <section class="verdict s-${esc(sev)} view-enter">
        ${confirmed ? `<div class="conf-banner"><svg class="ic"><use href="#i-check"/></svg>
          已确认 — 该告警处置完成，确认结果已写入研判历史。</div>` : ''}
        <div class="verdict-top">
          <div class="verdict-cell">
            <div class="lbl">行为定性</div>
            <div class="val" style="color:${disp.color}">${esc(disp.zh)}</div>
          </div>
          <div class="verdict-vr"></div>
          <div class="verdict-cell">
            <div class="lbl">风险等级</div>
            <div class="val sevv">${esc(sev)}</div>
            <div class="grade-row"><div class="grade"><i style="width:${seg}%"></i></div>
              <span class="grade-n">${RISK_LEVEL[sev] || '—'}</span></div>
            <div class="hint" style="margin-top:5px">${delta}</div>
          </div>
          <div class="verdict-vr"></div>
          <div class="verdict-cell verdict-grow">
            <div class="lbl">攻击类型</div>
            <div class="val" style="font-size:16px;font-weight:600">${esc(r.attack_type)}</div>
            <div class="hint" style="margin-top:5px">ATT&amp;CK ${(r.attack_techniques || []).length} 项映射 · 置信度见下方</div>
          </div>
        </div>
        <p class="verdict-sum">${esc(r.summary)}</p>
        <div class="verdict-meta">
          <span class="pill"><svg class="ic ic-sm"><use href="#i-clock"/></svg>${esc(r.triage_time || '—')}</span>
          <span class="pill info">模拟研判 · MockProvider</span>
          <span class="pill"><svg class="ic ic-sm"><use href="#i-list-check"/></svg>${(r.evidence || []).length} 条证据 · ${(r.uncertainties || []).length} 项信息缺口</span>
        </div>
      </section>`;
  }

  function techCard(e, r) {
    const list = r.attack_techniques || [];
    if (!list.length) {
      const a = alertOf(e.id);
      const ph = a.scenario === 'normal_login'
        ? '良性行为，不映射攻击技术。'
        : a.scenario === 'duplicate'
          ? '重复告警不单独映射技术——请参考聚合组主告警的映射结果。'
          : '未匹配到已知 ATT&CK 技术。';
      return `
        <section class="card">
          <h3 class="card-h"><svg class="ic"><use href="#i-target"/></svg>ATT&amp;CK 技术映射</h3>
          <div class="empty-inline">${esc(ph)}</div>
        </section>`;
    }
    const CONF = { high: 3, medium: 2, low: 1 };
    return `
      <section class="card">
        <h3 class="card-h"><svg class="ic"><use href="#i-target"/></svg>ATT&amp;CK 技术映射
          <span class="grow"></span><span style="font-weight:400;text-transform:none;letter-spacing:0">点击查看技术说明</span>
        </h3>
        <div class="techs">
          ${list.map((t) => {
            const key = e.id + ':' + t.technique_id;
            const open = S.techOpen.has(key);
            const c = CONF[t.confidence] || 0;
            return `
              <div class="tech-wrap ${open ? 'is-open' : ''}">
                <button class="tech" data-act="tech" data-key="${esc(key)}" aria-expanded="${open}">
                  <span class="tech-id">${esc(t.technique_id)}</span>
                  <span class="tech-name"><b>${esc(t.name)}</b><span>${esc(t.tactic)}</span></span>
                  <span class="tech-conf">
                    <span class="dots">${[1, 2, 3].map((k) => `<i class="${k <= c ? 'on' : ''}"></i>`).join('')}</span>
                    置信度 ${t.confidence === 'high' ? '高' : t.confidence === 'medium' ? '中' : '低'}
                  </span>
                </button>
                ${open ? `<div class="tech-desc">${esc(t.description || '（暂无技术说明）')}
                  <div style="margin-top:6px"><a href="https://attack.mitre.org/techniques/${esc(t.technique_id.replace('.', '/'))}/"
                     target="_blank" rel="noopener">MITRE ATT&amp;CK 官方参考 ↗</a></div></div>` : ''}
              </div>`;
          }).join('')}
        </div>
      </section>`;
  }

  function blockCard(title, icon, items, kind) {
    const empty = '（无）';
    let body;
    if (!items || !items.length) {
      body = `<div class="empty-inline">${empty}</div>`;
    } else if (kind === 'ev') {
      body = `<ol class="ev">${items.map((x) => `<li>${esc(x)}</li>`).join('')}</ol>`;
    } else if (kind === 'unc') {
      body = `<ul class="unc">${items.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`;
    } else {
      body = `<ul class="rec">${items.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`;
    }
    return `
      <section class="block">
        <div class="block-h"><svg class="ic"><use href="#${icon}"/></svg>${title}
          <span class="n">${(items || []).length}</span></div>
        <div class="block-b">${body}</div>
      </section>`;
  }

  function triageSection(e) {
    const st = stateOf(e.id);
    if (st === 'analyzing') return analyzingCard();
    if (st === 'failed') return failedCard(e);
    const r = S.results[e.id];
    if (!r) return pendingCard();
    return `
      ${verdictCard(e, r, st)}
      ${techCard(e, r)}
      ${blockCard('证据（直接可见）', 'i-quote', r.evidence, 'ev')}
      ${blockCard('信息缺口 / 推断', 'i-help', r.uncertainties, 'unc')}
      ${blockCard('处置建议', 'i-list-check', r.recommendations, 'rec')}`;
  }

  /* ── 侧栏 ── */
  const ASSET = { critical: ['关键资产', 'var(--high)', 100], important: ['重要资产', 'var(--med)', 66], normal: ['普通资产', 'var(--low)', 33] };

  function enrichCard(r) {
    const en = r.enrichment;
    if (!en) return '';
    const [az, ac] = ASSET[en.asset_importance] || ASSET.normal;
    const ha = en.historical_activity || {};
    const ti = en.threat_intel || 'unknown';
    const tiLabel = D.labels.threat_intel[ti] || ti;
    const tiTone = ti === 'unknown' ? 'var(--text-2)' : 'var(--high)';
    return `
      <section class="card">
        <h3 class="card-h"><svg class="ic"><use href="#i-layers"/></svg>上下文丰富</h3>
        <div class="enrich">
          <div class="enrich-i">
            <svg class="ic"><use href="#i-box"/></svg>
            <div style="flex:1">
              <div class="enrich-k">资产重要性</div>
              <div class="enrich-v" style="color:${ac}">${esc(az)}<small>${esc(en.asset_importance_note || '内置资产重要性表')}</small></div>
            </div>
          </div>
          <div class="enrich-i">
            <svg class="ic"><use href="#i-clock"/></svg>
            <div style="flex:1">
              <div class="enrich-k">历史行为</div>
              <div class="enrich-v">${esc(ha.note || '无历史数据')}</div>
            </div>
          </div>
          <div class="enrich-i">
            <svg class="ic"><use href="#i-shield"/></svg>
            <div style="flex:1">
              <div class="enrich-k">威胁情报</div>
              <div class="enrich-v" style="color:${tiTone}">${esc(tiLabel)}<small class="mono">${esc(ti)}</small></div>
            </div>
          </div>
        </div>
        <div class="hint">来源：内置资产重要性表 / 告警历史实时统计 / 内置威胁情报表（演示数据）</div>
      </section>`;
  }

  function exportCard(e) {
    return `
      <section class="card">
        <h3 class="card-h"><svg class="ic"><use href="#i-download"/></svg>导出研判结果</h3>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px">
          <button class="btn btn-sm" data-act="export" data-fmt="json">
            <svg class="ic ic-sm"><use href="#i-file"/></svg>JSON</button>
          <button class="btn btn-sm" data-act="export" data-fmt="md">
            <svg class="ic ic-sm"><use href="#i-file"/></svg>Markdown</button>
        </div>
        <div class="hint">浏览器端生成下载，不写服务端磁盘。文件名 <span class="mono">${esc(e.id)}-triage.*</span></div>
      </section>`;
  }

  function feedbackCard(e) {
    const r = S.results[e.id];
    const existing = S.feedback.find((f) => f.alert_id === e.id);
    if (existing) {
      return `
        <section class="card">
          <h3 class="card-h"><svg class="ic"><use href="#i-flag"/></svg>研判质量反馈</h3>
          <div class="pill ok" style="width:100%;justify-content:flex-start">
            <svg class="ic ic-sm"><use href="#i-check"/></svg>
            已反馈：${esc(D.labels.feedback[existing.type] || existing.type)} · ${esc(existing.time.slice(11, 16))}
          </div>
          <div class="hint">同一研判重复提交不会重复记录（幂等键：告警 ID + 研判时间）。</div>
        </section>`;
    }
    return `
      <section class="card">
        <h3 class="card-h"><svg class="ic"><use href="#i-flag"/></svg>研判质量反馈
          <span class="grow"></span><span style="font-weight:400;text-transform:none;letter-spacing:0">只读沉淀</span>
        </h3>
        <div class="fb-btns">
          <button class="fb-btn" data-act="feedback" data-k="useful">
            <svg class="ic"><use href="#i-thumb-up"/></svg>有用</button>
          <button class="fb-btn" data-act="feedback" data-k="useless">
            <svg class="ic"><use href="#i-thumb-down"/></svg>无用</button>
          <button class="fb-btn" data-act="feedback" data-k="misjudged">
            <svg class="ic"><use href="#i-flag"/></svg>误判</button>
        </div>
        <div class="field" style="margin-top:8px;margin-bottom:0">
          <textarea class="inp" id="fbReason" rows="2" maxlength="200"
            placeholder="反馈理由（可选，≤200 字）">${esc(S.reason[e.id] || '')}</textarea>
        </div>
        <div class="hint">反馈仅用于评估与 Prompt 优化，<b style="color:var(--text-2)">不会</b>改变告警状态或研判结果。</div>
      </section>`;
  }

  function sourceCard() {
    return `
      <section class="card">
        <h3 class="card-h"><svg class="ic"><use href="#i-info"/></svg>数据说明</h3>
        <div class="hint" style="margin-top:0">
          当前展示为 <b style="color:var(--text-2)">模拟数据</b>（30 条，脚本生成），仅用于演示与验证，
          不代表真实环境告警分布或准确率。
        </div>
        <div class="chips" style="margin-top:10px">
          <span class="chip">ssh_bruteforce <b>6</b></span>
          <span class="chip">anomalous_login <b>5</b></span>
          <span class="chip">port_scan <b>5</b></span>
          <span class="chip">normal_login <b>8</b></span>
          <span class="chip">duplicate <b>6</b></span>
        </div>
      </section>`;
  }

  function sideCol(e) {
    const st = stateOf(e.id);
    const r = S.results[e.id];
    let html = '';
    if (r && r.enrichment) html += enrichCard(r);
    if (r && (st === 'review' || st === 'confirmed')) html += exportCard(e) + feedbackCard(e);
    if (!r) html += sourceCard();
    return `<aside class="ws-side">${html}</aside>`;
  }

  function renderWs() {
    const e = entryFor(S.selected);
    const head = $('#wsHead');
    const body = $('#wsBody');
    if (!e) {
      head.style.display = 'none';
      body.innerHTML = `<div class="placeholder">
        <div class="ring"><svg class="ic"><use href="#i-queue"/></svg></div>
        <h3>从左侧选择一条告警开始研判</h3>
        <p>也可以按 <kbd class="k">J</kbd> / <kbd class="k">K</kbd> 在队列中上下移动，<kbd class="k">Enter</kbd> 开始研判。</p>
      </div>`;
      return;
    }
    head.style.display = 'flex';
    head.innerHTML = headHTML(e);
    body.innerHTML = `<div class="ws-main">${summaryCard(e)}${triageSection(e)}</div>${sideCol(e)}`;
  }

  /* ── 反馈视图 ── */
  function triagedCount() {
    return Object.keys(S.states).filter((id) => (S.states[id] === 'review' || S.states[id] === 'confirmed') && S.results[id]).length;
  }

  function suggestions() {
    const out = [];
    const mis = {};
    S.feedback.forEach((f) => {
      if (f.type !== 'misjudged') return;
      const sc = (D.alerts[f.alert_id] || {}).scenario || 'unknown';
      (mis[sc] = mis[sc] || []).push(f.alert_id);
    });
    Object.entries(mis).forEach(([sc, ids]) => {
      if (ids.length < 2) return;
      out.push({
        id: 'S-1',
        trigger: `「${sc}」场景连续误判 ${ids.length} 次`,
        text: `在 System Prompt 中为该场景追加专项核对清单：先确认是否存在成功登录 / 横向移动迹象，再给出风险等级，避免直接沿用告警原始等级。`,
        based: ids
      });
    });
    const useless = S.feedback.filter((f) => f.type === 'useless');
    if (useless.length >= 2) {
      out.push({
        id: 'S-2', trigger: `无用反馈 ${useless.length} 次`,
        text: '精简输出长度：合并「信息缺口」中重复度高的条目，证据条目上限 5 条，避免过度阐述。',
        based: useless.map((f) => f.alert_id)
      });
    }
    const useful = S.feedback.filter((f) => f.type === 'useful');
    if (useful.length >= 3) {
      out.push({
        id: 'S-3', trigger: `有用反馈 ${useful.length} 次`,
        text: '当前提示词表现稳定，建议保持现有结构与字段，不做大幅调整。',
        based: useful.map((f) => f.alert_id)
      });
    }
    return out;
  }

  function feedbackView() {
    const total = S.feedback.length;
    const tc = triagedCount();
    const rate = tc ? total / tc : 0;
    const n = (k) => S.feedback.filter((f) => f.type === k).length;
    const sg = suggestions();

    const metricsHTML = `
      <div class="metrics">
        <div class="metric ok"><div class="l">有用</div><div class="v">${n('useful')}</div>
          <div class="bar"><i style="width:${total ? (n('useful') / total) * 100 : 0}%"></i></div></div>
        <div class="metric mid"><div class="l">无用</div><div class="v">${n('useless')}</div>
          <div class="bar"><i style="width:${total ? (n('useless') / total) * 100 : 0}%"></i></div></div>
        <div class="metric warn"><div class="l">误判</div><div class="v">${n('misjudged')}</div>
          <div class="bar"><i style="width:${total ? (n('misjudged') / total) * 100 : 0}%"></i></div></div>
        <div class="metric acc"><div class="l">反馈率</div><div class="v">${(rate * 100).toFixed(0)}%</div>
          <div class="bar"><i style="width:${rate * 100}%"></i></div></div>
      </div>`;

    const suggHTML = sg.length ? sg.map((s) => `
      <div class="sugg">
        <div class="sugg-h"><span class="sugg-id">${s.id}</span><span class="sugg-t">${esc(s.trigger)}</span>
          <span class="grow" style="flex:1"></span></div>
        <div class="sugg-b">${esc(s.text)}</div>
        <div class="sugg-f">
          <span class="hint" style="margin:0">依据：${s.based.slice(0, 5).map((x) => esc(x)).join('、')}</span>
          <span style="flex:1"></span>
          <button class="btn btn-sm btn-primary" data-act="apply" data-id="${s.id}">应用到会话 Prompt</button>
        </div>
      </div>`).join('') : `
      <div class="sugg"><div class="sugg-b" style="color:var(--text-3)">
        暂无达到阈值的优化建议。当前反馈量未触及「同场景误判 ≥ 2 次 / 无用 ≥ 2 次 / 有用 ≥ 3 次」任一规则。</div></div>`;

    const rows = S.feedback.length ? S.feedback.map((f) => {
      const a = D.alerts[f.alert_id] || {};
      const disp = (DISP[f.disposition] || {}).zh || f.disposition;
      return `<tr data-act="select" data-id="${esc(f.alert_id)}">
        <td class="mono">${esc(f.alert_id)}</td>
        <td class="nm">${esc(a.alert_name || '')}</td>
        <td>${esc(D.labels.feedback[f.type] || f.type)}</td>
        <td>${esc(disp)} <span class="sev s-${esc(f.risk)}" style="margin-left:4px">${esc(f.risk)}</span></td>
        <td class="mono">${esc(f.time)}</td>
        <td>${esc(f.reason || '—')}</td>
      </tr>`;
    }).join('') : `<tr><td colspan="6" style="text-align:center;color:var(--text-3);padding:22px">
      暂无反馈记录 — 在告警研判结果区提交反馈后会出现在这里</td></tr>`;

    return `
      <div class="wide view-enter">
        <div class="wide-h">
          <div>
            <h2>反馈与 Prompt 优化</h2>
            <p>评估层的只读沉淀：反馈不改状态、不改结果、不改统计口径；Prompt 优化仅作用于当前会话。</p>
          </div>
          <span style="flex:1"></span>
          <span class="pill"><svg class="ic ic-sm"><use href="#i-clock"/></svg>会话级 · 刷新即重置</span>
        </div>
        ${metricsHTML}
        <section class="card">
          <h3 class="card-h"><svg class="ic"><use href="#i-spark"/></svg>Prompt 优化建议
            <span class="grow"></span>
            <span style="font-weight:400;text-transform:none;letter-spacing:0">${sg.length} 条可用</span></h3>
          <div style="display:flex;flex-direction:column;gap:10px">${suggHTML}</div>
          ${S.optimized ? `
            <div class="conf-banner" style="margin:12px 0 0">
              <svg class="ic"><use href="#i-check"/></svg>会话级 Prompt 优化已应用（模拟，不影响磁盘模板）
              <span style="flex:1"></span>
              <button class="btn btn-sm" data-act="reset-prompt">恢复默认</button>
            </div>` : ''}
        </section>
        <section class="card">
          <h3 class="card-h"><svg class="ic"><use href="#i-list-check"/></svg>反馈记录
            <span class="grow"></span><span class="n" style="font:500 10.5px var(--mono);color:var(--text-3)">${S.feedback.length} 条</span></h3>
          <table class="table">
            <thead><tr><th>告警</th><th>名称</th><th>反馈</th><th>定性 · 风险</th><th>时间</th><th>理由</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
          <div class="hint">点击任意一行可回到该告警的研判结果。</div>
        </section>
      </div>`;
  }

  /* ── 历史视图 ── */
  function historyView() {
    const rows = S.history.length ? S.history.slice().reverse().map((h) => `
      <tr data-act="select" data-id="${esc(h.alert_id)}">
        <td>${h.confirmed
          ? '<span class="st st-confirmed">已确认</span>'
          : '<span class="st st-review">待确认</span>'}</td>
        <td class="mono">${esc(h.alert_id)}</td>
        <td class="nm">${esc(h.name)}</td>
        <td><span class="sev s-${esc(h.risk)}">${esc(h.risk)}</span></td>
        <td>${esc((DISP[h.disposition] || {}).zh || h.disposition)}</td>
        <td class="mono">${esc(h.time)}</td>
        <td style="text-align:right"><span class="link-btn">回看 →</span></td>
      </tr>`).join('') : `<tr><td colspan="7" style="text-align:center;color:var(--text-3);padding:26px">
        本会话尚未完成研判 — 完成研判后快照会出现在这里</td></tr>`;

    const done = S.history.filter((h) => h.confirmed).length;
    return `
      <div class="wide view-enter">
        <div class="wide-h">
          <div><h2>研判历史</h2>
            <p>追加式快照，只读。点击任意记录回看该告警，不触发任何状态迁移。</p></div>
          <span style="flex:1"></span>
          <span class="pill">${S.history.length} 条研判 · ${done} 条已确认</span>
        </div>
        <section class="card">
          <table class="table">
            <thead><tr><th>状态</th><th>告警 ID</th><th>名称</th><th>风险</th><th>定性</th><th>研判时间</th><th></th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </section>
      </div>`;
  }

  /* ── 渲染入口 ── */
  function render() {
    document.querySelectorAll('.rail-btn[data-view]').forEach((b) => {
      b.setAttribute('aria-current', b.dataset.view === S.view ? 'true' : 'false');
    });
    renderQueue();
    const head = $('#wsHead');
    const body = $('#wsBody');
    if (S.view === 'queue') {
      renderWs();
    } else if (S.view === 'feedback') {
      head.style.display = 'none';
      body.innerHTML = feedbackView();
    } else {
      head.style.display = 'none';
      body.innerHTML = historyView();
    }
  }

  /* ── 行为 ── */
  function selectEntry(id) {
    if (!D.alerts[id]) return;
    S.selected = id;
    S.view = 'queue';
    render();
    const row = document.querySelector(`.qrow[data-id="${id}"]`);
    if (row) row.scrollIntoView({ block: 'nearest' });
  }

  function startTriage() {
    const id = S.selected;
    if (!id || stateOf(id) === 'analyzing') return;
    S.states[id] = 'analyzing';
    S.step = 0;
    renderWs();
    renderQueue();
    $('#wsHead').innerHTML = headHTML(entryFor(id));

    let i = 0;
    const timer = setInterval(() => {
      i += 1;
      S.step = i;
      if (i >= STEPS.length) {
        clearInterval(timer);
        S.results[id] = D.results[id];
        S.states[id] = 'review';
        S.step = 0;
        pushHistory(id);
        render();
        toast('研判完成 — 结果可逐项复核');
        return;
      }
      if (S.selected === id && S.view === 'queue') {
        const sec = document.querySelector('.steps');
        if (sec) {
          renderWs();
          $('#wsHead').innerHTML = headHTML(entryFor(id));
        }
      }
    }, 380);
  }

  function pushHistory(id) {
    const r = S.results[id];
    if (!r) return;
    const a = D.alerts[id];
    S.history.push({
      alert_id: id, name: a.alert_name, disposition: r.disposition, risk: r.risk_level,
      time: r.triage_time, confirmed: false
    });
  }

  function confirmTriage() {
    const id = S.selected;
    if (stateOf(id) !== 'review') return;
    S.states[id] = 'confirmed';
    for (let i = S.history.length - 1; i >= 0; i -= 1) {
      if (S.history[i].alert_id === id) { S.history[i].confirmed = true; break; }
    }
    render();
    toast('已确认 — 处置完成');
  }

  function doFeedback(kind) {
    const id = S.selected;
    const r = S.results[id];
    if (!r) return;
    if (S.feedback.some((f) => f.alert_id === id)) return;
    S.feedback.push({
      alert_id: id, type: kind, reason: (S.reason[id] || '').trim(),
      disposition: r.disposition, risk: r.risk_level, time: r.triage_time
    });
    render();
    toast('反馈已记录');
  }

  function exportResult(fmt) {
    const id = S.selected;
    const r = S.results[id];
    if (!r) return;
    let text; let mime; let name;
    if (fmt === 'json') {
      text = JSON.stringify(r, null, 2);
      mime = 'application/json'; name = id + '-triage.json';
    } else {
      text = [
        `# 告警研判结果 · ${id}`,
        '',
        `- 行为定性：${(DISP[r.disposition] || {}).zh || r.disposition}`,
        `- 风险等级：${r.risk_level}`,
        `- 攻击类型：${r.attack_type}`,
        `- 研判时间：${r.triage_time}`,
        '', '## 结论', '', r.summary, '',
        '## ATT&CK 技术映射', '',
        ...(r.attack_techniques || []).map((t) => `- \`${t.technique_id}\` ${t.name} · ${t.tactic}（置信度 ${t.confidence}）`),
        '', '## 证据', '', ...(r.evidence || []).map((x) => `- ${x}`),
        '', '## 信息缺口 / 推断', '', ...(r.uncertainties || []).map((x) => `- ${x}`),
        '', '## 处置建议', '', ...(r.recommendations || []).map((x) => `- ${x}`), ''
      ].join('\n');
      mime = 'text/markdown'; name = id + '-triage.md';
    }
    const blob = new Blob([text], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    toast('已生成 ' + name);
  }

  /* ── 事件委派 ── */
  document.addEventListener('click', (ev) => {
    const el = ev.target.closest('[data-act]');
    if (!el) return;
    const act = el.dataset.act;

    switch (act) {
      case 'nav':
        S.view = el.dataset.view;
        render();
        $('#wsBody').scrollTop = 0;
        break;
      case 'filter':
        S.filter = el.dataset.f;
        renderQueue();
        break;
      case 'select':
        selectEntry(el.dataset.id);
        break;
      case 'view-child':
        selectEntry(el.dataset.id);
        break;
      case 'toggle': {
        ev.stopPropagation();
        const id = el.dataset.id;
        if (S.expanded.has(id)) S.expanded.delete(id); else S.expanded.add(id);
        renderQueue();
        break;
      }
      case 'log-more': {
        const id = el.dataset.id;
        if (S.logOpen.has(id)) S.logOpen.delete(id); else S.logOpen.add(id);
        renderWs();
        break;
      }
      case 'tech': {
        const key = el.dataset.key;
        if (S.techOpen.has(key)) S.techOpen.delete(key); else S.techOpen.add(key);
        renderWs();
        break;
      }
      case 'triage':
        startTriage();
        break;
      case 'confirm':
        confirmTriage();
        break;
      case 'feedback':
        doFeedback(el.dataset.k);
        break;
      case 'export':
        exportResult(el.dataset.fmt);
        break;
      case 'apply':
        S.optimized = true;
        render();
        toast('已应用到会话级 Prompt（不影响磁盘模板）');
        break;
      case 'reset-prompt':
        S.optimized = false;
        render();
        toast('已恢复默认 Prompt');
        break;
      case 'copy': {
        const a = D.alerts[el.dataset.id];
        const txt = JSON.stringify(a, null, 2);
        navigator.clipboard.writeText(txt).then(() => toast('已复制原始 JSON'), () => toast('复制失败'));
        break;
      }
      case 'theme': {
        const cur = document.documentElement.getAttribute('data-theme');
        const next = cur === 'dark' ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', next);
        document.querySelector('[data-act="theme"] .ic use').setAttribute('href', next === 'dark' ? '#i-moon' : '#i-sun');
        break;
      }
      case 'disclaimer':
        toast('模拟数据 · 仅用于演示与验证，不代表真实告警分布');
        break;
      default:
        break;
    }
  });

  $('#q').addEventListener('input', (e) => {
    S.query = e.target.value;
    renderQueue();
  });

  document.addEventListener('input', (e) => {
    if (e.target && e.target.id === 'fbReason') {
      S.reason[S.selected] = e.target.value;
    }
  });

  document.addEventListener('keydown', (e) => {
    const tag = (e.target.tagName || '').toLowerCase();
    const typing = tag === 'input' || tag === 'textarea';

    if (e.key === '/' && !typing) {
      e.preventDefault();
      $('#q').focus();
      return;
    }
    if (e.key === 'Escape') {
      if (typing) { e.target.blur(); return; }
      S.selected = null;
      renderWs();
      return;
    }
    if (typing) return;

    const list = visibleEntries();
    if (!list.length) return;
    const idx = list.findIndex((x) => x.id === S.selected);

    if (e.key === 'ArrowDown' || e.key.toLowerCase() === 'j') {
      e.preventDefault();
      const next = list[Math.min(list.length - 1, idx + 1)];
      if (next) selectEntry(next.id);
    } else if (e.key === 'ArrowUp' || e.key.toLowerCase() === 'k') {
      e.preventDefault();
      const prev = list[Math.max(0, idx - 1)];
      if (prev) selectEntry(prev.id);
    } else if (e.key === 'Enter' && idx >= 0) {
      const st = stateOf(S.selected);
      // 仅「发起研判」走快捷键；人工确认必须显式点击——避免滚动列表时误提交
      if (st === 'pending' || st === 'failed') startTriage();
      else if (st === 'review') toast('确认需点击「确认研判」按钮完成');
    }
  });

  render();
})();
