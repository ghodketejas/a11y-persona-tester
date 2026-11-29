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
  function issueCard(issue) {
    return `<article class="issue"><div class="issue-top"><span class="pill ${escapeHtml(issue.impact)}">${escapeHtml(issue.impact)}</span><span class="issue-type">${escapeHtml(issue.persona.replace('_',' '))}</span></div><h4>${escapeHtml(issue.title)}</h4><p>${escapeHtml(issue.help)}</p><code>${escapeHtml(issue.selector)}</code></article>`;
  }
  function renderIssues(scan) {
    const filter = byId('issue-filter').value;
    const issues = scan.issues.filter(x => filter==='all' || x.impact===filter);
    byId('issue-list').innerHTML = issues.length ? issues.map(issueCard).join('') : `<p class="empty-copy">No ${escapeHtml(filter==='all'?'':'matching ')}issues detected in this limited scan.</p>`;
  }
  function render(scan) {
    activeScan = scan;
    byId('results').classList.remove('hidden');
    byId('report-meta').innerHTML = `<strong>${escapeHtml(scan.page_title)}</strong> · ${escapeHtml(scan.url)} · <span> ${escapeHtml(new Date(scan.created_at).toLocaleString())}</span>`;
    const s = scan.summary;
    const labels = [{name:'All findings',num:s.total_issues,cls:''},{name:'Serious',num:s.serious,cls:'serious'},{name:'Moderate',num:s.moderate,cls:'moderate'},{name:'Minor',num:s.minor,cls:'minor'}];
    byId('metrics').innerHTML = labels.map(l => `<div class="metric ${l.cls}"><span class="metric-label">${l.name}</span><span class="metric-num">${l.num}</span></div>`).join('');
    byId('issue-filter').value='all';
    renderIssues(scan);
    const kb = scan.keyboard;
    const isPositive = kb.task_status==='reachable';
    byId('keyboard-details').innerHTML = `<span class="task-badge ${isPositive?'':'pending'}">${escapeHtml(kb.task_status.replace('_',' '))}</span><p class="task-desc">${escapeHtml(kb.task_message)}</p><p class="task-desc"><strong>${kb.observed_focus_stops} distinct focus stops observed</strong> (up to 60).</p>` +
      (kb.focus_path_sample.length ? `<details><summary class="task-desc">Show focus order sample</summary><ol class="focus-list">${kb.focus_path_sample.map(x=>`<li>${escapeHtml(x.tag)} — ${escapeHtml(x.label||'(unnamed)')}</li>`).join('')}</ol></details>` : '');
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
      setStatus(`Finished. Found ${data.summary.total_issues} issue(s).`);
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
