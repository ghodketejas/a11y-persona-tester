(() => {
  'use strict';

  const VIEWS = ['overview', 'scan', 'personas', 'tasks', 'results', 'history'];
  const SAFE_ID = /^[A-Za-z0-9_-]{1,64}$/;
  const TASK_STATUS_NOTES = {
    success: 'Independently verified success. This is not a conformance score.',
    accessibility_barrier: 'A probe confirmed a barrier. This is not, by itself, a WCAG certification result.',
    not_observed: 'Inconclusive. This is not a confirmed site barrier.',
    policy_denied: 'Persona policy denied a required step. This is not a confirmed site barrier.',
    scope_denied: 'The scope guard denied a required step. This is not a confirmed site barrier.',
    timeout: 'The run reached its time limit. This is not a confirmed site barrier.',
    step_limit: 'The step budget was exhausted. This is not a confirmed site barrier.',
    execution_error: 'Execution failed. This is not a confirmed site barrier.',
    cancelled: 'The run was cancelled. This is not a confirmed site barrier.',
    planner_error: 'The planner stopped without a valid decision. This is not a site result.',
  };
  const NON_BARRIER = new Set([
    'not_observed', 'policy_denied', 'scope_denied', 'timeout', 'step_limit',
    'execution_error', 'cancelled', 'planner_error',
  ]);

  const byId = id => document.getElementById(id);
  let library = [];
  let taskCatalog = [];
  let plannerModes = null;
  let activeScan = null;
  let displayedReport = null;
  let exportMode = 'none';
  let exportInFlight = false;
  let suppressSelectionEdit = false;
  let scanViewToken = 0;
  let taskViewToken = 0;
  let announceSeq = 0;
  let lastDraftContext = null;

  function el(tag, options = {}) {
    const node = document.createElement(tag);
    if (options.className) node.className = options.className;
    if (options.text != null) node.textContent = String(options.text);
    if (options.attrs) {
      Object.entries(options.attrs).forEach(([key, value]) => {
        if (value != null) node.setAttribute(key, String(value));
      });
    }
    (options.children || []).forEach(child => {
      if (child) node.appendChild(child);
    });
    return node;
  }

  function clear(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function safeId(value) {
    return typeof value === 'string' && SAFE_ID.test(value);
  }

  function evidenceUrl(kind, ownerId, evidenceId) {
    if (!safeId(ownerId) || !safeId(evidenceId)) return '';
    if (kind === 'scan') {
      return `/api/scans/${encodeURIComponent(ownerId)}/evidence/${encodeURIComponent(evidenceId)}`;
    }
    if (kind === 'task') {
      return `/api/task-runs/${encodeURIComponent(ownerId)}/evidence/${encodeURIComponent(evidenceId)}`;
    }
    return '';
  }

  function storageGet(key) {
    try { return sessionStorage.getItem(key) || ''; } catch (error) { return ''; }
  }

  function storageSet(key, value) {
    try { sessionStorage.setItem(key, value); } catch (error) { /* private mode */ }
  }

  function announce(message) {
    const region = byId('app-announcer');
    if (!region) return;
    region.textContent = '';
    const seq = ++announceSeq;
    window.setTimeout(() => {
      if (seq === announceSeq) region.textContent = message;
    }, 30);
  }

  function setStatus(node, message, isError = false, doAnnounce = true) {
    if (!node) return;
    node.textContent = message;
    node.classList.toggle('error', Boolean(isError));
    if (doAnnounce) announce(message);
  }

  function formatErrorDetail(detail) {
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail.map(item => {
        if (!item || typeof item !== 'object') return String(item);
        if (item.message) return item.field ? `${item.field}: ${item.message}` : item.message;
        return item.msg || 'Invalid value';
      }).join('; ');
    }
    if (detail && typeof detail === 'object') {
      if (detail.message) return String(detail.message);
      if (detail.reason || detail.status) {
        return `${detail.status || 'error'}: ${detail.reason || 'request failed'}`;
      }
    }
    return null;
  }

  async function jsonFetch(url, options = {}) {
    let response;
    try {
      response = await fetch(url, options);
    } catch (error) {
      throw new Error('Network connection failed before a response arrived.');
    }
    let data = null;
    try { data = await response.json(); } catch (error) { data = null; }
    if (!response.ok) {
      const detail = data && Object.prototype.hasOwnProperty.call(data, 'detail') ? data.detail : null;
      throw new Error(formatErrorDetail(detail) || `Request failed: HTTP ${response.status}`);
    }
    return data;
  }

  function createProgress(statusEl, elapsedEl, button, idleLabel) {
    let token = 0;
    let timer = 0;
    function label(text) {
      const slot = button.querySelector('[data-button-label]');
      if (slot) slot.textContent = text;
    }
    return {
      start(message) {
        const current = ++token;
        button.disabled = true;
        button.setAttribute('aria-busy', 'true');
        label('Working…');
        const started = Date.now();
        elapsedEl.textContent = 'Elapsed in this browser: 0 s';
        window.clearInterval(timer);
        timer = window.setInterval(() => {
          if (current !== token) return;
          const seconds = Math.floor((Date.now() - started) / 1000);
          elapsedEl.textContent = `Elapsed in this browser: ${seconds} s (not a server measurement)`;
        }, 1000);
        setStatus(statusEl, message, false, true);
        return current;
      },
      update(current, message) {
        if (current !== token) return;
        setStatus(statusEl, message, false, true);
      },
      finish(current, message, isError) {
        if (current !== token) return false;
        window.clearInterval(timer);
        button.disabled = false;
        button.removeAttribute('aria-busy');
        label(idleLabel);
        setStatus(statusEl, message, isError, true);
        return true;
      },
    };
  }

  const scanProgress = createProgress(byId('scan-status'), byId('scan-elapsed'), byId('submit-btn'), 'Run accessibility scan');
  const taskProgress = createProgress(byId('task-status'), byId('task-elapsed'), byId('task-run-btn'), 'Run task');
  const reportProgress = createProgress(
    byId('report-status'), byId('report-elapsed'), byId('report-generate-btn'), 'Generate and save report'
  );

  function namedView() {
    const name = (location.hash || '').replace(/^#/, '');
    return VIEWS.includes(name) ? name : 'overview';
  }

  function showView(name, options = {}) {
    const view = VIEWS.includes(name) ? name : 'overview';
    document.querySelectorAll('[data-view-panel]').forEach(panel => {
      panel.hidden = panel.getAttribute('data-view-panel') !== view;
    });
    document.querySelectorAll('[data-nav]').forEach(button => {
      if (button.getAttribute('data-nav') === view) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
    if (options.updateHash) {
      const next = `#${view}`;
      if (location.hash !== next) history.pushState({view}, '', next);
    }
    if (options.focus) {
      const heading = document.querySelector(`#view-${view} h2`);
      if (heading) heading.focus();
    }
  }

  function showResultPanel(panel) {
    const map = {scan: 'scan-result-panel', task: 'task-result-panel', comparison: 'comparison-panel'};
    const pressed = {scan: 'show-scan-result', task: 'show-task-result', comparison: 'show-comparison'};
    Object.entries(map).forEach(([key, id]) => {
      const node = byId(id);
      if (node) node.hidden = key !== panel;
    });
    Object.entries(pressed).forEach(([key, id]) => {
      const button = byId(id);
      if (button) button.setAttribute('aria-pressed', key === panel ? 'true' : 'false');
    });
  }

  function openResults(panel) {
    showView('results', {focus: false, updateHash: true});
    showResultPanel(panel);
    const headings = {scan: 'scan-findings-heading', task: 'task-outcome-heading', comparison: 'comparison-heading'};
    const heading = byId(headings[panel]);
    if (heading) heading.focus();
  }

  function countText(value) {
    return Number.isInteger(value) ? String(value) : 'unavailable';
  }

  function yesNoUnknown(value) {
    if (value === true) return 'yes';
    if (value === false) return 'no';
    return 'unavailable';
  }

  function descriptionList(pairs) {
    const list = el('dl', {className: 'kv'});
    pairs.forEach(([term, value]) => {
      const wrap = el('div');
      const shown = value == null || value === '' ? 'unavailable' : String(value);
      wrap.append(el('dt', {text: term}), el('dd', {text: shown}));
      list.append(wrap);
    });
    return list;
  }

  function bulletList(items, emptyText) {
    if (!items || !items.length) return el('p', {className: 'muted', text: emptyText});
    const list = el('ul', {className: 'task-list'});
    items.forEach(item => list.append(el('li', {text: String(item)})));
    return list;
  }

  function dataTable(caption, headers, rows, limit) {
    const total = rows.length;
    const visible = limit && total > limit ? rows.slice(0, limit) : rows;
    const wrap = el('div', {className: 'table-scroll', attrs: {tabindex: '0', role: 'group'}});
    wrap.setAttribute('aria-label', caption);
    const table = el('table');
    table.append(el('caption', {text: caption}));
    const head = el('tr');
    headers.forEach(header => head.append(el('th', {text: header, attrs: {scope: 'col'}})));
    table.append(el('thead', {children: [head]}));
    const body = el('tbody');
    if (!visible.length) {
      body.append(el('tr', {children: [el('td', {text: 'None in this report.', attrs: {colspan: String(headers.length)}})]}));
    }
    visible.forEach(values => {
      const row = el('tr');
      values.forEach(value => {
        const shown = value == null || value === '' ? 'unavailable' : String(value);
        row.append(el('td', {text: shown}));
      });
      body.append(row);
    });
    table.append(body);
    wrap.append(table);
    if (limit && total > limit) {
      return el('div', {children: [
        wrap,
        el('p', {className: 'muted', text: `Showing ${limit} of ${total}. The saved export contains the full list. This table is not the complete record.`}),
      ]});
    }
    return wrap;
  }

  function formatRate(rate) {
    if (!rate || typeof rate !== 'object') return 'unavailable';
    if (!Number.isInteger(rate.numerator) || !Number.isInteger(rate.denominator)) return 'unavailable';
    if (rate.available !== true || rate.denominator <= 0) {
      return `unavailable (numerator ${rate.numerator}, denominator ${rate.denominator})`;
    }
    const ratio = typeof rate.value === 'number' && Number.isFinite(rate.value)
      ? ` Server-reported ratio ${rate.value}.`
      : '';
    return `${rate.numerator}/${rate.denominator}.${ratio} ${rate.definition || ''}`.trim();
  }

  function dequeHelpLink(url) {
    if (typeof url !== 'string') return null;
    let parsed;
    try { parsed = new URL(url); } catch (error) { return null; }
    if (parsed.protocol !== 'https:' || parsed.hostname !== 'dequeuniversity.com') return null;
    const link = el('a', {text: 'Deque rule help (opens in a new tab)'});
    link.href = parsed.href;
    link.rel = 'noopener noreferrer';
    link.target = '_blank';
    return link;
  }

  function evidenceFigure(src, alt, caption) {
    const figure = el('figure', {className: 'evidence-fig'});
    const image = el('img', {attrs: {alt, src, loading: 'lazy'}});
    const failed = el('p', {className: 'muted', text: ''});
    image.addEventListener('error', () => {
      failed.textContent = 'The image did not load. The record does not prove that a file is still stored.';
    });
    figure.append(image, el('figcaption', {className: 'muted', text: caption}), failed);
    return figure;
  }

  function wcagLabel(issue) {
    const wcag = issue.wcag || {};
    const criteria = (wcag.criteria || []).join(', ');
    const levels = (wcag.levels || []).join('/');
    if (criteria) return levels ? `${criteria} (${levels})` : criteria;
    if (wcag.is_best_practice) return 'best-practice';
    if (issue.source === 'legacy' || issue.source === 'reflow') return 'custom heuristic';
    return 'unmapped';
  }

  function selectedPersonaIds() {
    return Array.from(document.querySelectorAll('input[name="persona-select"]:checked'))
      .map(node => node.value)
      .filter(safeId);
  }

  function updateScanPersonaSummary() {
    const ids = selectedPersonaIds();
    storageSet('synth-scan-personas', JSON.stringify(ids));
    const node = byId('scan-persona-summary');
    if (!node) return;
    node.textContent = ids.length
      ? `Scan persona metadata: ${ids.join(', ')}. This does not enforce those personas on the generic scan.`
      : 'Scan persona metadata: none selected. Choose profiles under Personas. That selection does not enforce a persona on this scan.';
  }

  function storedScanPersonaIds() {
    try {
      const parsed = JSON.parse(storageGet('synth-scan-personas') || '[]');
      return Array.isArray(parsed) ? parsed.filter(safeId) : [];
    } catch (error) {
      return [];
    }
  }

  function capabilityLines(caps) {
    if (!caps || typeof caps !== 'object') return ['Capabilities unavailable.'];
    const actions = Array.isArray(caps.allowed_actions) ? caps.allowed_actions.join(', ') : 'unavailable';
    const keys = Array.isArray(caps.allowed_keys) ? caps.allowed_keys.join(', ') : 'unavailable';
    return [
      `Allowed actions: ${actions || 'none'}.`,
      `Allowed keys: ${keys || 'none'}.`,
      `Pointer permitted: ${yesNoUnknown(caps.pointer_permitted)}.`,
      `Programmatic DOM shortcuts: ${yesNoUnknown(caps.programmatic_dom_shortcuts)}.`,
      `Visual-only observation: ${yesNoUnknown(caps.visual_only_observation)}.`,
      `Semantic observation: ${yesNoUnknown(caps.semantic_observation)}.`,
      `Max text entry length: ${countText(caps.max_text_entry_length)}.`,
      `Viewport width: ${caps.viewport_width_min ?? 'none'}–${caps.viewport_width_max ?? 'none'}.`,
      `Zoom percent: ${caps.zoom_percent_min ?? 'none'}–${caps.zoom_percent_max ?? 'none'}.`,
    ];
  }

  function renderLibrary() {
    const root = byId('persona-library');
    clear(root);
    if (!library.length) {
      root.append(el('p', {className: 'empty-copy', text: 'No personas are available.'}));
      return;
    }
    const remembered = new Set(storedScanPersonaIds());
    library.forEach(persona => {
      const card = el('article', {className: 'persona-card'});
      card.append(el('h3', {text: persona.display_name || persona.name || persona.id || 'Unnamed profile'}));
      card.append(el('p', {text: `${persona.provenance || 'unknown provenance'} · ${persona.review_status || 'unknown status'} · base ${persona.base_profile_id || 'unavailable'}`}));
      card.append(el('p', {text: persona.needs || ''}));
      card.append(el('p', {className: 'muted', text: persona.limitations || ''}));
      capabilityLines(persona.capabilities).forEach(line => card.append(el('p', {className: 'muted', text: line})));
      if (persona.review_status === 'active' && safeId(persona.id)) {
        const label = el('label', {className: 'toggle', text: ''});
        const box = el('input', {attrs: {type: 'checkbox', name: 'persona-select', value: persona.id}});
        box.checked = remembered.has(persona.id);
        label.append(box, el('span', {text: 'Select for generic-scan metadata'}));
        card.append(label);
      } else if (persona.review_status === 'draft') {
        card.append(el('p', {text: 'Draft — review it before use. It is not selectable.'}));
      } else {
        card.append(el('p', {text: 'Not selectable.'}));
      }
      const actions = el('div', {className: 'persona-actions'});
      if (safeId(persona.id)) {
        actions.append(el('button', {className: 'text-button', text: 'Inspect', attrs: {type: 'button', 'data-action': 'inspect', 'data-persona': persona.id}}));
        if (persona.review_status === 'draft') {
          actions.append(el('button', {className: 'text-button', text: 'Review draft', attrs: {type: 'button', 'data-action': 'review', 'data-persona': persona.id}}));
        }
        if (persona.provenance !== 'built_in' && persona.review_status !== 'discarded') {
          actions.append(el('button', {
            className: 'text-button',
            text: 'Discard',
            attrs: {type: 'button', 'data-action': 'discard', 'data-persona': persona.id, 'data-name': persona.display_name || persona.id},
          }));
        }
      }
      card.append(actions);
      root.append(card);
    });
    updateScanPersonaSummary();
    populateTaskPersonas();
  }

  async function refreshLibrary() {
    try {
      library = await jsonFetch('/api/personas/library');
      if (!Array.isArray(library)) library = [];
      renderLibrary();
      renderNarrowing();
    } catch (error) {
      try {
        library = await jsonFetch('/api/personas');
        if (!Array.isArray(library)) library = [];
        renderLibrary();
        renderNarrowing();
        setStatus(byId('custom-persona-status'), `Library list failed. Showing built-ins only. ${error.message}`, true, true);
      } catch (inner) {
        setStatus(byId('custom-persona-status'), inner.message, true, true);
      }
    }
  }

  function baseProfile(baseId) {
    return library.find(persona => persona.id === baseId && persona.provenance === 'built_in') || null;
  }

  function renderNarrowing() {
    const root = byId('custom-narrowing');
    const base = baseProfile(byId('custom-base').value);
    clear(root);
    if (!base || !base.capabilities) {
      root.append(el('p', {className: 'empty-copy', text: 'Base capabilities are not loaded yet, so narrowing controls are unavailable.'}));
      return;
    }
    const caps = base.capabilities;
    root.append(el('p', {className: 'section-note', text: 'Check items to remove them. Ranges can only move inside the base. The server rejects anything wider.'}));
    const actions = el('fieldset', {className: 'check-grid'});
    actions.append(el('legend', {text: 'Remove actions'}));
    (caps.allowed_actions || []).forEach(action => {
      const label = el('label', {className: 'toggle'});
      const box = el('input', {attrs: {type: 'checkbox', name: 'remove-action', value: action}});
      label.append(box, el('span', {text: action}));
      actions.append(label);
    });
    const keys = el('fieldset', {className: 'check-grid'});
    keys.append(el('legend', {text: 'Remove keys'}));
    (caps.allowed_keys || []).forEach(key => {
      const label = el('label', {className: 'toggle'});
      label.append(el('input', {attrs: {type: 'checkbox', name: 'remove-key', value: key}}), el('span', {text: key}));
      keys.append(label);
    });
    root.append(actions, keys);
    root.append(numberField('custom-max-text', 'Maximum text entry length', `Blank keeps ${caps.max_text_entry_length}. Larger than the base is refused.`));
    const viewportOk = Number.isInteger(caps.viewport_width_min) && Number.isInteger(caps.viewport_width_max);
    root.append(numberField('custom-viewport-min', 'Viewport minimum', viewportOk ? `Base ${caps.viewport_width_min}–${caps.viewport_width_max}.` : 'This base has no viewport range. Setting one is refused.', !viewportOk));
    root.append(numberField('custom-viewport-max', 'Viewport maximum', viewportOk ? 'Must stay inside the base range.' : 'Unavailable for this base.', !viewportOk));
    const zoomOk = Number.isInteger(caps.zoom_percent_min) && Number.isInteger(caps.zoom_percent_max);
    root.append(numberField('custom-zoom-min', 'Zoom minimum', zoomOk ? `Base ${caps.zoom_percent_min}–${caps.zoom_percent_max}.` : 'This base has no zoom range.', !zoomOk));
    root.append(numberField('custom-zoom-max', 'Zoom maximum', zoomOk ? 'Must stay inside the base range.' : 'Unavailable for this base.', !zoomOk));
    root.append(flagField('custom-disable-pointer', 'Disable pointer', caps.pointer_permitted));
    root.append(flagField('custom-disable-dom', 'Disable programmatic DOM shortcuts', caps.programmatic_dom_shortcuts));
    root.append(flagField('custom-disable-visual', 'Disable visual-only observation', caps.visual_only_observation));
  }

  function numberField(id, labelText, help, disabled = false) {
    const label = el('label', {attrs: {for: id}, text: labelText});
    const input = el('input', {attrs: {id, type: 'text', inputmode: 'numeric', autocomplete: 'off'}});
    input.disabled = disabled;
    label.append(input);
    return el('div', {children: [label, el('p', {className: 'helper', text: help})]});
  }

  function flagField(id, labelText, allowed) {
    const label = el('label', {className: 'toggle', attrs: {for: id}});
    const box = el('input', {attrs: {id, type: 'checkbox'}});
    box.disabled = !allowed;
    const note = allowed ? labelText : `${labelText} (already off on this base)`;
    label.append(box, el('span', {text: note}));
    return label;
  }

  function optionalWholeNumber(id, label, min, max) {
    const input = byId(id);
    if (!input || input.disabled) return {ok: true, omit: true};
    const raw = input.value.trim();
    if (!raw) return {ok: true, omit: true};
    if (!/^\d+$/.test(raw)) return {ok: false, message: `${label} must be a whole number or blank.`};
    const value = Number(raw);
    if (value < min || value > max) return {ok: false, message: `${label} must stay within ${min}–${max}.`};
    return {ok: true, value};
  }

  function checkedValues(name) {
    return Array.from(document.querySelectorAll(`input[name="${name}"]:checked`)).map(node => node.value);
  }

  async function inspectPersona(id) {
    if (!safeId(id)) return;
    try {
      const detail = await jsonFetch(`/api/personas/${encodeURIComponent(id)}`);
      const panel = byId('persona-detail');
      clear(panel);
      const card = el('article', {className: 'report-panel'});
      card.append(el('h3', {text: detail.display_name || detail.name || id}));
      card.append(descriptionList([
        ['Id', detail.id],
        ['Provenance', detail.provenance],
        ['Status', detail.review_status],
        ['Base', detail.base_profile_id],
      ]));
      card.append(el('p', {text: detail.method || ''}));
      card.append(el('p', {text: detail.limitations || ''}));
      card.append(el('p', {text: detail.policy_note || ''}));
      card.append(el('h4', {text: 'Effective capabilities stored for this profile'}));
      capabilityLines(detail.capabilities).forEach(line => card.append(el('p', {text: line})));
      panel.append(card);
    } catch (error) {
      setStatus(byId('custom-persona-status'), error.message, true, true);
    }
  }

  async function discardPersona(id, name) {
    if (!safeId(id)) return;
    const confirmed = window.confirm(`Discard “${name || id}”? It will no longer be selectable. This does not delete a built-in profile.`);
    if (!confirmed) return;
    try {
      await jsonFetch(`/api/personas/${encodeURIComponent(id)}`, {method: 'DELETE'});
      setStatus(byId('persona-gen-status'), 'Profile discarded. It is no longer selectable.', false, true);
      if (lastDraftContext && lastDraftContext.persona && lastDraftContext.persona.id === id) {
        clear(byId('persona-draft-review'));
        lastDraftContext = null;
      }
      await refreshLibrary();
    } catch (error) {
      setStatus(byId('persona-gen-status'), error.message, true, true);
    }
  }

  function renderDraftReview(context) {
    lastDraftContext = context;
    const root = byId('persona-draft-review');
    clear(root);
    const card = el('article', {className: 'report-panel'});
    card.append(el('h3', {text: 'Review AI draft'}));
    if (!context || !context.persona) {
      card.append(el('p', {className: 'status error', text: context && context.reason ? `${context.status || 'error'}: ${context.reason}` : 'No draft to review.'}));
      root.append(card);
      return;
    }
    const persona = context.persona;
    card.append(el('p', {text: 'This draft is not active. Accept it only after you read the proposed constraints. Discard leaves it unused.'}));
    card.append(descriptionList([
      ['Status', context.status || persona.review_status || 'draft'],
      ['Server reason', context.reason || 'unavailable'],
      ['Base', persona.base_profile_id],
      ['Provenance', persona.provenance],
      ['Review state', persona.review_status],
      ['Display name', persona.display_name || persona.name],
    ]));
    card.append(el('h4', {text: 'Requirements'}));
    card.append(el('p', {text: context.requirements || 'unavailable'}));
    if (context.requirementsNote) card.append(el('p', {className: 'muted', text: context.requirementsNote}));
    card.append(el('h4', {text: 'Proposed needs, method, and limitations'}));
    card.append(el('p', {text: persona.needs || 'unavailable'}));
    card.append(el('p', {text: persona.method || 'unavailable'}));
    card.append(el('p', {text: persona.limitations || 'unavailable'}));
    card.append(el('h4', {text: 'Proposed constraints'}));
    capabilityLines(persona.capabilities).forEach(line => card.append(el('p', {text: line})));
    const actions = el('div', {className: 'action-row'});
    if (persona.review_status === 'draft' && safeId(persona.id)) {
      actions.append(el('button', {className: 'primary-button', text: 'Accept reviewed draft', attrs: {type: 'button', id: 'accept-draft-btn'}}));
      actions.append(el('button', {className: 'secondary-button', text: 'Discard draft', attrs: {type: 'button', id: 'discard-draft-btn'}}));
    } else {
      card.append(el('p', {text: 'Accept is unavailable because this profile is not an unreviewed draft.'}));
    }
    card.append(actions);
    root.append(card);
    const accept = byId('accept-draft-btn');
    const discard = byId('discard-draft-btn');
    if (accept) accept.addEventListener('click', () => acceptDraft(persona.id));
    if (discard) discard.addEventListener('click', () => discardPersona(persona.id, persona.display_name));
  }

  async function acceptDraft(id) {
    if (!safeId(id)) return;
    try {
      await jsonFetch(`/api/personas/${encodeURIComponent(id)}/accept`, {method: 'POST'});
      setStatus(byId('persona-gen-status'), 'Draft accepted. It can now be selected. Built-in profiles were not changed.', false, true);
      clear(byId('persona-draft-review'));
      lastDraftContext = null;
      await refreshLibrary();
    } catch (error) {
      setStatus(byId('persona-gen-status'), error.message, true, true);
    }
  }

  function populateTaskPersonas() {
    const select = byId('task-persona');
    const previous = select.value || storageGet('synth-task-persona');
    const active = library.filter(persona => persona.review_status === 'active' && safeId(persona.id));
    clear(select);
    select.append(el('option', {text: 'Choose an active persona', attrs: {value: ''}}));
    active.forEach(persona => {
      select.append(el('option', {text: persona.display_name || persona.id, attrs: {value: persona.id}}));
    });
    if (previous && active.some(persona => persona.id === previous)) {
      select.value = previous;
    } else if (previous) {
      select.value = '';
      storageSet('synth-task-persona', '');
      setStatus(byId('task-status'), 'State: idle. The previous persona is no longer active. Choose an active persona. Nothing was substituted.', true, true);
    }
    renderTaskScope();
  }

  function renderTaskScope() {
    const root = byId('task-scope');
    clear(root);
    const task = taskCatalog.find(item => item.task_id === byId('task-select').value);
    if (!task) {
      root.append(el('p', {className: 'empty-copy', text: 'Choose a catalog task to see its objective, fixture, approved scope, and limits.'}));
      return;
    }
    const persona = library.find(item => item.id === byId('task-persona').value);
    const scope = task.scope || {};
    const limits = task.limits || {};
    const expectation = task.fixture_design_expectation || {};
    root.append(el('p', {text: `Objective: ${task.objective || 'unavailable'}`}));
    root.append(descriptionList([
      ['Variant', task.variant],
      ['Fixture', task.fixture_id],
      ['Approved paths', (scope.approved_paths || []).join(', ')],
      ['Scope permits', (scope.permitted_actions || []).join(', ')],
      ['Keys allowed by scope', (scope.allowed_keys || []).join(', ') || 'none'],
      ['Persona allows', persona && persona.capabilities ? (persona.capabilities.allowed_actions || []).join(', ') : 'choose a persona'],
      ['Network', scope.network_egress],
      ['External navigation', scope.external_navigation],
      ['Limits', `${limits.max_total_steps ?? 'unavailable'} steps, ${limits.max_elapsed_seconds ?? 'unavailable'} s, ${limits.max_denied_attempts ?? 'unavailable'} denied attempts`],
      ['Success criterion', (task.success_criterion || []).join(' ')],
    ]));
    root.append(el('p', {className: 'muted', text: 'Effective permissions are the intersection decided by the server. This form cannot widen them.'}));
    root.append(el('p', {className: 'muted', text: `Fixture design note: ${expectation.note || 'unavailable'} ${expectation.caution || ''}`}));
  }

  function selectedPlannerMode() {
    const checked = document.querySelector('input[name="planner-mode"]:checked');
    return checked && checked.value === 'ai' ? 'ai' : 'deterministic';
  }

  function renderPlannerStatus() {
    const radio = byId('planner-ai');
    const ai = plannerModes && plannerModes.ai;
    const ready = Boolean(ai && ai.status === 'ready');
    const wasAi = radio.checked;
    radio.disabled = !ready;
    if (!ready && wasAi) {
      byId('planner-deterministic').checked = true;
      setStatus(byId('task-status'), 'State: idle. The AI planner is not ready, so the choice returned to deterministic. Nothing was run.', true, true);
    }
    const instructions = ai && ai.instructions ? ai.instructions : '';
    byId('planner-status').textContent = ready
      ? `AI planner reports ready (${ai.provider || 'provider'} / ${ai.model || 'model'}). Ready means a key and model id are configured. It is not proof a live call will succeed.`
      : `AI planner unavailable (${ai ? ai.status : 'unknown'}). ${instructions} Deterministic runs are unchanged.`;
  }

  async function loadTaskCatalog() {
    try {
      const data = await jsonFetch('/api/tasks');
      taskCatalog = data.tasks || [];
      plannerModes = data.planner_modes || null;
      const select = byId('task-select');
      const remembered = storageGet('synth-task-id');
      clear(select);
      select.append(el('option', {text: 'Choose a catalog task', attrs: {value: ''}}));
      taskCatalog.forEach(task => {
        select.append(el('option', {text: task.title || task.task_id, attrs: {value: task.task_id}}));
      });
      if (remembered && taskCatalog.some(task => task.task_id === remembered)) select.value = remembered;
      else if (remembered) {
        setStatus(byId('task-status'), 'State: idle. The saved task id is not in the catalog. Choose a task. Nothing was substituted.', true, true);
      }
      renderTaskScope();
      renderPlannerStatus();
      const limits = byId('task-scope');
      if (Array.isArray(data.unsupported_actions) && limits) {
        limits.append(el('p', {className: 'muted', text: `Unsupported actions stay denied: ${data.unsupported_actions.join(', ')}.`}));
      }
    } catch (error) {
      const select = byId('task-select');
      clear(select);
      select.append(el('option', {text: 'Catalog unavailable', attrs: {value: ''}}));
      clear(byId('task-scope'));
      byId('task-scope').append(el('p', {className: 'empty-copy', text: 'The task catalog is unavailable. Nothing was substituted.'}));
      setStatus(byId('task-status'), `State: error. Could not load the task catalog. ${error.message}`, true, true);
    }
  }

  function renderAgentSummary(run) {
    const wrap = el('div', {className: 'report-panel'});
    wrap.append(el('h4', {text: 'Planner'}));
    if (run.planner_mode !== 'ai' || !run.agent) {
      wrap.append(el('p', {text: 'Deterministic (scripted). No data was sent to a model provider.'}));
      return wrap;
    }
    const agent = run.agent;
    const source = agent.provenance === 'live_provider'
      ? 'live provider. This label is not a measure of model accuracy.'
      : agent.provenance === 'injected_test_double'
        ? 'injected test double (not a live model and not live performance).'
        : `${agent.provenance || 'unknown provenance'}.`;
    const usage = agent.usage || {};
    const usageText = usage.reported_calls
      ? `${usage.input_tokens ?? 'unavailable'} in / ${usage.output_tokens ?? 'unavailable'} out / ${usage.total_tokens ?? 'unavailable'} total (provider-reported tokens, not a cost).`
      : 'Token counts were not reported.';
    wrap.append(el('p', {text: `AI · ${agent.provider || 'unavailable'} · model ${agent.model || 'unavailable'} · ${source}`}));
    wrap.append(el('p', {text: `Calls ${agent.provider_calls ?? 'unavailable'}, validated actions ${agent.action_decisions ?? 'unavailable'}, stops ${agent.stop_decisions ?? 'unavailable'}, retries ${agent.transient_retries ?? 'unavailable'}, repairs ${agent.repair_attempts ?? 'unavailable'}, invalid replies ${agent.invalid_replies ?? 'unavailable'}, provider errors ${agent.provider_errors ?? 'unavailable'}.`}));
    if (Array.isArray(agent.rejected_reply_codes) && agent.rejected_reply_codes.length) {
      wrap.append(el('p', {text: `Rejected replies: ${agent.rejected_reply_codes.join(', ')}.`}));
    }
    wrap.append(el('p', {text: `Planner ended: ${agent.end_reason || 'unavailable'} (${agent.end_reason_code || 'unavailable'}). ${usageText}`}));
    if (agent.model_stop_claim) {
      wrap.append(el('p', {text: `Model stop claim (advisory, not the verified result): ${agent.model_stop_claim}`}));
    }
    wrap.append(el('p', {text: `Shared with the provider: ${agent.data_shared || 'unavailable'}. Screenshots shared: no.`}));
    return wrap;
  }

  function decisionText(decision) {
    if (!decision) return 'unavailable';
    return `${decision.layer || 'layer'}: ${decision.allowed ? 'allowed' : 'DENIED'} (${decision.reason_code || 'no code'})`;
  }

  function renderTrace(trace) {
    const rows = (Array.isArray(trace) ? trace : []).map(event => {
      const params = event.parameters && Object.keys(event.parameters).length ? JSON.stringify(event.parameters) : 'none';
      return [
        event.sequence,
        event.event_type,
        event.action,
        params,
        decisionText(event.persona_decision),
        decisionText(event.scope_decision),
        event.outcome,
        event.reason_code,
        event.observation_summary || event.note || '',
      ];
    });
    return dataTable('Action trace', ['Sequence', 'Type', 'Action', 'Parameters', 'Persona decision', 'Scope decision', 'Outcome', 'Reason', 'Observation'], rows);
  }

  function renderTaskRun(run) {
    const root = byId('task-result');
    clear(root);
    byId('task-result-empty').hidden = true;
    const outcome = run.outcome || {};
    const counts = run.counts || {};
    const profile = (run.persona && run.persona.profile) || {};
    const status = outcome.status || 'unknown';
    const card = el('article', {className: 'report-panel'});
    const heading = el('div', {className: 'panel-heading'});
    heading.append(el('h4', {text: (run.task && run.task.title) || run.task_id || 'Task run'}));
    heading.append(el('span', {className: `task-pill status-${SAFE_ID.test(status) ? status : 'unknown'}`, text: status}));
    card.append(heading);
    card.append(el('p', {text: TASK_STATUS_NOTES[status] || 'This status has no extra definition in the dashboard.'}));
    if (NON_BARRIER.has(status)) {
      card.append(el('p', {text: 'This terminal status is not a confirmed accessibility barrier on the fixture.'}));
    }
    card.append(el('p', {text: `${outcome.summary || 'No summary was stored.'} (${outcome.reason_code || 'no reason code'})`}));
    card.append(descriptionList([
      ['Run id', run.run_id],
      ['Schema', run.schema_version],
      ['App version', run.app_version],
      ['Planner mode', run.planner_mode],
      ['Persona', `${profile.display_name || profile.id || 'unavailable'} (${profile.id || 'unavailable'})`],
      ['Server step count', counts.total_steps],
      ['Interactions', counts.interactions],
      ['Observations', counts.observations],
      ['Denied attempts', counts.denied_attempts],
      ['Server elapsed ms', counts.elapsed_ms],
    ]));
    card.append(renderAgentSummary(run));
    if (outcome.barrier) {
      card.append(el('h4', {text: 'Verified barrier'}));
      card.append(el('p', {text: `${outcome.barrier.kind || 'barrier'}: ${outcome.barrier.detail || ''}`}));
      card.append(el('p', {text: `Probe confirmed: ${yesNoUnknown(outcome.barrier.probe_confirmed)}. Trace steps: ${(outcome.barrier.evidence_sequences || []).join(', ') || 'none listed'}.`}));
    } else {
      card.append(el('p', {text: 'No verified barrier object is stored on this outcome.'}));
    }
    const restrictions = outcome.restrictions || {};
    card.append(el('h4', {text: 'Policy and scope'}));
    card.append(el('p', {text: `Persona denials ${restrictions.policy_denials ?? 'unavailable'}, scope denials ${restrictions.scope_denials ?? 'unavailable'}. ${restrictions.required_step_blocked_by ? `A required step was blocked by ${restrictions.required_step_blocked_by}.` : ''}`}));
    card.append(el('h4', {text: 'Success criteria'}));
    card.append(bulletList(outcome.expected_criteria, 'No expected criteria were stored.'));
    const conditions = (outcome.conditions || []).map(item => `${item.kind}: ${item.satisfied ? 'met' : 'not met'} — ${item.detail || ''}`);
    card.append(bulletList(conditions, 'No condition results were stored.'));
    const observed = outcome.observed || {};
    card.append(el('h4', {text: 'Observations'}));
    const observedPairs = [
      ['Page', `${observed.page_id_before || '—'} → ${observed.page_id_after || '—'}`],
      ['Focus stops', observed.focus_stops_observed],
    ];
    if (observed.form_status_before) observedPairs.push(['Form status', `${observed.form_status_before} → ${observed.form_status_after || '—'}`]);
    if (observed.observed_fact) observedPairs.push(['Observed fact (permitted observation)', observed.observed_fact]);
    if (observed.claimed_value) observedPairs.push(["Planner's answer (claim, not evidence)", observed.claimed_value]);
    card.append(descriptionList(observedPairs));
    card.append(el('h4', {text: 'Trace'}));
    card.append(renderTrace(run.trace));
    card.append(el('h4', {text: 'Evidence'}));
    card.append(renderTaskEvidence(run));
    card.append(bulletList(run.disclaimers, 'No extra disclaimers were stored.'));
    if (safeId(run.run_id)) {
      const exportRun = el('button', {className: 'secondary-button', text: 'Save a comparative report of this run', attrs: {type: 'button'}});
      exportRun.addEventListener('click', () => saveComparison([], [run.run_id]));
      card.append(exportRun);
    }
    root.append(card);
  }

  function renderTaskEvidence(run) {
    const items = Array.isArray(run.evidence) ? run.evidence : [];
    if (!items.length) {
      return el('p', {text: 'No screenshot evidence is stored for this run. That can mean screenshots were not permitted or were not captured. It is not a pass, and it does not prove a finding.'});
    }
    const wrap = el('div', {className: 'stack'});
    items.forEach(item => {
      const src = evidenceUrl('task', run.run_id, item.evidence_id);
      if (!src) {
        wrap.append(el('p', {text: 'An evidence id was not a safe local id, so no image is requested.'}));
        return;
      }
      const caption = `Sequence ${item.sequence ?? 'unavailable'}, id ${item.evidence_id}, ${item.size_bytes ?? 'unavailable'} bytes. A screenshot shows the fixture at that step. It does not by itself prove a specific finding.`;
      wrap.append(evidenceFigure(src, `Screenshot for task run ${run.run_id}, evidence ${item.evidence_id}`, caption));
    });
    return wrap;
  }

  function renderIssueList(scan) {
    const list = byId('issue-list') || el('div');
    if (!list.parentNode) return list;
    clear(list);
    const impact = byId('issue-filter') ? byId('issue-filter').value : 'all';
    const source = byId('source-filter') ? byId('source-filter').value : 'all';
    const matches = issue => (impact === 'all' || issue.impact === impact) && (source === 'all' || issue.source === source);
    const issues = (scan.issues || []).filter(matches);
    const incomplete = (scan.incomplete || []).filter(matches);
    if (!issues.length) {
      list.append(el('p', {className: 'empty-copy', text: 'No confirmed finding rows match this filter.'}));
    }
    issues.forEach(issue => list.append(issueCard(issue, 'Confirmed finding row')));
    if (incomplete.length) {
      list.append(el('h4', {text: `Incomplete checks (${incomplete.length}). These are not passes.`}));
      incomplete.forEach(issue => list.append(issueCard(issue, 'Incomplete check')));
    } else if (impact === 'all' && source === 'all') {
      list.append(el('p', {className: 'muted', text: 'No incomplete checks were stored. Incomplete checks are not the same as passes.'}));
    }
    return list;
  }

  function issueCard(issue, kind) {
    const card = el('article', {className: 'issue'});
    const top = el('div', {className: 'issue-top'});
    const impact = typeof issue.impact === 'string' ? issue.impact : 'unknown';
    top.append(el('span', {className: `pill ${['serious', 'moderate', 'minor'].includes(impact) ? impact : ''}`, text: impact}));
    top.append(el('span', {text: kind}));
    top.append(el('span', {text: `${issue.source || 'unknown source'} · ${issue.result_kind || 'finding'}`}));
    if (issue.rule_id) top.append(el('span', {text: `rule ${issue.rule_id}`}));
    card.append(top);
    card.append(el('h4', {text: issue.title || 'Untitled finding'}));
    card.append(el('p', {text: issue.help || issue.description || ''}));
    card.append(el('p', {text: `WCAG mapping: ${wcagLabel(issue)}`}));
    card.append(el('p', {children: [el('span', {text: 'Selector: '}), el('code', {text: issue.selector || 'unavailable'})]}));
    const help = dequeHelpLink(issue.help_url);
    if (help) card.append(help);
    return card;
  }

  function renderScan(scan) {
    activeScan = scan;
    byId('scan-result-empty').hidden = false;
    byId('scan-result-empty').hidden = true;
    const root = byId('scan-result');
    clear(root);
    const summary = scan.summary || {};
    const engines = scan.engines || {};
    const axe = engines.axe || {};
    const reflow = scan.reflow || {};
    const at320 = reflow.wcag_reflow_320 || {};
    const legacy640 = reflow.legacy_640 || {};
    const selection = scan.persona_selection;
    root.append(el('p', {text: `${scan.page_title || 'Untitled'} · ${scan.url || 'unavailable'} · ${scan.created_at || 'time unavailable'}`}));
    root.append(el('p', {className: 'muted', text: summary.count_note || 'Combined rows can overlap across engines. They are not a unique-violation total and they are not a score.'}));
    const metrics = el('div', {className: 'metrics'});
    [
      ['Combined rows', summary.combined_finding_rows ?? summary.total_issues],
      ['Legacy findings', summary.legacy_issue_count],
      ['axe violations', summary.axe_violations],
      ['Incomplete checks', summary.axe_incomplete ?? summary.incomplete_count],
    ].forEach(([label, value]) => {
      const box = el('div', {className: 'metric'});
      box.append(el('span', {className: 'metric-label', text: label}), el('span', {className: 'metric-num', text: countText(value)}));
      metrics.append(box);
    });
    root.append(metrics);
    const filters = el('div', {className: 'form-grid'});
    filters.append(filterSelect('issue-filter', 'Impact', [['all', 'All impacts'], ['serious', 'Serious'], ['moderate', 'Moderate'], ['minor', 'Minor']]));
    filters.append(filterSelect('source-filter', 'Source', [['all', 'All sources'], ['legacy', 'Legacy'], ['axe', 'axe-core'], ['reflow', 'Reflow']]));
    root.append(filters);
    const list = el('div', {attrs: {id: 'issue-list'}});
    root.append(list);
    byId('issue-filter').addEventListener('change', () => renderIssueList(scan));
    byId('source-filter').addEventListener('change', () => renderIssueList(scan));
    renderIssueList(scan);
    root.append(el('h4', {text: 'Keyboard probe'}));
    root.append(renderKeyboard(scan.keyboard));
    root.append(el('h4', {text: 'Reflow, engines, and persona metadata'}));
    root.append(el('p', {text: `Schema ${scan.schema_version || 'unavailable'} · app ${scan.app_version || 'unavailable'}.`}));
    root.append(el('p', {text: `axe-core status: ${axe.status || 'unavailable'}${axe.version ? ` (v${axe.version})` : ''}${axe.error ? ` — ${axe.error}` : ''}.`}));
    if (axe.status && axe.status !== 'ok') {
      root.append(el('p', {text: 'The audit engine did not complete successfully. That is not a clean pass.'}));
    }
    root.append(el('p', {text: `Reflow overflow at 640px: ${yesNoUnknown(legacy640.horizontal_overflow)}. At 320px: ${yesNoUnknown(at320.horizontal_overflow)}.`}));
    if (selection && Array.isArray(selection.selected_persona_ids) && selection.selected_persona_ids.length) {
      root.append(el('p', {text: `Persona metadata: ${selection.selected_persona_ids.join(', ')}. Governs execution: ${yesNoUnknown(selection.governs_execution)}.`}));
    } else {
      root.append(el('p', {text: 'Persona metadata: none. This generic scan was not a persona-constrained task.'}));
    }
    root.append(el('h4', {text: 'Evidence'}));
    root.append(renderScanEvidence(scan));
    root.append(el('h4', {text: 'AI summary'}));
    root.append(el('p', {text: aiSummaryText(scan)}));
    root.append(el('p', {text: scan.disclaimer || 'These checks are not WCAG certification and do not replace assistive-technology testing.'}));
    const download = el('button', {className: 'secondary-button', text: 'Download this scan JSON', attrs: {type: 'button', id: 'download-btn'}});
    download.addEventListener('click', downloadActiveScan);
    root.append(download);
  }

  function filterSelect(id, labelText, options) {
    const label = el('label', {attrs: {for: id}, text: labelText});
    const select = el('select', {attrs: {id}});
    options.forEach(([value, text]) => select.append(el('option', {text, attrs: {value}})));
    label.append(select);
    return label;
  }

  function renderKeyboard(keyboard) {
    const wrap = el('div');
    if (!keyboard) {
      wrap.append(el('p', {text: 'No keyboard data in this report. That is not a pass.'}));
      return wrap;
    }
    wrap.append(el('p', {text: `Target probe: ${keyboard.task_status || 'unknown'}. ${keyboard.task_message || ''}`}));
    wrap.append(el('p', {text: `Probe status: ${keyboard.probe_status || 'unavailable'}. A probe error is not a pass.`}));
    const errors = Array.isArray(keyboard.probe_errors) ? keyboard.probe_errors.filter(Boolean) : [];
    wrap.append(bulletList(errors, 'No probe errors were listed.'));
    wrap.append(el('p', {text: `Forward focus stops: ${countText(keyboard.observed_focus_stops)}. Reverse: ${countText(keyboard.reverse_focus_stops)}. Visible-focus hints: ${countText(keyboard.visible_focus_hints)}.`}));
    if (keyboard.forward_cycle_observed === true) {
      wrap.append(el('p', {text: 'A forward focus cycle was observed. It is not automatically labeled a trap.'}));
    }
    const activation = keyboard.activation || {};
    if (activation.attempted) {
      wrap.append(el('p', {text: `Fixture activation: ${activation.status || 'unknown'} — ${activation.message || ''}`}));
    }
    const sample = keyboard.focus_path_sample || [];
    if (sample.length) {
      const details = el('details');
      details.append(el('summary', {text: 'Focus order sample'}));
      details.append(bulletList(sample.map(item => `${item.tag || 'element'} — ${item.label || '(unnamed)'}`), 'No sample.'));
      wrap.append(details);
    }
    return wrap;
  }

  function aiSummaryText(scan) {
    if (scan.ai_summary) return String(scan.ai_summary);
    if (scan.ai_status === 'not_requested') return 'No AI summary was requested.';
    if (scan.ai_status === 'not_configured') return 'No Gemini API key is configured. The scan completed without an AI summary.';
    if (scan.ai_status) return `AI summary unavailable (${scan.ai_status}).`;
    return 'AI summary status unavailable.';
  }

  function renderScanEvidence(scan) {
    const items = Array.isArray(scan.evidence) ? scan.evidence : [];
    if (!items.length) return el('p', {text: 'No evidence records are stored for this scan.'});
    const wrap = el('div', {className: 'stack'});
    items.forEach(item => {
      if (item.status === 'captured') {
        const src = evidenceUrl('scan', scan.id, item.id);
        if (!src) {
          wrap.append(el('p', {text: 'Evidence id failed validation, so the image was not requested.'}));
          return;
        }
        wrap.append(evidenceFigure(
          src,
          `Scan screenshot ${item.id}. This image is run-level evidence, not proof of one finding by itself.`,
          `${item.id}, ${item.bytes ?? 'unavailable'} bytes, status ${item.status}.`
        ));
      } else {
        wrap.append(el('p', {text: `${item.id || 'evidence'}: ${item.status || 'unknown status'} ${item.reason || ''}`}));
      }
    });
    return wrap;
  }

  function downloadActiveScan() {
    if (!activeScan) return;
    const name = safeId(activeScan.id) ? `scan-${activeScan.id}.json` : 'scan-report.json';
    const blob = new Blob([JSON.stringify(activeScan, null, 2)], {type: 'application/json'});
    const url = URL.createObjectURL(blob);
    const link = el('a', {attrs: {href: url, download: name}});
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    setStatus(byId('scan-status'), 'Downloaded the scan JSON currently open in this page.', false, false);
  }

  function historyButton(title, meta, count, onClick) {
    const button = el('button', {className: 'history-row', attrs: {type: 'button'}});
    const info = el('span', {className: 'history-info'});
    info.append(el('span', {className: 'history-url', text: title}), el('span', {className: 'history-date', text: meta}));
    button.append(info, el('span', {className: 'history-count', text: count}));
    button.addEventListener('click', onClick);
    return button;
  }

  function applyHistoryFilter() {
    const query = (byId('history-filter').value || '').trim().toLowerCase();
    let visible = 0;
    let total = 0;
    document.querySelectorAll('#history .history-row, #task-history .history-row, #report-history .history-row').forEach(row => {
      total += 1;
      const match = !query || row.textContent.toLowerCase().includes(query);
      row.hidden = !match;
      if (match) visible += 1;
    });
    if (query && total && visible === 0) {
      setStatus(byId('history-status'), 'No loaded records match that filter.', false, false);
    }
  }

  async function refreshHistory(doAnnounce = false) {
    const root = byId('history');
    try {
      const scans = await jsonFetch('/api/scans?limit=50');
      clear(root);
      if (!Array.isArray(scans) || !scans.length) {
        root.append(el('p', {className: 'empty-copy', text: 'No scans are stored.'}));
      } else {
        scans.forEach(scan => {
          if (!safeId(scan.id)) return;
          const when = scan.created_at ? new Date(scan.created_at).toLocaleString() : 'time unavailable';
          root.append(historyButton(
            scan.url || 'Scan',
            `${when} · schema stored on the detail record`,
            `${countText(scan.issue_count)} combined row(s)`,
            () => openStoredScan(scan.id)
          ));
        });
        root.append(el('p', {className: 'empty-copy', text: `Showing ${scans.length} recent scan(s). The request limit is 50. Older scans are not deleted.`}));
      }
      applyHistoryFilter();
      if (doAnnounce) setStatus(byId('history-status'), 'Scan history refreshed.', false, false);
    } catch (error) {
      replaceHistoryPlaceholder(root, 'Scan history is unavailable.');
      setStatus(byId('history-status'), `Scan history unavailable. ${error.message}`, true, true);
    }
  }

  async function openStoredScan(id) {
    const token = ++scanViewToken;
    try {
      const scan = await jsonFetch(`/api/scans/${encodeURIComponent(id)}`);
      if (token !== scanViewToken) return;
      renderScan(scan);
      openResults('scan');
    } catch (error) {
      setStatus(byId('scan-status'), `State: error. ${error.message}`, true, true);
    }
  }

  async function refreshTaskHistory(doAnnounce = false) {
    const root = byId('task-history');
    try {
      const payload = await jsonFetch('/api/task-runs?limit=50');
      const runs = payload.runs || [];
      clear(root);
      if (!runs.length) root.append(el('p', {className: 'empty-copy', text: 'No task runs are stored.'}));
      runs.forEach(run => {
        if (!safeId(run.run_id)) return;
        const when = run.created_at ? new Date(run.created_at).toLocaleString() : 'time unavailable';
        root.append(historyButton(
          run.task_title || run.task_id || 'Task run',
          `${run.persona_id || 'persona unavailable'} · ${run.planner_mode || 'planner unavailable'} · ${when}`,
          `${run.status || 'status unavailable'} · app ${run.app_version || 'unavailable'}`,
          () => openStoredTask(run.run_id)
        ));
      });
      if (runs.length) {
        root.append(el('p', {className: 'empty-copy', text: `Showing ${runs.length} recent task run(s). The request limit is 50.`}));
      }
      applyHistoryFilter();
      if (doAnnounce) setStatus(byId('history-status'), 'Task history refreshed.', false, false);
    } catch (error) {
      replaceHistoryPlaceholder(root, 'Task history is unavailable.');
      setStatus(byId('history-status'), `Task history unavailable. ${error.message}`, true, true);
    }
  }

  async function openStoredTask(id) {
    const token = ++taskViewToken;
    try {
      const run = await jsonFetch(`/api/task-runs/${encodeURIComponent(id)}`);
      if (token !== taskViewToken) return;
      renderTaskRun(run);
      openResults('task');
    } catch (error) {
      setStatus(byId('task-status'), `State: error. ${error.message}`, true, true);
    }
  }

  function idKey(ids) {
    return (ids || []).filter(safeId).slice().sort().join(',');
  }

  function requestedKey(report) {
    const selection = (report && report.selection) || {};
    return `${idKey(selection.requested_scan_ids)}|${idKey(selection.requested_task_run_ids)}`;
  }

  function pickerKey() {
    return `${idKey(selectedIds('report-scan-options'))}|${idKey(selectedIds('report-run-options'))}`;
  }

  function selectedIds(containerId) {
    return Array.from(document.querySelectorAll(`#${containerId} input[type="checkbox"]:checked`))
      .map(node => node.value)
      .filter(safeId);
  }

  function onSelectionEdited() {
    if (suppressSelectionEdit) return;
    if (exportMode === 'matched' || exportMode === 'snapshot') {
      exportMode = 'stale';
      updateExportButtons();
      setStatus(byId('report-status'), 'State: idle. The selection changed. Exports are off so they are not confused with the report still on screen.', false, true);
    }
  }

  function updateExportButtons() {
    const note = byId('export-state-note');
    const buttons = [
      ['report-export-json', 'JSON'],
      ['report-export-html', 'HTML'],
      ['report-export-csv', 'CSV'],
    ];
    const enabled = !exportInFlight && Boolean(displayedReport && safeId(displayedReport.report_id) && (exportMode === 'matched' || exportMode === 'snapshot'));
    buttons.forEach(([id, format]) => {
      const button = byId(id);
      button.disabled = !enabled;
      if (exportMode === 'stale') button.textContent = `Selection changed — ${format} export disabled`;
      else if (exportMode === 'snapshot') button.textContent = `Export opened snapshot (${format})`;
      else if (exportMode === 'matched') button.textContent = `Export displayed report (${format})`;
      else button.textContent = `Export ${format}`;
    });
    if (!displayedReport) note.textContent = 'Generate and save a report to export that snapshot.';
    else if (exportMode === 'stale') note.textContent = 'Selection changed. The report on screen is unchanged. Generate and save again to export the current selection.';
    else if (exportMode === 'snapshot') note.textContent = `Exports download saved report ${displayedReport.report_id}. They do not use a mismatched checkbox selection.`;
    else note.textContent = `Exports download saved report ${displayedReport.report_id}, the snapshot on screen.`;
  }

  function renderReportOptions(containerId, items, emptyText) {
    const root = byId(containerId);
    const previous = new Set(selectedIds(containerId));
    suppressSelectionEdit = true;
    clear(root);
    if (!items.length) {
      root.append(el('p', {className: 'empty-copy', text: emptyText}));
      suppressSelectionEdit = false;
      return;
    }
    items.forEach((item, index) => {
      if (!safeId(item.id)) return;
      const label = el('label', {className: 'report-option'});
      const input = el('input', {attrs: {type: 'checkbox', value: item.id, id: `${containerId}-${index}`}});
      input.checked = previous.has(item.id);
      input.addEventListener('change', onSelectionEdited);
      label.append(input, el('span', {text: item.label}));
      root.append(label);
    });
    suppressSelectionEdit = false;
  }

  async function refreshReportSources(doAnnounce = false) {
    try {
      const [scans, runsPayload] = await Promise.all([
        jsonFetch('/api/scans?limit=50'),
        jsonFetch('/api/task-runs?limit=50'),
      ]);
      const runs = runsPayload.runs || [];
      renderReportOptions('report-scan-options', (scans || []).filter(scan => safeId(scan.id)).map(scan => ({
        id: scan.id,
        label: `${scan.url || 'scan'} · ${countText(scan.issue_count)} row(s) · ${scan.created_at || ''}`,
      })), 'No scans are available.');
      renderReportOptions('report-run-options', runs.filter(run => safeId(run.run_id)).map(run => ({
        id: run.run_id,
        label: `${run.task_title || run.task_id} · ${run.persona_id || ''} · ${run.planner_mode || ''} · ${run.status || ''}`,
      })), 'No task runs are available.');
      if (exportMode === 'matched' && displayedReport && pickerKey() !== requestedKey(displayedReport)) {
        exportMode = 'stale';
      }
      updateExportButtons();
      if (doAnnounce) setStatus(byId('report-status'), 'State: idle. Sources refreshed. The open report was not regenerated.', false, false);
    } catch (error) {
      setStatus(byId('report-status'), `State: error. Could not refresh sources. ${error.message}`, true, true);
    }
  }

  function showSavedReport(report, mode) {
    displayedReport = report;
    exportMode = mode;
    renderComparison(report);
    updateExportButtons();
    openResults('comparison');
  }

  async function saveComparison(scanIds, taskRunIds) {
    if (byId('report-generate-btn').disabled) return null;
    if (!scanIds.length && !taskRunIds.length) {
      setStatus(byId('report-status'), 'State: error. Select at least one stored scan or task run. Nothing was saved.', true, true);
      return null;
    }
    const token = reportProgress.start('State: validating. Checking the selected record ids.');
    try {
      reportProgress.update(token, 'State: running. Saving a comparative report from stored records. This does not start a scan, a task, or a model call.');
      const report = await jsonFetch('/api/reports', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({scan_ids: scanIds, task_run_ids: taskRunIds, persist: true}),
      });
      if (!reportProgress.finish(token, `State: completed. Saved report ${report.report_id || 'without an id'}.`, false)) return null;
      const mode = pickerKey() === requestedKey(report) ? 'matched' : 'snapshot';
      showSavedReport(report, mode);
      await refreshReportHistory(false);
      return report;
    } catch (error) {
      reportProgress.finish(token, `State: error. ${error.message} Nothing new was kept by this failed request.`, true);
      return null;
    }
  }

  function exportButtons() {
    return ['report-export-json', 'report-export-html', 'report-export-csv'].map(byId);
  }

  async function exportDisplayed(format) {
    if (exportInFlight) return;
    if (!displayedReport || !safeId(displayedReport.report_id) || (exportMode !== 'matched' && exportMode !== 'snapshot')) {
      setStatus(byId('report-status'), 'State: error. Export is disabled until a saved report matches what the buttons claim.', true, true);
      return;
    }
    const reportId = displayedReport.report_id;
    const exportUrl = `/api/reports/${encodeURIComponent(reportId)}/export?format=${encodeURIComponent(format)}`;
    exportInFlight = true;
    exportButtons().forEach(button => {
      button.disabled = true;
      button.setAttribute('aria-busy', 'true');
    });
    try {
      let response;
      try {
        response = await fetch(exportUrl);
      } catch (error) {
        setStatus(byId('report-status'), `State: error. The browser could not complete the export request for saved report ${reportId}. Whether the server received it is unknown. The page did not retry.`, true, true);
        return;
      }
      if (!response.ok) {
        let detail = `Download failed: HTTP ${response.status}`;
        try {
          const data = await response.json();
          detail = formatErrorDetail(data.detail) || detail;
        } catch (error) { /* keep HTTP status */ }
        setStatus(byId('report-status'), `State: error. Export of saved report ${reportId} failed. ${detail}`, true, true);
        return;
      }
      let blob;
      try {
        blob = await response.blob();
      } catch (error) {
        setStatus(byId('report-status'), `State: error. Saved report ${reportId} responded, but the page could not read the downloaded file. The page did not retry.`, true, true);
        return;
      }
      const disposition = response.headers.get('Content-Disposition') || '';
      const match = /filename="(synth-a11y-report\.(?:json|html|csv))"/.exec(disposition);
      const filename = match ? match[1] : `synth-a11y-report.${format}`;
      const url = URL.createObjectURL(blob);
      const link = el('a', {attrs: {href: url, download: filename}});
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setStatus(byId('report-status'), `Downloaded ${filename} for saved report ${reportId}.`, false, true);
    } finally {
      exportInFlight = false;
      exportButtons().forEach(button => button.removeAttribute('aria-busy'));
      updateExportButtons();
    }
  }

  function renderComparison(report) {
    const root = byId('report-view');
    clear(root);
    const card = el('article', {className: 'report-panel'});
    card.append(el('h4', {text: 'Saved comparative report'}));
    card.append(el('p', {attrs: {id: 'displayed-report-id'}, text: report.report_id || 'unavailable'}));
    card.append(descriptionList([
      ['Schema', report.schema_version],
      ['Generation version', report.generation_version],
      ['App version', report.app_version],
      ['Created', report.created_at],
      ['Membership frozen', yesNoUnknown(report.membership_frozen)],
    ]));
    const selection = report.selection || {};
    card.append(el('h4', {text: 'Selection'}));
    card.append(descriptionList([
      ['Requested scans', (selection.requested_scan_ids || []).join(', ') || 'none'],
      ['Loaded scans', (selection.loaded_scan_ids || []).join(', ') || 'none'],
      ['Requested task runs', (selection.requested_task_run_ids || []).join(', ') || 'none'],
      ['Loaded task runs', (selection.loaded_task_run_ids || []).join(', ') || 'none'],
      ['Findings truncated', yesNoUnknown(selection.findings_truncated)],
    ]));
    const omissions = selection.omissions || [];
    card.append(dataTable(
      'Omissions',
      ['Record', 'Kind', 'Reason'],
      omissions.map(item => [item.record_id, item.kind, item.reason])
    ));
    if (selection.non_barrier_outcome_counts && typeof selection.non_barrier_outcome_counts === 'object') {
      const bits = Object.keys(selection.non_barrier_outcome_counts).sort().map(key => `${key}: ${selection.non_barrier_outcome_counts[key]}`);
      card.append(el('p', {text: `Non-barrier outcomes excluded from finding rows: ${bits.join('; ') || 'none'}. These are not violations.`}));
    }
    card.append(el('h4', {text: 'Counts from this report'}));
    const metrics = report.metrics || {};
    const grid = el('div', {className: 'metrics'});
    [
      ['Source findings', countText(report.source_finding_count)],
      ['Deduped groups', countText(report.deduplicated_group_count)],
      ['Completion', formatRate(metrics.completion)],
      ['Evaluable subset', formatRate(metrics.success_among_evaluable)],
    ].forEach(([label, value]) => {
      const box = el('div', {className: 'metric'});
      box.append(el('span', {className: 'metric-label', text: label}), el('span', {className: 'metric-num', text: value}));
      grid.append(box);
    });
    card.append(grid);
    card.append(el('p', {className: 'muted', text: 'Completion and the evaluable subset are separate. An empty denominator is unavailable, not zero percent.'}));
    const outcomeCounts = metrics.outcome_counts || {};
    card.append(dataTable(
      'Outcome counts',
      ['Status', 'Count'],
      Object.keys(outcomeCounts).sort().map(key => [key, outcomeCounts[key]])
    ));
    card.append(el('p', {text: metrics.non_violation_outcomes_note || 'Policy, scope, timeout, planner, and inconclusive outcomes are not accessibility violations.'}));
    card.append(renderCohorts(metrics.cohorts_by_planner_provenance));
    const missing = metrics.missing_pairs_for_seen_personas;
    if (Array.isArray(missing)) {
      card.append(dataTable('Unpaired catalog pairs for seen personas', ['Task', 'Persona'], missing.map(item => [item.task_id, item.persona_id])));
    } else {
      card.append(el('p', {text: 'Missing-pair list unavailable.'}));
    }
    const aggregates = metrics.aggregates || {};
    const units = aggregates.units || {};
    card.append(descriptionList([
      ['Sample size', aggregates.sample_size],
      ['Total steps', `${aggregates.total_steps ?? 'unavailable'} ${units.total_steps || ''}`.trim()],
      ['Elapsed ms', `${aggregates.elapsed_ms ?? 'unavailable'} ${units.elapsed_ms || ''}`.trim()],
      ['Aggregate definition', aggregates.definition],
    ]));
    card.append(el('h4', {text: 'Test conditions'}));
    card.append(bulletList(report.test_conditions, 'No test conditions were stored.'));
    const priorityByGroup = {};
    (report.priorities || []).forEach(item => { priorityByGroup[item.group_id] = item; });
    card.append(dataTable(
      'Finding groups and priorities',
      ['Priority', 'Engine', 'Rule', 'Members', 'Title', 'Rationale'],
      (report.finding_groups || []).map(group => {
        const priority = priorityByGroup[group.group_id] || {};
        return [priority.priority, group.engine, group.rule_id, group.member_count, group.representative_title, priority.explanation];
      }),
      80
    ));
    card.append(el('p', {className: 'muted', text: report.priority_rule || 'Priority rules were not included.'}));
    card.append(el('p', {className: 'muted', text: report.dedup_rule || 'Dedup rules were not included.'}));
    card.append(dataTable(
      'Associations',
      ['Status', 'Rationale', 'Scan finding', 'Barrier finding'],
      (report.associations || []).map(item => [item.status, item.rationale, item.scan_finding_id, item.barrier_finding_id]),
      80
    ));
    card.append(el('p', {className: 'muted', text: 'Associations are descriptive. Co-occurrence is not a causal claim. possible does not raise priority.'}));
    card.append(renderComparisonBlock('Persona comparison', report.comparisons && report.comparisons.personas, true));
    card.append(renderComparisonBlock('Planner comparison', report.comparisons && report.comparisons.planners, false));
    card.append(el('h4', {text: 'Recommendations'}));
    card.append(dataTable(
      'Recommendations',
      ['Title', 'Guidance', 'Category'],
      (report.recommendations || []).map(item => [item.title, item.guidance, item.category]),
      40
    ));
    card.append(el('h4', {text: 'Provenance'}));
    const provenance = report.provenance || {};
    card.append(dataTable(
      'Scan provenance',
      ['Scan', 'App', 'URL'],
      (provenance.scans || []).map(item => [item.scan_id, item.app_version, item.url])
    ));
    card.append(dataTable(
      'Task-run provenance',
      ['Run', 'Task', 'Persona', 'Planner', 'Provenance', 'Digest'],
      (provenance.task_runs || []).map(item => [item.run_id, item.task_id, item.persona_id, item.planner_mode, item.planner_provenance, item.persona_digest])
    ));
    card.append(el('h4', {text: 'Limitations'}));
    card.append(bulletList(report.limitations, 'No limitations text was stored.'));
    card.append(el('p', {text: report.import_policy || 'Import policy unavailable.'}));
    root.append(card);
  }

  function renderCohorts(cohorts) {
    const wrap = el('div');
    wrap.append(el('h4', {text: 'Provenance cohorts'}));
    if (!cohorts || typeof cohorts !== 'object') {
      wrap.append(el('p', {text: 'Provenance cohorts unavailable.'}));
      return wrap;
    }
    const labels = Object.keys(cohorts).sort();
    if (!labels.length) wrap.append(el('p', {text: 'No task runs were in this report, so there are no cohorts.'}));
    labels.forEach(label => {
      const cohort = cohorts[label] || {};
      wrap.append(el('h4', {text: `Cohort: ${label}`}));
      if (label === 'injected_test_double') {
        wrap.append(el('p', {text: 'Injected test double. Do not read this cohort as live model performance.'}));
      } else if (label === 'live_provider') {
        wrap.append(el('p', {text: 'Stored as live_provider. This report does not certify model accuracy.'}));
      } else if (label === 'deterministic') {
        wrap.append(el('p', {text: 'Deterministic planner. No model provider was involved.'}));
      }
      wrap.append(el('p', {text: formatRate(cohort.completion)}));
      if (cohort.note) wrap.append(el('p', {text: cohort.note}));
      const counts = cohort.outcome_counts || {};
      wrap.append(el('p', {text: Object.keys(counts).sort().map(key => `${key}: ${counts[key]}`).join('; ') || 'Outcome counts unavailable.'}));
    });
    return wrap;
  }

  function renderComparisonBlock(title, block, personaMode) {
    const wrap = el('div');
    wrap.append(el('h4', {text: title}));
    if (!block) {
      wrap.append(el('p', {text: 'Comparison unavailable.'}));
      return wrap;
    }
    wrap.append(el('p', {text: block.grouping_rule || 'Grouping rule unavailable.'}));
    wrap.append(el('p', {text: block.caveat || 'Comparison caveat unavailable.'}));
    const matched = block.matched_rows || [];
    const rows = personaMode
      ? matched.map(row => [row.task_id, row.provenance, row.left_persona, (row.left_statuses || []).join(', '), row.right_persona, (row.right_statuses || []).join(', '), (row.left_run_ids || []).join(', '), (row.right_run_ids || []).join(', '), (row.left_digests || []).join(', '), (row.right_digests || []).join(', ')])
      : matched.map(row => [row.task_id, row.persona_id, row.persona_digest, row.left_provenance, (row.left_statuses || []).join(', '), row.right_provenance, (row.right_statuses || []).join(', '), (row.left_run_ids || []).join(', '), (row.right_run_ids || []).join(', '), row.note]);
    const headers = personaMode
      ? ['Task', 'Provenance', 'Left persona', 'Left statuses', 'Right persona', 'Right statuses', 'Left runs', 'Right runs', 'Left digests', 'Right digests']
      : ['Task', 'Persona', 'Digest', 'Left planner', 'Left statuses', 'Right planner', 'Right statuses', 'Left runs', 'Right runs', 'Note'];
    wrap.append(dataTable(`${title}: matched rows`, headers, rows));
    const unpaired = block.unpaired || [];
    wrap.append(dataTable(
      `${title}: unpaired rows`,
      ['Task', 'Detail', 'Statuses', 'Runs', 'Reason'],
      unpaired.map(row => [
        row.task_id,
        row.persona_id || row.provenance || '',
        (row.statuses || []).join(', '),
        (row.run_ids || []).join(', '),
        row.reason,
      ])
    ));
    return wrap;
  }

  async function refreshReportHistory(doAnnounce = false) {
    const root = byId('report-history');
    try {
      const payload = await jsonFetch('/api/reports?limit=30');
      const reports = payload.reports || [];
      clear(root);
      if (!reports.length) root.append(el('p', {className: 'empty-copy', text: 'No saved comparative reports are stored.'}));
      reports.forEach(report => {
        if (!safeId(report.report_id)) return;
        const label = report.readable
          ? `${report.loaded_scan_ids ? report.loaded_scan_ids.length : 'unavailable'} scan(s) · ${report.loaded_task_run_ids ? report.loaded_task_run_ids.length : 'unavailable'} run(s) · ${countText(report.deduplicated_group_count)} group(s)`
          : `Unreadable (${report.error || 'error'})`;
        root.append(historyButton(
          report.report_id,
          `${report.created_at || 'time unavailable'} · app ${report.app_version || 'unavailable'} · schema ${report.schema_version || 'unavailable'}`,
          label,
          () => openSavedReport(report.report_id, report.readable)
        ));
      });
      if (reports.length) {
        root.append(el('p', {className: 'empty-copy', text: `Showing ${reports.length} recent saved report(s). The request limit is 30. Opening one does not create another.`}));
      }
      applyHistoryFilter();
      if (doAnnounce) setStatus(byId('history-status'), 'Saved-report history refreshed.', false, false);
    } catch (error) {
      replaceHistoryPlaceholder(root, 'Saved-report history is unavailable.');
      setStatus(byId('history-status'), `Saved-report history unavailable. ${error.message}`, true, true);
    }
  }

  function replaceHistoryPlaceholder(root, text) {
    if (!root || root.querySelector('.history-row')) return;
    clear(root);
    root.append(el('p', {className: 'empty-copy', text: text}));
  }

  async function openSavedReport(id, readable) {
    if (!safeId(id)) {
      setStatus(byId('report-status'), 'State: error. That report id cannot be opened.', true, true);
      return;
    }
    if (readable === false) {
      setStatus(byId('report-status'), 'State: error. That saved row is unreadable. It was not regenerated.', true, true);
      openResults('comparison');
      return;
    }
    try {
      const report = await jsonFetch(`/api/reports/${encodeURIComponent(id)}`);
      showSavedReport(report, 'snapshot');
      setStatus(byId('report-status'), `State: completed. Opened saved report ${report.report_id}. Membership was checked by the server.`, false, true);
    } catch (error) {
      setStatus(byId('report-status'), `State: error. ${error.message} The report was not regenerated.`, true, true);
      openResults('comparison');
    }
  }

  async function refreshOverview() {
    const root = byId('overview-counts');
    clear(root);
    const cards = [
      ['Recent scans', 'unavailable'],
      ['Recent task runs', 'unavailable'],
      ['Saved reports', 'unavailable'],
      ['App version', 'unavailable'],
    ];
    try {
      const [health, scans, runs, reports] = await Promise.all([
        jsonFetch('/api/health'),
        jsonFetch('/api/scans?limit=50'),
        jsonFetch('/api/task-runs?limit=50'),
        jsonFetch('/api/reports?limit=30'),
      ]);
      const version = health && /^[0-9]+\.[0-9]+\.[0-9]+$/.test(health.version) ? health.version : null;
      if (version) byId('app-version').textContent = `v${version}`;
      cards[0][1] = Array.isArray(scans) ? String(scans.length) : 'unavailable';
      cards[1][1] = runs && Array.isArray(runs.runs) ? String(runs.runs.length) : 'unavailable';
      cards[2][1] = reports && Array.isArray(reports.reports) ? String(reports.reports.length) : 'unavailable';
      cards[3][1] = version ? `v${version}` : 'unavailable';
      if (Array.isArray(scans) && scans.length === 50) cards[0][1] += ' (list limit)';
      if (runs && Array.isArray(runs.runs) && runs.runs.length === 50) cards[1][1] += ' (list limit)';
      if (reports && Array.isArray(reports.reports) && reports.reports.length === 30) cards[2][1] += ' (list limit)';
    } catch (error) {
      cards[0][1] = 'unavailable';
    }
    cards.forEach(([label, value]) => {
      const box = el('div', {className: 'metric'});
      box.append(el('span', {className: 'metric-label', text: label}), el('span', {className: 'metric-num', text: value}));
      root.append(box);
    });
  }

  function bindNavigation() {
    document.querySelectorAll('[data-nav]').forEach(button => {
      button.addEventListener('click', () => {
        showView(button.getAttribute('data-nav'), {focus: true, updateHash: true});
      });
    });
    const followHash = () => {
      const name = (location.hash || '').replace(/^#/, '');
      // #main is the skip-link target. It must not change the open view or steal focus.
      if (name === 'main') return;
      const view = VIEWS.includes(name) ? name : 'overview';
      showView(view, {focus: true, updateHash: false});
    };
    window.addEventListener('hashchange', followHash);
    window.addEventListener('popstate', followHash);
    byId('goto-scan').addEventListener('click', () => showView('scan', {focus: true, updateHash: true}));
    byId('goto-tasks').addEventListener('click', () => showView('tasks', {focus: true, updateHash: true}));
    byId('goto-personas').addEventListener('click', () => showView('personas', {focus: true, updateHash: true}));
    byId('show-scan-result').addEventListener('click', () => showResultPanel('scan'));
    byId('show-task-result').addEventListener('click', () => showResultPanel('task'));
    byId('show-comparison').addEventListener('click', () => showResultPanel('comparison'));
  }

  function bindScanForm() {
    byId('use-inaccessible').addEventListener('click', () => {
      byId('site-url').value = 'demo://inaccessible';
      byId('task-target').value = 'Contact us';
    });
    byId('use-accessible').addEventListener('click', () => {
      byId('site-url').value = 'demo://accessible';
      byId('task-target').value = 'Contact us';
    });
    byId('scan-form').addEventListener('submit', async event => {
      event.preventDefault();
      if (byId('submit-btn').disabled) return;
      const viewToken = ++scanViewToken;
      const token = scanProgress.start('State: validating. Checking the URL and options.');
      try {
        const url = byId('site-url').value.trim();
        if (!url) throw new Error('Enter an offline example or an authorized public URL.');
        scanProgress.update(token, 'State: running. Scan submitted. Waiting for the server. Live step progress and cancellation are unavailable.');
        const data = await jsonFetch('/api/scans', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            url,
            task_target: byId('task-target').value.trim(),
            use_ai: byId('use-ai').checked,
            persona_ids: selectedPersonaIds(),
          }),
        });
        if (!scanProgress.finish(token, 'State: completed. The scan response is stored. Combined rows are not unique violations.', false)) return;
        if (viewToken !== scanViewToken) {
          setStatus(byId('scan-status'), 'State: completed. A newer result is open, so this late response was not shown.', false, true);
          await refreshHistory(false);
          return;
        }
        renderScan(data);
        openResults('scan');
        await refreshHistory(false);
        await refreshReportSources(false);
        await refreshOverview();
      } catch (error) {
        scanProgress.finish(token, `State: error. ${error.message} The page did not retry.`, true);
      }
    });
  }

  function bindPersonas() {
    byId('persona-library').addEventListener('change', event => {
      if (event.target && event.target.name === 'persona-select') updateScanPersonaSummary();
    });
    byId('persona-library').addEventListener('click', event => {
      const button = event.target.closest('button');
      if (!button || !byId('persona-library').contains(button)) return;
      const id = button.getAttribute('data-persona');
      const action = button.getAttribute('data-action');
      if (action === 'inspect') inspectPersona(id);
      if (action === 'review') reviewDraft(id);
      if (action === 'discard') discardPersona(id, button.getAttribute('data-name'));
    });
    byId('custom-base').addEventListener('change', renderNarrowing);
    byId('custom-persona-form').addEventListener('submit', async event => {
      event.preventDefault();
      const base = baseProfile(byId('custom-base').value);
      if (!base || !base.capabilities) {
        setStatus(byId('custom-persona-status'), 'Base capabilities are not loaded. Nothing was saved.', true, true);
        return;
      }
      const caps = base.capabilities;
      const textLimit = optionalWholeNumber('custom-max-text', 'Text length', 0, Number.isInteger(caps.max_text_entry_length) ? caps.max_text_entry_length : 0);
      const viewMin = optionalWholeNumber('custom-viewport-min', 'Viewport minimum', caps.viewport_width_min || 0, caps.viewport_width_max || 0);
      const viewMax = optionalWholeNumber('custom-viewport-max', 'Viewport maximum', caps.viewport_width_min || 0, caps.viewport_width_max || 0);
      const zoomMin = optionalWholeNumber('custom-zoom-min', 'Zoom minimum', caps.zoom_percent_min || 0, caps.zoom_percent_max || 0);
      const zoomMax = optionalWholeNumber('custom-zoom-max', 'Zoom maximum', caps.zoom_percent_min || 0, caps.zoom_percent_max || 0);
      const problem = [textLimit, viewMin, viewMax, zoomMin, zoomMax].find(item => !item.ok);
      if (problem) {
        setStatus(byId('custom-persona-status'), problem.message, true, true);
        return;
      }
      if (!viewMin.omit && !viewMax.omit && viewMin.value > viewMax.value) {
        setStatus(byId('custom-persona-status'), 'Viewport minimum cannot exceed the maximum.', true, true);
        return;
      }
      if (!zoomMin.omit && !zoomMax.omit && zoomMin.value > zoomMax.value) {
        setStatus(byId('custom-persona-status'), 'Zoom minimum cannot exceed the maximum.', true, true);
        return;
      }
      const body = {
        base_profile_id: byId('custom-base').value,
        display_name: byId('custom-name').value.trim(),
        needs: byId('custom-needs').value.trim(),
        method: byId('custom-method').value.trim(),
        limitations: byId('custom-limitations').value.trim(),
        remove_actions: checkedValues('remove-action'),
        remove_keys: checkedValues('remove-key'),
        disable_pointer: Boolean(byId('custom-disable-pointer') && byId('custom-disable-pointer').checked),
        disable_dom_shortcuts: Boolean(byId('custom-disable-dom') && byId('custom-disable-dom').checked),
        disable_visual_observation: Boolean(byId('custom-disable-visual') && byId('custom-disable-visual').checked),
      };
      if (!textLimit.omit) body.max_text_entry_length = textLimit.value;
      if (!viewMin.omit) body.viewport_width_min = viewMin.value;
      if (!viewMax.omit) body.viewport_width_max = viewMax.value;
      if (!zoomMin.omit) body.zoom_percent_min = zoomMin.value;
      if (!zoomMax.omit) body.zoom_percent_max = zoomMax.value;
      try {
        const saved = await jsonFetch('/api/personas/custom', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(body),
        });
        byId('custom-name').value = '';
        setStatus(byId('custom-persona-status'), 'Custom profile saved. Review the stored capabilities; the server applied the narrowing.', false, true);
        await refreshLibrary();
        if (saved && safeId(saved.id)) await inspectPersona(saved.id);
      } catch (error) {
        setStatus(byId('custom-persona-status'), error.message, true, true);
      }
    });
    byId('generate-persona-form').addEventListener('submit', async event => {
      event.preventDefault();
      const button = byId('generate-draft-btn');
      if (button.disabled) return;
      button.disabled = true;
      setStatus(byId('persona-gen-status'), 'State: running. Requesting a draft. It will not be activated automatically.', false, true);
      const requirements = byId('gen-requirements').value.trim();
      try {
        const result = await jsonFetch('/api/personas/generate', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            base_profile_id: byId('gen-base').value,
            requirements,
            display_name_hint: byId('gen-name').value.trim(),
          }),
        });
        renderDraftReview({
          persona: result.persona,
          requirements,
          status: result.status,
          reason: result.reason,
        });
        setStatus(byId('persona-gen-status'), `State: completed. Draft status ${result.status || 'unknown'}. Review it before accepting.`, false, true);
        const review = byId('persona-draft-review');
        review.tabIndex = -1;
        review.focus();
        await refreshLibrary();
      } catch (error) {
        renderDraftReview({persona: null, status: 'error', reason: error.message});
        setStatus(byId('persona-gen-status'), `State: error. ${error.message} No draft was activated.`, true, true);
      } finally {
        button.disabled = false;
      }
    });
  }

  async function reviewDraft(id) {
    if (!safeId(id)) return;
    try {
      const detail = await jsonFetch(`/api/personas/${encodeURIComponent(id)}`);
      renderDraftReview({
        persona: detail,
        requirements: detail.needs || '',
        requirementsNote: 'The original requirements box is not stored. The needs text below is what the profile kept.',
        status: detail.review_status,
        reason: 'Review the base and capabilities before accepting.',
      });
      const review = byId('persona-draft-review');
      review.tabIndex = -1;
      review.focus();
    } catch (error) {
      setStatus(byId('persona-gen-status'), error.message, true, true);
    }
  }

  function bindTasks() {
    byId('task-select').addEventListener('change', () => {
      storageSet('synth-task-id', byId('task-select').value);
      renderTaskScope();
    });
    byId('task-persona').addEventListener('change', () => {
      storageSet('synth-task-persona', byId('task-persona').value);
      renderTaskScope();
    });
    byId('task-run-form').addEventListener('submit', async event => {
      event.preventDefault();
      const button = byId('task-run-btn');
      if (button.disabled) return;
      const viewToken = ++taskViewToken;
      const token = taskProgress.start('State: validating. Checking the persona, task, and planner.');
      try {
        const personaId = byId('task-persona').value;
        const taskId = byId('task-select').value;
        if (!safeId(personaId) || !library.some(persona => persona.id === personaId && persona.review_status === 'active')) {
          throw new Error('Choose an active persona. Nothing was substituted.');
        }
        if (!taskCatalog.some(task => task.task_id === taskId)) {
          throw new Error('Choose a catalog task. Nothing was substituted.');
        }
        if (selectedPlannerMode() === 'ai' && byId('planner-ai').disabled) {
          throw new Error('The AI planner is not ready. The run was not started.');
        }
        const plannerMode = selectedPlannerMode();
        taskProgress.update(token, plannerMode === 'ai'
          ? 'State: running. AI task submitted. Waiting for the server. Live step progress and cancellation are unavailable.'
          : 'State: running. Deterministic task submitted. Waiting for the server. Live step progress and cancellation are unavailable.');
        const run = await jsonFetch('/api/task-runs', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({task_id: taskId, persona_id: personaId, planner_mode: plannerMode}),
        });
        const status = run.outcome && run.outcome.status ? run.outcome.status : 'unknown';
        if (!taskProgress.finish(token, `State: completed. ${status}. ${TASK_STATUS_NOTES[status] || ''}`, false)) return;
        if (viewToken !== taskViewToken) {
          setStatus(byId('task-status'), 'State: completed. A newer result is open, so this late response was not shown.', false, true);
          await refreshTaskHistory(false);
          return;
        }
        renderTaskRun(run);
        openResults('task');
        await refreshTaskHistory(false);
        await refreshReportSources(false);
        await refreshOverview();
      } catch (error) {
        const extra = /already in progress/i.test(error.message)
          ? ' Wait, then refresh task history before trying again.'
          : ' The page did not retry.';
        taskProgress.finish(token, `State: error. ${error.message}${extra}`, true);
      }
    });
  }

  function bindReports() {
    byId('report-refresh-sources').addEventListener('click', () => refreshReportSources(true));
    byId('report-generate-btn').addEventListener('click', () => {
      saveComparison(selectedIds('report-scan-options'), selectedIds('report-run-options'));
    });
    byId('report-export-json').addEventListener('click', () => exportDisplayed('json'));
    byId('report-export-html').addEventListener('click', () => exportDisplayed('html'));
    byId('report-export-csv').addEventListener('click', () => exportDisplayed('csv'));
    byId('refresh-btn').addEventListener('click', () => refreshHistory(true));
    byId('task-refresh-btn').addEventListener('click', () => refreshTaskHistory(true));
    byId('report-refresh-history').addEventListener('click', () => refreshReportHistory(true));
    byId('history-filter').addEventListener('input', applyHistoryFilter);
    updateExportButtons();
  }

  function init() {
    bindNavigation();
    bindScanForm();
    bindPersonas();
    bindTasks();
    bindReports();
    showView(namedView(), {focus: false, updateHash: false});
    refreshOverview();
    refreshLibrary();
    loadTaskCatalog();
    refreshHistory(false);
    refreshTaskHistory(false);
    refreshReportHistory(false);
    refreshReportSources(false);
  }

  init();
})();
