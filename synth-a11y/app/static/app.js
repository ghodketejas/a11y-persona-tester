(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const form = byId('scan-form');
  const status = byId('status');
  let activeScan = null;

  function escapeHtml(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }
  function setStatus(message, error=false) {
    status.textContent = message;
    status.classList.toggle('error', error);
  }
  function formatErrorDetail(detail) {
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail.map(item => item.msg || JSON.stringify(item)).join('; ') || `Request failed`;
    }
    return null;
  }
  async function jsonFetch(url, options={}) {
    const r = await fetch(url, options);
    let data;
    try {
      data = await r.json();
    } catch {
      throw new Error(`Request failed: HTTP ${r.status}`);
    }
    if (!r.ok) {
      throw new Error(formatErrorDetail(data.detail) || `Request failed: HTTP ${r.status}`);
    }
    return data;
  }
  function wcagLabel(issue) {
    const wcag = issue.wcag || {};
    const criteria = (wcag.criteria || []).join(', ');
    const levels = (wcag.levels || []).join('/');
    if (criteria) return `${criteria}${levels ? ' (' + levels + ')' : ''}`;
    if (wcag.is_best_practice) return 'best-practice';
    if (issue.source === 'legacy' || issue.source === 'reflow') return 'custom heuristic';
    return 'unmapped';
  }
  function issueCard(issue) {
    const source = escapeHtml(issue.source || 'legacy');
    const kind = escapeHtml(issue.result_kind || 'finding');
    const rule = issue.rule_id ? `<span class="issue-type">rule ${escapeHtml(issue.rule_id)}</span>` : '';
    const helpUrl = issue.help_url && /^https:\/\/dequeuniversity\.com\//i.test(issue.help_url)
      ? `<p class="task-desc"><a href="${escapeHtml(issue.help_url)}" rel="noopener noreferrer" target="_blank">Deque rule help</a></p>`
      : '';
    return `<article class="issue"><div class="issue-top"><span class="pill ${escapeHtml(issue.impact)}">${escapeHtml(issue.impact)}</span><span class="issue-type">${escapeHtml((issue.persona||'general').replace('_',' '))}</span><span class="issue-type">${source} · ${kind}</span>${rule}</div><h4>${escapeHtml(issue.title)}</h4><p>${escapeHtml(issue.help || issue.description || '')}</p><p class="task-desc">WCAG: ${escapeHtml(wcagLabel(issue))}</p><code>${escapeHtml(issue.selector)}</code>${helpUrl}</article>`;
  }
  function renderIssues(scan) {
    const filter = byId('issue-filter').value;
    const incomplete = scan.incomplete || [];
    const issues = (scan.issues || []).filter(x => filter==='all' || x.impact===filter);
    let html = issues.length ? issues.map(issueCard).join('') : `<p class="empty-copy">No ${escapeHtml(filter==='all'?'':'matching ')}confirmed issues in this limited scan.</p>`;
    if (filter==='all' && incomplete.length) {
      html += `<div class="incomplete-block"><h4 class="task-desc">Incomplete / needs review (${incomplete.length}) — not counted as passes</h4>${incomplete.map(issueCard).join('')}</div>`;
    }
    byId('issue-list').innerHTML = html;
  }
  function renderKeyboard(kb) {
    if (!kb) return '<p class="empty-copy">No keyboard data in this report.</p>';
    const isPositive = kb.task_status==='reachable';
    const activation = kb.activation || {};
    let html = `<span class="task-badge ${isPositive?'':'pending'}">${escapeHtml((kb.task_status||'unknown').replace('_',' '))}</span><p class="task-desc">${escapeHtml(kb.task_message||'')}</p><p class="task-desc"><strong>${escapeHtml(kb.observed_focus_stops ?? 0)} distinct forward focus stops</strong> (up to 60). Reverse: ${escapeHtml(kb.reverse_focus_stops ?? 0)}. Visible-focus hints: ${escapeHtml(kb.visible_focus_hints ?? 0)}.</p>`;
    if (kb.forward_cycle_observed) {
      html += `<p class="task-desc">Forward focus cycle observed (not automatically labeled a trap).</p>`;
    }
    if (activation.attempted) {
      html += `<p class="task-desc">Fixture activation: <strong>${escapeHtml(activation.status||'')}</strong> — ${escapeHtml(activation.message||'')}</p>`;
    }
    if ((kb.focus_path_sample||[]).length) {
      html += `<details><summary class="task-desc">Show focus order sample</summary><ol class="focus-list">${kb.focus_path_sample.map(x=>`<li>${escapeHtml(x.tag)} — ${escapeHtml(x.label||'(unnamed)')}</li>`).join('')}</ol></details>`;
    }
    return html;
  }
  function renderEngines(scan) {
    const s = scan.summary || {};
    const engines = scan.engines || {};
    const axe = engines.axe || {};
    const reflow = scan.reflow || {};
    const at320 = reflow.wcag_reflow_320 || {};
    const legacy640 = reflow.legacy_640 || reflow;
    const axeStatus = escapeHtml(axe.status||'n/a');
    const axeWarn = axe.status && axe.status !== 'ok'
      ? `<p class="task-desc">Audit engine did not complete successfully — this is <strong>not</strong> a clean pass.</p>`
      : '';
    return `<p class="task-desc">Schema ${escapeHtml(scan.schema_version||'1.x')} · app ${escapeHtml(scan.app_version||'0.1.0')}</p>
      <p class="task-desc">Legacy findings: <strong>${escapeHtml(s.legacy_issue_count ?? 'n/a')}</strong> · axe violations: <strong>${escapeHtml(s.axe_violations ?? 0)}</strong> · incomplete: <strong>${escapeHtml(s.axe_incomplete ?? s.incomplete_count ?? 0)}</strong></p>
      <p class="task-desc">Combined report rows: <strong>${escapeHtml(s.combined_finding_rows ?? s.total_issues ?? 0)}</strong> (not unique violations)</p>
      <p class="task-desc">axe-core: ${axeStatus} ${axe.version?('(v'+escapeHtml(axe.version)+')'):''}${axe.error?(' — '+escapeHtml(axe.error)):''}</p>
      ${axeWarn}
      <p class="task-desc">Reflow 640px overflow: <strong>${escapeHtml(String(!!legacy640.horizontal_overflow))}</strong> · 320px overflow: <strong>${escapeHtml(String(!!at320.horizontal_overflow))}</strong></p>
      <p class="task-desc">Source counts stay separate (legacy vs axe). Overlaps may appear twice — combined rows ≠ unique violations.</p>`;
  }
  function renderEvidence(scan) {
    const items = scan.evidence || [];
    if (!items.length) {
      return '<p class="empty-copy">No evidence captured (legacy report or capture skipped).</p>';
    }
    return items.map(item => {
      if (item.status === 'captured' && item.id && scan.id) {
        const src = `/api/scans/${encodeURIComponent(scan.id)}/evidence/${encodeURIComponent(item.id)}`;
        return `<figure class="evidence-fig"><img src="${src}" alt="Scan evidence ${escapeHtml(item.id)}" loading="lazy"><figcaption class="task-desc">${escapeHtml(item.id)} (${escapeHtml(item.bytes||0)} bytes)</figcaption></figure>`;
      }
      return `<p class="task-desc">${escapeHtml(item.id||'evidence')}: ${escapeHtml(item.status||'')} ${escapeHtml(item.reason||'')}</p>`;
    }).join('');
  }
  function render(scan) {
    activeScan = scan;
    byId('results').classList.remove('hidden');
    byId('report-meta').innerHTML = `<strong>${escapeHtml(scan.page_title)}</strong> · ${escapeHtml(scan.url)} · <span> ${escapeHtml(new Date(scan.created_at).toLocaleString())}</span>`;
    const s = scan.summary || {};
    const labels = [
      {name:'Combined rows',num:s.combined_finding_rows ?? s.total_issues ?? 0,cls:''},
      {name:'Serious',num:s.serious ?? 0,cls:'serious'},
      {name:'Moderate',num:s.moderate ?? 0,cls:'moderate'},
      {name:'Minor',num:s.minor ?? 0,cls:'minor'},
    ];
    byId('metrics').innerHTML = labels.map(l => `<div class="metric ${l.cls}"><span class="metric-label">${l.name}</span><span class="metric-num">${l.num}</span></div>`).join('') +
      `<p class="task-desc" style="grid-column:1/-1;margin:0">Combined rows span engines and may overlap; not a unique-violation total. Prefer legacy vs axe source counts.</p>`;
    byId('issue-filter').value='all';
    renderIssues(scan);
    byId('keyboard-details').innerHTML = renderKeyboard(scan.keyboard);
    const engineEl = byId('engine-details');
    if (engineEl) engineEl.innerHTML = renderEngines(scan);
    const evidenceEl = byId('evidence-details');
    if (evidenceEl) evidenceEl.innerHTML = renderEvidence(scan);
    const aiMessage = scan.ai_summary || (scan.ai_status==='not_requested' ? 'No AI summary requested. Check the optional box when scanning to enable it.' : scan.ai_status==='not_configured' ? 'No Gemini API key configured. Add GEMINI_API_KEY to your environment and restart.' : `AI summary unavailable: ${scan.ai_status}`);
    byId('ai-details').textContent = aiMessage;
    byId('results').scrollIntoView({behavior:'smooth',block:'start'});
  }
  async function refreshHistory() {
    try {
      const scans = await jsonFetch('/api/scans');
      const el = byId('history');
      if (!scans.length) {el.innerHTML='<p class="empty-copy">No scans yet. Run the built-in demo to create your first report.</p>';return;}
      el.innerHTML = scans.map(s => `<button class="history-row" data-id="${escapeHtml(s.id)}" type="button"><span class="history-info"><span class="history-url">${escapeHtml(s.url)}</span><span class="history-date">${escapeHtml(new Date(s.created_at).toLocaleString())}</span></span><span class="history-count">${s.issue_count} issue(s) ↗</span></button>`).join('');
      el.querySelectorAll('button[data-id]').forEach(b => b.addEventListener('click', async () => {
        try {render(await jsonFetch('/api/scans/'+encodeURIComponent(b.dataset.id)));} catch(e) {setStatus(e.message,true);}
      }));
    } catch(e) {setStatus('Could not load scan history: '+e.message,true);}
  }
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const btn=byId('submit-btn');
    btn.disabled = true;
    btn.querySelector('span').textContent = 'Scanning website…';
    setStatus('Launching Chromium and checking the page. This can take a few seconds.');
    try {
      const data=await jsonFetch('/api/scans',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:byId('site-url').value.trim(),task_target:byId('task-target').value.trim(),use_ai:byId('use-ai').checked})});
      const rows = data.summary.combined_finding_rows ?? data.summary.total_issues;
      setStatus(`Finished. ${rows} combined report row(s) — not unique violations (${data.summary.legacy_issue_count ?? '?'} legacy · ${data.summary.axe_violations ?? 0} axe).`);
      render(data);
      await refreshHistory();
    } catch(err) {setStatus(err.message,true);} finally {btn.disabled=false;btn.querySelector('span').textContent='Run accessibility scan';}
  });
  byId('issue-filter').addEventListener('change',()=> {if(activeScan)renderIssues(activeScan);});
  byId('refresh-btn').addEventListener('click',refreshHistory);
  byId('download-btn').addEventListener('click',()=>{
    if(!activeScan)return;
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([JSON.stringify(activeScan,null,2)],{type:'application/json'}));
    a.download=`accessibility-report-${activeScan.id.slice(0,8)}.json`;
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  });
  refreshHistory();
})();
