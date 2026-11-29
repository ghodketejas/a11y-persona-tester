(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const form = byId('scan-form');
  const status = byId('status');
  let activeScan = null;
  let library = [];

  function escapeHtml(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }
  function setStatus(message, error=false) {
    status.textContent = message;
    status.classList.toggle('error', error);
  }
  function setGenStatus(message, error=false) {
    const el = byId('persona-gen-status');
    if (!el) return;
    el.textContent = message;
    el.classList.toggle('error', error);
  }
  function formatErrorDetail(detail) {
    if (typeof detail === 'string') return detail;
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      if (detail.reason || detail.status) {
        return `${detail.status || 'error'}: ${detail.reason || 'request failed'}`;
      }
    }
    if (detail && typeof detail === 'object' && !Array.isArray(detail) && detail.message) {
      return String(detail.message);
    }
    if (Array.isArray(detail)) {
      return detail.map(item => {
        if (item.message) return item.field ? `${item.field}: ${item.message}` : item.message;
        return item.msg || JSON.stringify(item);
      }).join('; ') || `Request failed`;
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
  function selectedPersonaIds() {
    return Array.from(document.querySelectorAll('input[name="persona-select"]:checked'))
      .map(el => el.value)
      .filter(Boolean);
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
    const selection = scan.persona_selection;
    let selectionHtml = '<p class="task-desc">Persona selection: none (default generic scan).</p>';
    if (selection && selection.selected_persona_ids && selection.selected_persona_ids.length) {
      selectionHtml = `<p class="task-desc">Persona selection (metadata only): <strong>${escapeHtml(selection.selected_persona_ids.join(', '))}</strong>. Governs execution: <strong>${escapeHtml(String(!!selection.governs_execution))}</strong>.</p>`;
    }
    return `<p class="task-desc">Schema ${escapeHtml(scan.schema_version||'1.x')} · app ${escapeHtml(scan.app_version||'0.1.0')}</p>
      <p class="task-desc">Legacy findings: <strong>${escapeHtml(s.legacy_issue_count ?? 'n/a')}</strong> · axe violations: <strong>${escapeHtml(s.axe_violations ?? 0)}</strong> · incomplete: <strong>${escapeHtml(s.axe_incomplete ?? s.incomplete_count ?? 0)}</strong></p>
      <p class="task-desc">Combined report rows: <strong>${escapeHtml(s.combined_finding_rows ?? s.total_issues ?? 0)}</strong> (not unique violations)</p>
      <p class="task-desc">axe-core: ${axeStatus} ${axe.version?('(v'+escapeHtml(axe.version)+')'):''}${axe.error?(' — '+escapeHtml(axe.error)):''}</p>
      ${axeWarn}
      <p class="task-desc">Reflow 640px overflow: <strong>${escapeHtml(String(!!legacy640.horizontal_overflow))}</strong> · 320px overflow: <strong>${escapeHtml(String(!!at320.horizontal_overflow))}</strong></p>
      ${selectionHtml}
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
  function capabilitySummary(caps) {
    if (!caps) return '';
    const actions = (caps.allowed_actions || []).slice(0, 8).join(', ');
    return `Actions: ${actions}${(caps.allowed_actions||[]).length > 8 ? '…' : ''}. Pointer: ${caps.pointer_permitted ? 'yes' : 'no'}. DOM shortcuts: ${caps.programmatic_dom_shortcuts ? 'yes' : 'no'}. Visual-only: ${caps.visual_only_observation ? 'yes' : 'no'}.`;
  }
  function renderLibrary() {
    const el = byId('persona-library');
    if (!el) return;
    if (!library.length) {
      el.innerHTML = '<p class="empty-copy">Loading personas…</p>';
      return;
    }
    el.innerHTML = library.map(p => {
      const draft = p.review_status === 'draft';
      const discarded = p.review_status === 'discarded';
      const selectable = p.review_status === 'active';
      const checkbox = selectable
        ? `<label class="persona-select"><input type="checkbox" name="persona-select" value="${escapeHtml(p.id)}"> Select for scan metadata</label>`
        : `<span class="persona-select muted">${draft ? 'Draft — accept before use' : 'Not selectable'}</span>`;
      const actions = draft
        ? `<div class="persona-actions"><button type="button" class="text-button" data-accept="${escapeHtml(p.id)}">Accept draft</button><button type="button" class="text-button" data-discard="${escapeHtml(p.id)}">Discard</button></div>`
        : (p.provenance !== 'built_in' && !discarded
          ? `<div class="persona-actions"><button type="button" class="text-button" data-discard="${escapeHtml(p.id)}">Discard</button></div>`
          : '');
      return `<article class="persona-card" data-persona-id="${escapeHtml(p.id)}">
        <span class="persona-icon" aria-hidden="true">${p.base_profile_id==='keyboard'?'⌨':p.base_profile_id==='low_vision'?'◫':'◉'}</span>
        <span class="persona-num">${escapeHtml((p.provenance||'').replace('_',' '))}</span>
        <h3>${escapeHtml(p.display_name || p.name)}</h3>
        <p>${escapeHtml(p.needs||'')}</p>
        <p class="task-desc">${escapeHtml(p.limitations||'')}</p>
        <p class="task-desc">${escapeHtml(capabilitySummary(p.capabilities))}</p>
        ${checkbox}
        <button type="button" class="text-button" data-inspect="${escapeHtml(p.id)}">Inspect details</button>
        ${actions}
        <span class="persona-footer">${escapeHtml(p.id)} · ${escapeHtml(p.review_status||'')}</span>
      </article>`;
    }).join('');
    el.querySelectorAll('[data-inspect]').forEach(btn => btn.addEventListener('click', () => inspectPersona(btn.getAttribute('data-inspect'))));
    el.querySelectorAll('[data-accept]').forEach(btn => btn.addEventListener('click', () => acceptPersona(btn.getAttribute('data-accept'))));
    el.querySelectorAll('[data-discard]').forEach(btn => btn.addEventListener('click', () => discardPersona(btn.getAttribute('data-discard'))));
    populateTaskPersonas();
  }
  async function inspectPersona(id) {
    try {
      const detail = await jsonFetch('/api/personas/' + encodeURIComponent(id));
      const panel = byId('persona-detail');
      panel.innerHTML = `<div class="report-panel"><h3>${escapeHtml(detail.display_name || detail.name)}</h3>
        <p class="task-desc"><strong>Provenance:</strong> ${escapeHtml(detail.provenance)} · <strong>Status:</strong> ${escapeHtml(detail.review_status)} · <strong>Base:</strong> ${escapeHtml(detail.base_profile_id)}</p>
        <p class="task-desc">${escapeHtml(detail.method||'')}</p>
        <p class="task-desc">${escapeHtml(detail.limitations||'')}</p>
        <p class="task-desc">${escapeHtml(detail.policy_note||'')}</p>
        <pre class="persona-pre">${escapeHtml(JSON.stringify(detail.capabilities||{}, null, 2))}</pre></div>`;
    } catch (e) {
      setStatus(e.message, true);
    }
  }
  async function refreshLibrary() {
    try {
      library = await jsonFetch('/api/personas/library');
      renderLibrary();
    } catch (e) {
      const fallback = await jsonFetch('/api/personas');
      library = fallback;
      renderLibrary();
      setStatus('Library endpoint unavailable; showing built-ins. ' + e.message, true);
    }
  }
  async function acceptPersona(id) {
    try {
      await jsonFetch('/api/personas/' + encodeURIComponent(id) + '/accept', {method:'POST'});
      setGenStatus('Draft accepted. You can select it for scan metadata.');
      await refreshLibrary();
    } catch (e) {
      setGenStatus(e.message, true);
    }
  }
  async function discardPersona(id) {
    try {
      await jsonFetch('/api/personas/' + encodeURIComponent(id), {method:'DELETE'});
      setGenStatus('Persona discarded.');
      await refreshLibrary();
    } catch (e) {
      setGenStatus(e.message, true);
    }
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
      const data=await jsonFetch('/api/scans',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
        url:byId('site-url').value.trim(),
        task_target:byId('task-target').value.trim(),
        use_ai:byId('use-ai').checked,
        persona_ids:selectedPersonaIds(),
      })});
      const rows = data.summary.combined_finding_rows ?? data.summary.total_issues;
      setStatus(`Finished. ${rows} combined report row(s) — not unique violations (${data.summary.legacy_issue_count ?? '?'} legacy · ${data.summary.axe_violations ?? 0} axe).`);
      render(data);
      await refreshHistory();
    } catch(err) {setStatus(err.message,true);} finally {btn.disabled=false;btn.querySelector('span').textContent='Run accessibility scan';}
  });
  const customForm = byId('custom-persona-form');
  if (customForm) {
    customForm.addEventListener('submit', async e => {
      e.preventDefault();
      try {
        await jsonFetch('/api/personas/custom', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            base_profile_id: byId('custom-base').value,
            display_name: byId('custom-name').value.trim(),
            disable_pointer: byId('custom-disable-pointer').checked,
            disable_visual_observation: byId('custom-disable-visual').checked,
          }),
        });
        byId('custom-name').value = '';
        setGenStatus('Custom profile saved.');
        await refreshLibrary();
      } catch (err) {
        setGenStatus(err.message, true);
      }
    });
  }
  const genForm = byId('generate-persona-form');
  if (genForm) {
    genForm.addEventListener('submit', async e => {
      e.preventDefault();
      setGenStatus('Requesting constrained AI draft…');
      try {
        const result = await jsonFetch('/api/personas/generate', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            base_profile_id: byId('gen-base').value,
            requirements: byId('gen-requirements').value.trim(),
          }),
        });
        setGenStatus(`Draft created (${result.status}). Review and accept before selecting.`);
        await refreshLibrary();
      } catch (err) {
        setGenStatus(err.message, true);
      }
    });
  }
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
  // ---- Task runs (offline fixtures only; deterministic or opt-in AI planner) -----
  const TASK_STATUS_LABELS = {
    success: 'Success (verified)',
    accessibility_barrier: 'Accessibility barrier observed',
    not_observed: 'Not observed (inconclusive)',
    policy_denied: 'Stopped: persona policy denied a required step',
    scope_denied: 'Stopped: scope guard denied a required step',
    timeout: 'Timed out',
    step_limit: 'Step limit reached',
    execution_error: 'Execution error',
    cancelled: 'Cancelled',
    planner_error: 'Stopped: AI planner error (not a site result)',
  };
  let taskCatalog = [];
  let plannerModes = null;
  const taskStatusEl = byId('task-status');
  function setTaskStatus(message, error=false) {
    taskStatusEl.textContent = message;
    taskStatusEl.classList.toggle('error', error);
  }
  function taskStatusLabel(status) {
    return TASK_STATUS_LABELS[status] || String(status || 'unknown');
  }
  function taskPill(status) {
    return `<span class="task-pill status-${escapeHtml(status)}">${escapeHtml(taskStatusLabel(status))}</span>`;
  }
  function populateTaskPersonas() {
    const select = byId('task-persona');
    if (!select) return;
    const previous = select.value;
    const active = library.filter(p => p.review_status === 'active');
    select.innerHTML = active.map(p => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.display_name || p.id)}</option>`).join('');
    if (active.some(p => p.id === previous)) select.value = previous;
    renderTaskScope();
  }
  function renderTaskScope() {
    const el = byId('task-scope');
    const task = taskCatalog.find(t => t.task_id === byId('task-select').value);
    if (!task) { el.innerHTML = ''; return; }
    const personaId = byId('task-persona').value;
    const persona = library.find(p => p.id === personaId);
    const personaActions = persona && persona.capabilities && persona.capabilities.allowed_actions;
    const scope = task.scope;
    el.innerHTML = `<p class="task-desc"><strong>Objective:</strong> ${escapeHtml(task.objective)}</p>`
      + `<dl class="kv"><div><dt>Fixture page</dt><dd>${escapeHtml(scope.approved_paths.join(', '))} (offline, in-memory)</dd></div>`
      + `<div><dt>Scope permits</dt><dd>${escapeHtml(scope.permitted_actions.join(', '))}</dd></div>`
      + `<div><dt>Keys allowed</dt><dd>${escapeHtml(scope.allowed_keys.join(', ') || 'none')}</dd></div>`
      + (personaActions ? `<div><dt>Persona allows</dt><dd>${escapeHtml(personaActions.join(', '))}</dd></div>` : '')
      + `<div><dt>Network</dt><dd>${escapeHtml(scope.network_egress)}; external navigation ${escapeHtml(scope.external_navigation)}</dd></div>`
      + `<div><dt>Limits</dt><dd>${escapeHtml(String(task.limits.max_total_steps))} steps, ${escapeHtml(String(task.limits.max_elapsed_seconds))}s, ${escapeHtml(String(task.limits.max_denied_attempts))} denied attempts</dd></div>`
      + `<div><dt>Success criterion</dt><dd>${escapeHtml(task.success_criterion.join(' '))}</dd></div></dl>`
      + `<p class="task-desc">Effective actions are the intersection of persona and scope; both layers decide every action. Fixture design note: ${escapeHtml(task.fixture_design_expectation.note)} (${escapeHtml(task.fixture_design_expectation.caution)})</p>`;
  }
  function aiRadio() {
    return document.querySelector('input[name="planner-mode"][value="ai"]');
  }
  function selectedPlannerMode() {
    const checked = document.querySelector('input[name="planner-mode"]:checked');
    return checked && checked.value === 'ai' ? 'ai' : 'deterministic';
  }
  function renderPlannerStatus() {
    const el = byId('planner-status');
    const radio = aiRadio();
    if (!el || !radio) return;
    const ai = plannerModes && plannerModes.ai;
    const ready = !!ai && ai.status === 'ready';
    radio.disabled = !ready;
    if (!ready && radio.checked) {
      document.querySelector('input[name="planner-mode"][value="deterministic"]').checked = true;
    }
    el.textContent = ready
      ? `AI planner ready: ${ai.provider} model ${ai.model}. Choosing it sends permitted synthetic observations to that provider for this run only.`
      : `AI planner unavailable (${ai ? ai.status : 'unknown'}). ${ai && ai.instructions ? ai.instructions : ''} Deterministic runs are unaffected.`;
  }
  async function loadTaskCatalog() {
    try {
      const data = await jsonFetch('/api/tasks');
      taskCatalog = data.tasks || [];
      plannerModes = data.planner_modes || null;
      byId('task-select').innerHTML = taskCatalog.map(t => `<option value="${escapeHtml(t.task_id)}">${escapeHtml(t.title)}</option>`).join('');
      renderTaskScope();
      renderPlannerStatus();
    } catch (e) {
      setTaskStatus('Could not load the task catalog: ' + e.message, true);
    }
  }
  function renderAgentSummary(run) {
    const agent = run.agent;
    if (run.planner_mode !== 'ai' || !agent) {
      return '<p class="task-desc"><strong>Planner:</strong> deterministic (scripted). No data was sent to any model provider.</p>';
    }
    const source = agent.provenance === 'live_provider' ? 'live provider' : 'injected test double (not a live model)';
    const u = agent.usage || {};
    const usage = u.reported_calls
      ? `${escapeHtml(String(u.input_tokens ?? 'n/a'))} in / ${escapeHtml(String(u.output_tokens ?? 'n/a'))} out / ${escapeHtml(String(u.total_tokens ?? 'n/a'))} total (provider-reported, not a cost figure)`
      : 'not reported by the provider';
    const claim = agent.model_stop_claim
      ? `<p class="task-desc">Model's stop claim (advisory, not used as the result): <code>${escapeHtml(agent.model_stop_claim)}</code></p>` : '';
    const rejected = (agent.rejected_reply_codes || []).length
      ? ` Rejected replies: ${escapeHtml(agent.rejected_reply_codes.join(', '))}.` : '';
    return `<div class="agent-summary"><p class="task-desc"><strong>Planner:</strong> AI · ${escapeHtml(agent.provider)} · model ${escapeHtml(agent.model)} · ${escapeHtml(source)}</p>`
      + `<p class="task-desc">Provider calls: ${escapeHtml(String(agent.provider_calls))} (validated actions ${escapeHtml(String(agent.action_decisions))}, stops ${escapeHtml(String(agent.stop_decisions))}, retries ${escapeHtml(String(agent.transient_retries))}, repairs ${escapeHtml(String(agent.repair_attempts))}, invalid replies ${escapeHtml(String(agent.invalid_replies))}, provider errors ${escapeHtml(String(agent.provider_errors))}).${rejected}</p>`
      + `<p class="task-desc">Planner ended: <code>${escapeHtml(agent.end_reason)}</code> (${escapeHtml(agent.end_reason_code)}) · token usage: ${usage}</p>${claim}`
      + `<p class="task-desc">Shared with the provider: ${escapeHtml(agent.data_shared)}. Screenshots shared: no.</p></div>`;
  }
  function renderTraceEvent(ev) {
    const params = Object.keys(ev.parameters || {}).length ? ` <code>${escapeHtml(JSON.stringify(ev.parameters))}</code>` : '';
    const decision = (d) => d ? `${escapeHtml(d.layer)}: ${d.allowed ? 'allowed' : 'DENIED'} (${escapeHtml(d.reason_code)})` : '';
    const obs = ev.observation_summary ? `<div class="trace-obs">${escapeHtml(ev.observation_summary)}</div>` : '';
    const note = ev.note ? `<div class="trace-obs">${escapeHtml(ev.note)}</div>` : '';
    const net = ev.network_denials ? `<div class="trace-obs">Network requests denied: ${escapeHtml(String(ev.network_denials))}</div>` : '';
    return `<li class="trace-event ${ev.outcome === 'executed' ? '' : 'trace-blocked'}"><div><strong>${escapeHtml(ev.action)}</strong>${params} — ${escapeHtml(ev.outcome)} <span class="tiny-muted">(${escapeHtml(ev.reason_code)})</span></div>`
      + `<div class="trace-decisions">${decision(ev.persona_decision)} · ${decision(ev.scope_decision)}</div>${obs}${note}${net}</li>`;
  }
  function renderTaskRun(run) {
    const o = run.outcome;
    const c = run.counts;
    const conditions = (o.conditions || []).map(x => `<li>${escapeHtml(x.kind)}: ${x.satisfied ? 'satisfied' : 'not satisfied'} — ${escapeHtml(x.detail)}</li>`).join('');
    const barrier = o.barrier ? `<p class="task-desc"><strong>Barrier:</strong> ${escapeHtml(o.barrier.kind)} — ${escapeHtml(o.barrier.detail)} (probe-confirmed: ${escapeHtml(String(o.barrier.probe_confirmed))}; trace step(s) ${escapeHtml(o.barrier.evidence_sequences.join(', '))})</p>` : '';
    const r = o.restrictions || {};
    const restrictions = (r.policy_denials || r.scope_denials)
      ? `<p class="task-desc"><strong>Denials:</strong> ${escapeHtml(String(r.policy_denials))} persona policy, ${escapeHtml(String(r.scope_denials))} scope. ${r.required_step_blocked_by ? 'A required step was blocked by ' + escapeHtml(r.required_step_blocked_by) + '.' : ''}</p>` : '';
    const obs = o.observed || {};
    const recorded = Object.entries(obs.recorded_values || {}).map(([k, v]) => `${escapeHtml(k)}=${escapeHtml(v)}`).join(', ');
    const observedHtml = `<dl class="kv"><div><dt>Page</dt><dd>${escapeHtml(obs.page_id_before || '—')} → ${escapeHtml(obs.page_id_after || '—')}</dd></div>`
      + (obs.form_status_before ? `<div><dt>Form status</dt><dd>${escapeHtml(obs.form_status_before)} → ${escapeHtml(obs.form_status_after || '—')}</dd></div>` : '')
      + (recorded ? `<div><dt>Recorded values</dt><dd>${recorded} <span class="tiny-muted">(${escapeHtml(obs.recorded_values_label)})</span></dd></div>` : '')
      + (obs.observed_fact ? `<div><dt>Observed fact (permitted observation)</dt><dd>${escapeHtml(obs.observed_fact)}</dd></div>` : '')
      + (obs.claimed_value ? `<div><dt>Planner's answer (claim, not evidence)</dt><dd>${escapeHtml(obs.claimed_value)}</dd></div>` : '')
      + `<div><dt>Focus stops</dt><dd>${escapeHtml(String(obs.focus_stops_observed))}</dd></div></dl>`;
    const evidence = (run.evidence_links || []).length
      ? run.evidence_links.map(l => `<figure class="evidence-fig"><img src="${escapeHtml(l.url)}" alt="Screenshot ${escapeHtml(l.evidence_id)} captured from the offline fixture page during this run" loading="lazy"><figcaption class="task-desc">${escapeHtml(l.evidence_id)} (fixture page only)</figcaption></figure>`).join('')
      : '<p class="task-desc">No screenshot evidence: this persona or scope does not permit visual observation.</p>';
    const trace = (run.trace || []).map(renderTraceEvent).join('');
    byId('task-result').innerHTML = `<article class="report-panel task-panel">`
      + `<div class="panel-heading"><h3>${escapeHtml(run.task.title)}</h3>${taskPill(o.status)}</div>`
      + `<p>${escapeHtml(o.summary)} <span class="tiny-muted">(${escapeHtml(o.reason_code)})</span></p>`
      + `<p class="task-desc">Persona: <strong>${escapeHtml(run.persona.profile.display_name)}</strong> · ${escapeHtml(String(c.total_steps))} step(s): ${escapeHtml(String(c.interactions))} interaction(s), ${escapeHtml(String(c.observations))} observation(s), ${escapeHtml(String(c.denied_attempts))} denied · ${escapeHtml(String(c.elapsed_ms))} ms</p>`
      + renderAgentSummary(run)
      + barrier + restrictions
      + `<h4>Expected vs observed</h4><p class="task-desc">${escapeHtml((o.expected_criteria || []).join(' '))}</p><ul class="task-list">${conditions}</ul>${observedHtml}`
      + `<details open class="trace-details"><summary>Action trace (${escapeHtml(String((run.trace || []).length))} events)</summary><ol class="trace-list">${trace}</ol></details>`
      + `<h4>Evidence</h4>${evidence}`
      + `<p class="task-desc">${(run.disclaimers || []).map(escapeHtml).join(' ')}</p></article>`;
  }
  async function refreshTaskHistory() {
    const el = byId('task-history');
    try {
      const data = await jsonFetch('/api/task-runs?limit=20');
      const runs = data.runs || [];
      if (!runs.length) { el.innerHTML = '<p class="empty-copy">No task runs yet.</p>'; return; }
      el.innerHTML = runs.map(r => `<button class="history-row" data-run="${escapeHtml(r.run_id)}" type="button"><span class="history-info"><span class="history-url">${escapeHtml(r.task_title)}</span><span class="history-date">${escapeHtml(r.persona_id)} · ${escapeHtml(r.planner_mode === 'ai' ? 'AI planner' : 'scripted')} · ${escapeHtml(new Date(r.created_at).toLocaleString())}</span></span><span class="history-count">${escapeHtml(taskStatusLabel(r.status))} · ${escapeHtml(String(r.action_count))} action(s) ↗</span></button>`).join('');
      el.querySelectorAll('button[data-run]').forEach(b => b.addEventListener('click', async () => {
        try {
          renderTaskRun(await jsonFetch('/api/task-runs/' + encodeURIComponent(b.dataset.run)));
          byId('task-result').focus();
        } catch (err) { setTaskStatus(err.message, true); }
      }));
    } catch (e) { setTaskStatus('Could not load task run history: ' + e.message, true); }
  }
  const taskForm = byId('task-run-form');
  if (taskForm) {
    byId('task-select').addEventListener('change', renderTaskScope);
    byId('task-persona').addEventListener('change', renderTaskScope);
    byId('task-refresh-btn').addEventListener('click', refreshTaskHistory);
    taskForm.addEventListener('submit', async e => {
      e.preventDefault();
      const btn = byId('task-run-btn');
      const plannerMode = selectedPlannerMode();
      btn.disabled = true;
      btn.querySelector('span').textContent = 'Running task…';
      setTaskStatus(plannerMode === 'ai'
        ? 'Running the task with the AI planner on the offline fixture. Each step is checked before it runs; this can take longer.'
        : 'Running the scripted task on the offline fixture. This takes a few seconds.');
      try {
        // Only identifiers and the explicit planner choice are sent; scope, limits and capabilities are server-side.
        const run = await jsonFetch('/api/task-runs', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({task_id: byId('task-select').value, persona_id: byId('task-persona').value, planner_mode: plannerMode}),
        });
        renderTaskRun(run);
        setTaskStatus(`Finished: ${taskStatusLabel(run.outcome.status)}.`);
        byId('task-result').focus();
        await refreshTaskHistory();
      } catch (err) {
        setTaskStatus(err.message, true);
      } finally {
        btn.disabled = false;
        btn.querySelector('span').textContent = 'Run task';
      }
    });
  }
  // Checkpoint 7: comparative results reporting (read-only).
  let lastReportSelection = {scan_ids: [], task_run_ids: []};
  function setReportStatus(message, error=false) {
    const el = byId('report-status');
    if (!el) return;
    el.textContent = message;
    el.classList.toggle('error', error);
  }
  function selectedReportIds(containerId) {
    return Array.from(document.querySelectorAll(`#${containerId} input[type="checkbox"]:checked`))
      .map(el => el.value)
      .filter(Boolean);
  }
  function clearChildren(el) {
    while (el.firstChild) el.removeChild(el.firstChild);
  }
  function appendText(el, tag, text, className) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = text;
    el.appendChild(node);
    return node;
  }
  function renderReportOptions(containerId, items, emptyText, labelFor) {
    const el = byId(containerId);
    if (!el) return;
    clearChildren(el);
    if (!items.length) {
      appendText(el, 'p', emptyText, 'empty-copy');
      return;
    }
    items.forEach((item, index) => {
      const label = document.createElement('label');
      label.className = 'report-option';
      const input = document.createElement('input');
      input.type = 'checkbox';
      input.value = item.id;
      input.id = `${containerId}-${index}`;
      const span = document.createElement('span');
      span.textContent = labelFor(item);
      label.appendChild(input);
      label.appendChild(span);
      el.appendChild(label);
    });
  }
  async function refreshReportSources() {
    try {
      const [scans, runsPayload] = await Promise.all([
        jsonFetch('/api/scans'),
        jsonFetch('/api/task-runs?limit=50'),
      ]);
      const runs = runsPayload.runs || [];
      renderReportOptions('report-scan-options', (scans || []).map(s => ({
        id: s.id,
        label: `${s.url} · ${s.issue_count} row(s) · ${new Date(s.created_at).toLocaleString()}`,
      })), 'No scans available.', item => item.label);
      renderReportOptions('report-run-options', runs.map(r => ({
        id: r.run_id,
        label: `${r.task_title} · ${r.persona_id} · ${r.planner_mode} · ${r.status}`,
      })), 'No task runs available.', item => item.label);
      setReportStatus('Sources refreshed.');
    } catch (err) {
      setReportStatus('Could not refresh report sources: ' + err.message, true);
    }
  }
  function renderGeneratedReport(report) {
    const view = byId('report-view');
    if (!view) return;
    clearChildren(view);
    const panel = document.createElement('article');
    panel.className = 'report-panel';
    appendText(panel, 'h3', 'Results report');
    appendText(
      panel,
      'p',
      `Schema ${report.schema_version} · app ${report.app_version} · `
        + `${(report.selection && report.selection.loaded_scan_ids || []).length} scan(s), `
        + `${(report.selection && report.selection.loaded_task_run_ids || []).length} task run(s)`,
      'task-desc'
    );
    const completion = (report.metrics && report.metrics.completion) || {};
    const grid = document.createElement('div');
    grid.className = 'report-summary-grid';
    const metricBits = [
      ['Source findings', String(report.source_finding_count ?? 0)],
      ['Deduped groups', String(report.deduplicated_group_count ?? 0)],
      ['Completion', completion.available
        ? `${completion.numerator}/${completion.denominator}`
        : 'not available'],
    ];
    metricBits.forEach(([label, value]) => {
      const box = document.createElement('div');
      box.className = 'metric';
      appendText(box, 'span', label, 'metric-label');
      appendText(box, 'span', value, 'metric-num');
      grid.appendChild(box);
    });
    panel.appendChild(grid);

    appendText(panel, 'h4', 'Finding groups');
    const table = document.createElement('table');
    table.className = 'report-table';
    const thead = document.createElement('thead');
    const headRow = document.createElement('tr');
    ['Priority', 'Engine', 'Rule', 'Members', 'Title'].forEach(text => {
      appendText(headRow, 'th', text);
    });
    thead.appendChild(headRow);
    table.appendChild(thead);
    const tbody = document.createElement('tbody');
    const priorityMap = {};
    (report.priorities || []).forEach(item => { priorityMap[item.group_id] = item; });
    (report.finding_groups || []).forEach(group => {
      const row = document.createElement('tr');
      const p = priorityMap[group.group_id] || {};
      [p.priority || '—', group.engine, group.rule_id, String(group.member_count), group.representative_title]
        .forEach(text => appendText(row, 'td', text || ''));
      tbody.appendChild(row);
      if (p.explanation) {
        const explain = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 5;
        cell.className = 'task-desc';
        cell.textContent = p.explanation;
        explain.appendChild(cell);
        tbody.appendChild(explain);
      }
    });
    table.appendChild(tbody);
    panel.appendChild(table);

    appendText(panel, 'h4', 'Associations');
    const assocList = document.createElement('ul');
    assocList.className = 'task-list';
    (report.associations || []).slice(0, 20).forEach(item => {
      appendText(
        assocList,
        'li',
        `${item.status}: ${item.rationale}`
      );
    });
    panel.appendChild(assocList);

    appendText(panel, 'h4', 'Recommendations');
    const recList = document.createElement('ul');
    recList.className = 'task-list';
    (report.recommendations || []).slice(0, 20).forEach(item => {
      appendText(recList, 'li', `${item.title}: ${item.guidance}`);
    });
    panel.appendChild(recList);

    appendText(panel, 'p', report.import_policy || '', 'task-desc');
    view.appendChild(panel);
  }
  async function generateReport(persist=false) {
    const scan_ids = selectedReportIds('report-scan-options');
    const task_run_ids = selectedReportIds('report-run-options');
    lastReportSelection = {scan_ids, task_run_ids};
    if (!scan_ids.length && !task_run_ids.length) {
      setReportStatus('Select at least one stored scan or task run.', true);
      return null;
    }
    setReportStatus('Generating report from stored records…');
    const report = await jsonFetch('/api/reports/generate', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({scan_ids, task_run_ids, persist}),
    });
    renderGeneratedReport(report);
    setReportStatus(
      `Report ready: ${report.deduplicated_group_count} group(s), `
      + `${report.source_finding_count} source finding(s).`
    );
    byId('report-export-json').disabled = false;
    byId('report-export-html').disabled = false;
    byId('report-export-csv').disabled = false;
    byId('report-view').focus();
    return report;
  }
  async function exportReport(format) {
    try {
      const response = await fetch('/api/reports/export', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({...lastReportSelection, format, persist: false}),
      });
      if (!response.ok) {
        let detail = `Export failed: HTTP ${response.status}`;
        try {
          const data = await response.json();
          detail = formatErrorDetail(data.detail) || detail;
        } catch (_) {}
        throw new Error(detail);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `synth-a11y-report.${format}`;
      a.click();
      URL.revokeObjectURL(url);
      setReportStatus(`Exported ${format.toUpperCase()} report.`);
    } catch (err) {
      setReportStatus(err.message, true);
    }
  }
  if (byId('report-generate-btn')) {
    byId('report-refresh-sources').addEventListener('click', refreshReportSources);
    byId('report-generate-btn').addEventListener('click', async () => {
      try { await generateReport(false); }
      catch (err) { setReportStatus(err.message, true); }
    });
    byId('report-export-json').addEventListener('click', () => exportReport('json'));
    byId('report-export-html').addEventListener('click', () => exportReport('html'));
    byId('report-export-csv').addEventListener('click', () => exportReport('csv'));
    refreshReportSources();
  }

  loadTaskCatalog();
  refreshTaskHistory();
  refreshLibrary();
  refreshHistory();
})();
