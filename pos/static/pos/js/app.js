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
  const POS_SOUND_KEY = 'fs_pos_sound_v1';
  function loadPosTheme() {
    try {
      return localStorage.getItem(POS_THEME_KEY) || 'light';
    } catch {
      return 'light';
    }
  }
  function loadPosSoundEnabled() {
    try {
      return localStorage.getItem(POS_SOUND_KEY) !== 'off';
    } catch {
      return true;
    }
  }

  const POS_PAGE_SIZE = 6;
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
    varDishGroup: 'All',
    invSearch: '',
    invCat: 'All',
    invDishGroup: 'All',
    invStatusFilter: 'All',
    dashCapDishGroup: 'All',
    bomDishGroup: 'All',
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
    fbSearch: '',
    fbRatingFilter: 'all',
    modalSelectedIngIds: [],
    modalClearImg: false,
    confirmCallback: null,
    theme: loadPosTheme(),
    soundEnabled: loadPosSoundEnabled(),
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

  function matchesDishGroup(category, group) {
    if (!group || group === 'All') return true;
    if (group === 'Frankie') return ['Veg', 'Paneer & Cheese', 'Special', 'Jain Frankie'].includes(category);
    return category === group;
  }

  function renderAdminCancelBtn(orderNumber, btnClass, label = 'Cancel Order', orderStatus = '') {
    const ordNum = Number(orderNumber || 0);
    if (!ordNum) return '';
    const ord =
      orderStatus
        ? { status: orderStatus }
        : state && Array.isArray(state.orders)
        ? state.orders.find((o) => Number(o.order_number) === ordNum)
        : null;
    if (ord && ord.status === 'Cancelled') return '';
    const canCancel = isAdmin() || (ord && ord.status === 'Preparing');
    if (!canCancel) return '';
    return `<button type="button" class="${btnClass} js-cancel-order" data-order="${ordNum}">${label}</button>`;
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
    return String(Number(n.toFixed(4)));
  }

  function defaultBomQtyForUnit(unit) {
    const u = String(unit || '').trim().toLowerCase();
    if (u === 'kg' || u === 'l') return 0.02;
    if (u === 'pcs') return 1;
    return 20;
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
    const el = document.getElementById(id);
    if (el) el.classList.add('hidden');
    if (id === 'modal-receipt') {
      pendingReceiptWhatsappOrderNum = null;
    }
    if (id !== 'modal-low-stock-alert') {
      maybeNotifyLowStock();
    }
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

  let posAudioCtx = null;
  let posAudioUnlocked = false;
  const POS_CHIME_PATTERNS = {
    'new-order': [
      { delay: 0.01, freq: 1046.5, overtone: 2093.0, peak: 0.26, duration: 0.52 },
      { delay: 0.21, freq: 1318.5, overtone: 2637.0, peak: 0.28, duration: 0.58 },
      { delay: 0.41, freq: 1568.0, overtone: 2093.0, peak: 0.30, duration: 0.72 },
    ],
    cancelled: [
      { delay: 0.01, freq: 698.46, overtone: 0, peak: 0.20, duration: 0.32, wave: 'triangle' },
      { delay: 0.22, freq: 523.25, overtone: 0, peak: 0.22, duration: 0.42, wave: 'triangle' },
    ],
  };

  function getPosAudioContext() {
    const Ctor = window.AudioContext || window.webkitAudioContext;
    if (!Ctor) return null;
    if (!posAudioCtx) {
      try {
        posAudioCtx = new Ctor();
      } catch {
        return null;
      }
    }
    return posAudioCtx;
  }

  function scheduleBellNote(ctx, baseTime, note) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    const startAt = baseTime + note.delay;
    osc.type = note.wave || 'sine';
    osc.frequency.setValueAtTime(note.freq, startAt);
    gain.gain.setValueAtTime(0.0001, startAt);
    gain.gain.exponentialRampToValueAtTime(note.peak, startAt + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.0001, startAt + note.duration);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(startAt);
    osc.stop(startAt + note.duration + 0.02);

    if (note.overtone) {
      const harmonic = ctx.createOscillator();
      const harmGain = ctx.createGain();
      harmonic.type = 'sine';
      harmonic.frequency.setValueAtTime(note.overtone, startAt);
      harmGain.gain.setValueAtTime(0.0001, startAt);
      harmGain.gain.exponentialRampToValueAtTime(note.peak * 0.32, startAt + 0.012);
      harmGain.gain.exponentialRampToValueAtTime(0.0001, startAt + note.duration * 0.72);
      harmonic.connect(harmGain);
      harmGain.connect(ctx.destination);
      harmonic.start(startAt);
      harmonic.stop(startAt + note.duration * 0.75);
    }
  }

  function unlockPosAudio() {
    const ctx = getPosAudioContext();
    if (!ctx) return;
    const markUnlocked = () => {
      if (!posAudioUnlocked && ctx.state === 'running') {
        try {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          gain.gain.value = 0.0001;
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start();
          osc.stop(ctx.currentTime + 0.01);
          posAudioUnlocked = true;
        } catch {
          // Ignore silent unlock failure
        }
      }
      if (ctx.state === 'running') {
        document.querySelectorAll('.pos-audio-unlock-hint').forEach((el) => el.remove());
      }
    };
    if (ctx.state === 'suspended') {
      ctx.resume().then(markUnlocked).catch(() => {});
    } else {
      markUnlocked();
    }
  }

  ['pointerdown', 'keydown', 'touchstart'].forEach((evt) => {
    document.addEventListener(evt, unlockPosAudio, { capture: true, passive: true });
  });

  function playPosAlertSound(kind = 'new-order', force = false) {
    if (!force && !ui.soundEnabled) return false;
    const notes = POS_CHIME_PATTERNS[kind] || POS_CHIME_PATTERNS['new-order'];
    const ctx = getPosAudioContext();
    window.__fsLastPosSound = {
      kind,
      at: Date.now(),
      count: ((window.__fsLastPosSound && window.__fsLastPosSound.count) || 0) + 1,
      state: ctx ? ctx.state : 'unavailable',
    };
    if (!ctx) return false;

    const trigger = () => {
      try {
        const baseTime = ctx.currentTime;
        notes.forEach((n) => scheduleBellNote(ctx, baseTime, n));
        window.__fsLastPosSound.state = ctx.state;
        return true;
      } catch {
        return false;
      }
    };

    if (ctx.state === 'suspended') {
      ctx.resume().then(() => {
        posAudioUnlocked = ctx.state === 'running';
        if (ctx.state === 'running') trigger();
      }).catch(() => {});
      return false;
    }
    return trigger();
  }

  function applyPosSoundUi(enabled, persist = false) {
    ui.soundEnabled = Boolean(enabled);
    if (persist) {
      try {
        localStorage.setItem(POS_SOUND_KEY, ui.soundEnabled ? 'on' : 'off');
      } catch {
        // Ignore storage write error
      }
    }
    const pill = document.getElementById('pill-pos-sound');
    const valEl = document.getElementById('pos-sound-val');
    const row = document.getElementById('row-pos-sound-toggle');
    if (pill) pill.classList.toggle('on', ui.soundEnabled);
    if (valEl) valEl.textContent = ui.soundEnabled ? 'Bell On' : 'Muted';
    if (row) row.setAttribute('aria-pressed', ui.soundEnabled ? 'true' : 'false');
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
          ? (
              ui.previousTab === 'report'
                ? 'report'
                : ui.previousTab === 'payments'
                ? 'payments'
                : ui.previousTab === 'feedback'
                ? 'feedback'
                : 'logs'
            )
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
    } else if (tabName === 'pos') {
      maybeNotifyLowStock();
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
          : ui.previousTab === 'feedback'
          ? 'Back to Customer Feedback'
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

    const existing = ui.tray.find(
      (t) =>
        t.variety_id === varietyId &&
        (t.spice_level || 'Medium') === 'Medium' &&
        !(t.custom_note || '').trim()
    );
    if (existing) {
      existing.quantity += 1;
    } else {
      ui.tray.push({ variety_id: varietyId, quantity: 1, spice_level: 'Medium', custom_note: '' });
    }
    renderTray();
    if (showFeedback) {
      showToast(`Added ${v.name} to order tray`);
    }
  }

  function updateTrayQty(idxOrId, delta, byIndex = false) {
    const idx = byIndex
      ? Number(idxOrId)
      : ui.tray.findIndex((t) => t.variety_id === Number(idxOrId));
    if (idx < 0 || idx >= ui.tray.length) return;
    const row = ui.tray[idx];
    if (delta > 0) {
      const v = state.varieties.find((x) => x.id === row.variety_id);
      if (!v) return;
      const remMap = computeRemainingStockMap();
      for (const ri of v.ingredients) {
        if ((remMap[ri.ingredient_id] || 0) + 1e-9 < ri.quantity) {
          showToast(`Insufficient ${ri.name} to add another ${v.name}`, true);
          return;
        }
      }
      row.quantity += 1;
      renderTray();
      return;
    }
    row.quantity += delta;
    if (row.quantity <= 0) {
      ui.tray.splice(idx, 1);
    }
    renderTray();
  }

  /* ==================== RENDERING ==================== */
  const knownOrderStatusByNum = new Map();
  const locallyPlacedOrderNums = new Set();
  let pendingReceiptWhatsappOrderNum = null;
  const sentReceiptWhatsappOrderNums = new Set();
  const knownFeedbackIds = new Set();
  let stateMutationSeq = 0;
  let inFlightTrackerUpdates = 0;
  let trackerPostChain = Promise.resolve();

  function rememberKnownOrders(st) {
    if (!st || !Array.isArray(st.orders)) return;
    st.orders.forEach((o) => {
      knownOrderStatusByNum.set(Number(o.order_number), String(o.status || 'Preparing'));
    });
  }

  function rememberKnownFeedbacks(st) {
    if (!st || !Array.isArray(st.feedbacks)) return;
    st.feedbacks.forEach((fb) => {
      if (fb && fb.id) knownFeedbackIds.add(Number(fb.id));
    });
  }

  rememberKnownOrders(state);
  rememberKnownFeedbacks(state);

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
    rememberKnownFeedbacks(state);
    syncRoleUi();
    renderCloudSyncStatus();
    renderSidebarBadge();
    renderPosView();
    renderTray();
    renderTopSelling();
    renderDashboard();
    renderFeedbacks();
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
    maybeNotifyLowStock();
  }

  function renderSidebarBadge() {
    const badge = document.getElementById('nav-preparing-badge');
    const count = state.stats.preparing_count || 0;
    badge.textContent = count;
    badge.classList.toggle('hidden', count === 0);

    const fbBadge = document.getElementById('nav-feedback-badge');
    if (fbBadge) {
      const fbTotal = (state.feedback_stats && state.feedback_stats.total) || (state.feedbacks || []).length || 0;
      fbBadge.textContent = fbTotal;
      fbBadge.classList.toggle('hidden', fbTotal === 0);
    }
  }

  function renderPosView() {
    document.getElementById('pos-veg-count').textContent = `${state.stats.total_varieties || state.varieties.length} Pure Veg Menu Items`;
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
              ${renderAdminCancelBtn(o.order_number, 'btn-cancel-soft', 'Cancel Order', o.status)}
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

  function renderSuggestionDropdown({
    dropdownEl,
    clearBtnEl,
    query,
    items,
    emptyText,
    headingAll,
    headingMatch,
    formatMeta,
    allowQuickAdd = false,
  }) {
    const trimmed = String(query || '').trim();
    if (clearBtnEl) {
      clearBtnEl.classList.toggle('hidden', !trimmed);
    }
    if (!dropdownEl) return;

    const shown = items.slice(0, trimmed ? 8 : 5);
    const hintLabel = trimmed ? `${headingMatch} (${items.length})` : headingAll;

    if (!shown.length) {
      dropdownEl.innerHTML = `<div class="pos-search-dd-empty">${escapeHtml(emptyText)} "${escapeHtml(trimmed)}"</div>`;
      return;
    }

    dropdownEl.innerHTML = `
      <div class="pos-search-dd-head">${escapeHtml(hintLabel)}</div>
      ${shown
        .map((item) => {
          const addBtnHtml = allowQuickAdd
            ? `<button type="button" class="btn-sm-orange pos-search-opt-add js-search-quick-add" data-id="${item.id}" ${item.can_make <= 0 ? 'disabled' : ''}>+ Add</button>`
            : '';
          return `
            <div class="pos-search-opt" data-id="${item.id}" data-name="${escapeHtml(item.name)}">
              <div class="pos-search-opt-main">
                <span class="pos-search-opt-name">${escapeHtml(item.name)}</span>
                <span class="pos-search-opt-meta">${escapeHtml(formatMeta(item))}</span>
              </div>
              ${addBtnHtml}
            </div>
          `;
        })
        .join('')}
    `;
  }

  function renderPosSearchDropdown() {
    const dd = document.getElementById('pos-search-dropdown');
    const clearBtn = document.getElementById('btn-pos-search-clear');
    if (!state || !Array.isArray(state.varieties)) return;

    const q = ui.posSearch.trim().toLowerCase();
    const matches = state.varieties.filter((v) => {
      if (!q) return true;
      return (
        v.name.toLowerCase().includes(q) ||
        v.ingredients_summary.toLowerCase().includes(q) ||
        v.category.toLowerCase().includes(q)
      );
    });
    renderSuggestionDropdown({
      dropdownEl: dd,
      clearBtnEl: clearBtn,
      query: ui.posSearch,
      items: matches,
      emptyText: 'No Frankie matches',
      headingAll: 'Quick Frankie Suggestions',
      headingMatch: 'Matching Frankies',
      formatMeta: (v) => `${v.category} • ₹${v.selling_price} • ${v.can_make > 0 ? `${v.can_make} left` : 'Out of stock'}`,
      allowQuickAdd: true,
    });
  }

  function renderVarietiesSearchDropdown() {
    const dd = document.getElementById('var-search-dropdown');
    const clearBtn = document.getElementById('btn-var-search-clear');
    if (!state || !Array.isArray(state.varieties)) return;

    const q = ui.varSearch.trim().toLowerCase();
    const matches = state.varieties.filter((v) => {
      if (!q) return true;
      return (
        v.name.toLowerCase().includes(q) ||
        v.ingredients_summary.toLowerCase().includes(q) ||
        v.category.toLowerCase().includes(q)
      );
    });
    renderSuggestionDropdown({
      dropdownEl: dd,
      clearBtnEl: clearBtn,
      query: ui.varSearch,
      items: matches,
      emptyText: 'No Frankie matches',
      headingAll: 'Quick Frankie Suggestions',
      headingMatch: 'Matching Frankies',
      formatMeta: (v) => `${v.category} • ₹${v.selling_price} • ${v.can_make > 0 ? `${v.can_make} pcs` : 'Out of stock'}`,
      allowQuickAdd: false,
    });
  }

  function renderInventorySearchDropdown() {
    const dd = document.getElementById('inv-search-dropdown');
    const clearBtn = document.getElementById('btn-inv-search-clear');
    if (!state || !Array.isArray(state.ingredients)) return;

    const q = ui.invSearch.trim().toLowerCase();
    const matches = state.ingredients.filter((i) => {
      if (!q) return true;
      return (
        i.name.toLowerCase().includes(q) ||
        (i.supplier || '').toLowerCase().includes(q) ||
        (i.category || '').toLowerCase().includes(q)
      );
    });
    renderSuggestionDropdown({
      dropdownEl: dd,
      clearBtnEl: clearBtn,
      query: ui.invSearch,
      items: matches,
      emptyText: 'No stock item matches',
      headingAll: 'Quick Stock Suggestions',
      headingMatch: 'Matching Stock Items',
      formatMeta: (i) => `${i.category} • ${fmtNum(i.current_stock)}/${fmtNum(i.target_stock)} ${i.unit} • ${i.supplier || 'Local'}`,
      allowQuickAdd: false,
    });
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

  let selectedOnlineMethod = 'UPI (GPay)';

  const UPI_METHOD_NAMES = {
    'UPI (GPay)': 'Google Pay',
    'UPI (Paytm)': 'Paytm',
    'UPI (PhonePe)': 'PhonePe',
    'UPI (Other App)': 'Other UPI App',
  };

  function getCurrentTrayUpiTotal() {
    let sub = 0;
    ui.tray.forEach((t) => {
      const v = state.varieties.find((x) => x.id === t.variety_id);
      if (v) sub += v.selling_price * t.quantity;
    });
    return sub > 0 ? sub + Math.round(sub * 0.05) : 0;
  }

  function buildPosUpiUri() {
    const cfg = (state && state.upi_config) || {};
    const upiId = String(cfg.upi_id || '').trim();
    const upiName = String(cfg.upi_name || 'Frankie Station').trim() || 'Frankie Station';
    if (!upiId) return { upiId: '', upiName, uri: '', total: 0, token: 0 };
    const total = getCurrentTrayUpiTotal();
    const token = Number((state.stats && state.stats.next_order_number) || 0);
    const appName = UPI_METHOD_NAMES[selectedOnlineMethod] || 'UPI';
    const params = [
      `pa=${encodeURIComponent(upiId).replace(/%40/g, '@')}`,
      `pn=${encodeURIComponent(upiName)}`,
      ...(total > 0 ? [`am=${total.toFixed(2)}`] : []),
      'cu=INR',
      ...(total > 0 && token ? [`tn=${encodeURIComponent(`Order #${token} (${appName})`)}`] : []),
    ];
    return { upiId, upiName, uri: `upi://pay?${params.join('&')}`, total, token, appName };
  }

  function populatePosQrModal(info, appLbl) {
    const mSvg = document.getElementById('pos-qr-modal-svg');
    const mAmt = document.getElementById('pos-qr-modal-amt');
    const mId = document.getElementById('pos-qr-modal-upi-id');
    const mSub = document.getElementById('pos-qr-modal-sub');
    if (mSub) mSub.textContent = `${info.upiName} • ${appLbl}`;
    if (mAmt) mAmt.textContent = info.total > 0 ? `Pay ₹${info.total}` : 'Scan to Pay';
    if (mId) mId.textContent = info.upiId;
    if (mSvg && info.uri && window.FrankiePosQr) {
      mSvg.innerHTML = window.FrankiePosQr.renderSvg(info.uri, 220);
    }
  }

  function renderPosUpiQr() {
    const qrSvgBox = document.getElementById('tray-upi-qr-svg');
    const badgeEl = document.getElementById('tray-upi-qr-app-label');
    const amtEl = document.getElementById('tray-upi-qr-amt');
    const payeeEl = document.getElementById('tray-upi-qr-payee');
    const idEl = document.getElementById('tray-upi-qr-id');
    const zoomBtn = document.getElementById('btn-expand-upi-qr');
    if (!qrSvgBox) return;

    const info = buildPosUpiUri();
    const appLbl = UPI_METHOD_NAMES[selectedOnlineMethod] || 'UPI App';
    if (badgeEl) badgeEl.textContent = `${appLbl} • Scan & Pay`;

    if (!info.upiId || !window.FrankiePosQr) {
      qrSvgBox.innerHTML = '<div class="tray-upi-qr-missing">Add SHOP_UPI_ID in .env</div>';
      if (amtEl) amtEl.textContent = info.total > 0 ? `Pay ₹${info.total}` : 'UPI Setup Needed';
      if (payeeEl) payeeEl.textContent = `To ${info.upiName}`;
      if (idEl) idEl.textContent = 'Set SHOP_UPI_ID in .env to show live QR';
      if (zoomBtn) zoomBtn.classList.add('hidden');
      return;
    }

    if (zoomBtn) zoomBtn.classList.remove('hidden');
    qrSvgBox.dataset.upiUri = info.uri;
    qrSvgBox.innerHTML = window.FrankiePosQr.renderSvg(info.uri, 96);
    if (amtEl) amtEl.textContent = info.total > 0 ? `Pay ₹${info.total}` : 'Any Amount QR';
    if (payeeEl) payeeEl.textContent = info.total > 0 ? `To ${info.upiName} • Order #${info.token}` : `To ${info.upiName}`;
    if (idEl) idEl.textContent = info.upiId;

    const modalWrap = document.getElementById('modal-pos-upi-qr');
    if (modalWrap && !modalWrap.classList.contains('hidden')) {
      populatePosQrModal(info, appLbl);
    }
  }

  function openPosQrExpandModal() {
    const info = buildPosUpiUri();
    if (!info.upiId || !info.uri) {
      showToast('Set SHOP_UPI_ID in .env to show live UPI QR', true);
      return;
    }
    const appLbl = UPI_METHOD_NAMES[selectedOnlineMethod] || 'UPI App';
    populatePosQrModal(info, appLbl);
    openModal('modal-pos-upi-qr');
  }

  let tableNoteUserEdited = false;
  let lastAutoTableNote = '';

  function syncAutoTableNote(forceReset = false) {
    const tableEl = document.getElementById('tray-table-note');
    if (!tableEl) return;
    const nextNum = state && state.stats ? Number(state.stats.next_order_number || 0) : 0;
    const autoVal = nextNum > 0 ? `Order #${nextNum}` : '';
    if (forceReset) {
      tableNoteUserEdited = false;
    }
    const cur = tableEl.value;
    if (!tableNoteUserEdited && (forceReset || cur === '' || cur === lastAutoTableNote) && autoVal) {
      tableEl.value = autoVal;
    }
    lastAutoTableNote = autoVal;
  }

  function renderTray() {
    document.getElementById('tray-order-badge').textContent = `Order #${state.stats.next_order_number}`;
    document.querySelectorAll('.order-type-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.type === ui.orderType);
    });
    syncAutoTableNote();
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
      renderPosUpiQr();
      return;
    }

    let subtotal = 0;
    container.innerHTML = ui.tray
      .map((t, idx) => {
        const v = state.varieties.find((x) => x.id === t.variety_id);
        const lineTotal = v.selling_price * t.quantity;
        subtotal += lineTotal;
        const spice = String(t.spice_level || 'Medium').trim() || 'Medium';
        const cNote = String(t.custom_note || '').trim();
        const isCustom = Boolean(cNote) || spice !== 'Medium';
        const extraLbl = cNote ? `${spice} • ${cNote}` : spice;
        return `
          <div class="tray-item-row" data-idx="${idx}">
            <div class="tray-item-top">
              <div>
                <div class="tray-item-name">${escapeHtml(v.name)}</div>
                <div class="tray-item-unit">₹${v.selling_price} each • <span class="${isCustom ? 'tray-custom-text' : ''}">${escapeHtml(extraLbl)}</span></div>
              </div>
              <div class="tray-item-controls">
                <button type="button" class="qty-btn js-tray-dec" data-idx="${idx}" data-id="${v.id}">−</button>
                <span class="tray-qty-val">${t.quantity}</span>
                <button type="button" class="qty-btn js-tray-inc" data-idx="${idx}" data-id="${v.id}">+</button>
                <span class="tray-line-price">₹${lineTotal}</span>
              </div>
            </div>
            <button type="button" class="btn-tray-customize js-tray-customize ${isCustom ? 'is-custom' : ''}" data-idx="${idx}">
              ✎ ${isCustom ? 'Customized • Edit' : 'Customize Your Frankie'}
            </button>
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
    renderPosUpiQr();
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

    document.querySelectorAll('#dash-cap-pills .dash-cap-pill').forEach((b) => {
      b.classList.toggle('active', b.dataset.dish === ui.dashCapDishGroup);
    });
    const capItems = state.varieties.filter((v) => matchesDishGroup(v.category, ui.dashCapDishGroup));
    const unitForCap = (cat) => {
      if (cat === 'Quesadillas') return 'quesadillas';
      if (cat === 'Fries') return 'fries';
      if (cat === 'Burgers') return 'burgers';
      return 'frankies';
    };
    document.getElementById('dash-capacity-list').innerHTML = capItems.length
      ? capItems
          .map((v) => {
            const pct = Math.min(100, Math.max(v.can_make > 0 ? 4 : 0, (v.can_make / 140) * 100));
            const cls = v.can_make <= 0 ? 'out' : v.can_make <= 5 ? 'low' : '';
            return `
          <div>
            <div class="capacity-row-head">
              <span>${escapeHtml(v.name)}</span>
              <span class="capacity-val ${cls}">${v.can_make} ${unitForCap(v.category)} possible</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill ${cls}" style="width: ${pct.toFixed(1)}%"></div>
            </div>
          </div>
        `;
          })
          .join('')
      : `<div style="color:#94a3b8;padding:16px 0;font-size:13px;">No items in this category yet.</div>`;

    const fbAvgEl = document.getElementById('dash-feedback-avg');
    const fbListEl = document.getElementById('dash-feedback-list');
    if (fbListEl) {
      const feedbacks = (state && state.feedbacks) || [];
      const fbStats = (state && state.feedback_stats) || {};
      if (fbAvgEl) {
        fbAvgEl.classList.toggle('hidden', !feedbacks.length);
        if (feedbacks.length) {
          fbAvgEl.textContent = `${Number(fbStats.avg_rating || 0).toFixed(1)} ★ (${fbStats.total || feedbacks.length})`;
        }
      }
      if (!feedbacks.length) {
        fbListEl.innerHTML = `<div class="fb-empty-state" style="padding:18px;">No customer reviews synced yet. Reviews submitted on the Customer App will appear here automatically.</div>`;
      } else {
        fbListEl.innerHTML = `<div class="fb-dash-grid">${feedbacks
          .slice(0, 3)
          .map(
            (fb) => `
            <div class="fb-review-card">
              <div class="fb-review-top">
                <span class="fb-review-name">${escapeHtml(fb.customer_name || 'Customer')}</span>
                <span class="fb-review-stars">${'★'.repeat(fb.rating)}${'☆'.repeat(5 - fb.rating)}</span>
              </div>
              <div class="fb-review-meta" style="margin-top:4px;">
                <span>${escapeHtml(fb.date_label || '')}</span>
                ${fb.order_number ? `<button type="button" class="report-order-btn js-track-order" data-order="${fb.order_number}" data-from="dashboard">#${fb.order_number}</button>` : ''}
              </div>
              <div class="fb-review-comment">${escapeHtml(fb.comment || 'Rated via Customer App')}</div>
            </div>
          `
          )
          .join('')}</div>`;
      }
    }
  }

  function renderFeedbacks() {
    const listEl = document.getElementById('feedback-list');
    if (!listEl || !state) return;

    const feedbacks = state.feedbacks || [];
    const fbStats = state.feedback_stats || {
      total: feedbacks.length,
      avg_rating: 0,
      five_star_count: 0,
      low_rating_count: 0,
    };

    const avgEl = document.getElementById('fb-kpi-avg');
    const totEl = document.getElementById('fb-kpi-total');
    const fiveEl = document.getElementById('fb-kpi-five');
    const lowEl = document.getElementById('fb-kpi-low');
    if (avgEl) avgEl.textContent = `${Number(fbStats.avg_rating || 0).toFixed(1)} ★`;
    if (totEl) totEl.textContent = fbStats.total || 0;
    if (fiveEl) fiveEl.textContent = fbStats.five_star_count || 0;
    if (lowEl) lowEl.textContent = fbStats.low_rating_count || 0;

    document.querySelectorAll('#fb-rating-pills .filter-pill').forEach((p) => {
      p.classList.toggle('active', p.dataset.rating === ui.fbRatingFilter);
    });

    const q = (ui.fbSearch || '').trim().toLowerCase();
    const filtered = feedbacks.filter((fb) => {
      const r = Number(fb.rating || 5);
      if (ui.fbRatingFilter === '5' && r !== 5) return false;
      if (ui.fbRatingFilter === '4' && r !== 4) return false;
      if (ui.fbRatingFilter === 'low' && r > 3) return false;
      if (!q) return true;
      const hay = `${fb.customer_name || ''} ${fb.customer_phone || ''} ${fb.comment || ''} #${fb.order_number || ''}`.toLowerCase();
      return hay.includes(q);
    });

    if (!filtered.length) {
      listEl.innerHTML = feedbacks.length
        ? `<div class="fb-empty-state">No feedback matches your search or rating filter.</div>`
        : `<div class="fb-empty-state">No customer feedback yet. When a customer submits a rating in Account → Your Feedback on the Customer App, it syncs directly here!</div>`;
      return;
    }

    listEl.innerHTML = filtered
      .map(
        (fb) => `
        <div class="fb-review-card" data-fb-id="${fb.id}">
          <div class="fb-review-top">
            <div class="fb-review-who">
              <span class="fb-review-name">${escapeHtml(fb.customer_name || 'Customer')}</span>
              ${fb.customer_phone ? `<span class="pos-source-pill">${escapeHtml(fb.customer_phone)}</span>` : ''}
              <span class="online-source-pill">📱 ${escapeHtml(fb.source || 'Customer App')}</span>
              ${fb.order_number ? `<button type="button" class="report-order-btn js-track-order" data-order="${fb.order_number}" data-from="feedback">Token #${fb.order_number}</button>` : ''}
            </div>
            <span class="fb-review-stars" aria-label="${fb.rating} out of 5 stars">${'★'.repeat(fb.rating)}${'☆'.repeat(5 - fb.rating)} (${fb.rating}/5)</span>
          </div>
          <div class="fb-review-comment">${escapeHtml(fb.comment || 'Great Frankie & fast service!')}</div>
          <div class="fb-review-meta" style="margin-top:8px;">
            <span>🕒 ${escapeHtml(fb.date_label || '')}</span>
            ${fb.customer_email ? `<span>• ${escapeHtml(fb.customer_email)}</span>` : ''}
          </div>
        </div>
      `
      )
      .join('');
  }

  function renderVarieties() {
    const s = state.stats;
    document.getElementById('var-total-value').textContent = `₹${s.total_stock_value}`;
    document.getElementById('var-below-target').textContent = `${s.below_target_count} items (Est ₹${s.below_target_est_cost})`;
    document.getElementById('var-wastage-loss').textContent = `₹${s.wastage_loss}`;

    const varTitleMap = {
      All: 'Menu Varieties & Pricing',
      Frankie: 'Frankie Varieties & Menu',
      'Jain Frankie': 'Jain Frankie Varieties & Menu',
      Quesadillas: 'Quesadillas Varieties & Menu',
      Fries: 'Fries Varieties & Menu',
      Burgers: 'Burgers Varieties & Menu',
    };
    const varTitleEl = document.getElementById('var-page-title');
    if (varTitleEl) varTitleEl.textContent = varTitleMap[ui.varDishGroup] || varTitleMap.All;
    document.querySelectorAll('#var-dish-pills .dish-group-pill').forEach((b) => {
      b.classList.toggle('active', b.dataset.dish === ui.varDishGroup);
    });
    const addVarBtn = document.getElementById('btn-add-variety');
    if (addVarBtn) {
      addVarBtn.textContent =
        ui.varDishGroup === 'Quesadillas'
          ? '+ Add New Quesadilla'
          : ui.varDishGroup === 'Fries'
          ? '+ Add New Fries'
          : ui.varDishGroup === 'Burgers'
          ? '+ Add New Burger'
          : ui.varDishGroup === 'Jain Frankie'
          ? '+ Add Jain Frankie'
          : '+ Add New Item';
    }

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
      const dishOk = matchesDishGroup(v.category, ui.varDishGroup);
      const catOk = ui.varCat === 'All' || v.category === ui.varCat;
      const textOk =
        !q ||
        v.name.toLowerCase().includes(q) ||
        v.ingredients_summary.toLowerCase().includes(q) ||
        v.category.toLowerCase().includes(q);
      return dishOk && catOk && textOk;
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
          : `<span>${escapeHtml(v.category || 'Item')}</span>`;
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

    const invTitleMap = {
      All: 'Raw Material & Stock Inventory',
      Frankie: 'Frankie Stock Inventory',
      Quesadillas: 'Quesadillas Stock Inventory',
      Burgers: 'Burgers Stock Inventory',
      Fries: 'Fries Stock Inventory',
    };
    const invTitleEl = document.getElementById('inv-page-title');
    if (invTitleEl) invTitleEl.textContent = invTitleMap[ui.invDishGroup] || invTitleMap.All;
    document.querySelectorAll('#inv-dish-pills .dish-group-pill').forEach((b) => {
      b.classList.toggle('active', b.dataset.dish === ui.invDishGroup);
    });

    const dishIngs = state.ingredients.filter(
      (i) => ui.invDishGroup === 'All' || (i.dish_groups || []).includes(ui.invDishGroup)
    );
    const catSelect = document.getElementById('inv-cat-select');
    const cats = ['All', ...new Set(dishIngs.map((i) => i.category))];
    if (!cats.includes(ui.invCat)) ui.invCat = 'All';
    catSelect.innerHTML = cats
      .map(
        (c) => `<option value="${escapeHtml(c)}" ${ui.invCat === c ? 'selected' : ''}>${c === 'All' ? 'All Categories' : escapeHtml(c)}</option>`
      )
      .join('');

    const q = ui.invSearch.trim().toLowerCase();
    const list = dishIngs.filter((i) => {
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
    document.querySelectorAll('#bom-dish-pills .dish-group-pill').forEach((b) => {
      b.classList.toggle('active', b.dataset.dish === ui.bomDishGroup);
    });

    const filteredBomItems = state.varieties.filter((v) => matchesDishGroup(v.category, ui.bomDishGroup));
    if (!filteredBomItems.length) {
      document.getElementById('bom-variety-list').innerHTML = '';
      document.getElementById('bom-editor-card').innerHTML = '<p style="color:#94a3b8;padding:18px;">No menu items in this category yet.</p>';
      return;
    }

    if (!ui.selectedBomId || !filteredBomItems.some((v) => v.id === ui.selectedBomId)) {
      const classicVeg = filteredBomItems.find((v) => v.name === 'Classic Veg Aloo Frankie' || v.name === 'Classic Veg Frankie');
      ui.selectedBomId = classicVeg ? classicVeg.id : filteredBomItems[0].id;
    }

    document.getElementById('bom-variety-list').innerHTML = filteredBomItems
      .map((v) => {
        const active = v.id === ui.selectedBomId ? 'active' : '';
        return `
          <button type="button" class="bom-select-card ${active} js-bom-select" data-id="${v.id}">
            <div>
              <div class="bom-card-name">${escapeHtml(v.name)}</div>
              <div class="bom-card-meta">${escapeHtml(v.category)} • ₹${v.selling_price} • Cost ₹${fmtCost(v.recipe_cost)}</div>
            </div>
            <span class="bom-chevron">›</span>
          </button>
        `;
      })
      .join('');

    const selected = filteredBomItems.find((v) => v.id === ui.selectedBomId) || filteredBomItems[0];
    const usedIds = new Set(selected.ingredients.map((r) => r.ingredient_id));
    const availableIngs = state.ingredients.filter((i) => !usedIds.has(i.id));
    const bomChoices = availableIngs.length ? availableIngs : state.ingredients;
    const defaultAddQty = bomChoices.length ? defaultBomQtyForUnit(bomChoices[0].unit) : 20;
    const dropdownOpts = bomChoices
      .map((i) => `<option value="${i.id}" data-unit="${escapeHtml(i.unit)}">${escapeHtml(i.name)} (${escapeHtml(i.unit)})</option>`)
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
              <input type="number" step="any" min="0.0001" class="bom-qty-input js-bom-qty-input" data-ing="${r.ingredient_id}" data-orig="${fmtNum(r.quantity)}" value="${fmtNum(r.quantity)}" />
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

    const servingUnitUpper =
      selected.category === 'Quesadillas'
        ? 'QUESADILLA'
        : selected.category === 'Fries'
        ? 'FRIES ORDER'
        : selected.category === 'Burgers'
        ? 'BURGER'
        : 'FRANKIE';

    document.getElementById('bom-editor-card').innerHTML = `
      <div class="bom-editor-top">
        <div>
          <div class="eyebrow-text">RECIPE FORMULA (PER 1 ${servingUnitUpper})</div>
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

      <div class="bom-section-label">INGREDIENTS DEDUCTED PER 1 ${servingUnitUpper} SOLD</div>
      <div class="bom-ingredients-stack">${rowsHtml}</div>

      <div class="bom-add-bar">
        <select id="bom-add-select" class="bom-add-select">${dropdownOpts}</select>
        <div class="bom-add-controls">
          <input type="number" step="any" min="0.0001" id="bom-add-qty" class="bom-add-qty" value="${defaultAddQty}" placeholder="Qty" />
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
        const cancelBtn = o.status === 'Cancelled'
          ? `<span style="color:#94a3b8;font-size:11.5px;">Cancelled</span>`
          : renderAdminCancelBtn(o.order_number, 'link-action-crimson', 'Cancel Order', o.status);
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
                  ${cancelBtn}
                </div>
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
        const logOrder = lg.order_number
          ? state.orders.find((x) => Number(x.order_number) === Number(lg.order_number))
          : null;
        const canCancelLog = Boolean(logOrder && logOrder.status !== 'Cancelled');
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
              <div class="log-bottom-actions">
                <button type="button" class="btn-track-order-pill js-track-order" data-order="${lg.order_number}" data-from="logs">Track Order →</button>
                ${canCancelLog ? renderAdminCancelBtn(lg.order_number, 'btn-cancel-order-pill', 'Cancel Order', logOrder.status) : ''}
              </div>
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
                ${r.status !== 'Cancelled' ? renderAdminCancelBtn(r.order_number, 'link-action-crimson', 'Cancel Order', r.status) : ''}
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
            <div class="tracker-footer-right">
              ${renderAdminCancelBtn(order.order_number, 'btn-cancel-soft', 'Cancel Order', order.status)}
              <button type="button" class="btn-primary js-tracker-set-step" data-order="${order.order_number}" data-step="${curStep + 1}" ${curStep >= 5 ? 'disabled' : ''}>
                ${nextBtnText}
              </button>
            </div>
          </div>
        `}
      </div>
    `;
  }

    /* ==================== RECEIPT MODAL ==================== */
  const RECEIPT_LOGO_SVG = `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M12 2c.5 3.2-1.5 5.2-3 7-1.2 1.5-2 3-2 4.8A5 5 0 0 0 12 19a5 5 0 0 0 5-5.2c0-2.5-1.5-4.3-2.5-5.8-.5 1.3-1.4 2-2.2 2.2.4-2.1.3-4.8-.3-8.2Z" fill="#ffffff" stroke="none"/>
      <path d="M12 19a2.5 2.5 0 0 1-2.5-2.5c0-1.4 1-2.4 2.5-3.8 1.5 1.4 2.5 2.4 2.5 3.8A2.5 2.5 0 0 1 12 19Z" fill="#EA580C" stroke="none"/>
    </svg>
  `;

  function showReceiptModal(order, options = {}) {
    const ordNum = Number(order && order.order_number ? order.order_number : 0);
    if (options && options.sendWhatsappOnDone && ordNum && !sentReceiptWhatsappOrderNums.has(ordNum)) {
      pendingReceiptWhatsappOrderNum = ordNum;
    } else {
      pendingReceiptWhatsappOrderNum = null;
    }
    document.getElementById('receipt-modal-title').textContent = `Order #${order.order_number} Receipt`;
    const customerText = (order.customer_note || '').trim() || 'Walk-in Counter Customer';
    const orderType = (order.order_type || 'Takeaway / Parcel').trim();
    const payMethod = (order.payment_method && order.payment_method !== 'Counter POS') ? order.payment_method : 'Counter Cash';
    const dateTimeParts = [order.order_date, order.time_label].filter(Boolean).join(' • ');

    const linesHtml = (order.items || [])
      .map((it) => {
        const spice = String(it.spice_level || 'Medium').trim() || 'Medium';
        const note = String(it.custom_note || '').trim();
        const isCustom = Boolean(note) || spice !== 'Medium';
        const extra = note ? `${spice} • ${note}` : (spice !== 'Medium' ? spice : 'Standard (Medium)');
        return `
        <div class="receipt-line">
          <span class="receipt-line-left">
            <div class="receipt-item-title">${it.quantity}× ${escapeHtml(it.frankie_name)}</div>
            <div class="receipt-extra-note ${isCustom ? 'is-custom' : ''}">${it.quantity} × ₹${it.unit_price} • ${escapeHtml(extra)}</div>
          </span>
          <strong class="receipt-line-amt">₹${it.line_total}</strong>
        </div>
      `;
      })
      .join('');

    const customLines = (order.items || [])
      .map((it) => {
        const spice = String(it.spice_level || 'Medium').trim() || 'Medium';
        const note = String(it.custom_note || '').trim();
        if (!note && spice === 'Medium') return '';
        const text = note ? `${spice} • ${note}` : spice;
        return `<div class="receipt-custom-line"><strong>${it.quantity}× ${escapeHtml(it.frankie_name)}:</strong> ${escapeHtml(text)}</div>`;
      })
      .filter(Boolean);
    const customFallback = !customLines.length && (order.customizations_summary || '').trim()
      ? [`<div class="receipt-custom-line">${escapeHtml(order.customizations_summary)}</div>`]
      : customLines;
    const customBoxHtml = customFallback.length
      ? `
        <div class="receipt-custom-box" id="receipt-customizations-box">
          <div class="receipt-custom-title">Customizations</div>
          ${customFallback.join('')}
        </div>
      `
      : '';

    document.getElementById('receipt-paper').innerHTML = `
      <div class="receipt-top-wrap">
        <div class="receipt-header-brand">
          <div class="receipt-logo-badge" aria-hidden="true">${RECEIPT_LOGO_SVG}</div>
          <div class="receipt-brand-copy">
            <div class="receipt-brand">FRANKIE STATION</div>
            <div class="receipt-tagline">Pure Veg &amp; Cheese Kitchen • Official Receipt</div>
          </div>
        </div>

        <div class="receipt-token-strip">
          <span class="receipt-token-pill">Token #${order.order_number}</span>
          <span class="receipt-type-tag">${escapeHtml(orderType)}</span>
        </div>

        <div class="receipt-details-card" id="receipt-customer-details">
          <div class="receipt-detail-row">
            <span class="receipt-detail-lbl">Customer</span>
            <span class="receipt-detail-val">${escapeHtml(customerText)}</span>
          </div>
          <div class="receipt-detail-row">
            <span class="receipt-detail-lbl">Order Type</span>
            <span class="receipt-detail-val">${escapeHtml(orderType)}</span>
          </div>
          <div class="receipt-detail-row">
            <span class="receipt-detail-lbl">Payment</span>
            <span class="receipt-detail-val">${escapeHtml(payMethod)}</span>
          </div>
          ${dateTimeParts ? `
            <div class="receipt-detail-row">
              <span class="receipt-detail-lbl">Date &amp; Time</span>
              <span class="receipt-detail-val">${escapeHtml(dateTimeParts)}</span>
            </div>
          ` : ''}
        </div>

        <div class="receipt-items-box">
          <div class="receipt-items-head">
            <span>ITEM DETAILS</span>
            <span>AMOUNT</span>
          </div>
          ${linesHtml}
        </div>

        ${customBoxHtml}
      </div>

      <div class="receipt-summary-bottom">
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
        <div class="receipt-print-footer">Thank you for visiting Frankie Station • 100% Pure Veg Kitchen</div>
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
      document.getElementById('modal-variety-title').textContent = 'Edit Menu Item';
      document.getElementById('vf-id').value = v.id;
      document.getElementById('vf-name').value = v.name;
      document.getElementById('vf-category').value = v.category;
      document.getElementById('vf-price').value = v.selling_price;
      document.getElementById('vf-img-url').value = v.image_url && !v.image_url.startsWith('/media/') ? v.image_url : '';
      ui.modalSelectedIngIds = v.ingredients.map((r) => r.ingredient_id);
      updateVarietyImagePreview(v.image_url);
    } else {
      const presetCat = ['Jain Frankie', 'Quesadillas', 'Fries', 'Burgers'].includes(ui.varDishGroup)
        ? ui.varDishGroup
        : 'Veg';
      const titleLabel =
        presetCat === 'Quesadillas'
          ? 'Add New Quesadilla'
          : presetCat === 'Fries'
          ? 'Add New Fries'
          : presetCat === 'Burgers'
          ? 'Add New Burger'
          : presetCat === 'Jain Frankie'
          ? 'Add Jain Frankie'
          : 'Add New Menu Item';
      document.getElementById('modal-variety-title').textContent = titleLabel;
      document.getElementById('vf-id').value = '';
      document.getElementById('vf-name').value = '';
      document.getElementById('vf-category').value = presetCat;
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
      const fallbackAdd = (ing.unit === 'kg' || ing.unit === 'L') ? 1 : 50;
      qtyInput.value = fmtNum(ing.shortfall > 0 ? ing.shortfall : fallbackAdd);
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
    const dashViewFbBtn = document.getElementById('btn-dash-view-feedback');
    if (dashViewFbBtn) {
      dashViewFbBtn.addEventListener('click', () => switchTab('feedback'));
    }

    const fbSearchEl = document.getElementById('fb-search');
    if (fbSearchEl) {
      fbSearchEl.addEventListener('input', (e) => {
        ui.fbSearch = e.target.value || '';
        renderFeedbacks();
      });
    }
    const fbPillsEl = document.getElementById('fb-rating-pills');
    if (fbPillsEl) {
      fbPillsEl.addEventListener('click', (e) => {
        const pill = e.target.closest('.filter-pill');
        if (!pill) return;
        ui.fbRatingFilter = pill.dataset.rating || 'all';
        renderFeedbacks();
      });
    }
    const fbSyncNowBtn = document.getElementById('btn-feedback-sync-now');
    if (fbSyncNowBtn) {
      fbSyncNowBtn.addEventListener('click', () => {
        runCloudSyncNow(fbSyncNowBtn, 'Customer feedback synced!');
      });
    }

    // Back from Live Order Tracker
    document.getElementById('btn-tracker-back').addEventListener('click', () => {
      switchTab(ui.previousTab && ui.previousTab !== 'tracker' ? ui.previousTab : 'logs');
    });

    // Shared search suggestions controller for POS & Orders, Frankie Varieties, and Stock Inventory
    function setupSearchAutocomplete({ wrapId, inputId, dropdownId, clearBtnId, renderDropdown, onInput, onSelect, onQuickAdd }) {
      const inputEl = document.getElementById(inputId);
      const ddEl = document.getElementById(dropdownId);
      const clearEl = document.getElementById(clearBtnId);

      function openDd() {
        renderDropdown();
        if (ddEl) ddEl.classList.remove('hidden');
      }

      if (inputEl) {
        inputEl.addEventListener('focus', openDd);
        inputEl.addEventListener('click', openDd);
        inputEl.addEventListener('input', (e) => {
          onInput(e.target.value);
          openDd();
        });
        inputEl.addEventListener('keydown', (e) => {
          if (e.key === 'Escape' && ddEl) {
            ddEl.classList.add('hidden');
            inputEl.blur();
          }
        });
      }

      if (clearEl) {
        clearEl.addEventListener('click', () => {
          if (inputEl) inputEl.value = '';
          onInput('');
          openDd();
          if (inputEl) inputEl.focus();
        });
      }

      if (ddEl) {
        ddEl.addEventListener('click', (e) => {
          if (onQuickAdd) {
            const quickAdd = e.target.closest('.js-search-quick-add');
            if (quickAdd) {
              e.stopPropagation();
              onQuickAdd(Number(quickAdd.dataset.id));
              return;
            }
          }
          const opt = e.target.closest('.pos-search-opt');
          if (opt) {
            const pickedName = opt.dataset.name || '';
            if (inputEl) inputEl.value = pickedName;
            ddEl.classList.add('hidden');
            onSelect(pickedName, Number(opt.dataset.id));
          }
        });
      }

      document.addEventListener('click', (e) => {
        if (ddEl && !e.target.closest(`#${wrapId}`)) {
          ddEl.classList.add('hidden');
        }
      });
    }

    setupSearchAutocomplete({
      wrapId: 'pos-search-box-wrap',
      inputId: 'pos-search',
      dropdownId: 'pos-search-dropdown',
      clearBtnId: 'btn-pos-search-clear',
      renderDropdown: renderPosSearchDropdown,
      onInput: (val) => {
        ui.posSearch = val;
        ui.posPage = 1;
        renderPosView();
      },
      onSelect: (name) => {
        ui.posSearch = name;
        ui.posCat = 'All';
        ui.posPage = 1;
        document.querySelectorAll('#pos-category-pills .filter-pill').forEach((p) => p.classList.toggle('active', p.dataset.cat === 'All'));
        renderPosView();
      },
      onQuickAdd: (id) => addToTray(id),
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
    const orderTypeToggleEl = document.querySelector('.order-type-toggle');
    if (orderTypeToggleEl) {
      orderTypeToggleEl.addEventListener('click', (e) => {
        const btn = e.target.closest('.order-type-btn');
        if (!btn) return;
        ui.orderType = btn.dataset.type || 'Takeaway / Parcel';
        document.querySelectorAll('.order-type-btn').forEach((b) => {
          b.classList.toggle('active', b === btn);
        });
      });
    }

    const trayPayPills = document.getElementById('tray-payment-pills');
    const trayOnlinePanel = document.getElementById('tray-online-apps-panel');

    const expandQrBtn = document.getElementById('btn-expand-upi-qr');
    const inlineQrBox = document.getElementById('tray-upi-qr-svg');
    if (expandQrBtn) expandQrBtn.addEventListener('click', openPosQrExpandModal);
    if (inlineQrBox) {
      inlineQrBox.addEventListener('click', openPosQrExpandModal);
      inlineQrBox.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          openPosQrExpandModal();
        }
      });
    }

    function setPosPaymentPicker(category, appMethod = '') {
      const isOnline = category === 'online';
      if (isOnline && appMethod) {
        selectedOnlineMethod = appMethod;
      }
      ui.posPaymentMethod = isOnline ? selectedOnlineMethod : 'Cash on Delivery';

      if (trayPayPills) {
        trayPayPills.querySelectorAll('.tray-pay-pill').forEach((b) => {
          b.classList.toggle('active', b.dataset.posPayCat === (isOnline ? 'online' : 'cod'));
        });
      }
      if (trayOnlinePanel) {
        trayOnlinePanel.classList.toggle('hidden', !isOnline);
        trayOnlinePanel.querySelectorAll('.tray-app-pill').forEach((b) => {
          b.classList.toggle('active', isOnline && b.dataset.posAppMethod === selectedOnlineMethod);
        });
        if (isOnline) renderPosUpiQr();
      }
    }

    function clearTrayInputs() {
      const nEl = document.getElementById('tray-customer-note');
      const pEl = document.getElementById('tray-customer-phone');
      const tEl = document.getElementById('tray-table-note');
      if (nEl) nEl.value = '';
      if (pEl) pEl.value = '';
      tableNoteUserEdited = false;
      lastAutoTableNote = '';
      if (tEl) tEl.value = '';
      syncAutoTableNote(true);
    }

    const trayTableNoteEl = document.getElementById('tray-table-note');
    if (trayTableNoteEl) {
      trayTableNoteEl.addEventListener('input', () => {
        tableNoteUserEdited = true;
      });
    }

    document.getElementById('btn-clear-tray').addEventListener('click', () => {
      ui.tray = [];
      setPosPaymentPicker('cod');
      clearTrayInputs();
      renderTray();
    });

    if (trayPayPills) {
      trayPayPills.addEventListener('click', (e) => {
        const pill = e.target.closest('.tray-pay-pill');
        if (!pill) return;
        setPosPaymentPicker(pill.dataset.posPayCat || 'cod');
      });
    }
    if (trayOnlinePanel) {
      trayOnlinePanel.addEventListener('click', (e) => {
        const appBtn = e.target.closest('.tray-app-pill');
        if (!appBtn) return;
        setPosPaymentPicker('online', appBtn.dataset.posAppMethod || 'UPI (GPay)');
        openPosQrExpandModal();
      });
    }

    // POS Tray Customization Modal
    let activeCustTrayIdx = null;
    let activeCustSpice = 'Medium';

    function syncPosPrefChipsState(noteVal) {
      const lower = String(noteVal || '').toLowerCase();
      document.querySelectorAll('#pos-cust-pref-chips .pos-pref-chip').forEach((chip) => {
        const pref = (chip.dataset.pref || '').replace(/^\+\s*/, '').trim().toLowerCase();
        chip.classList.toggle('active', Boolean(pref) && lower.includes(pref));
      });
    }

    function openPosTrayCustomizeModal(idx) {
      const item = ui.tray[idx];
      if (!item) return;
      const v = state.varieties.find((x) => x.id === item.variety_id);
      activeCustTrayIdx = idx;
      activeCustSpice = item.spice_level || 'Medium';

      const nameEl = document.getElementById('pos-cust-item-name');
      if (nameEl) nameEl.textContent = v ? `${v.name} (₹${v.selling_price})` : 'Frankie Item';

      document.querySelectorAll('#pos-cust-spice-pills .pos-spice-pill').forEach((b) => {
        b.classList.toggle('active', b.dataset.spice === activeCustSpice);
      });
      const noteInput = document.getElementById('pos-cust-note');
      if (noteInput) {
        noteInput.value = item.custom_note || '';
        syncPosPrefChipsState(noteInput.value);
      }
      openModal('modal-tray-customize');
    }

    const spicePillsEl = document.getElementById('pos-cust-spice-pills');
    if (spicePillsEl) {
      spicePillsEl.addEventListener('click', (e) => {
        const pill = e.target.closest('.pos-spice-pill');
        if (!pill) return;
        activeCustSpice = pill.dataset.spice || 'Medium';
        spicePillsEl.querySelectorAll('.pos-spice-pill').forEach((b) => b.classList.toggle('active', b === pill));
      });
    }

    const prefChipsEl = document.getElementById('pos-cust-pref-chips');
    if (prefChipsEl) {
      prefChipsEl.addEventListener('click', (e) => {
        const chip = e.target.closest('.pos-pref-chip');
        if (!chip) return;
        const noteInput = document.getElementById('pos-cust-note');
        if (!noteInput) return;
        const prefText = (chip.dataset.pref || '').replace(/^\+\s*/, '').trim();
        const parts = noteInput.value
          .split(',')
          .map((x) => x.trim())
          .filter(Boolean);
        const existingIdx = parts.findIndex((p) => p.toLowerCase() === prefText.toLowerCase());
        if (existingIdx >= 0) {
          parts.splice(existingIdx, 1);
        } else {
          parts.push(prefText);
        }
        noteInput.value = parts.join(', ');
        syncPosPrefChipsState(noteInput.value);
      });
    }

    const custNoteEl = document.getElementById('pos-cust-note');
    if (custNoteEl) {
      custNoteEl.addEventListener('input', () => syncPosPrefChipsState(custNoteEl.value));
    }

    const posCustomizeForm = document.getElementById('form-pos-customize');
    if (posCustomizeForm) {
      posCustomizeForm.addEventListener('submit', (e) => {
        e.preventDefault();
        if (activeCustTrayIdx === null || !ui.tray[activeCustTrayIdx]) return;
        const cur = ui.tray[activeCustTrayIdx];
        const nextSpice = activeCustSpice || 'Medium';
        const nextNote = (document.getElementById('pos-cust-note').value || '').trim();
        const dupIdx = ui.tray.findIndex(
          (t, i) =>
            i !== activeCustTrayIdx &&
            t.variety_id === cur.variety_id &&
            (t.spice_level || 'Medium') === nextSpice &&
            (t.custom_note || '').trim() === nextNote
        );
        if (dupIdx >= 0) {
          ui.tray[dupIdx].quantity += cur.quantity;
          ui.tray.splice(activeCustTrayIdx, 1);
        } else {
          cur.spice_level = nextSpice;
          cur.custom_note = nextNote;
        }
        activeCustTrayIdx = null;
        closeModal('modal-tray-customize');
        renderTray();
        showToast('Frankie customization updated');
      });
    }

    // Place Order
    document.getElementById('btn-place-order').addEventListener('click', async () => {
      if (!ui.tray.length) return;
      const nameEl = document.getElementById('tray-customer-note');
      const nameVal = (nameEl ? nameEl.value : '').trim();
      if (!nameVal) {
        showToast('Please enter the customer name!', true);
        if (nameEl) nameEl.focus();
        return;
      }
      const phoneEl = document.getElementById('tray-customer-phone');
      const phoneVal = (phoneEl ? phoneEl.value : '').trim();
      const phoneDigits = phoneVal.replace(/\D+/g, '');
      if (phoneDigits.length < 10) {
        showToast('Please enter a valid 10-digit phone number!', true);
        if (phoneEl) phoneEl.focus();
        return;
      }
      const tableEl = document.getElementById('tray-table-note');
      const tableVal = (tableEl ? tableEl.value : '').trim();
      if (!tableVal) {
        showToast('Please enter the table or pickup number!', true);
        if (tableEl) tableEl.focus();
        return;
      }
      const combinedNote = [nameVal, phoneVal, tableVal].filter(Boolean).join(' • ');

      stateMutationSeq += 1;
      try {
        const data = await apiPost('/api/orders/place/', {
          items: ui.tray,
          order_type: ui.orderType,
          customer_note: combinedNote,
          payment_method: ui.posPaymentMethod || 'Cash on Delivery',
        });
        if (data && data.order && data.order.order_number) {
          locallyPlacedOrderNums.add(Number(data.order.order_number));
        }
        ui.tray = [];
        setPosPaymentPicker('cod');
        clearTrayInputs();
        rememberKnownOrders(data.state);
        state = data.state;
        renderAll();
        showReceiptModal(data.order, { sendWhatsappOnDone: true });
        showToast(`Order #${data.order.order_number} placed & stock deducted!`);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Varieties Search Dropdown (NO + Add button), Category Dropdown & Pills
    setupSearchAutocomplete({
      wrapId: 'var-search-box-wrap',
      inputId: 'var-search',
      dropdownId: 'var-search-dropdown',
      clearBtnId: 'btn-var-search-clear',
      renderDropdown: renderVarietiesSearchDropdown,
      onInput: (val) => {
        ui.varSearch = val;
        renderVarieties();
      },
      onSelect: (name) => {
        ui.varSearch = name;
        ui.varCat = 'All';
        renderVarieties();
      },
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

    // Varieties Dish-Group Filter Buttons (Frankies, Jain, Quesadillas, Fries, Burgers)
    const varDishPills = document.getElementById('var-dish-pills');
    if (varDishPills) {
      varDishPills.addEventListener('click', (e) => {
        const pill = e.target.closest('.dish-group-pill');
        if (!pill) return;
        ui.varDishGroup = pill.dataset.dish || 'All';
        ui.varCat = 'All';
        renderVarieties();
      });
    }

    // Inventory Dish-Group Filter Buttons (All Stock, Frankie, Quesadillas, Burgers, Fries)
    const invDishPills = document.getElementById('inv-dish-pills');
    if (invDishPills) {
      invDishPills.addEventListener('click', (e) => {
        const pill = e.target.closest('.dish-group-pill');
        if (!pill) return;
        ui.invDishGroup = pill.dataset.dish || 'All';
        ui.invCat = 'All';
        renderInventory();
      });
    }

    // Dashboard Live Menu Capacity Filter Buttons
    const dashCapPills = document.getElementById('dash-cap-pills');
    if (dashCapPills) {
      dashCapPills.addEventListener('click', (e) => {
        const pill = e.target.closest('.dash-cap-pill');
        if (!pill) return;
        ui.dashCapDishGroup = pill.dataset.dish || 'All';
        renderDashboard();
      });
    }

    // Recipes (BOM) Dish-Group Filter Buttons
    const bomDishPills = document.getElementById('bom-dish-pills');
    if (bomDishPills) {
      bomDishPills.addEventListener('click', (e) => {
        const pill = e.target.closest('.dish-group-pill');
        if (!pill) return;
        ui.bomDishGroup = pill.dataset.dish || 'All';
        renderBom();
      });
    }

    // Inventory Search Dropdown (NO + Add button), Category & Status Pills
    setupSearchAutocomplete({
      wrapId: 'inv-search-box-wrap',
      inputId: 'inv-search',
      dropdownId: 'inv-search-dropdown',
      clearBtnId: 'btn-inv-search-clear',
      renderDropdown: renderInventorySearchDropdown,
      onInput: (val) => {
        ui.invSearch = val;
        renderInventory();
      },
      onSelect: (name) => {
        ui.invSearch = name;
        ui.invCat = 'All';
        ui.invStatusFilter = 'All';
        document.querySelectorAll('#inv-status-pills .filter-pill').forEach((p) => p.classList.toggle('active', p.dataset.filter === 'All'));
        renderInventory();
      },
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
    const ingCatDefaults = {
      'Roti': { unit: 'pcs', current: '100', target: '120', min: '20', cost: '4.50' },
      'Tortilla & Breads': { unit: 'pcs', current: '100', target: '150', min: '25', cost: '6.00' },
      'Fries & Patties': { unit: 'pcs', current: '80', target: '120', min: '20', cost: '16.00' },
      'Sauces & Chutneys': { unit: 'kg', current: '2', target: '2.5', min: '0.3', cost: '240' },
      'Dairy & Cheese': { unit: 'g', current: '1000', target: '2000', min: '300', cost: '0.55' },
      'Fillings & Protein': { unit: 'g', current: '500', target: '1000', min: '100', cost: '0.50' },
      'Veggies & Produce': { unit: 'g', current: '500', target: '1000', min: '100', cost: '0.50' },
      'Spices & Butter': { unit: 'g', current: '500', target: '1000', min: '100', cost: '0.50' },
    };
    const ingFieldIds = ['ing-unit', 'ing-current', 'ing-target', 'ing-min', 'ing-cost'];
    ingFieldIds.forEach((fid) => {
      const fEl = document.getElementById(fid);
      if (fEl) {
        fEl.addEventListener('input', () => { fEl.dataset.dirty = '1'; });
        fEl.addEventListener('change', () => { fEl.dataset.dirty = '1'; });
      }
    });
    function applyIngCategoryDefaults(forceAll = false) {
      const catEl = document.getElementById('ing-category');
      if (!catEl) return;
      const spec = ingCatDefaults[catEl.value] || ingCatDefaults['Fillings & Protein'];
      const map = {
        'ing-unit': spec.unit,
        'ing-current': spec.current,
        'ing-target': spec.target,
        'ing-min': spec.min,
        'ing-cost': spec.cost,
      };
      Object.entries(map).forEach(([fid, val]) => {
        const fEl = document.getElementById(fid);
        if (fEl && (forceAll || !fEl.dataset.dirty)) {
          fEl.value = val;
        }
      });
    }
    const ingCatSelect = document.getElementById('ing-category');
    if (ingCatSelect) {
      ingCatSelect.addEventListener('change', () => applyIngCategoryDefaults(false));
    }

    document.getElementById('btn-add-ingredient').addEventListener('click', () => {
      document.getElementById('form-ingredient').reset();
      ingFieldIds.forEach((fid) => {
        const fEl = document.getElementById(fid);
        if (fEl) delete fEl.dataset.dirty;
      });
      applyIngCategoryDefaults(true);
      openModal('modal-ingredient');
    });
    document.getElementById('btn-open-restock-list').addEventListener('click', openRestockListModal);

    // Close Modal Buttons
    document.querySelectorAll('[data-close]').forEach((btn) => {
      btn.addEventListener('click', () => closeModal(btn.dataset.close));
    });

    // Print Receipt
    document.getElementById('btn-print-receipt').addEventListener('click', () => window.print());

    // Receipt Done -> send WhatsApp order-received message + Receipt PDF (no Track Order button)
    const btnReceiptDone = document.getElementById('btn-receipt-done');
    if (btnReceiptDone) {
      btnReceiptDone.addEventListener('click', async () => {
        const orderNum = pendingReceiptWhatsappOrderNum;
        pendingReceiptWhatsappOrderNum = null;
        closeModal('modal-receipt');
        if (!orderNum || sentReceiptWhatsappOrderNums.has(orderNum)) return;
        sentReceiptWhatsappOrderNums.add(orderNum);
        try {
          const res = await apiPost(`/api/orders/${orderNum}/send-receipt-whatsapp/`, {});
          const r = (res && res.result) || {};
          if (r.sent) {
            showToast(`Order #${orderNum} received message & Receipt PDF sent on WhatsApp!`);
          } else if (r.status === 'error') {
            showToast(`Receipt closed — WhatsApp error: ${r.detail || r.reason}`, true);
          } else if (r.reason === 'whatsapp_api_not_configured' && r.phone) {
            showToast('Receipt closed! Add Meta WhatsApp ID & Token in .env to auto-send Receipt PDF.', true);
          }
        } catch (err) {
          sentReceiptWhatsappOrderNums.delete(orderNum);
          showToast(err.message, true);
        }
      });
    }

    async function runCloudSyncNow(btnEl, okMsg = '') {
      if (!btnEl) return;
      const orig = btnEl.textContent;
      btnEl.disabled = true;
      btnEl.textContent = 'Syncing...';
      try {
        const prevSeq = stateMutationSeq;
        const data = await apiPost('/api/cloud/sync/', {});
        if (data && data.state && prevSeq === stateMutationSeq && inFlightTrackerUpdates === 0) {
          detectAndNotifyOrderUpdates(data.state);
          state = data.state;
          renderAll();
        }
        const cs = (state && state.cloud_sync) || {};
        if (okMsg) {
          showToast(cs.state === 'error' ? (cs.message || 'Sync error') : okMsg, cs.state === 'error');
        } else {
          showToast(cs.state === 'active' ? 'Live synced with Customer App!' : (cs.message || 'Sync checked'), cs.state === 'error');
        }
      } catch (err) {
        showToast(err.message, true);
      } finally {
        btnEl.disabled = false;
        btnEl.textContent = orig;
      }
    }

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
      syncNowBtn.addEventListener('click', () => runCloudSyncNow(syncNowBtn));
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

    // POS Settings Popup (Theme, Alert Sound, Reset Demo Data & Logout)
    const settingsBtn = document.getElementById('btn-pos-settings');
    if (settingsBtn) {
      settingsBtn.addEventListener('click', () => {
        applyPosTheme(ui.theme, false);
        applyPosSoundUi(ui.soundEnabled, false);
        openModal('modal-pos-settings');
      });
    }
    const soundToggleRow = document.getElementById('row-pos-sound-toggle');
    if (soundToggleRow) {
      soundToggleRow.addEventListener('click', () => {
        unlockPosAudio();
        applyPosSoundUi(!ui.soundEnabled, true);
        if (ui.soundEnabled) {
          playPosAlertSound('new-order', true);
        }
        showToast(ui.soundEnabled ? 'New Order Bell Chime enabled' : 'POS Alert Sound muted');
      });
    }
    const testSoundBtn = document.getElementById('btn-pos-test-sound');
    if (testSoundBtn) {
      testSoundBtn.addEventListener('click', () => {
        unlockPosAudio();
        playPosAlertSound('new-order', true);
        showToast('Playing New Order Bell Chime');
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
            stateMutationSeq += 1;
            const data = await apiPost('/api/demo/reset/', {});
            ui.tray = [];
            ui.trackedOrderNumber = null;
            knownOrderStatusByNum.clear();
            locallyPlacedOrderNums.clear();
            sentReceiptWhatsappOrderNums.clear();
            pendingReceiptWhatsappOrderNum = null;
            tableNoteUserEdited = false;
            lastAutoTableNote = '';
            knownFeedbackIds.clear();
            acknowledgedLowStockById.clear();
            lastNotifiedLowSignature = '';
            closeModal('modal-low-stock-alert');
            pendingPopupOrders = [];
            pendingCancelledPopupOrders = [];
            closeModal('modal-new-order-alert');
            closeModal('modal-cancelled-order-alert');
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

    // BOM Qty Save on change / Enter + auto-default unit qty when switching add-ingredient
    document.addEventListener('change', (e) => {
      if (e.target.classList.contains('js-bom-qty-input')) {
        saveBomQuantity(e.target);
      } else if (e.target.id === 'bom-add-select') {
        const selOpt = e.target.options[e.target.selectedIndex];
        const qtyEl = document.getElementById('bom-add-qty');
        if (selOpt && qtyEl && !qtyEl.dataset.dirty) {
          qtyEl.value = defaultBomQtyForUnit(selOpt.dataset.unit);
        }
      }
    });
    document.addEventListener('input', (e) => {
      if (e.target.id === 'bom-add-qty') {
        e.target.dataset.dirty = '1';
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

      // Tray +/- & Customize
      const custBtn = target.closest('.js-tray-customize');
      if (custBtn) {
        openPosTrayCustomizeModal(Number(custBtn.dataset.idx));
        return;
      }
      const incBtn = target.closest('.js-tray-inc');
      if (incBtn) {
        updateTrayQty(Number(incBtn.dataset.idx), 1, true);
        return;
      }
      const decBtn = target.closest('.js-tray-dec');
      if (decBtn) {
        updateTrayQty(Number(decBtn.dataset.idx), -1, true);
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

      // Tracker Step Change (instant optimistic update + serialized backend sync)
      const stepBtn = target.closest('.js-tracker-set-step');
      if (stepBtn && !stepBtn.disabled) {
        const ordNum = Number(stepBtn.dataset.order);
        const stepNum = Number(stepBtn.dataset.step);
        commitTrackerStep(ordNum, stepNum);
        return;
      }

      // Mark Kitchen Queue Order Ready
      const readyBtn = target.closest('.js-mark-ready');
      if (readyBtn) {
        const ordNum = Number(readyBtn.dataset.order);
        commitOrderReady(ordNum);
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

      // BOM Select Menu Item
      const bomSel = target.closest('.js-bom-select');
      if (bomSel) {
        ui.selectedBomId = Number(bomSel.dataset.id);
        renderBom();
        const ed = document.getElementById('bom-editor-card');
        if (ed) {
          ed.scrollTop = 0;
          const rect = ed.getBoundingClientRect();
          if (rect.top < 10 || rect.top > window.innerHeight * 0.7) {
            ed.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          }
        }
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
              const seq = ++stateMutationSeq;
              const data = await apiPost(`/api/orders/${ordNum}/cancel/`, {});
              const cancelledOrd = (data.state && Array.isArray(data.state.orders)
                ? data.state.orders.find((o) => Number(o.order_number) === ordNum)
                : null);
              if (seq === stateMutationSeq) {
                state = data.state;
                renderAll();
              }
              if (cancelledOrd) {
                showCancelledOrderPopup(
                  [cancelledOrd],
                  isAdmin() ? 'Cancelled by Admin • Logged to Wastage Loss' : 'Cancelled at Counter • Logged to Wastage Loss'
                );
              }
              showToast(`Order #${ordNum} cancelled & added to Wastage & Variance Loss!`);
            } catch (err) {
              showToast(err.message, true);
            }
          }
        );
      }
    });
  }

  function applyOptimisticTrackerOrder(ordNum, stepNum) {
    const ord = state && Array.isArray(state.orders)
      ? state.orders.find((o) => Number(o.order_number) === ordNum)
      : null;
    if (!ord || ord.status === 'Cancelled' || stepNum < 1 || stepNum > 5 || Number(ord.tracker_step) === stepNum) {
      return null;
    }
    const prev = {
      tracker_step: Number(ord.tracker_step || 1),
      status: String(ord.status || 'Preparing'),
      preparing_count: state.stats ? Number(state.stats.preparing_count || 0) : 0,
    };
    const nextStatus = stepNum >= 5 ? 'Completed' : 'Preparing';
    ord.tracker_step = stepNum;
    ord.status = nextStatus;
    if (state.stats && prev.status !== nextStatus) {
      state.stats.preparing_count = Math.max(0, prev.preparing_count + (nextStatus === 'Preparing' ? 1 : -1));
    }
    knownOrderStatusByNum.set(ordNum, nextStatus);
    renderSidebarBadge();
    renderPosView();
    renderLogs();
    if (ui.activeTab === 'tracker' && Number(ui.trackedOrderNumber) === ordNum) {
      renderTracker();
    }
    return { ord, prev };
  }

  function restoreOptimisticTrackerOrder(snapshot) {
    if (!snapshot || !snapshot.ord) return;
    snapshot.ord.tracker_step = snapshot.prev.tracker_step;
    snapshot.ord.status = snapshot.prev.status;
    if (state && state.stats) {
      state.stats.preparing_count = snapshot.prev.preparing_count;
    }
    knownOrderStatusByNum.set(Number(snapshot.ord.order_number), snapshot.prev.status);
    renderSidebarBadge();
    renderPosView();
    renderLogs();
    if (ui.activeTab === 'tracker' && Number(ui.trackedOrderNumber) === Number(snapshot.ord.order_number)) {
      renderTracker();
    }
  }

  function commitTrackerStep(ordNum, stepNum) {
    const snap = applyOptimisticTrackerOrder(ordNum, stepNum);
    if (!snap) return;

    const seq = ++stateMutationSeq;
    inFlightTrackerUpdates += 1;
    const stepObj = ((state && state.tracker_steps) || []).find((s) => s.step === stepNum);
    showToast(`Order #${ordNum} → ${stepObj ? stepObj.label : `Step ${stepNum} of 5`}`);

    trackerPostChain = trackerPostChain
      .catch(() => {})
      .then(async () => {
        try {
          const data = await apiPost(`/api/orders/${ordNum}/tracker/`, { tracker_step: stepNum });
          if (seq === stateMutationSeq && data && data.state) {
            state = data.state;
            renderAll();
          }
        } catch (err) {
          if (seq === stateMutationSeq) {
            restoreOptimisticTrackerOrder(snap);
          }
          showToast(err.message, true);
        } finally {
          inFlightTrackerUpdates = Math.max(0, inFlightTrackerUpdates - 1);
        }
      });
  }

  function commitOrderReady(ordNum) {
    const snap = applyOptimisticTrackerOrder(ordNum, 5);
    if (!snap) return;

    const seq = ++stateMutationSeq;
    inFlightTrackerUpdates += 1;
    showToast(`Order #${ordNum} marked ready!`);

    trackerPostChain = trackerPostChain
      .catch(() => {})
      .then(async () => {
        try {
          const data = await apiPost(`/api/orders/${ordNum}/ready/`, {});
          if (seq === stateMutationSeq && data && data.state) {
            state = data.state;
            renderAll();
          }
        } catch (err) {
          if (seq === stateMutationSeq) {
            restoreOptimisticTrackerOrder(snap);
          }
          showToast(err.message, true);
        } finally {
          inFlightTrackerUpdates = Math.max(0, inFlightTrackerUpdates - 1);
        }
      });
  }

  let pendingPopupOrders = [];
  let pendingCancelledPopupOrders = [];

  function dismissNewOrderPopup() {
    pendingPopupOrders = [];
    closeModal('modal-new-order-alert');
  }

  function dismissCancelledOrderPopup() {
    pendingCancelledPopupOrders = [];
    closeModal('modal-cancelled-order-alert');
  }

  function renderOrderAlertPopup({ modalId, subId, bodyId, items, singleSub, multiSub, noteForOrder }) {
    const modal = document.getElementById(modalId);
    const subEl = document.getElementById(subId);
    const bodyEl = document.getElementById(bodyId);
    if (!modal || !bodyEl || !items.length) return;

    if (subEl) {
      subEl.textContent = items.length === 1 ? singleSub(items[0]) : multiSub(items.length);
    }

    bodyEl.innerHTML = `<div class="new-order-popup-stack">${items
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
        const extraNote = noteForOrder ? noteForOrder(ord) : '';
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
            ${extraNote ? `<div class="new-order-cancelled-reason">${escapeHtml(extraNote)}</div>` : ''}
            <div class="new-order-total-row">
              <span>${escapeHtml(ord.payment_method || 'Cash on Delivery')} • <strong>₹${ord.total}</strong></span>
              <button type="button" class="btn-outline btn-xs js-popup-track-order" data-order="${ord.order_number}">Track →</button>
            </div>
          </div>
        `;
      })
      .join('')}</div>`;

    openModal(modalId);
  }

  function renderNewOrderPopupStack() {
    renderOrderAlertPopup({
      modalId: 'modal-new-order-alert',
      subId: 'new-order-popup-sub',
      bodyId: 'new-order-popup-body',
      items: pendingPopupOrders,
      singleSub: (first) => `Token #${first.order_number} added to Kitchen Queue`,
      multiSub: (cnt) => `${cnt} Customer Orders added to Kitchen Queue`,
    });
  }

  function renderCancelledOrderPopupStack() {
    renderOrderAlertPopup({
      modalId: 'modal-cancelled-order-alert',
      subId: 'cancelled-order-popup-sub',
      bodyId: 'cancelled-order-popup-body',
      items: pendingCancelledPopupOrders,
      singleSub: (first) => `Token #${first.order_number} was cancelled`,
      multiSub: (cnt) => `${cnt} Orders Cancelled`,
      noteForOrder: (ord) => ord._cancelPopupNote || (ord.source === 'Customer App' ? 'Cancelled via Customer App • Logged to Wastage Loss' : 'Order Cancelled • Logged to Wastage Loss'),
    });
  }

  function mergePopupOrders(targetList, incomingList, extraNote) {
    const ordered = [...incomingList].sort((a, b) => Number(a.order_number) - Number(b.order_number));
    let addedCount = 0;
    ordered.forEach((ord) => {
      const tagged = extraNote ? { ...ord, _cancelPopupNote: extraNote } : ord;
      if (!targetList.some((x) => Number(x.order_number) === Number(ord.order_number))) {
        targetList.push(tagged);
        addedCount += 1;
      }
    });
    return addedCount;
  }

  function appendAudioUnlockHintIfNeeded(bodyId) {
    if (!ui.soundEnabled) return;
    const ctx = getPosAudioContext();
    if (!ctx || ctx.state !== 'suspended') return;
    const bodyEl = document.getElementById(bodyId);
    if (!bodyEl || bodyEl.querySelector('.pos-audio-unlock-hint')) return;
    const hint = document.createElement('div');
    hint.className = 'pos-audio-unlock-hint';
    hint.textContent = 'Tip: Click anywhere on the POS page once so browser sound chimes automatically.';
    bodyEl.appendChild(hint);
  }

  function showNewOrderPopup(incomingList) {
    if (!incomingList || !incomingList.length) return;
    const added = mergePopupOrders(pendingPopupOrders, incomingList);
    renderNewOrderPopupStack();
    if (added > 0) {
      playPosAlertSound('new-order');
      appendAudioUnlockHintIfNeeded('new-order-popup-body');
    }
  }

  function showCancelledOrderPopup(cancelledList, customNote = '', playTone = false) {
    if (!cancelledList || !cancelledList.length) return;
    const cancelledNums = new Set(cancelledList.map((o) => Number(o.order_number)));
    const prevLen = pendingPopupOrders.length;
    pendingPopupOrders = pendingPopupOrders.filter((o) => !cancelledNums.has(Number(o.order_number)));
    if (prevLen !== pendingPopupOrders.length) {
      if (pendingPopupOrders.length) renderNewOrderPopupStack();
      else closeModal('modal-new-order-alert');
    }
    const added = mergePopupOrders(pendingCancelledPopupOrders, cancelledList, customNote);
    renderCancelledOrderPopupStack();
    if (playTone && added > 0) {
      playPosAlertSound('cancelled');
    }
  }

  function detectAndNotifyOrderUpdates(nextState) {
    const nextOrders = (nextState && nextState.orders) || [];
    const incomingNew = [];
    const incomingCancelled = [];

    nextOrders.forEach((o) => {
      const num = Number(o.order_number);
      const prevStatus = knownOrderStatusByNum.get(num);
      if (o.status === 'Cancelled') {
        if (prevStatus !== 'Cancelled') {
          incomingCancelled.push(o);
        }
      } else if (!prevStatus) {
        if (o.source === 'Customer App' && !locallyPlacedOrderNums.has(num)) {
          incomingNew.push(o);
        }
      }
    });

    return { incomingNew, incomingCancelled };
  }

  async function handlePopupGotItConfirm() {
    const ordersToConfirm = [...pendingPopupOrders];
    dismissNewOrderPopup();
    const orderNums = ordersToConfirm.map((o) => Number(o.order_number)).filter(Boolean);
    if (!orderNums.length) return;

    const seq = ++stateMutationSeq;
    try {
      const data = await apiPost('/api/orders/confirm-got-it/', { order_numbers: orderNums });
      if (data && data.state && seq === stateMutationSeq && inFlightTrackerUpdates === 0) {
        state = data.state;
        renderAll();
      }
      const results = data && Array.isArray(data.results) ? data.results : [];
      const freshSent = results.filter((r) => r.sent && !r.already_sent);
      const alreadySent = results.filter((r) => r.sent && r.already_sent);
      const errItem = results.find((r) => r.status === 'error');
      const unconfigured = results.some((r) => r.reason === 'whatsapp_api_not_configured');
      const withPhone = results.filter((r) => Boolean(r.phone));
      if (freshSent.length) {
        const numsLabel = freshSent.map((r) => `#${r.order_number}`).join(', ');
        showToast(`Order ${numsLabel} confirmed & WhatsApp sent to customer!`);
      } else if (alreadySent.length) {
        const numsLabel = alreadySent.map((r) => `#${r.order_number}`).join(', ');
        showToast(`Order ${numsLabel} confirmed in Kitchen Queue (WhatsApp already sent)!`);
      } else if (errItem) {
        showToast(`Order confirmed in Kitchen, WhatsApp error: ${errItem.detail || errItem.reason}`, true);
      } else if (unconfigured && withPhone.length) {
        showToast('Order confirmed in Kitchen! Paste Meta WhatsApp ID & Token in .env to auto-send.', true);
      } else {
        showToast('Order confirmed in Kitchen Queue!');
      }
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function bindOrderAlertModal(modalId, okBtnId, onDismiss, onConfirm) {
    const el = document.getElementById(modalId);
    if (!el) return;
    el.addEventListener('click', (e) => {
      const trackBtn = e.target.closest('.js-popup-track-order');
      if (trackBtn) {
        const ordNum = Number(trackBtn.dataset.order);
        onDismiss();
        if (ordNum) openOrderTracker(ordNum, 'pos');
        return;
      }
      if (okBtnId && e.target.closest(`#${okBtnId}`)) {
        onConfirm();
        return;
      }
      if (e.target.closest(`[data-close="${modalId}"]`) || e.target === el) {
        onDismiss();
      }
    });
  }

  const acknowledgedLowStockById = new Map();
  let lastNotifiedLowSignature = '';

  function getLowStockIngredients() {
    if (!state || !Array.isArray(state.ingredients)) return [];
    return state.ingredients.filter((i) => Number(i.current_stock) <= Number(i.min_alert));
  }

  function pruneAcknowledgedLowStock(lowItems) {
    const activeLowIds = new Set(lowItems.map((i) => Number(i.id)));
    Array.from(acknowledgedLowStockById.keys()).forEach((id) => {
      if (!activeLowIds.has(id)) {
        acknowledgedLowStockById.delete(id);
      }
    });
  }

  function hasUnacknowledgedLowStock(lowItems) {
    return lowItems.some((i) => {
      const id = Number(i.id);
      if (!acknowledgedLowStockById.has(id)) return true;
      return Number(i.current_stock) < acknowledgedLowStockById.get(id) - 1e-6;
    });
  }

  function acknowledgeLowStockPopup() {
    getLowStockIngredients().forEach((i) => {
      acknowledgedLowStockById.set(Number(i.id), Number(i.current_stock));
    });
    lastNotifiedLowSignature = '';
    const el = document.getElementById('modal-low-stock-alert');
    if (el) el.classList.add('hidden');
  }

  function renderLowStockPopup(lowItems) {
    const subEl = document.getElementById('low-stock-popup-sub');
    const bodyEl = document.getElementById('low-stock-popup-body');
    if (!bodyEl || !lowItems.length) return;
    if (subEl) {
      subEl.textContent = `${lowItems.length} item${lowItems.length === 1 ? '' : 's'} at or below minimum stock`;
    }
    const adminUser = isAdmin();
    bodyEl.innerHTML = `<div class="low-stock-popup-list">${lowItems
      .map((i) => {
        const out = Number(i.current_stock) <= 0;
        return `
          <div class="low-stock-popup-row ${out ? 'is-out' : ''}">
            <div class="low-stock-popup-main">
              <div class="low-stock-popup-name">${escapeHtml(i.name)}</div>
              <div class="low-stock-popup-meta">
                ${fmtNum(i.current_stock)} / ${fmtNum(i.target_stock)} ${escapeHtml(i.unit)} • Min: ${fmtNum(i.min_alert)} ${escapeHtml(i.unit)}
                ${i.supplier ? ` • ${escapeHtml(i.supplier)}` : ''}
              </div>
            </div>
            <div class="low-stock-popup-right">
              <span class="status-pill ${out ? 'status-out' : 'status-low'}">${out ? '• Out of Stock' : '• Low Stock'}</span>
              ${adminUser ? `<button type="button" class="btn-stock-add btn-xs js-low-popup-restock" data-id="${i.id}">+ Restock</button>` : ''}
            </div>
          </div>
        `;
      })
      .join('')}</div>`;
  }

  function maybeNotifyLowStock() {
    const lowItems = getLowStockIngredients();
    pruneAcknowledgedLowStock(lowItems);
    const modalEl = document.getElementById('modal-low-stock-alert');
    if (!modalEl) return false;
    if (!lowItems.length) {
      lastNotifiedLowSignature = '';
      modalEl.classList.add('hidden');
      return false;
    }
    if (ui.activeTab !== 'pos') return false;

    const alreadyOpen = !modalEl.classList.contains('hidden');
    const blockingModalOpen = Boolean(
      document.querySelector('.modal-backdrop:not(.hidden):not(#modal-low-stock-alert):not(#modal-new-order-alert):not(#modal-cancelled-order-alert)')
    );
    if (blockingModalOpen) return false;

    if (!hasUnacknowledgedLowStock(lowItems)) {
      if (alreadyOpen) renderLowStockPopup(lowItems);
      return false;
    }

    const sig = lowItems.map((i) => `${i.id}:${fmtNum(i.current_stock)}`).join('|');
    if (alreadyOpen && sig === lastNotifiedLowSignature) {
      return false;
    }

    lastNotifiedLowSignature = sig;
    renderLowStockPopup(lowItems);
    openModal('modal-low-stock-alert');
    playPosAlertSound('new-order');
    appendAudioUnlockHintIfNeeded('low-stock-popup-body');
    return true;
  }

  const lowStockModalEl = document.getElementById('modal-low-stock-alert');
  if (lowStockModalEl) {
    lowStockModalEl.addEventListener('click', (e) => {
      const restockBtn = e.target.closest('.js-low-popup-restock');
      if (restockBtn) {
        const ingId = Number(restockBtn.dataset.id);
        acknowledgeLowStockPopup();
        if (ingId) openStockAdjustModal(ingId, 'add');
        return;
      }
      if (e.target.closest('#btn-low-stock-inv')) {
        acknowledgeLowStockPopup();
        ui.invStatusFilter = 'Low';
        const sel = document.getElementById('inv-status-filter');
        if (sel) sel.value = 'Low';
        switchTab('inventory');
        renderInventory();
        return;
      }
      if (
        e.target.closest('#btn-low-stock-ok') ||
        e.target.closest('[data-close="modal-low-stock-alert"]') ||
        e.target === lowStockModalEl
      ) {
        acknowledgeLowStockPopup();
      }
    });
  }

  bindOrderAlertModal(
    'modal-new-order-alert',
    'btn-new-order-ok',
    dismissNewOrderPopup,
    handlePopupGotItConfirm
  );
  bindOrderAlertModal(
    'modal-cancelled-order-alert',
    'btn-cancelled-order-ok',
    dismissCancelledOrderPopup,
    dismissCancelledOrderPopup
  );

  function startLivePosPolling() {
    let pollInFlight = false;
    setInterval(async () => {
      if (document.visibilityState === 'hidden' || pollInFlight || inFlightTrackerUpdates > 0) return;
      const otherModalOpen = Boolean(
        document.querySelector('.modal-backdrop:not(.hidden):not(#modal-new-order-alert):not(#modal-cancelled-order-alert):not(#modal-low-stock-alert)')
      );
      if (otherModalOpen) return;

      const activeTag = document.activeElement ? document.activeElement.tagName : '';
      const typingInsideEditableTab =
        (activeTag === 'INPUT' || activeTag === 'TEXTAREA' || activeTag === 'SELECT') &&
        (ui.activeTab === 'varieties' || ui.activeTab === 'inventory' || ui.activeTab === 'bom' || ui.activeTab === 'report' || ui.activeTab === 'payments');
      if (typingInsideEditableTab) return;

      pollInFlight = true;
      const pollSeq = stateMutationSeq;
      try {
        const res = await fetch('/api/state/', { method: 'GET' });
        if (res.status === 401 || !res.ok) return;
        const data = await res.json();
        if (!data || !data.ok || !data.state) return;
        if (pollSeq !== stateMutationSeq || inFlightTrackerUpdates > 0) return;

        const nextState = data.state;
        const { incomingNew, incomingCancelled } = detectAndNotifyOrderUpdates(nextState);
        const newFeedbacks = (nextState.feedbacks || []).filter((fb) => fb && fb.id && !knownFeedbackIds.has(Number(fb.id)));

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
        if (incomingCancelled.length > 0) {
          showCancelledOrderPopup(incomingCancelled, '', true);
        }
        if (newFeedbacks.length > 0) {
          const latestFb = newFeedbacks[0];
          showToast(`⭐ New ${latestFb.rating}★ feedback from ${latestFb.customer_name || 'Customer'}`);
        }
      } catch {
        // Ignore transient offline errors during background poll
      } finally {
        pollInFlight = false;
      }
    }, 1000);
  }

  applyPosTheme(ui.theme, false);
  applyPosSoundUi(ui.soundEnabled, false);
  bindEvents();
  if (ui.trackedOrderNumber) {
    switchTab('tracker');
  }
  renderAll();
  startLivePosPolling();
})();
