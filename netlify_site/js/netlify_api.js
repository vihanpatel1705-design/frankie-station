(function () {
  'use strict';

  var STORAGE_MENU = 'fs_netlify_menu_v1';
  var STORAGE_ORDERS = 'fs_netlify_orders_v1';
  var STORAGE_NEXT_NUM = 'fs_netlify_next_num_v1';
  var AUTH_STORAGE_KEY = 'fs_netlify_auth_user_v1';
  var PROFILE_STORAGE_KEY = 'fs_customer_profile_v1';

  function readNetlifyAuthUser() {
    try {
      var raw = localStorage.getItem(AUTH_STORAGE_KEY);
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      if (parsed && parsed.uid && parsed.emailVerified) {
        return parsed;
      }
    } catch (_err) {
      return null;
    }
    return null;
  }

  function clearNetlifyAuthStorage() {
    localStorage.removeItem(AUTH_STORAGE_KEY);
    try {
      var prof = JSON.parse(localStorage.getItem(PROFILE_STORAGE_KEY) || '{}') || {};
      prof.name = '';
      prof.email = '';
      localStorage.setItem(PROFILE_STORAGE_KEY, JSON.stringify(prof));
    } catch (_err) {
      // Ignore local profile cleanup error
    }
  }

  var authUser = readNetlifyAuthUser();
  if (!authUser) {
    document.documentElement.style.visibility = 'hidden';
    window.location.replace('/login.html');
    return;
  }

  var STEPS_META = [
    { step: 1, key: 'received', label: 'Order Received', subtitle: 'Confirmed at counter' },
    { step: 2, key: 'preparing', label: 'Order Preparing', subtitle: 'Rolling & grilling fresh' },
    { step: 3, key: 'ready', label: 'Order Ready', subtitle: 'Ready at pickup counter' },
    { step: 4, key: 'packed', label: 'Packed & Quality Check', subtitle: 'Wrapped hot with chutneys' },
    { step: 5, key: 'completed', label: 'Completed / Served', subtitle: 'Handed to customer' },
  ];

  var DEFAULT_ITEMS = [
    {
      id: 1,
      name: 'Classic Veg Aloo Frankie',
      category: 'Veg',
      description: 'Butter-toasted roti filled with spiced potato masala, crunchy cabbage & onions, tangy mint chutney & eggless garlic mayo.',
      ingredients_text: 'Frankie Roti / Wrap • Spiced Aloo Masala • Shredded Cabbage & Onion • Mint Coriander Chutney • Signature Frankie Masala • Salted Butter • Eggless Garlic Mayo',
      selling_price: 70,
      image_url: '/images/classic-veg-aloo.jpg',
      available_qty: 39,
      is_bestseller: true,
      prep_minutes: 8,
      spice_tag: 'Medium',
    },
    {
      id: 2,
      name: 'Schezwan Paneer Frankie',
      category: 'Paneer & Cheese',
      description: 'Soft malai paneer cubes tossed in fiery Schezwan sauce with crisp shredded veggies, fresh mint chutney & toasted butter wrap.',
      ingredients_text: 'Frankie Roti / Wrap • Malai Paneer Cubes • Spicy Schezwan Sauce • Shredded Cabbage & Onion • Mint Coriander Chutney • Signature Frankie Masala • Salted Butter',
      selling_price: 120,
      image_url: '/images/schezwan-paneer.jpg',
      available_qty: 23,
      is_bestseller: true,
      prep_minutes: 10,
      spice_tag: 'Spicy',
    },
    {
      id: 3,
      name: 'Cheese Mayo Veg Frankie',
      category: 'Paneer & Cheese',
      description: 'Creamy eggless garlic mayo and melted grated cheese layered generously over spiced aloo masala and crunchy slaw.',
      ingredients_text: 'Frankie Roti / Wrap • Spiced Aloo Masala • Processed Cheese (Grated) • Eggless Garlic Mayo • Shredded Cabbage & Onion • Mint Coriander Chutney • Signature Frankie Masala • Salted Butter',
      selling_price: 100,
      image_url: '/images/cheese-mayo-veg.jpg',
      available_qty: 39,
      is_bestseller: false,
      prep_minutes: 10,
      spice_tag: 'Mild',
    },
    {
      id: 4,
      name: 'Tandoori Aloo Tikki Frankie',
      category: 'Veg',
      description: 'Smoky aloo tikki masala paired with spicy Schezwan kick, cooling mint coriander chutney, creamy mayo & toasted wrap.',
      ingredients_text: 'Frankie Roti / Wrap • Spiced Aloo Masala • Eggless Garlic Mayo • Mint Coriander Chutney • Shredded Cabbage & Onion • Signature Frankie Masala • Salted Butter • Spicy Schezwan Sauce',
      selling_price: 85,
      image_url: '/images/tandoori-aloo-tikki.jpg',
      available_qty: 37,
      is_bestseller: false,
      prep_minutes: 10,
      spice_tag: 'Spicy',
    },
    {
      id: 5,
      name: 'Classic Chesse Overload Frankie',
      category: 'Paneer & Cheese',
      description: 'Pure melted cheese heaven wrapped with crunchy cabbage, red onions and our signature tangy street-style masala.',
      ingredients_text: 'Frankie Roti / Wrap • Processed Cheese (Grated) • Shredded Cabbage & Onion • Signature Frankie Masala',
      selling_price: 110,
      image_url: '/images/cheese-overload.jpg',
      available_qty: 74,
      is_bestseller: false,
      prep_minutes: 9,
      spice_tag: 'Mild',
    },
    {
      id: 6,
      name: 'Franki Station Special',
      category: 'Special',
      description: 'Our #1 bestseller! Grilled malai paneer cubes + loaded melted cheese, crunchy slaw and extra signature Frankie masala.',
      ingredients_text: 'Frankie Roti / Wrap • Malai Paneer Cubes • Processed Cheese (Grated) • Shredded Cabbage & Onion • Signature Frankie Masala',
      selling_price: 150,
      image_url: '/images/station-special.jpg',
      available_qty: 74,
      is_bestseller: true,
      prep_minutes: 12,
      spice_tag: 'Medium',
    },
    {
      id: 7,
      name: 'Classic Veg Frankie',
      category: 'Veg',
      description: 'Traditional Mumbai-style potato masala roll seasoned with signature Frankie spice mix and rich salted butter.',
      ingredients_text: 'Spiced Aloo Masala • Signature Frankie Masala • Salted Butter',
      selling_price: 110,
      image_url: '/images/classic-veg.jpg',
      available_qty: 342,
      is_bestseller: false,
      prep_minutes: 8,
      spice_tag: 'Medium',
    },
  ];

  function buildSteps(curStep, isCancelled) {
    return STEPS_META.map(function (st) {
      var state = isCancelled
        ? 'cancelled'
        : st.step < curStep
        ? 'done'
        : st.step === curStep
        ? 'current'
        : 'upcoming';
      return {
        step: st.step,
        key: st.key,
        label: st.label,
        subtitle: st.subtitle,
        state: state,
      };
    });
  }

  function formatOrder(o) {
    var step = o.status === 'Completed' ? 5 : Math.max(1, Math.min(5, o.tracker_step || 1));
    var isCancelled = o.status === 'Cancelled';
    var items = o.items || [];
    return {
      order_number: o.order_number,
      order_type: o.order_type,
      customer_name: o.customer_name,
      customer_phone: o.customer_phone || '',
      table_or_note: o.table_or_note || '',
      payment_method: o.payment_method || 'Pay at Counter (Cash / UPI)',
      order_date: o.order_date,
      time_label: o.time_label,
      subtotal: o.subtotal,
      gst: o.gst,
      total: o.total,
      status: o.status,
      tracker_step: step,
      progress_pct: isCancelled ? 0 : Math.round(((step - 1) / 4) * 100),
      steps: buildSteps(step, isCancelled),
      items: items,
      items_summary: items.map(function (it) { return it.quantity + '× ' + it.frankie_name; }).join(', '),
    };
  }

  function todayIso() {
    var d = new Date();
    var m = String(d.getMonth() + 1).padStart(2, '0');
    var day = String(d.getDate()).padStart(2, '0');
    return d.getFullYear() + '-' + m + '-' + day;
  }

  function nowTimeLabel() {
    var d = new Date();
    var h = d.getHours();
    var mins = String(d.getMinutes()).padStart(2, '0');
    var ampm = h >= 12 ? 'pm' : 'am';
    h = h % 12 || 12;
    return h + ':' + mins + ' ' + ampm;
  }

  function ensureSeeded() {
    if (!localStorage.getItem(STORAGE_MENU)) {
      localStorage.setItem(STORAGE_MENU, JSON.stringify(DEFAULT_ITEMS));
    }
    if (!localStorage.getItem(STORAGE_ORDERS)) {
      var today = todayIso();
      var seeded = [
        formatOrder({
          order_number: 113,
          order_type: 'Takeaway / Parcel',
          customer_name: 'Walk-in Customer',
          customer_phone: '',
          table_or_note: '',
          payment_method: 'Pay at Counter (Cash / UPI)',
          order_date: today,
          time_label: '12:39 pm',
          subtotal: 110,
          gst: 6,
          total: 116,
          status: 'Preparing',
          tracker_step: 2,
          items: [
            {
              menu_item_id: 5,
              frankie_name: 'Classic Chesse Overload Frankie',
              unit_price: 110,
              quantity: 1,
              spice_level: 'Mild',
              custom_note: '',
              line_total: 110,
            },
          ],
        }),
        formatOrder({
          order_number: 112,
          order_type: 'Takeaway / Parcel',
          customer_name: 'Aarav Patel',
          customer_phone: '9876543210',
          table_or_note: 'Pickup counter',
          payment_method: 'UPI QR Instant',
          order_date: today,
          time_label: '12:22 pm',
          subtotal: 110,
          gst: 6,
          total: 116,
          status: 'Completed',
          tracker_step: 5,
          items: [
            {
              menu_item_id: 7,
              frankie_name: 'Classic Veg Frankie',
              unit_price: 110,
              quantity: 1,
              spice_level: 'Medium',
              custom_note: '',
              line_total: 110,
            },
          ],
        }),
      ];
      localStorage.setItem(STORAGE_ORDERS, JSON.stringify(seeded));
    }
    if (!localStorage.getItem(STORAGE_NEXT_NUM)) {
      localStorage.setItem(STORAGE_NEXT_NUM, '114');
    }
  }

  function getMenuPayload() {
    ensureSeeded();
    var items = JSON.parse(localStorage.getItem(STORAGE_MENU) || '[]');
    var orders = JSON.parse(localStorage.getItem(STORAGE_ORDERS) || '[]');
    var nextNum = Number(localStorage.getItem(STORAGE_NEXT_NUM) || '114');
    var prepCnt = orders.filter(function (o) { return o.status === 'Preparing'; }).length;
    return {
      mode: 'netlify_static',
      kitchen_status: 'Kitchen Open • 10–15 min prep',
      preparing_count: prepCnt,
      next_order_number: nextNum,
      items: items,
    };
  }

  function getOrdersList() {
    ensureSeeded();
    return JSON.parse(localStorage.getItem(STORAGE_ORDERS) || '[]');
  }

  function makeJsonResponse(obj, status) {
    return Promise.resolve({
      ok: status >= 200 && status < 300,
      status: status || 200,
      json: function () { return Promise.resolve(obj); },
    });
  }

  ensureSeeded();

  if (typeof window.frankieCustomerLogout !== 'function') {
    window.frankieCustomerLogout = function () {
      clearNetlifyAuthStorage();
      window.location.replace('/login.html');
    };
  }

  function writeBootTag(id, val) {
    var el = document.getElementById(id);
    if (!el) {
      el = document.createElement('script');
      el.id = id;
      el.type = 'application/json';
      document.body.appendChild(el);
    }
    el.textContent = JSON.stringify(val);
  }

  var trackPathMatch = String(window.location.pathname || '').match(/\/orders\/(\d+)\/track\/?/);
  var initialOrders = getOrdersList();
  var trackedInitial = trackPathMatch
    ? initialOrders.find(function (o) { return Number(o.order_number) === Number(trackPathMatch[1]); }) || null
    : null;

  writeBootTag('initial-menu-data', getMenuPayload());
  writeBootTag('initial-orders-data', initialOrders);
  writeBootTag('initial-tab-data', trackedInitial ? 'track' : 'menu');
  writeBootTag('initial-tracked-data', trackedInitial);
  writeBootTag('initial-user-data', {
    authenticated: true,
    name: authUser.name || 'Customer',
    email: authUser.email || '',
    role: authUser.role || 'customer',
    role_label: authUser.role_label || 'Verified Member',
  });

  var nativeFetch = window.fetch ? window.fetch.bind(window) : null;
  window.fetch = function (url, opts) {
    var urlStr = String(url || '');
    if (urlStr.indexOf('/api/menu/') !== -1) {
      return makeJsonResponse({ ok: true, menu: getMenuPayload() }, 200);
    }

    if (urlStr.indexOf('/api/orders/place/') !== -1) {
      try {
        var body = JSON.parse((opts && opts.body) || '{}');
        var custName = String(body.customer_name || '').trim();
        if (!custName) {
          return makeJsonResponse({ ok: false, error: 'Please enter your name so we can call out your order token.' }, 400);
        }
        var itemsReq = body.items || [];
        if (!itemsReq.length) {
          return makeJsonResponse({ ok: false, error: 'Your cart is empty. Add at least one Frankie to order.' }, 400);
        }

        var menuItems = JSON.parse(localStorage.getItem(STORAGE_MENU) || '[]');
        var byId = {};
        menuItems.forEach(function (m) { byId[m.id] = m; });

        var neededById = {};
        itemsReq.forEach(function (r) {
          var q = Number(r.quantity || 0);
          if (q > 0) neededById[r.menu_item_id] = (neededById[r.menu_item_id] || 0) + q;
        });

        for (var mid in neededById) {
          var m = byId[mid];
          if (!m) return makeJsonResponse({ ok: false, error: 'Selected Frankie unavailable.' }, 400);
          if (m.available_qty < neededById[mid]) {
            return makeJsonResponse({ ok: false, error: 'Only ' + m.available_qty + ' left for ' + m.name + '.' }, 400);
          }
        }

        var subtotal = 0;
        var lineItems = [];
        itemsReq.forEach(function (r) {
          var q = Number(r.quantity || 0);
          if (q <= 0) return;
          var item = byId[r.menu_item_id];
          var lineTotal = item.selling_price * q;
          subtotal += lineTotal;
          lineItems.push({
            menu_item_id: item.id,
            frankie_name: item.name,
            unit_price: item.selling_price,
            quantity: q,
            spice_level: r.spice_level || 'Medium',
            custom_note: r.custom_note || '',
            line_total: lineTotal,
          });
        });

        for (var mid2 in neededById) {
          byId[mid2].available_qty = Math.max(0, byId[mid2].available_qty - neededById[mid2]);
        }
        localStorage.setItem(STORAGE_MENU, JSON.stringify(menuItems));

        var gst = Math.round(subtotal * 0.05);
        var orders = getOrdersList();
        var nextNum = Number(localStorage.getItem(STORAGE_NEXT_NUM) || '114');
        var newOrder = formatOrder({
          order_number: nextNum,
          order_type: body.order_type || 'Takeaway / Parcel',
          customer_name: custName,
          customer_phone: body.customer_phone || '',
          table_or_note: body.table_or_note || '',
          payment_method: body.payment_method || 'Pay at Counter (Cash / UPI)',
          order_date: todayIso(),
          time_label: nowTimeLabel(),
          subtotal: subtotal,
          gst: gst,
          total: subtotal + gst,
          status: 'Preparing',
          tracker_step: 1,
          items: lineItems,
        });
        orders.unshift(newOrder);
        localStorage.setItem(STORAGE_ORDERS, JSON.stringify(orders));
        localStorage.setItem(STORAGE_NEXT_NUM, String(nextNum + 1));

        return makeJsonResponse({ ok: true, order: newOrder, menu: getMenuPayload() }, 200);
      } catch (_err) {
        return makeJsonResponse({ ok: false, error: 'Could not process order.' }, 400);
      }
    }

    if (urlStr.indexOf('/api/orders/lookup/') !== -1) {
      var qMatch = urlStr.match(/[?&]q=([^&]*)/);
      var qVal = qMatch ? decodeURIComponent(qMatch[1]).trim().toLowerCase() : '';
      var all = getOrdersList();
      var filtered = !qVal
        ? all
        : all.filter(function (o) {
            return (
              String(o.order_number) === qVal.replace(/^#/, '') ||
              (o.customer_name || '').toLowerCase().indexOf(qVal) !== -1 ||
              (o.customer_phone || '').indexOf(qVal) !== -1
            );
          });
      return makeJsonResponse({ ok: true, orders: filtered }, 200);
    }

    var cancelMatch = urlStr.match(/\/api\/orders\/(\d+)\/cancel\/?/);
    if (cancelMatch) {
      var cancelNum = Number(cancelMatch[1]);
      var ordersList = getOrdersList();
      var targetIdx = -1;
      for (var i = 0; i < ordersList.length; i++) {
        if (Number(ordersList[i].order_number) === cancelNum) {
          targetIdx = i;
          break;
        }
      }
      if (targetIdx === -1) {
        return makeJsonResponse({ ok: false, code: 'not_found', error: 'Order #' + cancelNum + ' was not found.' }, 404);
      }
      var targetOrd = ordersList[targetIdx];
      if (targetOrd.status === 'Cancelled') {
        return makeJsonResponse({ ok: false, code: 'already_cancelled', error: 'Order #' + cancelNum + ' is already cancelled.', order: targetOrd }, 400);
      }
      if (targetOrd.status === 'Completed' || Number(targetOrd.tracker_step || 1) >= 2) {
        return makeJsonResponse({ ok: false, code: 'order_preparing', error: 'Order is preparing', order: targetOrd }, 409);
      }
      var menuNow = JSON.parse(localStorage.getItem(STORAGE_MENU) || '[]');
      var mById = {};
      menuNow.forEach(function (m) { mById[m.id] = m; });
      (targetOrd.items || []).forEach(function (it) {
        var qtyRestore = Number(it.quantity || 0);
        if (it.menu_item_id && mById[it.menu_item_id] && qtyRestore > 0) {
          mById[it.menu_item_id].available_qty = Number(mById[it.menu_item_id].available_qty || 0) + qtyRestore;
        }
      });
      localStorage.setItem(STORAGE_MENU, JSON.stringify(menuNow));
      targetOrd.status = 'Cancelled';
      var updatedOrd = formatOrder(targetOrd);
      ordersList[targetIdx] = updatedOrd;
      localStorage.setItem(STORAGE_ORDERS, JSON.stringify(ordersList));
      return makeJsonResponse({ ok: true, order: updatedOrd, menu: getMenuPayload() }, 200);
    }

    var detailMatch = urlStr.match(/\/api\/orders\/(\d+)\//);
    if (detailMatch) {
      var num = Number(detailMatch[1]);
      var found = getOrdersList().find(function (o) { return Number(o.order_number) === num; });
      if (!found) return makeJsonResponse({ ok: false, error: 'Order #' + num + ' was not found.' }, 404);
      return makeJsonResponse({ ok: true, order: found }, 200);
    }

    return nativeFetch ? nativeFetch(url, opts) : Promise.reject(new Error('Unsupported request'));
  };

  document.addEventListener('DOMContentLoaded', function () {
    var logoutBtn = document.getElementById('btn-logout');
    if (logoutBtn) {
      logoutBtn.classList.remove('hidden');
      logoutBtn.addEventListener('click', function () {
        window.frankieCustomerLogout();
      });
    }
  });
})();
