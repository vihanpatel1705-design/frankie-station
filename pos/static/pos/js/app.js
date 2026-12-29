(function () {
  'use strict';

  const initialRaw = document.getElementById('initial-state-data');
  const initialReportRaw = document.getElementById('initial-sales-report');
  const initialPaymentsRaw = document.getElementById('initial-payments-report');
  const initialTrackerRaw = document.getElementById('initial-tracker-order');
  let state = initialRaw ? JSON.parse(initialRaw.textContent) : null;
  let reportData = initialReportRaw ? JSON.parse(initialReportRaw.textContent) : null;
  let paymentsData = initialPaymentsRaw ? JSON.parse(initialPaymentsRaw.textContent) : null;
  const initialTrackerOrder = initialTrackerRaw ? JSON.parse(initialTrackerRaw.textContent) : null;

  const POS_THEME_KEY = 'fs_pos_theme_v1';
  function loadPosTheme() {
    try {
      return localStorage.getItem(POS_THEME_KEY) || 'light';
    } catch {
      return 'light';
    }
  }

  const POS_PAGE_SIZE = 5;
  const ui = {
    activeTab: 'pos',
    previousTab: 'logs',
    trackedOrderNumber: initialTrackerOrder || null,
    posSearch: '',
    posCat: 'All',
    posPage: 1,
    highlightedVarietyId: null,
    orderType: 'Takeaway / Parcel',
    tray: [], // [{ variety_id, quantity }]
    varSearch: '',
    varCat: 'All',
    invSearch: '',
    invCat: 'All',
    invStatusFilter: 'All',
    selectedBomId: null,
    logFilter: 'All',
    reportPeriod: 'today',
    reportDate: '',
    reportStartDate: '',
    reportEndDate: '',
    reportSearch: '',
    reportStatus: 'active',
    posPaymentMethod: 'Cash on Delivery',
    payPeriod: 'today',
    payDate: '',
    payStartDate: '',
    payEndDate: '',
    paySearch: '',
    payStatus: 'active',
    payMethod: 'all',
    modalSelectedIngIds: [],
    modalClearImg: false,
    confirmCallback: null,
    theme: loadPosTheme(),
  };
  let highlightRowTimer = null;
  let reportSearchTimer = null;
  let paySearchTimer = null;

  function getCookie(name) {
    const cookies = document.cookie ? document.cookie.split(';') : [];
    for (let i = 0; i < cookies.length; i++) {
      const c = cookies[i].trim();
      if (c.startsWith(name + '=')) {
        return decodeURIComponent(c.substring(name.length + 1));
      }
    }
    return '';
  }

  function isAdmin() {
    return Boolean(state && state.current_user && state.current_user.is_admin);
  }

  function syncRoleUi() {
    const admin = isAdmin();
    document.body.classList.toggle('role-cashier', !admin);
    const cu = state && state.current_user ? state.current_user : null;
    if (!cu) return;
    const nameEl = document.getElementById('sidebar-user-name');
    const roleEl = document.getElementById('sidebar-user-role');
    const avatarEl = document.getElementById('sidebar-user-avatar');
    if (nameEl) nameEl.textContent = cu.name || 'Staff User';
    if (avatarEl) avatarEl.textContent = (cu.name || 'S').trim().charAt(0).toUpperCase();
    if (roleEl) {
      roleEl.textContent = cu.role_label || (admin ? 'Admin' : 'Cashier');
      roleEl.classList.toggle('role-pill-admin', admin);
      roleEl.classList.toggle('role-pill-cashier', !admin);
    }
  }

  async function apiGet(url) {
    const res = await fetch(url, { method: 'GET' });
    if (res.status === 401) {
      const next = encodeURIComponent(window.location.pathname + window.location.search);
      window.location.href = `/login/?next=${next}`;
      throw new Error('Session expired. Redirecting to login...');
    }
    let data = {};
    try {
      data = await res.json();
    } catch {
      data = { ok: false, error: 'Unexpected server response' };
    }
    if (!res.ok || !data.ok) {
      throw new Error(data.error || 'Request failed');
    }
    return data;
  }

  async function apiPost(url, payload, isFormData = false) {
    const headers = { 'X-CSRFToken': getCookie('csrftoken') };
    const options = { method: 'POST', headers };
    if (isFormData) {
      options.body = payload;
    } else {
      headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(payload || {});
    }
    const res = await fetch(url, options);
    if (res.status === 401) {
      const next = encodeURIComponent(window.location.pathname + window.location.search);
      window.location.href = `/login/?next=${next}`;
      throw new Error('Session expired. Redirecting to login...');
    }
    let data = {};
    try {
      data = await res.json();
    } catch {
      data = { ok: false, error: 'Unexpected server response' };
    }
    if (!res.ok || !data.ok) {
      throw new Error(data.error || 'Request failed');
    }
    return data;
  }

  function showToast(msg, isError = false) {
    const container = document.getElementById('toast-container');
    const el = document.createElement('div');
    el.className = 'toast' + (isError ? ' error' : '');
    el.textContent = msg;
    container.appendChild(el);
    setTimeout(() => {
      el.remove();
    }, 3200);
  }

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function fmtNum(val) {
    const n = Number(val || 0);
    if (Math.abs(n - Math.round(n)) < 1e-6) return String(Math.round(n));
    return String(Number(n.toFixed(2)));
  }

  function fmtCost(val) {
    const n = Number(val || 0);
    if (Math.abs(n - Math.round(n)) < 1e-6) return String(Math.round(n));
    return String(Number(n.toFixed(1)));
  }

  function openModal(id) {
    document.getElementById(id).classList.remove('hidden');
  }

  function closeModal(id) {
    document.getElementById(id).classList.add('hidden');
  }

  function resolvePosTheme(themeOpt) {
    if (themeOpt === 'system') {
      const darkPref = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
      return darkPref ? 'dark' : 'light';
    }
    if (themeOpt === 'beige' || themeOpt === 'dark' || themeOpt === 'light') return themeOpt;
    return 'light';
  }

  function applyPosTheme(themeOpt, persist = false) {
    ui.theme = themeOpt || 'light';
    const resolved = resolvePosTheme(ui.theme);
    document.documentElement.dataset.theme = resolved === 'light' ? '' : resolved;
    document.documentElement.style.colorScheme = resolved === 'dark' ? 'dark' : 'light';
    const metaColor = resolved === 'dark' ? '#120F0D' : resolved === 'beige' ? '#F7F1E7' : '#F8F7F4';
    document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.setAttribute('content', metaColor));
    if (persist) {
      try {
        localStorage.setItem(POS_THEME_KEY, ui.theme);
      } catch {
        // Ignore storage write error
      }
    }
    const labelMap = {
      beige: 'Warm Beige',
      light: 'Light',
      dark: 'Dark',
      system: 'Device',
    };
    const valEl = document.getElementById('pos-theme-val');
    if (valEl) valEl.textContent = labelMap[ui.theme] || 'Light';
    document.querySelectorAll('.pos-theme-row[data-theme-opt]').forEach((row) => {
      row.classList.toggle('active', row.dataset.themeOpt === ui.theme);
    });
  }

  try {
    if (window.matchMedia) {
      const mql = window.matchMedia('(prefers-color-scheme: dark)');
      if (typeof mql.addEventListener === 'function') {
        mql.addEventListener('change', () => {
          if (ui.theme === 'system') applyPosTheme('system', false);
        });
      }
    }
  } catch {
    // Ignore media query listener errors
  }

  function askConfirm(title, message, onOk) {
    document.getElementById('confirm-title').textContent = title;
    document.getElementById('confirm-message').textContent = message;
    ui.confirmCallback = onOk;
    openModal('modal-confirm');
  }

  const ADMIN_ONLY_TABS = new Set(['varieties', 'inventory', 'bom']);

  function switchTab(tabName) {
    if (!isAdmin() && ADMIN_ONLY_TABS.has(tabName)) {
      tabName = 'pos';
    }
    ui.activeTab = tabName;
    if (tabName !== 'tracker') {
      ui.trackedOrderNumber = null;
    }
    document.querySelectorAll('.nav-item').forEach((btn) => {
      const highlightTab =
        tabName === 'tracker'
          ? (ui.previousTab === 'report' ? 'report' : ui.previousTab === 'payments' ? 'payments' : 'logs')
          : tabName;
      btn.classList.toggle('active', btn.dataset.tab === highlightTab);
    });
    document.querySelectorAll('.tab-view').forEach((view) => {
      view.classList.toggle('active', view.id === 'view-' + tabName);
    });
    if (tabName === 'report') {
      fetchSalesReport();
    } else if (tabName === 'payments') {
      fetchPaymentsReport();
    }
  }

  function openOrderTracker(orderNumber, fromTab = null) {
    ui.previousTab = fromTab || (ui.activeTab !== 'tracker' ? ui.activeTab : 'logs');
    ui.trackedOrderNumber = Number(orderNumber);
    const backBtn = document.getElementById('btn-tracker-back');
    if (backBtn) {
      const backLabel =
        ui.previousTab === 'report'
          ? 'Back to Sales Report'
          : ui.previousTab === 'payments'
          ? 'Back to Payments'
          : ui.previousTab === 'pos'
          ? 'Back to POS & Orders'
          : 'Back to Order History';
      backBtn.innerHTML = `<span>←</span><span>${backLabel}</span>`;
    }
    switchTab('tracker');
    renderTracker();
  }

  function computeRemainingStockMap() {
    const rem = {};
    state.ingredients.forEach((ing) => {
      rem[ing.id] = ing.current_stock;
    });
    ui.tray.forEach((t) => {
      const v = state.varieties.find((x) => x.id === t.variety_id);
      if (!v) return;
      v.ingredients.forEach((ri) => {
        rem[ri.ingredient_id] = (rem[ri.ingredient_id] || 0) - ri.quantity * t.quantity;
      });
    });
    return rem;
  }

  function addToTray(varietyId, showFeedback = false) {
    const v = state.varieties.find((x) => x.id === varietyId);
    if (!v) return;

    const remMap = computeRemainingStockMap();
    for (const ri of v.ingredients) {
      if ((remMap[ri.ingredient_id] || 0) + 1e-9 < ri.quantity) {
        showToast(`Insufficient ${ri.name} to add another ${v.name}`, true);
        return;
      }
    }

    const existing = ui.tray.find((t) => t.variety_id === varietyId);
    if (existing) {
      existing.quantity += 1;
    } else {
      ui.tray.push({ variety_id: varietyId, quantity: 1 });
    }
    renderTray();
    if (showFeedback) {
      showToast(`Added ${v.name} to order tray`);
    }
  }

  function updateTrayQty(varietyId, delta) {
    const idx = ui.tray.findIndex((t) => t.variety_id === varietyId);
    if (idx === -1) return;
    if (delta > 0) {
      addToTray(varietyId, false);
      return;
    }
    ui.tray[idx].quantity += delta;
    if (ui.tray[idx].quantity <= 0) {
      ui.tray.splice(idx, 1);
    }
    renderTray();
  }

  /* ==================== RENDERING ==================== */
  const knownOrderNums = new Set(
    ((state && state.orders) || []).map((o) => Number(o.order_number))
  );

  function rememberKnownOrders(st) {
    if (!st || !Array.isArray(st.orders)) return;
    st.orders.forEach((o) => knownOrderNums.add(Number(o.order_number)));
  }

  function renderCloudSyncStatus() {
    const cs = (state && state.cloud_sync) || {};
    const dot = document.getElementById('cloud-sync-dot');
    const label = document.getElementById('cloud-sync-label');
    if (dot) {
      dot.classList.toggle('is-active', cs.state === 'active');
      dot.classList.toggle('is-warn', cs.state === 'setup_needed' || cs.state === 'error');
    }
    if (label) {
      if (cs.state === 'active') {
        label.textContent = 'App Sync: Live Connected';
      } else if (cs.state === 'setup_needed') {
        label.textContent = 'App Sync: Setup Needed';
      } else if (cs.state === 'error') {
        label.textContent = 'App Sync: Retrying';
      } else if (cs.state === 'not_configured' || cs.state === 'disabled') {
        label.textContent = 'App Sync: Local DB Only';
      } else {
        label.textContent = 'App Sync: Checking';
      }
    }

    const modalCard = document.getElementById('cloud-sync-modal-status');
    const guideEl = document.getElementById('cloud-sync-setup-guide');
    const projEl = document.getElementById('cloud-project-id');
    const preEl = document.getElementById('cloud-rules-pre');
    if (modalCard) {
      modalCard.className =
        'cloud-sync-status-card ' +
        (cs.state === 'active' ? 'is-active' : cs.state === 'setup_needed' ? 'is-warn' : '');
      modalCard.innerHTML =
        `<strong>${escapeHtml(cs.state === 'active' ? 'Connected Live!' : cs.state === 'setup_needed' ? 'Firestore Setup Required' : 'Local Mode')}</strong><br>` +
        `${escapeHtml(cs.message || 'Same-PC SQLite sync via POS_DB_PATH is always supported.')}`;
    }
    if (projEl && cs.project_id) projEl.textContent = cs.project_id;
    if (preEl && cs.rules_snippet) preEl.textContent = cs.rules_snippet;
    if (guideEl) {
      guideEl.classList.toggle('hidden', cs.state === 'active' || cs.state === 'not_configured');
    }
  }

  function renderAll(options = {}) {
    if (!state) return;
    const { preserveEditableTabs = false } = options;
    rememberKnownOrders(state);
    syncRoleUi();
    renderCloudSyncStatus();
    renderSidebarBadge();
    renderPosView();
    renderTray();
    renderTopSelling();
    renderDashboard();
    if (isAdmin() && !preserveEditableTabs) {
      renderVarieties();
      renderInventory();
      renderBom();
    }
    renderLogs();
    if (!preserveEditableTabs || ui.activeTab === 'report') {
      renderSalesReport();
    }
    if (!preserveEditableTabs || ui.activeTab === 'payments') {
      renderPaymentsReport();
    }
    if (ui.activeTab === 'tracker' && ui.trackedOrderNumber) {
      renderTracker();
    }
    if (!preserveEditableTabs && ui.activeTab === 'report') {
      fetchSalesReport();
    } else if (!preserveEditableTabs && ui.activeTab === 'payments') {
      fetchPaymentsReport();
    }
  }

  function renderSidebarBadge() {
    const badge = document.getElementById('nav-preparing-badge');
    const count = state.stats.preparing_count || 0;
    badge.textContent = count;
    badge.classList.toggle('hidden', count === 0);
  }

  function renderPosView() {
    document.getElementById('pos-veg-count').textContent = `${state.stats.pure_veg_count} Pure Veg Frankies`;
    document.getElementById('pos-today-sales').textContent = `₹${state.stats.today_revenue}`;

    const q = ui.posSearch.trim().toLowerCase();
    const list = state.varieties.filter((v) => {
      const catOk = ui.posCat === 'All' || v.category === ui.posCat;
      const textOk =
        !q ||
        v.name.toLowerCase().includes(q) ||
        v.ingredients_summary.toLowerCase().includes(q) ||
        v.category.toLowerCase().includes(q);
      return catOk && textOk;
    });

    const totalPages = Math.max(1, Math.ceil(list.length / POS_PAGE_SIZE));
    if (ui.posPage > totalPages) ui.posPage = totalPages;
    if (ui.posPage < 1) ui.posPage = 1;
    const startIdx = (ui.posPage - 1) * POS_PAGE_SIZE;
    const pageItems = list.slice(startIdx, startIdx + POS_PAGE_SIZE);

    const tbody = document.getElementById('pos-menu-tbody');
    if (!list.length) {
      tbody.innerHTML = `<tr><td colspan="5" style="text-align:center;color:#94a3b8;padding:28px;">No Frankie varieties match your filter.</td></tr>`;
    } else {
      tbody.innerHTML = pageItems
        .map((v) => {
          const capClass = v.can_make <= 0 ? 'out' : v.can_make <= 5 ? 'low' : '';
          const capLabel = v.can_make <= 0 ? '• Out of Stock' : `• Can make: ${v.can_make}`;
          return `
            <tr data-id="${v.id}" class="${ui.highlightedVarietyId === v.id ? 'is-highlighted-row' : ''}">
              <td>
                <div class="item-name-main">${escapeHtml(v.name)}</div>
                <div class="item-ingredients-sub">${escapeHtml(v.ingredients_summary || 'No ingredients mapped')}</div>
              </td>
              <td><span class="cat-badge">${escapeHtml(v.category)}</span></td>
              <td><span class="can-make-pill ${capClass}">${capLabel}</span></td>
              <td class="price-cell">₹${v.selling_price}</td>
              <td class="text-right">
                <button type="button" class="btn-sm-orange js-pos-add" data-id="${v.id}" ${v.can_make <= 0 ? 'disabled' : ''}>
                  + Add to Tray
                </button>
              </td>
            </tr>
          `;
        })
        .join('');
    }

    renderPosPagination(list.length, totalPages, startIdx, pageItems.length);

    // Kitchen Queue (keep existing)
    const preparing = state.orders.filter((o) => o.status === 'Preparing');
    document.getElementById('kitchen-active-badge').textContent = `${preparing.length} active`;
    const kList = document.getElementById('kitchen-queue-list');
    if (!preparing.length) {
      kList.innerHTML = `<div style="color:#94a3b8;font-size:13px;padding:8px 0;">All orders handed over! Kitchen queue is clear.</div>`;
    } else {
      kList.innerHTML = preparing
        .map(
          (o) => `
          <div class="kitchen-item">
            <div>
              <div class="kitchen-order-id">#${o.order_number} • ${escapeHtml(o.order_type)}${o.source === 'Customer App' ? '<span class="online-source-pill">📱 Customer App</span>' : ''}</div>
              <div class="kitchen-order-items">${escapeHtml(o.time_label)}${o.customer_display && o.customer_display !== o.order_type ? ` • <strong>${escapeHtml(o.customer_display)}</strong>` : ''} — ${escapeHtml(o.items_summary)}</div>
              ${o.customizations_summary ? `<div class="kitchen-order-custom">Customize: ${escapeHtml(o.customizations_summary)}</div>` : ''}
            </div>
            <div class="kitchen-actions">
              <button type="button" class="btn-track-soft js-track-order" data-order="${o.order_number}" data-from="pos">Track</button>
              <button type="button" class="btn-mark-ready js-mark-ready" data-order="${o.order_number}">✓ Mark Ready</button>
            </div>
          </div>
        `
        )
        .join('');
    }
  }

  function buildPageTokens(current, total) {
    if (total <= 7) {
      return Array.from({ length: total }, (_, idx) => idx + 1);
    }
    const tokens = [1];
    if (current > 3) tokens.push('...');
    const start = Math.max(2, current - 1);
    const end = Math.min(total - 1, current + 1);
    for (let p = start; p <= end; p++) tokens.push(p);
    if (current < total - 2) tokens.push('...');
    tokens.push(total);
    return tokens;
  }

  function renderPosPagination(totalItems, totalPages) {
    const bar = document.getElementById('pos-pagination-bar');
    if (!bar) return;
    if (!totalItems || totalPages <= 1) {
      bar.classList.add('hidden');
      bar.innerHTML = '';
      return;
    }
    bar.classList.remove('hidden');
    const pageTokens = buildPageTokens(ui.posPage, totalPages);
    const numBtns = pageTokens
      .map((tok) => {
        if (tok === '...') {
          return `<span class="pos-page-ellipsis" aria-hidden="true">…</span>`;
        }
        const active = tok === ui.posPage ? 'active' : '';
        return `<button type="button" class="pos-page-btn pos-page-num ${active}" data-page="${tok}">${tok}</button>`;
      })
      .join('');

    bar.innerHTML = `
      <div class="pos-page-controls">
        <button type="button" class="pos-page-btn pos-page-nav" data-page="${ui.posPage - 1}" ${ui.posPage <= 1 ? 'disabled' : ''}>← Back</button>
        <div class="pos-page-numbers">${numBtns}</div>
        <button type="button" class="pos-page-btn pos-page-nav" data-page="${ui.posPage + 1}" ${ui.posPage >= totalPages ? 'disabled' : ''}>Next →</button>
      </div>
    `;
  }

  function renderPosSearchDropdown() {
    const dd = document.getElementById('pos-search-dropdown');
    const clearBtn = document.getElementById('btn-pos-search-clear');
    if (clearBtn) {
      clearBtn.classList.toggle('hidden', !ui.posSearch.trim());
    }
    if (!dd || !state || !Array.isArray(state.varieties)) return;

    const q = ui.posSearch.trim().toLowerCase();
    const matches = state.varieties.filter((v) => {
      if (!q) return true;
      return (
        v.name.toLowerCase().includes(q) ||
        v.ingredients_summary.toLowerCase().includes(q) ||
        v.category.toLowerCase().includes(q)
      );
    });
    const shown = matches.slice(0, q ? 8 : 5);
    const hintLabel = q
      ? `Matching Frankies (${matches.length})`
      : 'Quick Frankie Suggestions';

    if (!shown.length) {
      dd.innerHTML = `<div class="pos-search-dd-empty">No Frankie matches "${escapeHtml(ui.posSearch.trim())}"</div>`;
      return;
    }

    dd.innerHTML = `
      <div class="pos-search-dd-head">${hintLabel}</div>
      ${shown
        .map(
          (v) => `
          <div class="pos-search-opt" data-id="${v.id}" data-name="${escapeHtml(v.name)}">
            <div class="pos-search-opt-main">
              <span class="pos-search-opt-name">${escapeHtml(v.name)}</span>
              <span class="pos-search-opt-meta">${escapeHtml(v.category)} • ₹${v.selling_price} • ${v.can_make > 0 ? `${v.can_make} left` : 'Out of stock'}</span>
            </div>
            <button type="button" class="btn-sm-orange pos-search-opt-add js-search-quick-add" data-id="${v.id}" ${v.can_make <= 0 ? 'disabled' : ''}>+ Add</button>
          </div>
        `
        )
        .join('')}
    `;
  }

  function renderTopSelling() {
    const listEl = document.getElementById('pos-top-selling-list');
    if (!listEl) return;
    const top = ((state && state.top_selling) || []).slice(0, 3);
    if (!top.length) {
      listEl.innerHTML = `<div class="top-selling-empty">Top selling breakdown will appear once orders are placed.</div>`;
      return;
    }
    listEl.innerHTML = top
      .map((item, idx) => {
        const pct = Math.max(1, Math.min(100, Number(item.percent || 0)));
        const rank = idx + 1;
        return `
          <button
            type="button"
            class="top-selling-row js-jump-top-selling"
            data-id="${item.id || ''}"
            data-name="${escapeHtml(item.name)}"
            title="Go to ${escapeHtml(item.name)}"
          >
            <div class="top-selling-row-head">
              <span class="top-selling-rank rank-${rank <= 3 ? rank : 'other'}">#${rank}</span>
              <div class="top-selling-name">${escapeHtml(item.name)}</div>
            </div>
            <div class="top-selling-row-meta">
              <span class="top-selling-sold">${item.sold_qty} sold${item.selling_price ? ` • ₹${item.selling_price}` : ''}</span>
              <span class="top-selling-pct-pill">${pct}% Top Selling</span>
            </div>
            <div class="top-selling-bar-track">
              <div class="top-selling-bar-fill rank-${rank <= 3 ? rank : 'other'}" style="width:${pct}%"></div>
            </div>
          </button>
        `;
      })
      .join('');
  }

  function jumpToPosFrankie(varietyId, varietyName) {
    if (!state || !Array.isArray(state.varieties)) return;
    const numId = Number(varietyId);
    let targetIdx = numId ? state.varieties.findIndex((v) => v.id === numId) : -1;
    if (targetIdx < 0 && varietyName) {
      const norm = String(varietyName).trim().toLowerCase();
      targetIdx = state.varieties.findIndex(
        (v) => String(v.name || '').trim().toLowerCase() === norm
      );
    }
    if (targetIdx < 0) {
      showToast(`${varietyName || 'Frankie'} is not currently in the active menu`, true);
      return;
    }

    const target = state.varieties[targetIdx];
    ui.posCat = 'All';
    ui.posSearch = '';
    const posSearchEl = document.getElementById('pos-search');
    if (posSearchEl) posSearchEl.value = '';
    const posSearchDd = document.getElementById('pos-search-dropdown');
    if (posSearchDd) posSearchDd.classList.add('hidden');
    document.querySelectorAll('#pos-category-pills .filter-pill').forEach((p) => {
      p.classList.toggle('active', p.dataset.cat === 'All');
    });

    ui.posPage = Math.floor(targetIdx / POS_PAGE_SIZE) + 1;
    ui.highlightedVarietyId = target.id;
    if (highlightRowTimer) clearTimeout(highlightRowTimer);

    if (ui.activeTab !== 'pos') {
      switchTab('pos');
    } else {
      renderPosView();
    }

    const rowEl = document.querySelector(`#pos-menu-tbody tr[data-id="${target.id}"]`);
    if (rowEl) {
      rowEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    highlightRowTimer = setTimeout(() => {
      ui.highlightedVarietyId = null;
      const stale = document.querySelector('#pos-menu-tbody tr.is-highlighted-row');
      if (stale) stale.classList.remove('is-highlighted-row');
    }, 2400);
  }

  function renderTray() {
    document.getElementById('tray-order-badge').textContent = `Order #${state.stats.next_order_number}`;
    const container = document.getElementById('tray-items-container');
    const placeBtn = document.getElementById('btn-place-order');

    ui.tray = ui.tray.filter((t) => state.varieties.some((v) => v.id === t.variety_id));

    if (!ui.tray.length) {
      container.innerHTML = `
        <div class="tray-empty-state">
          <svg class="tray-empty-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="8" cy="21" r="1"/>
            <circle cx="19" cy="21" r="1"/>
            <path d="M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43H5.12"/>
          </svg>
          <div class="tray-empty-title">Your order tray is empty</div>
          <div class="tray-empty-sub">Select Frankies from the menu to start building an order.</div>
        </div>
      `;
      document.getElementById('tray-subtotal').textContent = '₹0';
      document.getElementById('tray-gst').textContent = '₹0';
      document.getElementById('tray-total').textContent = '₹0';
      placeBtn.disabled = true;
      return;
    }

    let subtotal = 0;
    container.innerHTML = ui.tray
      .map((t) => {
        const v = state.varieties.find((x) => x.id === t.variety_id);
        const lineTotal = v.selling_price * t.quantity;
        subtotal += lineTotal;
        return `
          <div class="tray-item-row">
            <div>
              <div class="tray-item-name">${escapeHtml(v.name)}</div>
              <div class="tray-item-unit">₹${v.selling_price} each</div>
            </div>
            <div class="tray-item-controls">
              <button type="button" class="qty-btn js-tray-dec" data-id="${v.id}">−</button>
              <span class="tray-qty-val">${t.quantity}</span>
              <button type="button" class="qty-btn js-tray-inc" data-id="${v.id}">+</button>
              <span class="tray-line-price">₹${lineTotal}</span>
            </div>
          </div>
        `;
      })
      .join('');

    const gst = Math.round(subtotal * 0.05);
    const total = subtotal + gst;
    document.getElementById('tray-subtotal').textContent = `₹${subtotal}`;
    document.getElementById('tray-gst').textContent = `₹${gst}`;
    document.getElementById('tray-total').textContent = `₹${total}`;
    placeBtn.disabled = false;
  }

  function renderDashboard() {
    const s = state.stats;
    document.getElementById('dash-revenue').textContent = `₹${s.today_revenue}`;
    document.getElementById('dash-orders').textContent = s.total_orders;
    document.getElementById('dash-frankies-rolled').textContent = `${s.frankies_rolled} Frankies rolled today`;
    document.getElementById('dash-low-count').textContent = s.low_out_of_stock_count;
    document.getElementById('dash-bestseller-name').textContent = s.bestseller_name;
    document.getElementById('dash-bestseller-qty').textContent = `${s.bestseller_qty} sold today`;

    const lowItems = state.ingredients.filter((i) => i.current_stock <= i.min_alert);
    const healthBody = document.getElementById('dash-stock-health-body');
    if (!lowItems.length) {
      healthBody.innerHTML = `
        <div class="well-stocked-box">
          <div class="well-stocked-check">✓</div>
          <div class="well-stocked-title">All Ingredients Well Stocked!</div>
          <div class="well-stocked-sub">Every raw material is above its minimum alert level.</div>
        </div>
      `;
    } else {
      const adminUser = isAdmin();
      healthBody.innerHTML = `<div class="capacity-list">${lowItems
        .map(
          (i) => `
          <div class="kitchen-item is-alert">
            <div>
              <div class="kitchen-order-id">${escapeHtml(i.name)}</div>
              <div class="kitchen-order-items">${fmtNum(i.current_stock)} ${escapeHtml(i.unit)} remaining (Min: ${fmtNum(i.min_alert)} ${escapeHtml(i.unit)})</div>
            </div>
            ${adminUser ? `<button type="button" class="btn-stock-add js-open-adj" data-id="${i.id}" data-action="add">+ Restock</button>` : ''}
          </div>
        `
        )
        .join('')}</div>`;
    }

    document.getElementById('dash-capacity-list').innerHTML = state.varieties
      .map((v) => {
        const pct = Math.min(100, Math.max(v.can_make > 0 ? 4 : 0, (v.can_make / 140) * 100));
        const cls = v.can_make <= 0 ? 'out' : v.can_make <= 5 ? 'low' : '';
        return `
          <div>
            <div class="capacity-row-head">
              <span>${escapeHtml(v.name)}</span>
              <span class="capacity-val ${cls}">${v.can_make} Frankies possible</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill ${cls}" style="width: ${pct.toFixed(1)}%"></div>
            </div>
          </div>
        `;
      })
      .join('');
  }

  function renderVarieties() {
    const s = state.stats;
    document.getElementById('var-total-value').textContent = `₹${s.total_stock_value}`;
    document.getElementById('var-below-target').textContent = `${s.below_target_count} items (Est ₹${s.below_target_est_cost})`;
    document.getElementById('var-wastage-loss').textContent = `₹${s.wastage_loss}`;

    // Populate category dropdown menu & label
    const cats = ['All', ...new Set(state.varieties.map((v) => v.category))];
    document.getElementById('var-cat-btn-label').textContent = ui.varCat === 'All' ? 'All Categories' : ui.varCat;
    document.getElementById('var-cat-menu').innerHTML = cats
      .map(
        (c) => `
        <button type="button" class="cat-dropdown-opt ${ui.varCat === c ? 'active' : ''} js-var-dropdown-opt" data-cat="${escapeHtml(c)}">
          <span>${c === 'All' ? 'All Categories' : escapeHtml(c)}</span>
          ${ui.varCat === c ? '<span>✓</span>' : ''}
        </button>
      `
      )
      .join('');

    document.querySelectorAll('#var-cat-pills .filter-pill').forEach((p) => {
      p.classList.toggle('active', p.dataset.cat === ui.varCat);
    });

    const q = ui.varSearch.trim().toLowerCase();
    const list = state.varieties.filter((v) => {
      const catOk = ui.varCat === 'All' || v.category === ui.varCat;
      const textOk =
        !q ||
        v.name.toLowerCase().includes(q) ||
        v.ingredients_summary.toLowerCase().includes(q);
      return catOk && textOk;
    });

    const tbody = document.getElementById('varieties-tbody');
    if (!list.length) {
      tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:#94a3b8;padding:28px;">No varieties match your filter.</td></tr>`;
      return;
    }

    tbody.innerHTML = list
      .map((v) => {
        const pct = Math.min(100, Math.max(v.can_make > 0 ? 6 : 0, (v.can_make / 150) * 100));
        const statusCls = v.can_make <= 0 ? 'status-out' : 'status-available';
        const statusLbl = v.can_make <= 0 ? '• Out of Stock' : '• Available';
        const thumb = v.image_url
          ? `<img src="${escapeHtml(v.image_url)}" alt="${escapeHtml(v.name)}" />`
          : `<span>Frankie</span>`;
        return `
          <tr>
            <td>
              <div class="variety-cell">
                <div class="variety-thumb">${thumb}</div>
                <div>
                  <div class="item-name-main">${escapeHtml(v.name)}</div>
                  <div class="item-sub-ellipsis">${escapeHtml(v.ingredients_summary || 'No ingredients')}</div>
                </div>
              </div>
            </td>
            <td class="td-category">${escapeHtml(v.category)}</td>
            <td class="price-cell">₹${v.selling_price}</td>
            <td>
              <div><strong>${v.can_make}</strong> <span class="td-unit-muted">pcs</span></div>
              <div class="mini-progress"><div class="mini-progress-bar" style="width:${pct.toFixed(0)}%"></div></div>
            </td>
            <td><span class="status-pill ${statusCls}">${statusLbl}</span></td>
            <td class="text-right">
              <div class="actions-row">
                <button type="button" class="btn-sm-orange js-pos-add" data-id="${v.id}" data-toast="1" ${v.can_make <= 0 ? 'disabled' : ''}>+ Add to Tray</button>
                <button type="button" class="btn-action-edit js-edit-variety" data-id="${v.id}">
                  <svg class="btn-svg-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M12 20h9"/>
                    <path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>
                  </svg>
                  <span>Edit</span>
                </button>
                <button type="button" class="btn-action-delete js-delete-variety" data-id="${v.id}">
                  <svg class="btn-svg-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M3 6h18"/>
                    <path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/>
                    <path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>
                  </svg>
                  <span>Delete</span>
                </button>
              </div>
            </td>
          </tr>
        `;
      })
      .join('');
  }

  function renderInventory() {
    const s = state.stats;
    document.getElementById('restock-list-badge').textContent = s.below_target_count;
    document.getElementById('inv-total-value').textContent = `₹${s.total_stock_value}`;
    document.getElementById('inv-below-target').textContent = `${s.below_target_count} items (Est ₹${s.below_target_est_cost})`;
    document.getElementById('inv-wastage-loss').textContent = `₹${s.wastage_loss}`;

    const catSelect = document.getElementById('inv-cat-select');
    const cats = ['All', ...new Set(state.ingredients.map((i) => i.category))];
    catSelect.innerHTML = cats
      .map(
        (c) => `<option value="${escapeHtml(c)}" ${ui.invCat === c ? 'selected' : ''}>${c === 'All' ? 'All Categories' : escapeHtml(c)}</option>`
      )
      .join('');

    const q = ui.invSearch.trim().toLowerCase();
    const list = state.ingredients.filter((i) => {
      const catOk = ui.invCat === 'All' || i.category === ui.invCat;
      const stOk = ui.invStatusFilter === 'All' || i.current_stock <= i.min_alert;
      const txtOk =
        !q ||
        i.name.toLowerCase().includes(q) ||
        i.supplier.toLowerCase().includes(q) ||
        i.category.toLowerCase().includes(q);
      return catOk && stOk && txtOk;
    });

    const tbody = document.getElementById('inventory-tbody');
    if (!list.length) {
      const emptyMsg =
        ui.invStatusFilter === 'Low'
          ? 'No low or out-of-stock items right now.'
          : 'No stock items match your filter.';
      tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:#94a3b8;padding:28px;">${emptyMsg}</td></tr>`;
      return;
    }

    tbody.innerHTML = list
      .map((i) => {
        const pct = Math.min(100, Math.max(0, (i.current_stock / Math.max(1, i.target_stock)) * 100));
        const statusCls = i.status === 'Out of Stock' ? 'status-out' : i.status === 'Low Stock' ? 'status-low' : 'status-available';
        return `
          <tr>
            <td>
              <div class="item-name-main">${escapeHtml(i.name)}</div>
              <div class="stock-subtext">Value: ₹${i.stock_value} • ${escapeHtml(i.supplier || 'Local Supplier')}</div>
            </td>
            <td class="td-category">${escapeHtml(i.category)}</td>
            <td>
              <div class="stock-ratio"><strong>${fmtNum(i.current_stock)}</strong> / ${fmtNum(i.target_stock)} ${escapeHtml(i.unit)}</div>
              <div class="mini-progress" style="width:92px;"><div class="mini-progress-bar" style="width:${pct.toFixed(0)}%"></div></div>
            </td>
            <td class="td-muted-cell">${fmtNum(i.min_alert)} ${escapeHtml(i.unit)}</td>
            <td><span class="status-pill ${statusCls}">• ${escapeHtml(i.status)}</span></td>
            <td class="text-right">
              <div class="actions-row">
                <button type="button" class="btn-stock-add js-open-adj" data-id="${i.id}" data-action="add">+ Add</button>
                <button type="button" class="btn-stock-waste js-open-adj" data-id="${i.id}" data-action="waste">- Waste</button>
                <button type="button" class="btn-stock-count js-open-adj" data-id="${i.id}" data-action="count">Count</button>
              </div>
            </td>
          </tr>
        `;
      })
      .join('');
  }

  function renderBom() {
    if (!state.varieties.length) {
      document.getElementById('bom-variety-list').innerHTML = '';
      document.getElementById('bom-editor-card').innerHTML = '<p style="color:#94a3b8;">No Frankie varieties yet.</p>';
      return;
    }

    if (!ui.selectedBomId || !state.varieties.some((v) => v.id === ui.selectedBomId)) {
      const classicVeg = state.varieties.find((v) => v.name === 'Classic Veg Frankie');
      ui.selectedBomId = classicVeg ? classicVeg.id : state.varieties[0].id;
    }

    document.getElementById('bom-variety-list').innerHTML = state.varieties
      .map((v) => {
        const active = v.id === ui.selectedBomId ? 'active' : '';
        return `
          <button type="button" class="bom-select-card ${active} js-bom-select" data-id="${v.id}">
            <div>
              <div class="bom-card-name">${escapeHtml(v.name)}</div>
              <div class="bom-card-meta">₹${v.selling_price} • Cost ₹${fmtCost(v.recipe_cost)}</div>
            </div>
            <span class="bom-chevron">›</span>
          </button>
        `;
      })
      .join('');

    const selected = state.varieties.find((v) => v.id === ui.selectedBomId);
    const usedIds = new Set(selected.ingredients.map((r) => r.ingredient_id));
    const availableIngs = state.ingredients.filter((i) => !usedIds.has(i.id));
    const dropdownOpts = (availableIngs.length ? availableIngs : state.ingredients)
      .map((i) => `<option value="${i.id}">${escapeHtml(i.name)} (${escapeHtml(i.unit)})</option>`)
      .join('');

    const rowsHtml = selected.ingredients.length
      ? selected.ingredients
          .map(
            (r) => `
          <div class="bom-ing-row">
            <div>
              <div class="bom-ing-name">${escapeHtml(r.name)}</div>
              <div class="bom-ing-stock">Current Stock: ${fmtNum(r.current_stock)} ${escapeHtml(r.unit)}</div>
            </div>
            <div class="bom-ing-controls">
              <input type="number" step="any" min="0.01" class="bom-qty-input js-bom-qty-input" data-ing="${r.ingredient_id}" data-orig="${fmtNum(r.quantity)}" value="${fmtNum(r.quantity)}" />
              <span class="bom-unit-lbl">${escapeHtml(r.unit)}</span>
              <button type="button" class="btn-trash-bom js-bom-remove" data-ing="${r.ingredient_id}" title="Remove ingredient">
                <svg class="btn-svg-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M3 6h18"/>
                  <path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/>
                  <path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>
                </svg>
              </button>
            </div>
          </div>
        `
          )
          .join('')
      : `<div style="color:#94a3b8;padding:16px 0;font-size:13px;">No ingredients mapped to this Frankie yet. Add one below.</div>`;

    document.getElementById('bom-editor-card').innerHTML = `
      <div class="bom-editor-top">
        <div>
          <div class="eyebrow-text">RECIPE FORMULA (PER 1 FRANKIE)</div>
          <h2 class="bom-editor-title">${escapeHtml(selected.name)}</h2>
        </div>
        <div class="bom-badges-row">
          <span class="pill-peach">Cost: ₹${fmtCost(selected.recipe_cost)} • Margin: ₹${selected.margin}</span>
          <span class="pill-mint">Max producible: ${selected.can_make} pcs</span>
          <button type="button" class="btn-outline js-edit-variety" data-id="${selected.id}">
            <svg class="btn-svg-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 20h9"/>
              <path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>
            </svg>
            <span>Edit Item</span>
          </button>
        </div>
      </div>

      <div class="bom-section-label">INGREDIENTS DEDUCTED PER 1 ROLL SOLD</div>
      <div class="bom-ingredients-stack">${rowsHtml}</div>

      <div class="bom-add-bar">
        <select id="bom-add-select" class="bom-add-select">${dropdownOpts}</select>
        <div class="bom-add-controls">
          <input type="number" step="any" min="0.01" id="bom-add-qty" class="bom-add-qty" value="20" placeholder="Qty" />
          <button type="button" class="btn-primary" id="btn-bom-add-ing">+ Add to Recipe</button>
        </div>
      </div>
    `;
  }

  function renderLogs() {
    document.getElementById('logs-total-orders').textContent = `${state.orders.length} total orders`;

    const adminUser = isAdmin();
    const tbody = document.getElementById('orders-history-tbody');
    tbody.innerHTML = state.orders
      .map((o) => {
        const stCls =
          o.status === 'Preparing'
            ? 'status-preparing'
            : o.status === 'Completed'
            ? 'status-completed'
            : 'status-cancelled';
        const cancelBtn = !adminUser
          ? ''
          : o.status !== 'Cancelled'
          ? `<button type="button" class="link-action-crimson js-cancel-order" data-order="${o.order_number}">Cancel &amp; Refund</button>`
          : `<span style="color:#94a3b8;font-size:11.5px;">Refunded</span>`;
        return `
          <tr>
            <td>
              <div class="order-num-bold">#${o.order_number}${o.source === 'Customer App' ? '<span class="online-source-pill">App</span>' : ''}</div>
              <div class="order-meta-sub">${escapeHtml(o.time_label)}<br>${escapeHtml(o.order_type)}${o.customer_display && o.customer_display !== o.order_type ? `<br>${escapeHtml(o.customer_display)}` : ''}</div>
            </td>
            <td class="history-items-cell">
              <div>${escapeHtml(o.items_summary)}</div>
              ${o.customizations_summary ? `<div class="history-custom-sub">${escapeHtml(o.customizations_summary)}</div>` : ''}
            </td>
            <td class="price-cell">₹${o.total}</td>
            <td><span class="status-pill ${stCls}">${escapeHtml(o.status)}</span></td>
            <td class="text-right">
              <div class="order-action-stack">
                <div class="order-action-top">
                  <button type="button" class="link-action-orange js-view-receipt" data-order="${o.order_number}">Receipt</button>
                  <button type="button" class="link-action-dark js-track-order" data-order="${o.order_number}" data-from="logs">Track</button>
                </div>
                ${cancelBtn}
              </div>
            </td>
          </tr>
        `;
      })
      .join('');

    const filteredLogs = state.logs.filter((lg) => {
      if (ui.logFilter === 'All') return true;
      if (ui.logFilter === 'Orders') return lg.log_type === 'Order';
      if (ui.logFilter === 'Restocks') return lg.log_type === 'Restock';
      if (ui.logFilter === 'WasteCount') return lg.log_type === 'Waste' || lg.log_type === 'Count';
      return true;
    });

    document.getElementById('logs-entries-count').textContent = `Showing ${filteredLogs.length} entries`;

    const logList = document.getElementById('audit-log-list');
    if (!filteredLogs.length) {
      logList.innerHTML = `<div style="color:#94a3b8;text-align:center;padding:24px;font-size:13px;">No audit log entries for this filter.</div>`;
      return;
    }

    logList.innerHTML = filteredLogs
      .map((lg) => {
        let cls = '';
        let icon = '↓';
        if (lg.log_type === 'Restock') {
          cls = 'log-restock';
          icon = '↑';
        } else if (lg.log_type === 'Waste') {
          cls = 'log-waste';
          icon = '−';
        } else if (lg.log_type === 'Count') {
          cls = 'log-count';
          icon = '⚖';
        }
        const footerHtml = lg.order_number
          ? `
            <div class="log-bottom-row">
              <span class="log-customer-tag">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/>
                  <circle cx="12" cy="7" r="4"/>
                </svg>
                <span>${escapeHtml(lg.customer_label || 'Takeaway / Parcel')}</span>
              </span>
              <button type="button" class="btn-track-order-pill js-track-order" data-order="${lg.order_number}" data-from="logs">Track Order →</button>
            </div>
          `
          : '';
        return `
          <div class="audit-log-card ${cls}">
            <span class="log-arrow-circle">${icon}</span>
            <div class="log-content">
              <div class="log-head">
                <span class="log-title">${escapeHtml(lg.title)}</span>
                <span class="log-time">${escapeHtml(lg.time_label)}</span>
              </div>
              <div class="log-desc">${escapeHtml(lg.description)}</div>
              ${footerHtml}
            </div>
          </div>
        `;
      })
      .join('');
  }

  /* ==================== SALES REPORT ==================== */
  function buildReportQueryString() {
    const params = new URLSearchParams();
    params.set('period', ui.reportPeriod || 'today');
    if (ui.reportPeriod === 'date' && ui.reportDate) {
      params.set('date', ui.reportDate);
    }
    if (ui.reportPeriod === 'range') {
      if (ui.reportStartDate) params.set('start_date', ui.reportStartDate);
      if (ui.reportEndDate) params.set('end_date', ui.reportEndDate);
    }
    if (ui.reportSearch.trim()) {
      params.set('q', ui.reportSearch.trim());
    }
    if (ui.reportStatus) {
      params.set('status', ui.reportStatus);
    }
    return params.toString();
  }

  async function fetchSalesReport() {
    try {
      const qs = buildReportQueryString();
      const data = await apiGet(`/api/reports/sales/?${qs}`);
      reportData = data.report;
      renderSalesReport();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function renderSalesReport() {
    const qs = buildReportQueryString();
    const exportBtn = document.getElementById('btn-report-excel');
    if (exportBtn) {
      exportBtn.href = `/api/reports/sales/export/?${qs}`;
    }

    document.querySelectorAll('#report-period-pills .filter-pill').forEach((p) => {
      p.classList.toggle('active', p.dataset.period === ui.reportPeriod);
    });
    const clearDateBtn = document.getElementById('btn-report-clear-date');
    if (clearDateBtn) {
      clearDateBtn.classList.toggle('hidden', ui.reportPeriod !== 'date' && ui.reportPeriod !== 'range');
    }

    if (!reportData) return;

    const s = reportData.summary || {};
    const f = reportData.filters || {};
    document.getElementById('rep-total-sale').textContent = `₹${s.total_sale || 0}`;
    document.getElementById('rep-sub-gst').textContent = `Subtotal ₹${s.total_subtotal || 0} + GST ₹${s.total_gst || 0}`;
    document.getElementById('rep-order-count').textContent = s.order_count || 0;
    document.getElementById('rep-qty-sold').textContent = `${s.total_quantity || 0} Frankies sold`;
    document.getElementById('rep-top-frankie').textContent = s.top_frankie || '—';
    document.getElementById('rep-top-qty').textContent = `${s.top_frankie_qty || 0} pcs sold`;
    document.getElementById('rep-avg-order').textContent = `₹${s.avg_order_value || 0}`;
    document.getElementById('rep-range-badge').textContent = f.range_label || 'Today';
    document.getElementById('report-showing-pill').textContent = `Showing: ${f.range_label || 'Today'}`;

    const rows = reportData.rows || [];
    const tbody = document.getElementById('report-tbody');
    const tfoot = document.getElementById('report-tfoot');

    if (!rows.length) {
      tbody.innerHTML = `
        <tr>
          <td colspan="10">
            <div class="report-empty-wrap">
              <div>No Frankie sales matched your selected date or search filter.</div>
              <div class="report-empty-actions">
                <button type="button" class="btn-outline js-report-quick-period" data-period="weekly">View Weekly</button>
                <button type="button" class="btn-outline js-report-quick-period" data-period="all">View All Dates</button>
              </div>
            </div>
          </td>
        </tr>
      `;
      tfoot.innerHTML = '';
      return;
    }

    tbody.innerHTML = rows
      .map((r) => {
        const stCls =
          r.status === 'Preparing'
            ? 'status-preparing'
            : r.status === 'Completed'
            ? 'status-completed'
            : 'status-cancelled';
        return `
          <tr>
            <td>
              <div class="report-primary-cell" style="font-weight:700;">${escapeHtml(r.order_date_display || r.order_date)}</div>
              <div class="order-meta-sub">${escapeHtml(r.time_label)}</div>
            </td>
            <td>
              <button type="button" class="report-order-btn js-track-order" data-order="${r.order_number}" data-from="report">#${r.order_number}</button>
            </td>
            <td>
              <div class="report-primary-cell" style="font-weight:600;">${escapeHtml(r.customer_name)}</div>
              <div class="order-meta-sub">${escapeHtml(r.order_type)}</div>
            </td>
            <td><strong>${escapeHtml(r.frankie_name)}</strong></td>
            <td class="text-right"><strong>${r.quantity}</strong></td>
            <td class="text-right">₹${r.unit_price}</td>
            <td class="text-right">₹${r.line_subtotal}</td>
            <td class="text-right">₹${r.gst_share}</td>
            <td class="text-right price-cell">₹${r.total_sale}</td>
            <td><span class="status-pill ${stCls}">${escapeHtml(r.status)}</span></td>
          </tr>
        `;
      })
      .join('');

    tfoot.innerHTML = `
      <tr class="report-tfoot-row">
        <td colspan="4">TOTAL SALE (${s.order_count || 0} orders • ${rows.length} line items)</td>
        <td class="text-right">${s.total_quantity || 0}</td>
        <td class="text-right">—</td>
        <td class="text-right">₹${s.total_subtotal || 0}</td>
        <td class="text-right">₹${s.total_gst || 0}</td>
        <td class="text-right report-total-sale-cell">₹${s.total_sale || 0}</td>
        <td></td>
      </tr>
    `;
  }

  /* ==================== PAYMENTS BREAKDOWN (ADMIN + CASHIER) ==================== */
  function buildPaymentsQueryString() {
    const params = new URLSearchParams();
    params.set('period', ui.payPeriod || 'today');
    if (ui.payPeriod === 'date' && ui.payDate) {
      params.set('date', ui.payDate);
    }
    if (ui.payPeriod === 'range') {
      if (ui.payStartDate) params.set('start_date', ui.payStartDate);
      if (ui.payEndDate) params.set('end_date', ui.payEndDate);
    }
    if (ui.payMethod) {
      params.set('method', ui.payMethod);
    }
    if (ui.paySearch.trim()) {
      params.set('q', ui.paySearch.trim());
    }
    if (ui.payStatus) {
      params.set('status', ui.payStatus);
    }
    return params.toString();
  }

  async function fetchPaymentsReport() {
    try {
      const qs = buildPaymentsQueryString();
      const data = await apiGet(`/api/payments/?${qs}`);
      paymentsData = data.payments;
      renderPaymentsReport();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function renderPaymentsReport() {
    const qs = buildPaymentsQueryString();
    const exportBtn = document.getElementById('btn-payments-excel');
    if (exportBtn) {
      exportBtn.href = `/api/payments/export/?${qs}`;
    }

    document.querySelectorAll('#pay-period-pills .filter-pill').forEach((p) => {
      p.classList.toggle('active', p.dataset.period === ui.payPeriod);
    });
    document.querySelectorAll('#pay-method-pills .filter-pill').forEach((p) => {
      p.classList.toggle('active', p.dataset.method === ui.payMethod);
    });
    document.querySelectorAll('.pay-kpi-grid .kpi-clickable').forEach((card) => {
      card.classList.toggle('active', card.dataset.payFilter === ui.payMethod);
    });
    const clearPayDateBtn = document.getElementById('btn-pay-clear-date');
    if (clearPayDateBtn) {
      clearPayDateBtn.classList.toggle('hidden', ui.payPeriod !== 'date' && ui.payPeriod !== 'range');
    }

    if (!paymentsData) return;

    const s = paymentsData.summary || {};
    const f = paymentsData.filters || {};
    const totalEl = document.getElementById('pay-total-collected');
    if (!totalEl) return;

    const fmtOrders = (n) => `${n || 0} order${n === 1 ? '' : 's'}`;
    totalEl.textContent = `₹${s.total_collected || 0}`;
    document.getElementById('pay-total-orders').textContent = `${fmtOrders(s.total_orders)} paid • ${s.online_pct || 0}% Online`;
    document.getElementById('pay-online-amt').textContent = `₹${s.online_amount || 0}`;
    document.getElementById('pay-online-sub').textContent = `${fmtOrders(s.online_count)} (${s.online_pct || 0}%) • UPI / Razorpay`;
    document.getElementById('pay-cod-amt').textContent = `₹${s.cod_amount || 0}`;
    document.getElementById('pay-cod-sub').textContent = `${fmtOrders(s.cod_count)} (${s.cod_pct || 0}%) • COD & Counter`;
    document.getElementById('pay-card-amt').textContent = `₹${s.card_amount || 0}`;
    document.getElementById('pay-card-sub').textContent = `${fmtOrders(s.card_count)} (${s.card_pct || 0}%) • Visa / Mastercard / RuPay`;
    document.getElementById('pay-showing-pill').textContent = `Showing: ${f.range_label || 'Today'}`;

    const segOnline = document.getElementById('pay-seg-online');
    const segCod = document.getElementById('pay-seg-cod');
    const segCard = document.getElementById('pay-seg-card');
    if (segOnline) segOnline.style.width = `${s.online_pct || 0}%`;
    if (segCod) segCod.style.width = `${s.cod_pct || 0}%`;
    if (segCard) segCard.style.width = `${s.card_pct || 0}%`;

    const channels = paymentsData.channels || [];
    const chipsEl = document.getElementById('pay-channel-chips');
    if (chipsEl) {
      if (!channels.length) {
        chipsEl.innerHTML = `<span class="pay-channel-empty">No completed or active payments in this date range yet.</span>`;
      } else {
        chipsEl.innerHTML = channels
          .map((ch) => {
            const cls = ch.category === 'online' ? 'is-online' : ch.category === 'card' ? 'is-card' : 'is-cod';
            return `
              <button type="button" class="pay-channel-chip ${cls} js-pay-chip-filter" data-method="${escapeHtml(ch.category)}" data-query="${escapeHtml(ch.channel)}">
                <span class="pay-chip-dot"></span>
                <strong>${escapeHtml(ch.channel)}</strong>
                <span>${ch.count} order${ch.count === 1 ? '' : 's'} • ₹${ch.amount} (${ch.percent}%)</span>
              </button>
            `;
          })
          .join('');
      }
    }

    const rows = paymentsData.rows || [];
    const tbody = document.getElementById('pay-tbody');
    const tfoot = document.getElementById('pay-tfoot');

    if (!rows.length) {
      tbody.innerHTML = `
        <tr>
          <td colspan="9">
            <div class="report-empty-wrap">
              <div>No customer payments matched your selected method, date, or search filter.</div>
              <div class="report-empty-actions">
                <button type="button" class="btn-outline js-pay-quick-reset" data-period="all" data-method="all">Show All Payments</button>
                <button type="button" class="btn-outline js-pay-quick-reset" data-period="weekly" data-method="all">View Weekly</button>
              </div>
            </div>
          </td>
        </tr>
      `;
      tfoot.innerHTML = '';
      return;
    }

    tbody.innerHTML = rows
      .map((r) => {
        const stCls =
          r.status === 'Preparing'
            ? 'status-preparing'
            : r.status === 'Completed'
            ? 'status-completed'
            : 'status-cancelled';
        const catCls =
          r.payment_category === 'online'
            ? 'pay-cat-online'
            : r.payment_category === 'card'
            ? 'pay-cat-card'
            : 'pay-cat-cod';
        const srcBadge =
          r.source === 'Customer App'
            ? '<span class="online-source-pill">App</span>'
            : '<span class="pos-source-pill">POS</span>';
        const amtHtml =
          r.status === 'Cancelled'
            ? `<span class="pay-amt-cancelled">₹${r.raw_total || 0}</span>`
            : `₹${r.total}`;
        return `
          <tr>
            <td>
              <div class="report-primary-cell" style="font-weight:700;">${escapeHtml(r.order_date_display || r.order_date)}</div>
              <div class="order-meta-sub">${escapeHtml(r.time_label)}</div>
            </td>
            <td>
              <button type="button" class="report-order-btn js-track-order" data-order="${r.order_number}" data-from="payments">#${r.order_number}</button>
              ${srcBadge}
            </td>
            <td>
              <div class="report-primary-cell" style="font-weight:700;">${escapeHtml(r.customer_name)}</div>
              <div class="order-meta-sub">${escapeHtml(r.order_type)}</div>
            </td>
            <td class="pay-items-cell">${escapeHtml(r.items_summary)}</td>
            <td><span class="pay-cat-pill ${catCls}">${escapeHtml(r.payment_category_label)}</span></td>
            <td><span class="pay-app-detail">${escapeHtml(r.payment_method)}</span></td>
            <td class="text-right price-cell">${amtHtml}</td>
            <td><span class="status-pill ${stCls}">${escapeHtml(r.status)}</span></td>
            <td class="text-right">
              <div class="order-action-top" style="justify-content:flex-end;">
                <button type="button" class="link-action-orange js-view-receipt" data-order="${r.order_number}">Receipt</button>
                <button type="button" class="link-action-dark js-track-order" data-order="${r.order_number}" data-from="payments">Track</button>
              </div>
            </td>
          </tr>
        `;
      })
      .join('');

    tfoot.innerHTML = `
      <tr class="report-tfoot-row">
        <td colspan="6">TOTAL PAYMENTS (${s.filtered_count || 0} active orders • Online ₹${s.online_amount || 0} • COD ₹${s.cod_amount || 0} • Card ₹${s.card_amount || 0})</td>
        <td class="text-right report-total-sale-cell">₹${s.filtered_total || 0}</td>
        <td colspan="2"></td>
      </tr>
    `;
  }

  function stepCheckSvg() {
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;
  }

  function stepSvg(stepNum) {
    if (stepNum === 1) {
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1Z"/><path d="M8 7h8M8 11h8M8 15h5"/></svg>`;
    }
    if (stepNum === 2) {
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.072-2.143-.224-4.054 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.153.433-2.294 1-3a2.5 2.5 0 0 0 2.5 2.5z"/></svg>`;
    }
    if (stepNum === 3) {
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m9 12 2 2 4-4"/></svg>`;
    }
    if (stepNum === 4) {
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/></svg>`;
    }
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 2 3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4Z"/><path d="M3 6h18"/><path d="M16 10a4 4 0 0 1-8 0"/></svg>`;
  }

  function renderTracker() {
    const order = state.orders.find((o) => o.order_number === ui.trackedOrderNumber);
    const container = document.getElementById('tracker-content');
    if (!order) {
      container.innerHTML = `<div class="card panel-card"><p class="td-muted-cell">Order not found.</p></div>`;
      return;
    }

    const stCls =
      order.status === 'Preparing'
        ? 'status-preparing'
        : order.status === 'Completed'
        ? 'status-completed'
        : 'status-cancelled';

    const curStep = order.status === 'Completed' ? 5 : Math.max(1, Math.min(5, order.tracker_step || 1));
    const steps = state.tracker_steps || [];
    const itemsPills = order.items
      .map(
        (it) => `<span class="tracker-frankie-pill">🔥 ${it.quantity}× ${escapeHtml(it.frankie_name)}</span>`
      )
      .join('');
    const customItemsHtml = (order.items || [])
      .map((it) => {
        const spice = (it.spice_level || 'Medium').trim() || 'Medium';
        const note = (it.custom_note || '').trim();
        const extra = note ? `${spice} • ${note}` : spice;
        const isCustom = Boolean(note) || spice !== 'Medium';
        return `
          <div class="tracker-custom-row">
            <span class="tracker-custom-item">${it.quantity}× ${escapeHtml(it.frankie_name)}</span>
            <span class="tracker-custom-pill ${isCustom ? 'is-custom' : ''}">${escapeHtml(extra)}</span>
          </div>
        `;
      })
      .join('');

    const isCancelled = order.status === 'Cancelled';
    const isCompleted = !isCancelled && (order.status === 'Completed' || curStep >= 5);
    const nextBtnText = curStep >= 5 ? 'Order Completed ✓' : curStep === 4 ? 'Mark Completed →' : 'Advance Step →';
    const segsHtml = [1, 2, 3, 4]
      .map((segIdx) => {
        const cls = isCancelled
          ? ''
          : isCompleted || segIdx + 1 < curStep
          ? 'completed'
          : segIdx + 1 === curStep
          ? 'active-in'
          : '';
        return `<div class="stepper-seg ${cls}"></div>`;
      })
      .join('');

    container.innerHTML = `
      <div class="card tracker-summary-card">
        <div class="tracker-top-row">
          <div>
            <div class="tracker-badges-meta">
              <span class="tracker-order-pill">#${order.order_number}</span>
              <span class="status-pill ${stCls}">${escapeHtml(order.status)}</span>
              <span class="tracker-time-meta">${escapeHtml(order.time_label)} • ${escapeHtml(order.order_type)}</span>
            </div>
            <h1 class="tracker-main-title">Live Order Tracker</h1>
          </div>
          <div class="tracker-grand-wrap">
            <div class="tracker-grand-label">GRAND TOTAL</div>
            <div class="tracker-grand-val">₹${order.total}</div>
          </div>
        </div>

        <div class="tracker-info-grid">
          <div class="tracker-info-box">
            <div class="tracker-info-lbl">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/>
                <circle cx="12" cy="7" r="4"/>
              </svg>
              <span>CUSTOMER NAME</span>
            </div>
            <div class="tracker-customer-val">${escapeHtml(order.customer_display)}</div>
          </div>

          <div class="tracker-info-box">
            <div class="tracker-info-lbl">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M6 2 3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4Z"/>
                <path d="M3 6h18"/>
                <path d="M16 10a4 4 0 0 1-8 0"/>
              </svg>
              <span>FRANKIE NAME(S) ORDERED</span>
            </div>
            <div class="tracker-items-pills">${itemsPills}</div>
          </div>

          <div class="tracker-info-box tracker-info-box-custom">
            <div class="tracker-info-lbl">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M12 20h9"/>
                <path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>
              </svg>
              <span>CUSTOMIZATIONS</span>
            </div>
            <div class="tracker-custom-list">${customItemsHtml || '<span class="tracker-custom-pill">Standard (Medium)</span>'}</div>
          </div>
        </div>
      </div>

      <div class="card tracker-progress-card">
        <div class="tracker-progress-head">
          <div>
            <h2 class="panel-title">${isCancelled ? 'Order Cancelled' : 'Order Fulfillment Progress'}</h2>
            <p class="panel-subtitle">${isCancelled ? 'Order cancelled — consumed Frankie stock recorded under Wastage &amp; Variance Loss' : 'Live 5-step tracker synced with Kitchen Queue &amp; Order History'}</p>
          </div>
          <span class="tracker-step-badge ${isCancelled ? 'is-cancelled' : ''}">${isCancelled ? 'Cancelled' : `Step ${curStep} of 5`}</span>
        </div>

        ${isCancelled ? `
          <div class="tracker-cancelled-card">
            <div class="tracker-cancelled-steps">
              <div class="tracker-cancelled-node is-placed">
                <span class="step-circle">${stepCheckSvg()}</span>
                <span class="step-label">Order Placed</span>
                <span class="step-sub">Token #${order.order_number} received</span>
              </div>
              <div class="tracker-cancelled-line"></div>
              <div class="tracker-cancelled-node is-cancelled">
                <span class="step-circle">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M18 6 6 18"/><path d="m6 6 12 12"/>
                  </svg>
                </span>
                <span class="step-label">Order Cancelled</span>
                <span class="step-sub">Logged under Wastage Loss</span>
              </div>
            </div>
            <div class="tracker-cancelled-banner">
              Order #${order.order_number} was cancelled. Consumed Frankie ingredients remain deducted from stock and are logged under <strong>Wastage &amp; Variance Loss</strong>.
            </div>
          </div>
        ` : `
          <div class="stepper-wrap">
            <div class="stepper-track-segments">${segsHtml}</div>
            ${steps
              .map((st) => {
                const isDone = isCompleted || st.step < curStep;
                const cls = isDone
                  ? 'done'
                  : st.step === curStep
                  ? 'current'
                  : '';
                const iconHtml = isDone ? stepCheckSvg() : stepSvg(st.step);
                return `
                  <button type="button" class="step-node ${cls} js-tracker-set-step" data-order="${order.order_number}" data-step="${st.step}">
                    <span class="step-circle">${iconHtml}</span>
                    <span class="step-label">${escapeHtml(st.label)}</span>
                    <span class="step-sub">${escapeHtml(st.subtitle)}</span>
                  </button>
                `;
              })
              .join('')}
          </div>

          <div class="tracker-footer-actions">
            <button type="button" class="btn-outline js-tracker-set-step" data-order="${order.order_number}" data-step="${curStep - 1}" ${curStep <= 1 ? 'disabled' : ''}>
              ← Previous Step
            </button>
            <button type="button" class="btn-primary js-tracker-set-step" data-order="${order.order_number}" data-step="${curStep + 1}" ${curStep >= 5 ? 'disabled' : ''}>
              ${nextBtnText}
            </button>
          </div>
        `}
      </div>
    `;
  }

  /* ==================== RECEIPT MODAL ==================== */
  function showReceiptModal(order) {
    document.getElementById('receipt-modal-title').textContent = `Order #${order.order_number} Receipt`;
    const noteDisplay = order.customer_note ? order.customer_note : order.order_type;
    const linesHtml = order.items
      .map((it) => {
        const extra = [it.spice_level, it.custom_note].filter(Boolean).join(' • ');
        return `
        <div class="receipt-line">
          <span>
            <div>${it.quantity}× ${escapeHtml(it.frankie_name)}</div>
            ${extra ? `<div class="receipt-extra-note">${escapeHtml(extra)}</div>` : ''}
          </span>
          <strong>₹${it.line_total}</strong>
        </div>
      `;
      })
      .join('');

    document.getElementById('receipt-paper').innerHTML = `
      <div class="receipt-brand">🔥 FRANKIE STATION</div>
      <div class="receipt-meta">${escapeHtml(order.order_type)} • ${escapeHtml(order.time_label)}${order.payment_method && order.payment_method !== 'Counter POS' ? ` • ${escapeHtml(order.payment_method)}` : ''}</div>
      <div class="receipt-meta">Customer / Note: ${escapeHtml(noteDisplay)}</div>
      <div class="receipt-items-box">${linesHtml}</div>
      <div class="receipt-line receipt-line-muted">
        <span>Subtotal</span>
        <span>₹${order.subtotal}</span>
      </div>
      <div class="receipt-line receipt-line-muted">
        <span>GST (5%)</span>
        <span>₹${order.gst}</span>
      </div>
      <div class="receipt-divider"></div>
      <div class="receipt-grand">
        <span>Grand Total</span>
        <span>₹${order.total}</span>
      </div>
    `;
    openModal('modal-receipt');
  }

  /* ==================== ADD / EDIT VARIETY MODAL ==================== */
  function openVarietyModal(varietyId = null) {
    const fileInput = document.getElementById('vf-file-input');
    fileInput.value = '';
    document.getElementById('vf-file-name').textContent = 'No file chosen';
    document.getElementById('vf-ing-search').value = '';
    ui.modalClearImg = false;

    if (varietyId) {
      const v = state.varieties.find((x) => x.id === varietyId);
      document.getElementById('modal-variety-title').textContent = 'Edit Frankie';
      document.getElementById('vf-id').value = v.id;
      document.getElementById('vf-name').value = v.name;
      document.getElementById('vf-category').value = v.category;
      document.getElementById('vf-price').value = v.selling_price;
      document.getElementById('vf-img-url').value = v.image_url && !v.image_url.startsWith('/media/') ? v.image_url : '';
      ui.modalSelectedIngIds = v.ingredients.map((r) => r.ingredient_id);
      updateVarietyImagePreview(v.image_url);
    } else {
      document.getElementById('modal-variety-title').textContent = 'Add New Frankie';
      document.getElementById('vf-id').value = '';
      document.getElementById('vf-name').value = '';
      document.getElementById('vf-category').value = 'Veg';
      document.getElementById('vf-price').value = '110';
      document.getElementById('vf-img-url').value = '';
      ui.modalSelectedIngIds = [];
      updateVarietyImagePreview('');
    }

    renderVarietyModalTags();
    renderVarietyIngredientDropdown();
    openModal('modal-variety');
  }

  function updateVarietyImagePreview(src) {
    const box = document.getElementById('vf-img-preview');
    if (src) {
      box.innerHTML = `<img src="${escapeHtml(src)}" alt="Preview" />`;
    } else {
      box.innerHTML = `<span>Frankie</span>`;
    }
  }

  function renderVarietyModalTags() {
    const tagsEl = document.getElementById('vf-selected-tags');
    tagsEl.innerHTML = ui.modalSelectedIngIds
      .map((iid) => {
        const ing = state.ingredients.find((i) => i.id === iid);
        if (!ing) return '';
        return `
          <span class="selected-tag-pill">
            <span>${escapeHtml(ing.name)}</span>
            <button type="button" class="js-vf-remove-tag" data-id="${ing.id}">×</button>
          </span>
        `;
      })
      .join('');
  }

  function renderVarietyIngredientDropdown() {
    const q = document.getElementById('vf-ing-search').value.trim().toLowerCase();
    const menu = document.getElementById('vf-ing-dropdown');
    const items = state.ingredients.filter((i) => !q || i.name.toLowerCase().includes(q));
    menu.innerHTML = items.length
      ? items
          .map((i) => {
            const sel = ui.modalSelectedIngIds.includes(i.id);
            return `
              <button type="button" class="dropdown-option ${sel ? 'selected' : ''} js-vf-toggle-ing" data-id="${i.id}">
                <span>${escapeHtml(i.name)} (${escapeHtml(i.unit)})</span>
                <span>${sel ? '✓ Selected' : '+ Add'}</span>
              </button>
            `;
          })
          .join('')
      : `<div style="padding:10px 12px;color:#94a3b8;font-size:12.5px;">No matching ingredients</div>`;
  }

  /* ==================== STOCK ADJUST & RESTOCK LIST ==================== */
  function openStockAdjustModal(ingId, action) {
    const ing = state.ingredients.find((i) => i.id === ingId);
    if (!ing) return;

    document.getElementById('adj-ing-id').value = ing.id;
    document.getElementById('adj-action').value = action;
    document.getElementById('adj-note').value = '';

    const titleEl = document.getElementById('adj-modal-title');
    const qtyLbl = document.getElementById('adj-qty-label');
    const qtyInput = document.getElementById('adj-qty');
    const submitBtn = document.getElementById('adj-submit-btn');
    const infoBox = document.getElementById('adj-info-box');

    infoBox.innerHTML = `<strong>${escapeHtml(ing.name)}</strong> • Current Stock: <strong>${fmtNum(ing.current_stock)} ${escapeHtml(ing.unit)}</strong> (Target: ${fmtNum(ing.target_stock)} ${escapeHtml(ing.unit)})`;

    if (action === 'add') {
      titleEl.textContent = `Restock: ${ing.name}`;
      qtyLbl.textContent = `Quantity to Add (${ing.unit})`;
      qtyInput.value = Math.max(1, Math.round(ing.shortfall || 50));
      submitBtn.textContent = '+ Add Stock';
    } else if (action === 'waste') {
      titleEl.textContent = `Log Wastage: ${ing.name}`;
      qtyLbl.textContent = `Wasted Quantity (${ing.unit})`;
      qtyInput.value = '';
      submitBtn.textContent = '- Log Waste';
    } else {
      titleEl.textContent = `Physical Shelf Count: ${ing.name}`;
      qtyLbl.textContent = `Actual Counted Stock (${ing.unit})`;
      qtyInput.value = fmtNum(ing.current_stock);
      submitBtn.textContent = 'Update Count';
    }
    openModal('modal-stock-adjust');
  }

  function openRestockListModal() {
    const below = state.ingredients.filter((i) => i.is_below_target);
    const body = document.getElementById('restock-list-body');
    const restockAllBtn = document.getElementById('btn-restock-all-target');

    if (!below.length) {
      body.innerHTML = `
        <div class="well-stocked-box">
          <div class="well-stocked-check">✓</div>
          <div class="well-stocked-title">All Ingredients At or Above Target!</div>
          <div class="well-stocked-sub">No vendor restock orders required right now.</div>
        </div>
      `;
      restockAllBtn.classList.add('hidden');
    } else {
      restockAllBtn.classList.remove('hidden');
      body.innerHTML = `
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>INGREDIENT</th>
                <th>SUPPLIER</th>
                <th>SHORTFALL</th>
                <th>EST. COST</th>
                <th class="text-right">ACTION</th>
              </tr>
            </thead>
            <tbody>
              ${below
                .map(
                  (i) => `
                  <tr>
                    <td>
                      <div class="item-name-main">${escapeHtml(i.name)}</div>
                      <div class="stock-subtext">${fmtNum(i.current_stock)} / ${fmtNum(i.target_stock)} ${escapeHtml(i.unit)}</div>
                    </td>
                    <td class="td-muted-cell">${escapeHtml(i.supplier || 'Local')}</td>
                    <td><strong>${fmtNum(i.shortfall)} ${escapeHtml(i.unit)}</strong></td>
                    <td><strong>₹${i.shortfall_cost}</strong></td>
                    <td class="text-right">
                      <button type="button" class="btn-stock-add js-quick-restock" data-id="${i.id}" data-qty="${i.shortfall}">+ Restock</button>
                    </td>
                  </tr>
                `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      `;
    }
    openModal('modal-restock-list');
  }

  /* ==================== BOM QUANTITY SAVING ==================== */
  async function saveBomQuantity(inputEl) {
    const ingId = Number(inputEl.dataset.ing);
    const qty = parseFloat(inputEl.value);
    const orig = parseFloat(inputEl.dataset.orig);
    if (!qty || qty <= 0) {
      inputEl.value = inputEl.dataset.orig;
      showToast('Quantity must be greater than zero', true);
      return;
    }
    if (Math.abs(qty - orig) < 1e-6) return;
    try {
      const data = await apiPost(`/api/recipes/${ui.selectedBomId}/update-item/`, {
        ingredient_id: ingId,
        quantity: qty,
      });
      state = data.state;
      renderAll();
      showToast('Recipe quantity updated');
    } catch (err) {
      inputEl.value = inputEl.dataset.orig;
      showToast(err.message, true);
    }
  }

  /* ==================== EVENT BINDING ==================== */
  function bindEvents() {
    // Sidebar tab navigation
    document.querySelectorAll('.nav-item').forEach((btn) => {
      btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });

    // Dashboard shortcuts
    document.getElementById('btn-dash-new-order').addEventListener('click', () => switchTab('pos'));
    document.getElementById('btn-dash-manage-stock').addEventListener('click', () => switchTab('inventory'));
    document.getElementById('btn-dash-edit-recipes').addEventListener('click', () => switchTab('bom'));

    // Back from Live Order Tracker
    document.getElementById('btn-tracker-back').addEventListener('click', () => {
      switchTab(ui.previousTab && ui.previousTab !== 'tracker' ? ui.previousTab : 'logs');
    });

    // POS Search, Quick Suggestions Dropdown, Category Pills & Modern Pagination
    const posSearchEl = document.getElementById('pos-search');
    const posSearchDd = document.getElementById('pos-search-dropdown');
    const posSearchClear = document.getElementById('btn-pos-search-clear');

    function openPosSearchDropdown() {
      renderPosSearchDropdown();
      if (posSearchDd) posSearchDd.classList.remove('hidden');
    }

    if (posSearchEl) {
      posSearchEl.addEventListener('focus', openPosSearchDropdown);
      posSearchEl.addEventListener('click', openPosSearchDropdown);
      posSearchEl.addEventListener('input', (e) => {
        ui.posSearch = e.target.value;
        ui.posPage = 1;
        renderPosView();
        openPosSearchDropdown();
      });
      posSearchEl.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && posSearchDd) {
          posSearchDd.classList.add('hidden');
          posSearchEl.blur();
        }
      });
    }

    if (posSearchClear) {
      posSearchClear.addEventListener('click', () => {
        ui.posSearch = '';
        ui.posPage = 1;
        if (posSearchEl) posSearchEl.value = '';
        renderPosView();
        openPosSearchDropdown();
        if (posSearchEl) posSearchEl.focus();
      });
    }

    if (posSearchDd) {
      posSearchDd.addEventListener('click', (e) => {
        const quickAdd = e.target.closest('.js-search-quick-add');
        if (quickAdd) {
          e.stopPropagation();
          addToTray(Number(quickAdd.dataset.id));
          return;
        }
        const opt = e.target.closest('.pos-search-opt');
        if (opt) {
          ui.posSearch = opt.dataset.name || '';
          ui.posCat = 'All';
          ui.posPage = 1;
          if (posSearchEl) posSearchEl.value = ui.posSearch;
          document.querySelectorAll('#pos-category-pills .filter-pill').forEach((p) => p.classList.toggle('active', p.dataset.cat === 'All'));
          posSearchDd.classList.add('hidden');
          renderPosView();
        }
      });
    }

    document.addEventListener('click', (e) => {
      if (posSearchDd && !e.target.closest('#pos-search-box-wrap')) {
        posSearchDd.classList.add('hidden');
      }
    });

    document.getElementById('pos-category-pills').addEventListener('click', (e) => {
      const pill = e.target.closest('.filter-pill');
      if (!pill) return;
      ui.posCat = pill.dataset.cat;
      ui.posPage = 1;
      document.querySelectorAll('#pos-category-pills .filter-pill').forEach((p) => p.classList.toggle('active', p === pill));
      renderPosView();
    });
    const pagBar = document.getElementById('pos-pagination-bar');
    if (pagBar) {
      pagBar.addEventListener('click', (e) => {
        const btn = e.target.closest('.pos-page-btn[data-page]');
        if (!btn || btn.disabled) return;
        ui.posPage = Number(btn.dataset.page || 1);
        renderPosView();
      });
    }

    const topSellingList = document.getElementById('pos-top-selling-list');
    if (topSellingList) {
      topSellingList.addEventListener('click', (e) => {
        const itemBtn = e.target.closest('.js-jump-top-selling');
        if (!itemBtn) return;
        jumpToPosFrankie(itemBtn.dataset.id, itemBtn.dataset.name);
      });
    }

    // Order Type Toggle & Tray Controls
    document.querySelectorAll('.order-type-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        ui.orderType = btn.dataset.type;
        document.querySelectorAll('.order-type-btn').forEach((b) => b.classList.toggle('active', b === btn));
      });
    });

    document.getElementById('btn-clear-tray').addEventListener('click', () => {
      ui.tray = [];
      ui.posPaymentMethod = 'Cash on Delivery';
      document.querySelectorAll('#tray-payment-pills .tray-pay-pill').forEach((b) => {
        b.classList.toggle('active', b.dataset.posPay === 'Cash on Delivery');
      });
      document.getElementById('tray-customer-note').value = '';
      renderTray();
    });

    const trayPayPills = document.getElementById('tray-payment-pills');
    if (trayPayPills) {
      trayPayPills.addEventListener('click', (e) => {
        const pill = e.target.closest('.tray-pay-pill');
        if (!pill) return;
        ui.posPaymentMethod = pill.dataset.posPay || 'Cash on Delivery';
        trayPayPills.querySelectorAll('.tray-pay-pill').forEach((b) => b.classList.toggle('active', b === pill));
      });
    }

    // Place Order
    document.getElementById('btn-place-order').addEventListener('click', async () => {
      if (!ui.tray.length) return;
      const note = document.getElementById('tray-customer-note').value.trim();
      try {
        const data = await apiPost('/api/orders/place/', {
          items: ui.tray,
          order_type: ui.orderType,
          customer_note: note,
          payment_method: ui.posPaymentMethod || 'Cash on Delivery',
        });
        ui.tray = [];
        ui.posPaymentMethod = 'Cash on Delivery';
        document.querySelectorAll('#tray-payment-pills .tray-pay-pill').forEach((b) => {
          b.classList.toggle('active', b.dataset.posPay === 'Cash on Delivery');
        });
        document.getElementById('tray-customer-note').value = '';
        rememberKnownOrders(data.state);
        state = data.state;
        renderAll();
        showReceiptModal(data.order);
        showToast(`Order #${data.order.order_number} placed & stock deducted!`);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Varieties Search, Category Dropdown & Pills
    document.getElementById('var-search').addEventListener('input', (e) => {
      ui.varSearch = e.target.value;
      renderVarieties();
    });
    document.getElementById('var-cat-btn').addEventListener('click', (e) => {
      e.stopPropagation();
      document.getElementById('var-cat-menu').classList.toggle('hidden');
    });
    document.getElementById('var-cat-pills').addEventListener('click', (e) => {
      const pill = e.target.closest('.filter-pill');
      if (!pill) return;
      ui.varCat = pill.dataset.cat;
      renderVarieties();
    });

    // Inventory Search, Category & Status Pills
    document.getElementById('inv-search').addEventListener('input', (e) => {
      ui.invSearch = e.target.value;
      renderInventory();
    });
    document.getElementById('inv-cat-select').addEventListener('change', (e) => {
      ui.invCat = e.target.value;
      renderInventory();
    });
    document.getElementById('inv-status-pills').addEventListener('click', (e) => {
      const pill = e.target.closest('.filter-pill');
      if (!pill) return;
      ui.invStatusFilter = pill.dataset.filter;
      document.querySelectorAll('#inv-status-pills .filter-pill').forEach((p) => p.classList.toggle('active', p === pill));
      renderInventory();
    });

    // Audit Log Filter Pills
    document.getElementById('log-filter-pills').addEventListener('click', (e) => {
      const pill = e.target.closest('.filter-pill');
      if (!pill) return;
      ui.logFilter = pill.dataset.type;
      document.querySelectorAll('#log-filter-pills .filter-pill').forEach((p) => p.classList.toggle('active', p === pill));
      renderLogs();
    });

    // Sales Report Filters & Search Bar
    document.getElementById('report-period-pills').addEventListener('click', (e) => {
      const pill = e.target.closest('.filter-pill');
      if (!pill) return;
      ui.reportPeriod = pill.dataset.period;
      ui.reportDate = '';
      ui.reportStartDate = '';
      ui.reportEndDate = '';
      document.getElementById('report-date-input').value = '';
      document.getElementById('report-start-input').value = '';
      document.getElementById('report-end-input').value = '';
      fetchSalesReport();
    });

    document.getElementById('report-date-input').addEventListener('change', (e) => {
      const val = e.target.value;
      if (!val) {
        ui.reportPeriod = 'today';
        ui.reportDate = '';
      } else {
        ui.reportPeriod = 'date';
        ui.reportDate = val;
        ui.reportStartDate = '';
        ui.reportEndDate = '';
        document.getElementById('report-start-input').value = '';
        document.getElementById('report-end-input').value = '';
      }
      fetchSalesReport();
    });

    const handleRangeChange = () => {
      const sVal = document.getElementById('report-start-input').value;
      const eVal = document.getElementById('report-end-input').value;
      if (!sVal && !eVal) {
        ui.reportPeriod = 'today';
        ui.reportStartDate = '';
        ui.reportEndDate = '';
      } else {
        ui.reportPeriod = 'range';
        ui.reportStartDate = sVal;
        ui.reportEndDate = eVal;
        ui.reportDate = '';
        document.getElementById('report-date-input').value = '';
      }
      fetchSalesReport();
    };
    document.getElementById('report-start-input').addEventListener('change', handleRangeChange);
    document.getElementById('report-end-input').addEventListener('change', handleRangeChange);

    document.getElementById('btn-report-clear-date').addEventListener('click', () => {
      ui.reportPeriod = 'today';
      ui.reportDate = '';
      ui.reportStartDate = '';
      ui.reportEndDate = '';
      document.getElementById('report-date-input').value = '';
      document.getElementById('report-start-input').value = '';
      document.getElementById('report-end-input').value = '';
      fetchSalesReport();
    });

    document.getElementById('report-search').addEventListener('input', (e) => {
      ui.reportSearch = e.target.value;
      clearTimeout(reportSearchTimer);
      reportSearchTimer = setTimeout(() => fetchSalesReport(), 180);
    });

    document.getElementById('report-status-select').addEventListener('change', (e) => {
      ui.reportStatus = e.target.value;
      fetchSalesReport();
    });

    // Payments Filters, KPI Cards & Channel Pills
    document.querySelectorAll('.pay-kpi-grid .kpi-clickable').forEach((card) => {
      card.addEventListener('click', () => {
        ui.payMethod = card.dataset.payFilter || 'all';
        fetchPaymentsReport();
      });
    });

    const payMethodPillsEl = document.getElementById('pay-method-pills');
    if (payMethodPillsEl) {
      payMethodPillsEl.addEventListener('click', (e) => {
        const pill = e.target.closest('.filter-pill');
        if (!pill) return;
        ui.payMethod = pill.dataset.method || 'all';
        fetchPaymentsReport();
      });
    }

    const payPeriodPillsEl = document.getElementById('pay-period-pills');
    if (payPeriodPillsEl) {
      payPeriodPillsEl.addEventListener('click', (e) => {
        const pill = e.target.closest('.filter-pill');
        if (!pill) return;
        ui.payPeriod = pill.dataset.period;
        ui.payDate = '';
        ui.payStartDate = '';
        ui.payEndDate = '';
        document.getElementById('pay-date-input').value = '';
        document.getElementById('pay-start-input').value = '';
        document.getElementById('pay-end-input').value = '';
        fetchPaymentsReport();
      });
    }

    const payDateEl = document.getElementById('pay-date-input');
    if (payDateEl) {
      payDateEl.addEventListener('change', (e) => {
        const val = e.target.value;
        if (!val) {
          ui.payPeriod = 'today';
          ui.payDate = '';
        } else {
          ui.payPeriod = 'date';
          ui.payDate = val;
          ui.payStartDate = '';
          ui.payEndDate = '';
          document.getElementById('pay-start-input').value = '';
          document.getElementById('pay-end-input').value = '';
        }
        fetchPaymentsReport();
      });
    }

    const handlePayRangeChange = () => {
      const sVal = document.getElementById('pay-start-input').value;
      const eVal = document.getElementById('pay-end-input').value;
      if (!sVal && !eVal) {
        ui.payPeriod = 'today';
        ui.payStartDate = '';
        ui.payEndDate = '';
      } else {
        ui.payPeriod = 'range';
        ui.payStartDate = sVal;
        ui.payEndDate = eVal;
        ui.payDate = '';
        document.getElementById('pay-date-input').value = '';
      }
      fetchPaymentsReport();
    };
    const payStartEl = document.getElementById('pay-start-input');
    const payEndEl = document.getElementById('pay-end-input');
    if (payStartEl) payStartEl.addEventListener('change', handlePayRangeChange);
    if (payEndEl) payEndEl.addEventListener('change', handlePayRangeChange);

    const payClearDateBtn = document.getElementById('btn-pay-clear-date');
    if (payClearDateBtn) {
      payClearDateBtn.addEventListener('click', () => {
        ui.payPeriod = 'today';
        ui.payDate = '';
        ui.payStartDate = '';
        ui.payEndDate = '';
        document.getElementById('pay-date-input').value = '';
        document.getElementById('pay-start-input').value = '';
        document.getElementById('pay-end-input').value = '';
        fetchPaymentsReport();
      });
    }

    const paySearchEl = document.getElementById('pay-search');
    if (paySearchEl) {
      paySearchEl.addEventListener('input', (e) => {
        ui.paySearch = e.target.value;
        clearTimeout(paySearchTimer);
        paySearchTimer = setTimeout(() => fetchPaymentsReport(), 180);
      });
    }

    const payStatusEl = document.getElementById('pay-status-select');
    if (payStatusEl) {
      payStatusEl.addEventListener('change', (e) => {
        ui.payStatus = e.target.value;
        fetchPaymentsReport();
      });
    }

    // Open Modals
    document.getElementById('btn-add-variety').addEventListener('click', () => openVarietyModal(null));
    document.getElementById('btn-bom-add-variety').addEventListener('click', () => openVarietyModal(null));
    document.getElementById('btn-add-ingredient').addEventListener('click', () => {
      document.getElementById('form-ingredient').reset();
      document.getElementById('ing-current').value = '500';
      document.getElementById('ing-target').value = '1000';
      document.getElementById('ing-min').value = '100';
      document.getElementById('ing-cost').value = '0.50';
      openModal('modal-ingredient');
    });
    document.getElementById('btn-open-restock-list').addEventListener('click', openRestockListModal);

    // Close Modal Buttons
    document.querySelectorAll('[data-close]').forEach((btn) => {
      btn.addEventListener('click', () => closeModal(btn.dataset.close));
    });

    // Print Receipt
    document.getElementById('btn-print-receipt').addEventListener('click', () => window.print());

    // Cloud Sync Modal & Actions
    const syncStatusBtn = document.getElementById('btn-cloud-sync-status');
    if (syncStatusBtn) {
      syncStatusBtn.addEventListener('click', () => {
        renderCloudSyncStatus();
        openModal('modal-cloud-sync');
      });
    }
    const syncNowBtn = document.getElementById('btn-cloud-sync-now');
    if (syncNowBtn) {
      syncNowBtn.addEventListener('click', async () => {
        const orig = syncNowBtn.textContent;
        syncNowBtn.disabled = true;
        syncNowBtn.textContent = 'Syncing...';
        try {
          const data = await apiPost('/api/cloud/sync/', {});
          state = data.state;
          renderAll();
          const cs = (state && state.cloud_sync) || {};
          showToast(cs.state === 'active' ? 'Live synced with Customer App!' : (cs.message || 'Sync checked'), cs.state === 'error');
        } catch (err) {
          showToast(err.message, true);
        } finally {
          syncNowBtn.disabled = false;
          syncNowBtn.textContent = orig;
        }
      });
    }
    const copyRulesBtn = document.getElementById('btn-copy-firestore-rules');
    if (copyRulesBtn) {
      copyRulesBtn.addEventListener('click', async () => {
        const text = (document.getElementById('cloud-rules-pre') || {}).textContent || '';
        if (!text) return;
        try {
          await navigator.clipboard.writeText(text);
          showToast('Firestore Security Rules copied!');
        } catch {
          showToast('Select the rules box and press Ctrl+C to copy');
        }
      });
    }

    // Confirm Modal OK
    document.getElementById('confirm-ok-btn').addEventListener('click', async () => {
      const fn = ui.confirmCallback;
      closeModal('modal-confirm');
      ui.confirmCallback = null;
      if (fn) await fn();
    });

    // POS Settings Popup (Theme, Reset Demo Data & Logout)
    const settingsBtn = document.getElementById('btn-pos-settings');
    if (settingsBtn) {
      settingsBtn.addEventListener('click', () => {
        applyPosTheme(ui.theme, false);
        openModal('modal-pos-settings');
      });
    }
    document.querySelectorAll('.pos-theme-row[data-theme-opt]').forEach((row) => {
      row.addEventListener('click', () => {
        applyPosTheme(row.dataset.themeOpt, true);
      });
    });
    const settingsModal = document.getElementById('modal-pos-settings');
    if (settingsModal) {
      settingsModal.addEventListener('click', (e) => {
        if (e.target === settingsModal) closeModal('modal-pos-settings');
      });
    }

    // Reset Demo Data
    document.getElementById('btn-reset-demo').addEventListener('click', () => {
      closeModal('modal-pos-settings');
      askConfirm(
        'Reset Demo Data?',
        'This will restore all stock levels, Frankie recipes, and sample orders back to the original demo dataset.',
        async () => {
          try {
            const data = await apiPost('/api/demo/reset/', {});
            ui.tray = [];
            ui.trackedOrderNumber = null;
            knownOrderNums.clear();
            pendingPopupOrders = [];
            closeModal('modal-new-order-alert');
            state = data.state;
            if (ui.activeTab === 'tracker') {
              switchTab('pos');
            }
            renderAll();
            showToast('Demo data restored');
          } catch (err) {
            showToast(err.message, true);
          }
        }
      );
    });

    // Variety Modal Searchable Dropdown & Image Handlers
    const vfSearch = document.getElementById('vf-ing-search');
    const vfDrop = document.getElementById('vf-ing-dropdown');
    vfSearch.addEventListener('focus', () => {
      renderVarietyIngredientDropdown();
      vfDrop.classList.remove('hidden');
    });
    vfSearch.addEventListener('input', () => {
      renderVarietyIngredientDropdown();
      vfDrop.classList.remove('hidden');
    });
    document.addEventListener('click', (e) => {
      if (!e.target.closest('#vf-dropdown-wrap')) {
        vfDrop.classList.add('hidden');
      }
      if (!e.target.closest('#var-cat-dropdown')) {
        document.getElementById('var-cat-menu').classList.add('hidden');
      }
    });

    document.getElementById('vf-file-input').addEventListener('change', (e) => {
      const file = e.target.files[0];
      if (!file) return;
      ui.modalClearImg = false;
      document.getElementById('vf-file-name').textContent = file.name;
      const reader = new FileReader();
      reader.onload = (ev) => updateVarietyImagePreview(ev.target.result);
      reader.readAsDataURL(file);
    });

    document.getElementById('vf-img-url').addEventListener('input', (e) => {
      const url = e.target.value.trim();
      ui.modalClearImg = false;
      updateVarietyImagePreview(url);
    });

    document.getElementById('vf-clear-img').addEventListener('click', () => {
      ui.modalClearImg = true;
      document.getElementById('vf-file-input').value = '';
      document.getElementById('vf-file-name').textContent = 'No file chosen';
      document.getElementById('vf-img-url').value = '';
      updateVarietyImagePreview('');
    });

    // Save Frankie Variety Form
    document.getElementById('form-variety').addEventListener('submit', async (e) => {
      e.preventDefault();
      const fd = new FormData();
      fd.append('id', document.getElementById('vf-id').value);
      fd.append('name', document.getElementById('vf-name').value.trim());
      fd.append('category', document.getElementById('vf-category').value);
      fd.append('selling_price', document.getElementById('vf-price').value);
      fd.append('image_url', document.getElementById('vf-img-url').value.trim());
      fd.append('clear_image', ui.modalClearImg ? 'true' : 'false');
      fd.append('ingredient_ids', JSON.stringify(ui.modalSelectedIngIds));
      const fileInput = document.getElementById('vf-file-input');
      if (fileInput.files[0]) {
        fd.append('image_file', fileInput.files[0]);
      }

      try {
        const data = await apiPost('/api/varieties/save/', fd, true);
        state = data.state;
        if (!document.getElementById('vf-id').value) {
          ui.selectedBomId = data.variety_id;
        }
        closeModal('modal-variety');
        renderAll();
        showToast('Frankie variety saved!');
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Create Ingredient Form
    document.getElementById('form-ingredient').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        const data = await apiPost('/api/ingredients/create/', {
          name: document.getElementById('ing-name').value.trim(),
          category: document.getElementById('ing-category').value,
          unit: document.getElementById('ing-unit').value,
          current_stock: document.getElementById('ing-current').value,
          target_stock: document.getElementById('ing-target').value,
          min_alert: document.getElementById('ing-min').value,
          cost_per_unit: document.getElementById('ing-cost').value,
          supplier: document.getElementById('ing-supplier').value.trim(),
        });
        state = data.state;
        closeModal('modal-ingredient');
        renderAll();
        showToast('New ingredient added to inventory!');
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Stock Adjust Form
    document.getElementById('form-stock-adjust').addEventListener('submit', async (e) => {
      e.preventDefault();
      const ingId = document.getElementById('adj-ing-id').value;
      const action = document.getElementById('adj-action').value;
      const qty = document.getElementById('adj-qty').value;
      const note = document.getElementById('adj-note').value.trim();

      try {
        const data = await apiPost(`/api/ingredients/${ingId}/adjust/`, { action, quantity: qty, note });
        state = data.state;
        closeModal('modal-stock-adjust');
        renderAll();
        showToast('Stock inventory updated!');
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Bulk Restock All Below Target
    document.getElementById('btn-restock-all-target').addEventListener('click', async () => {
      try {
        const data = await apiPost('/api/ingredients/restock-all/', {});
        state = data.state;
        closeModal('modal-restock-list');
        renderAll();
        showToast('All below-target ingredients restocked to target!');
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // BOM Qty Save on change / Enter
    document.addEventListener('change', (e) => {
      if (e.target.classList.contains('js-bom-qty-input')) {
        saveBomQuantity(e.target);
      }
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && e.target.classList.contains('js-bom-qty-input')) {
        e.preventDefault();
        saveBomQuantity(e.target);
      }
    });

    // Delegated Document Click Handlers
    document.addEventListener('click', async (e) => {
      const target = e.target;

      // Add to Tray
      const addBtn = target.closest('.js-pos-add');
      if (addBtn) {
        addToTray(Number(addBtn.dataset.id), addBtn.dataset.toast === '1');
        return;
      }

      // Tray +/-
      const incBtn = target.closest('.js-tray-inc');
      if (incBtn) {
        updateTrayQty(Number(incBtn.dataset.id), 1);
        return;
      }
      const decBtn = target.closest('.js-tray-dec');
      if (decBtn) {
        updateTrayQty(Number(decBtn.dataset.id), -1);
        return;
      }

      // Sales Report empty-state quick switch
      const quickRepBtn = target.closest('.js-report-quick-period');
      if (quickRepBtn) {
        ui.reportPeriod = quickRepBtn.dataset.period;
        ui.reportDate = '';
        ui.reportStartDate = '';
        ui.reportEndDate = '';
        document.getElementById('report-date-input').value = '';
        document.getElementById('report-start-input').value = '';
        document.getElementById('report-end-input').value = '';
        fetchSalesReport();
        return;
      }

      // Payments quick reset / channel chip filter
      const quickPayBtn = target.closest('.js-pay-quick-reset');
      if (quickPayBtn) {
        ui.payPeriod = quickPayBtn.dataset.period || 'all';
        ui.payMethod = quickPayBtn.dataset.method || 'all';
        ui.payDate = '';
        ui.payStartDate = '';
        ui.payEndDate = '';
        ui.paySearch = '';
        document.getElementById('pay-date-input').value = '';
        document.getElementById('pay-start-input').value = '';
        document.getElementById('pay-end-input').value = '';
        document.getElementById('pay-search').value = '';
        fetchPaymentsReport();
        return;
      }

      const chipPayBtn = target.closest('.js-pay-chip-filter');
      if (chipPayBtn) {
        ui.payMethod = chipPayBtn.dataset.method || 'all';
        fetchPaymentsReport();
        return;
      }

      // Open Order Tracker
      const trackBtn = target.closest('.js-track-order');
      if (trackBtn) {
        openOrderTracker(trackBtn.dataset.order, trackBtn.dataset.from || null);
        return;
      }

      // Tracker Step Change
      const stepBtn = target.closest('.js-tracker-set-step');
      if (stepBtn && !stepBtn.disabled) {
        const ordNum = Number(stepBtn.dataset.order);
        const stepNum = Number(stepBtn.dataset.step);
        try {
          const data = await apiPost(`/api/orders/${ordNum}/tracker/`, { tracker_step: stepNum });
          state = data.state;
          renderAll();
          const stepObj = (state.tracker_steps || []).find((s) => s.step === stepNum);
          const stepLabel = stepObj ? stepObj.label : `Step ${stepNum} of 5`;
          showToast(`Order #${ordNum} → ${stepLabel}`);
        } catch (err) {
          showToast(err.message, true);
        }
        return;
      }

      // Mark Kitchen Queue Order Ready
      const readyBtn = target.closest('.js-mark-ready');
      if (readyBtn) {
        const ordNum = readyBtn.dataset.order;
        try {
          const data = await apiPost(`/api/orders/${ordNum}/ready/`, {});
          state = data.state;
          renderAll();
          showToast(`Order #${ordNum} marked ready!`);
        } catch (err) {
          showToast(err.message, true);
        }
        return;
      }

      // Varieties Category Dropdown Option
      const varDropOpt = target.closest('.js-var-dropdown-opt');
      if (varDropOpt) {
        ui.varCat = varDropOpt.dataset.cat;
        document.getElementById('var-cat-menu').classList.add('hidden');
        renderVarieties();
        return;
      }

      // Edit Variety
      const editVarBtn = target.closest('.js-edit-variety');
      if (editVarBtn) {
        openVarietyModal(Number(editVarBtn.dataset.id));
        return;
      }

      // Delete Variety
      const delVarBtn = target.closest('.js-delete-variety');
      if (delVarBtn) {
        const vid = Number(delVarBtn.dataset.id);
        const v = state.varieties.find((x) => x.id === vid);
        askConfirm('Delete Frankie Variety?', `Are you sure you want to remove "${v ? v.name : 'this item'}" from the menu?`, async () => {
          try {
            const data = await apiPost(`/api/varieties/${vid}/delete/`, {});
            state = data.state;
            renderAll();
            showToast('Frankie variety deleted');
          } catch (err) {
            showToast(err.message, true);
          }
        });
        return;
      }

      // Variety Modal Tag Toggle / Remove
      const vfToggle = target.closest('.js-vf-toggle-ing');
      if (vfToggle) {
        const iid = Number(vfToggle.dataset.id);
        const idx = ui.modalSelectedIngIds.indexOf(iid);
        if (idx === -1) ui.modalSelectedIngIds.push(iid);
        else ui.modalSelectedIngIds.splice(idx, 1);
        renderVarietyModalTags();
        renderVarietyIngredientDropdown();
        return;
      }
      const vfRemove = target.closest('.js-vf-remove-tag');
      if (vfRemove) {
        const iid = Number(vfRemove.dataset.id);
        ui.modalSelectedIngIds = ui.modalSelectedIngIds.filter((x) => x !== iid);
        renderVarietyModalTags();
        renderVarietyIngredientDropdown();
        return;
      }

      // Stock Adjustment Modal Open
      const adjBtn = target.closest('.js-open-adj');
      if (adjBtn) {
        openStockAdjustModal(Number(adjBtn.dataset.id), adjBtn.dataset.action);
        return;
      }

      // Quick Restock inside Restock List Modal
      const quickRestock = target.closest('.js-quick-restock');
      if (quickRestock) {
        const ingId = Number(quickRestock.dataset.id);
        const qty = Number(quickRestock.dataset.qty);
        try {
          const data = await apiPost(`/api/ingredients/${ingId}/adjust/`, {
            action: 'add',
            quantity: qty,
            note: 'Vendor Restock to Target',
          });
          state = data.state;
          renderAll();
          openRestockListModal();
          showToast('Ingredient restocked to target!');
        } catch (err) {
          showToast(err.message, true);
        }
        return;
      }

      // BOM Select Frankie
      const bomSel = target.closest('.js-bom-select');
      if (bomSel) {
        ui.selectedBomId = Number(bomSel.dataset.id);
        renderBom();
        return;
      }

      // BOM Remove Ingredient
      const bomRem = target.closest('.js-bom-remove');
      if (bomRem) {
        const ingId = Number(bomRem.dataset.ing);
        try {
          const data = await apiPost(`/api/recipes/${ui.selectedBomId}/remove-item/`, { ingredient_id: ingId });
          state = data.state;
          renderAll();
          showToast('Ingredient removed from recipe');
        } catch (err) {
          showToast(err.message, true);
        }
        return;
      }

      // BOM Add Ingredient to Recipe
      if (target.closest('#btn-bom-add-ing')) {
        const ingId = Number(document.getElementById('bom-add-select').value);
        const qty = document.getElementById('bom-add-qty').value;
        if (!qty || Number(qty) <= 0) {
          showToast('Please enter a positive ingredient quantity', true);
          return;
        }
        try {
          const data = await apiPost(`/api/recipes/${ui.selectedBomId}/update-item/`, {
            ingredient_id: ingId,
            quantity: Number(qty),
          });
          state = data.state;
          renderAll();
          showToast('Ingredient added to recipe!');
        } catch (err) {
          showToast(err.message, true);
        }
        return;
      }

      // View Receipt in Order History
      const receiptBtn = target.closest('.js-view-receipt');
      if (receiptBtn) {
        const ordNum = Number(receiptBtn.dataset.order);
        const ord = state.orders.find((o) => o.order_number === ordNum);
        if (ord) showReceiptModal(ord);
        return;
      }

      // Cancel & Refund Order
      const cancelBtn = target.closest('.js-cancel-order');
      if (cancelBtn) {
        const ordNum = Number(cancelBtn.dataset.order);
        askConfirm(
          `Cancel & Log Wastage for Order #${ordNum}?`,
          'Cancelling this order will mark it Cancelled and move its deducted Frankie stock into Wastage & Variance Loss.',
          async () => {
            try {
              const data = await apiPost(`/api/orders/${ordNum}/cancel/`, {});
              state = data.state;
              renderAll();
              showToast(`Order #${ordNum} cancelled & added to Wastage & Variance Loss!`);
            } catch (err) {
              showToast(err.message, true);
            }
          }
        );
      }
    });
  }

  let pendingPopupOrders = [];
  function dismissNewOrderPopup() {
    pendingPopupOrders = [];
    closeModal('modal-new-order-alert');
  }

  function renderNewOrderPopupStack() {
    const modal = document.getElementById('modal-new-order-alert');
    const subEl = document.getElementById('new-order-popup-sub');
    const bodyEl = document.getElementById('new-order-popup-body');
    if (!modal || !bodyEl || !pendingPopupOrders.length) return;

    if (subEl) {
      const cnt = pendingPopupOrders.length;
      subEl.textContent =
        cnt === 1
          ? `Token #${pendingPopupOrders[0].order_number} added to Kitchen Queue`
          : `${cnt} Customer Orders added to Kitchen Queue`;
    }

    bodyEl.innerHTML = `<div class="new-order-popup-stack">${pendingPopupOrders
      .map((ord, idx) => {
        const who = ord.customer_display && ord.customer_display !== ord.order_type
          ? ord.customer_display
          : 'Customer App';
        const customBadges = (ord.items || [])
          .map((it) => {
            const spice = (it.spice_level || 'Medium').trim() || 'Medium';
            const note = (it.custom_note || '').trim();
            if (!note && spice === 'Medium') return '';
            return `<span class="new-order-custom-chip">${it.quantity}× ${escapeHtml(it.frankie_name)}: ${escapeHtml(note ? `${spice} • ${note}` : spice)}</span>`;
          })
          .filter(Boolean)
          .join('');
        return `
          <div class="new-order-stack-item" data-order="${ord.order_number}">
            <div class="new-order-meta-row">
              <span class="tracker-order-pill">#${ord.order_number}</span>
              ${ord.source === 'Customer App' ? '<span class="online-source-pill">Customer App</span>' : ''}
              <span class="new-order-time-txt">${escapeHtml(ord.time_label || '')} • ${escapeHtml(ord.order_type || '')}</span>
            </div>
            <div class="new-order-customer-name">${idx + 1}. ${escapeHtml(who)}</div>
            <div class="new-order-items-box">${escapeHtml(ord.items_summary || '')}</div>
            ${customBadges ? `<div class="new-order-custom-wrap">${customBadges}</div>` : ''}
            <div class="new-order-total-row">
              <span>${escapeHtml(ord.payment_method || 'Cash on Delivery')} • <strong>₹${ord.total}</strong></span>
              <button type="button" class="btn-outline btn-xs js-popup-track-order" data-order="${ord.order_number}">Track →</button>
            </div>
          </div>
        `;
      })
      .join('')}</div>`;

    openModal('modal-new-order-alert');
  }

  function showNewOrderPopup(incomingList) {
    if (!incomingList || !incomingList.length) return;
    const ordered = [...incomingList].sort((a, b) => Number(a.order_number) - Number(b.order_number));
    ordered.forEach((ord) => {
      if (!pendingPopupOrders.some((x) => Number(x.order_number) === Number(ord.order_number))) {
        pendingPopupOrders.push(ord);
      }
    });
    renderNewOrderPopupStack();
  }

  const newOrderModalEl = document.getElementById('modal-new-order-alert');
  if (newOrderModalEl) {
    newOrderModalEl.addEventListener('click', (e) => {
      const trackBtn = e.target.closest('.js-popup-track-order');
      if (trackBtn) {
        const ordNum = Number(trackBtn.dataset.order);
        dismissNewOrderPopup();
        if (ordNum) openOrderTracker(ordNum, 'pos');
        return;
      }
      if (e.target.closest('[data-close="modal-new-order-alert"]') || e.target === newOrderModalEl) {
        dismissNewOrderPopup();
      }
    });
  }

  function startLivePosPolling() {
    let pollInFlight = false;
    setInterval(async () => {
      if (document.visibilityState === 'hidden' || pollInFlight) return;
      const otherModalOpen = Boolean(document.querySelector('.modal-backdrop:not(.hidden):not(#modal-new-order-alert)'));
      if (otherModalOpen) return;

      const activeTag = document.activeElement ? document.activeElement.tagName : '';
      const typingInsideEditableTab =
        (activeTag === 'INPUT' || activeTag === 'TEXTAREA' || activeTag === 'SELECT') &&
        (ui.activeTab === 'varieties' || ui.activeTab === 'inventory' || ui.activeTab === 'bom' || ui.activeTab === 'report' || ui.activeTab === 'payments');
      if (typingInsideEditableTab) return;

      pollInFlight = true;
      try {
        const res = await fetch('/api/state/', { method: 'GET' });
        if (res.status === 401 || !res.ok) return;
        const data = await res.json();
        if (!data || !data.ok || !data.state) return;

        const nextState = data.state;
        const incomingNew = (nextState.orders || []).filter(
          (o) => !knownOrderNums.has(Number(o.order_number)) && o.status !== 'Cancelled'
        );

        state = nextState;
        const editingTabs = ui.activeTab === 'varieties' || ui.activeTab === 'inventory' || ui.activeTab === 'bom';
        renderAll({ preserveEditableTabs: editingTabs });
        if (ui.activeTab === 'report') {
          fetchSalesReport();
        } else if (ui.activeTab === 'payments') {
          fetchPaymentsReport();
        }

        if (incomingNew.length > 0) {
          const kCard = document.querySelector('.kitchen-card');
          if (kCard) {
            kCard.classList.add('has-new-online');
            setTimeout(() => kCard.classList.remove('has-new-online'), 4500);
          }
          showNewOrderPopup(incomingNew);
        }
      } catch {
        // Ignore transient offline errors during background poll
      } finally {
        pollInFlight = false;
      }
    }, 2500);
  }

  applyPosTheme(ui.theme, false);
  bindEvents();
  if (ui.trackedOrderNumber) {
    switchTab('tracker');
  }
  renderAll();
  startLivePosPolling();
})();
