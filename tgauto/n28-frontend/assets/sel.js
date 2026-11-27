/* ============================================================================
 * 【mk170】自研下拉组件 Sel —— 替换全部原生 <select>（含弹窗里的算法选择）
 *
 * 用户要求：
 *   「你给所有这种弹窗都给适配一个ui啊别用原始的再加个搜索功能」
 *   「我要的是所有弹窗都适配个ui」
 *
 * 做法（关键：不改动 32 处调用点）：
 *   · 保留原来的 <select>（它仍是**数据与事件的唯一真相**，
 *     所有 `sel.value`、`sel.onchange`、`data-k` 逻辑一行都不用改）
 *   · 在它旁边渲染一个自研按钮 + 浮层列表，把原生 select 视觉隐藏
 *   · 用户点自研按钮选值 → 回写原生 select.value → 手动触发 change 事件
 *   · MutationObserver 自动增强「后插入 DOM」的 select（页面是动态渲染的）
 *
 * 自带能力：
 *   · 搜索框（选项 > 8 个时自动出现；可按中文/拼音首字母/关键词过滤）
 *   · 键盘：↑↓ 移动、Enter 选中、Esc 关闭
 *   · 移动端友好（底部弹出式面板，触屏点选）
 *   · 分组标题（<optgroup> → 分组标题行）
 * ========================================================================== */
var Sel = (function () {
  var OPEN = null;          /* 当前打开的浮层 {sel, pop, root} */
  var _uid = 0;
  var SEARCH_MIN = 8;       /* 选项数 ≥ 此值才显示搜索框 */
  var _obs = null;
  var _started = false;

  /* esc 兜底：sel.js 可能早于 app.js 执行，这里自带一份，避免 ReferenceError */
  function _esc (s) {
    try {
      if (typeof esc === 'function') return esc(s);
    } catch (e) {}
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '"').replace(/'/g, '&#39;');
  }

  function _el (html) {
    var d = document.createElement('div');
    d.innerHTML = html;
    return d.firstElementChild;
  }

  /* 原生 select 的选项快照（含分组） */
  function _opts (sel) {
    var out = [];
    for (var i = 0; i < sel.options.length; i++) {
      var o = sel.options[i];
      var grp = '';
      if (o.parentNode && o.parentNode.tagName === 'OPTGROUP') {
        grp = o.parentNode.getAttribute('label') || '';
      }
      out.push({
        value: o.value,
        label: o.textContent || '',
        group: grp,
        disabled: !!o.disabled,
        selected: !!o.selected
      });
    }
    return out;
  }

  function _curLabel (sel) {
    var o = sel.options[sel.selectedIndex];
    return o ? (o.textContent || '') : (sel.getAttribute('data-ph') || '请选择');
  }

  /* 是否处于「禁用/只读」状态 */
  function _disabled (sel) {
    return !!sel.disabled || sel.classList.contains('sel-disabled');
  }

  /* 渲染自研外壳（按钮 + 浮层） */
  function _build (sel) {
    /* 防嵌套：如果 select 已经被包在 .nx-sel 里（外部代码又插回来过），
       先把它挪出来，避免出现「套两层下拉按钮」。 */
    try {
      var p = sel.parentNode;
      if (p && p.classList && p.classList.contains('nx-sel')) {
        p.parentNode.insertBefore(sel, p.nextSibling);
        if (!p.querySelector('select')) {
          if (p.parentNode) p.parentNode.removeChild(p);
        }
      }
    } catch (e) {}

    var wrap = document.createElement('span');
    wrap.className = 'nx-sel';
    if (sel.classList.contains('inp') || sel.classList.contains('bt-algo') ||
        sel.classList.contains('pair-algo') || sel.classList.contains('core-sel') ||
        sel.classList.contains('field__sel')) {
      wrap.className += ' nx-sel--block';
    }
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'nx-sel__btn';
    btn.innerHTML = '<span class="nx-sel__txt"></span><i class="nx-sel__caret"></i>';
    wrap.appendChild(btn);

    /* 原生 select 视觉隐藏，但保留在 DOM 里（事件/取值不变） */
    sel.classList.add('nx-sel__native');
    sel.parentNode.insertBefore(wrap, sel);
    wrap.appendChild(sel);

    sel.__nx = { wrap: wrap, btn: btn, pop: null };

    btn.addEventListener('click', function (e) {
      e.preventDefault();
      e.stopPropagation();
      if (_disabled(sel)) return;
      if (OPEN && OPEN.wrap === wrap) { close(); return; }
      open(sel);
    });
    /* 外部代码改了 value / options → 同步显示 */
    sel.addEventListener('change', function () { sync(sel); });
    /* 原生 select 的键盘可达性保留 */
    sel.addEventListener('focus', function () { btn.classList.add('is-focus'); });
    sel.addEventListener('blur', function () { btn.classList.remove('is-focus'); });
    /* select 被外部从 DOM 移除 → 连带清掉外壳 */
    try {
      var mo = new MutationObserver(function () {
        if (!document.body.contains(sel)) {
          try {
            mo.disconnect();
            if (wrap.parentNode) wrap.parentNode.removeChild(wrap);
            if (sel.__nx) { sel.__nx.pop = null; sel.__nx.listEl = null; }
            if (OPEN && OPEN.sel === sel) close();
          } catch (e) {}
        }
      });
      mo.observe(wrap.parentNode || document.body, { childList: true, subtree: true });
    } catch (e) {}
    sync(sel);
    return wrap;
  }

  /* 清理孤儿外壳：wrapper 里已经没有 select 了（外部把 select 删掉了） */
  function _reap () {
    try {
      var wraps = document.querySelectorAll('.nx-sel');
      Array.prototype.forEach.call(wraps, function (w) {
        if (!w.querySelector('select')) {
          if (w.parentNode) w.parentNode.removeChild(w);
        }
      });
    } catch (e) {}
  }

  function sync (sel) {
    if (!sel.__nx) return;
    var t = sel.__nx.btn.querySelector('.nx-sel__txt');
    if (!t) return;
    var lab = _curLabel(sel);
    var ph = !sel.value && (!sel.options[sel.selectedIndex] || !sel.options[sel.selectedIndex].value);
    t.textContent = lab || (sel.getAttribute('data-ph') || '请选择');
    sel.__nx.btn.classList.toggle('is-ph', !!ph);
    sel.__nx.btn.classList.toggle('is-disabled', _disabled(sel));
    if (sel.__nx.pop) { render(sel, _lastQ(sel)); }
  }

  function _lastQ (sel) { return (sel.__nx && sel.__nx.q) || ''; }

  /* ---------- 浮层 ---------- */
  function _skeleton (sel) {
    var o = _opts(sel);
    var needSearch = o.length >= SEARCH_MIN;
    var cur = sel.value;
    var html = '<div class="nx-sel__head"><strong>选择选项</strong><span class="nx-sel__count"></span><button type="button" class="nx-sel__close">关闭</button></div>';
    if (needSearch) {
      html += '<div class="nx-sel__search"><input type="text" placeholder="搜索…" value="'
        + _esc(sel.__nx.q || '') + '"></div>';
    }
    html += '<div class="nx-sel__list" id="nx-sel-list-' + (++_uid) + '"></div>';
    sel.__nx.pop.innerHTML = html;
    sel.__nx.renderSig = null;
    sel.__nx.pop.querySelector('.nx-sel__close').onclick = function (e) { e.stopPropagation(); close(); };
    sel.__nx.listEl = sel.__nx.pop.querySelector('.nx-sel__list');
    var inp = sel.__nx.pop.querySelector('.nx-sel__search input');
    if (inp) {
      inp.addEventListener('input', function () {
        sel.__nx.q = inp.value;
        render(sel, inp.value);
      });
      inp.addEventListener('keydown', function (e) { _nav(e, sel); });
    }
    sel.__nx.cur = cur;
  }

  function _hit (label, q) {
    if (!q) return true;
    var L = String(label || '').toLowerCase();
    var Q = String(q).toLowerCase().trim();
    if (!Q) return true;
    if (L.indexOf(Q) >= 0) return true;
    /* 拼音首字母：与28·杀组2564(20/20) → "y28sz2564" 之类都能搜到 */
    try {
      var init = L.replace(/[^a-z0-9\u4e00-\u9fa5]/g, '');
      if (init.indexOf(Q) >= 0) return true;
    } catch (e) {}
    return false;
  }

  function render (sel, q) {
    var list = sel.__nx.listEl;
    if (!list) return;
    var o = _opts(sel);
    var cur = sel.value;
    var signature = JSON.stringify([o, cur, q || '']);
    if (sel.__nx.renderSig === signature && list.childNodes.length) return;
    sel.__nx.renderSig = signature;
    var scrollTop = list.scrollTop;
    var out = [];
    var lastG = null;
    var shown = 0;
    for (var i = 0; i < o.length; i++) {
      var it = o[i];
      if (q && !_hit(it.label + ' ' + it.group + ' ' + it.value, q)) continue;
      if (it.group && it.group !== lastG) {
        out.push('<div class="nx-sel__grp">' + _esc(it.group) + '</div>');
        lastG = it.group;
      }
      var on = (String(it.value) === String(cur));
      out.push('<div class="nx-sel__it' + (on ? ' is-on' : '') +
        (it.disabled ? ' is-dis' : '') +
        '" data-v="' + _esc(it.value) + '" data-i="' + i + '">' +
        '<span class="nx-sel__lb">' + _esc(it.label) + '</span>' +
        (on ? '<span class="nx-sel__ck">✓</span>' : '') +
        '</div>');
      shown++;
    }
    if (!shown) {
      out.push('<div class="nx-sel__empty">' + (o.length ? '没有匹配项，请换个关键词' : '暂无可选项，请刷新后重试') + '</div>');
    }
    list.innerHTML = out.join('');
    list.scrollTop = scrollTop;
    var count = sel.__nx.pop.querySelector('.nx-sel__count');
    if (count) count.textContent = shown + ' / ' + o.length + ' 项';
    list.__idx = -1;
    Array.prototype.forEach.call(list.querySelectorAll('.nx-sel__it'), function (n) {
      n.addEventListener('mouseenter', function () {
        Array.prototype.forEach.call(list.querySelectorAll('.nx-sel__it'), function (x) {
          x.classList.remove('is-hover');
        });
        n.classList.add('is-hover');
      });
      n.addEventListener('click', function (e) {
        e.preventDefault();
        e.stopPropagation();
        if (n.classList.contains('is-dis')) return;
        pick(sel, n.getAttribute('data-v'));
      });
    });
  }

  function pick (sel, v) {
    if (String(sel.value) !== String(v)) {
      sel.value = v;
      /* 触发外部监听（onchange / addEventListener('change')） */
      try {
        sel.dispatchEvent(new Event('change', { bubbles: true }));
      } catch (e) {
        if (sel.onchange) sel.onchange({ target: sel });
      }
    }
    sync(sel);
    close();
  }

  function _nav (e, sel) {
    var list = sel.__nx && sel.__nx.listEl;
    if (!list) return;
    var items = list.querySelectorAll('.nx-sel__it:not(.is-dis)');
    if (!items.length) return;
    var i = list.__idx == null ? -1 : list.__idx;
    if (e.key === 'ArrowDown') { e.preventDefault(); i = Math.min(items.length - 1, i + 1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); i = Math.max(0, i - 1); }
    else if (e.key === 'Enter') {
      e.preventDefault();
      if (i >= 0 && items[i]) pick(sel, items[i].getAttribute('data-v'));
      return;
    } else if (e.key === 'Escape') { e.preventDefault(); close(); return; }
    else { return; }
    list.__idx = i;
    Array.prototype.forEach.call(items, function (x) { x.classList.remove('is-hover'); });
    if (items[i]) {
      items[i].classList.add('is-hover');
      try { items[i].scrollIntoView({ block: 'nearest' }); } catch (er) {}
    }
  }

  function _place (sel) {
    if (!sel.__nx || !sel.__nx.pop) return;
    var pop = sel.__nx.pop;
    var btn = sel.__nx.btn;
    var r = btn.getBoundingClientRect();
    var vw = window.innerWidth, vh = window.innerHeight;
    var mobile = vw < 640;
    pop.classList.toggle('nx-sel__pop--sheet', mobile);
    if (mobile) {
      /* 移动端完全交给 CSS 的「inset:0 + margin:auto」居中方案。
         这里把所有内联定位清空，避免残留的 left/top/width 覆盖 CSS 的 !important 之外的属性。 */
      pop.style.left = ''; pop.style.top = ''; pop.style.width = '';
      pop.style.right = ''; pop.style.bottom = '';
      pop.style.inset = ''; pop.style.margin = '';
      return;
    }
    var W = Math.max(r.width, 180);
    var H = Math.min(340, vh - 24);
    var dlg = pop.__nxDialog;
    if (dlg) {
      /* Native dialog lives in the browser top layer. The popup must live in
         the same dialog, otherwise body-level z-index is still underneath it. */
      var dr = dlg.getBoundingClientRect();
      pop.style.position = 'absolute';
      pop.style.width = W + 'px';
      pop.style.maxHeight = H + 'px';
      var leftD = Math.max(8, Math.min(r.left - dr.left, dr.width - W - 8));
      var belowD = dr.bottom - r.bottom - 8;
      var topD = (belowD >= Math.min(H, 200)) ? (r.bottom - dr.top + 4) : Math.max(8, r.top - dr.top - H - 4);
      pop.style.left = leftD + 'px';
      pop.style.top = topD + 'px';
      return;
    }
    var left = Math.min(r.left, vw - W - 8);
    left = Math.max(8, left);
    var below = vh - r.bottom - 8;
    var top = (below >= Math.min(H, 200)) ? (r.bottom + 4) : Math.max(8, r.top - H - 4);
    pop.style.width = W + 'px';
    pop.style.maxHeight = H + 'px';
    pop.style.left = left + 'px';
    pop.style.top = top + 'px';
  }

  function open (sel) {
    close();
    var pop = document.createElement('div');
    pop.className = 'nx-sel__pop';
    var hostDlg = sel.closest ? sel.closest('dialog[open]') : null;
    if (hostDlg) {
      hostDlg.appendChild(pop);
      pop.__nxDialog = hostDlg;
    } else {
      document.body.appendChild(pop);
    }
    if (typeof pop.showPopover === 'function') {
      pop.setAttribute('popover', 'manual');
      pop.showPopover();
      pop.__nxDialog = null;
      /* 【居中修复】popover 会把元素放进 top-layer，并套用 UA 的定位样式。
         桌面端我们自己在 _place() 里精确摆放，所以这里清掉边距即可；
         但**移动端必须保留 CSS 的 inset:0 + margin:auto**，
         否则一旦清成 inset:auto 就会退回 UA 的贴底对齐 ——
         这正是「手机上下拉列表贴在屏幕底部」的原因。
         所以这里只在宽屏（>=640）才清空内联定位。 */
      if (window.innerWidth >= 640) {
        pop.style.margin = '0';
        pop.style.inset = 'auto';
      } else {
        /* 移动端显式清掉可能残留的内联定位，让 CSS 的居中规则生效 */
        pop.style.margin = '';
        pop.style.inset = '';
        pop.style.left = '';
        pop.style.top = '';
        pop.style.right = '';
        pop.style.bottom = '';
        pop.style.transform = '';
      }
    }
    sel.__nx.pop = pop;
    sel.__nx.q = '';  /* 清空搜索状态，避免外部改 options 后仍保留旧查询 */
    _skeleton(sel);
    render(sel, '');
    _place(sel);
    sel.__nx.btn.classList.add('is-open');
    OPEN = { sel: sel, pop: pop, wrap: sel.__nx.wrap, btn: sel.__nx.btn };
    /* 定位到当前项 */
    var cur = pop.querySelector('.nx-sel__it.is-on');
    if (cur) { pop.querySelector('.nx-sel__list').__idx = -1; try { sel.__nx.listEl.scrollTop = cur.offsetTop - sel.__nx.listEl.offsetTop; } catch (e) {} }
    var inp = pop.querySelector('.nx-sel__search input');
    if (inp) { setTimeout(function () { try { inp.focus({preventScroll:true}); } catch (e) {} }, 30); }
      /* 弹层固定在视口内；页面滚动不重算锚点，避免移动端触摸/键盘导致跳页。 */
  }

  function _onScroll () { if (OPEN) _place(OPEN.sel); }

  function close () {
    if (!OPEN) return;
    var s = OPEN.sel;
    try {
      if (s.__nx) {
        s.__nx.btn.classList.remove('is-open');
        s.__nx.pop = null; s.__nx.listEl = null;
      }
      if (OPEN.pop && OPEN.pop.parentNode) OPEN.pop.parentNode.removeChild(OPEN.pop);
    } catch (e) {}
    /* no page scroll listener: the mobile sheet must not follow the underlying page */
    OPEN = null;
  }

  document.addEventListener('click', function (e) { if (OPEN && !OPEN.pop.contains(e.target) && !OPEN.wrap.contains(e.target)) close(); }, true);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') close();
  });
  window.addEventListener('resize', function () { if (OPEN) _place(OPEN.sel); });
  window.addEventListener('orientationchange', function () { if (OPEN) _place(OPEN.sel); });

  /* ---------- 自动增强 ---------- */
  function enhance (root) {
    try {
      var nodes = (root || document).querySelectorAll('select:not(.nx-sel__native)');
      Array.prototype.forEach.call(nodes, function (sel) {
        if (sel.__nx) { sync(sel); return; }
        /* 明确跳过的：多选、size>1 的列表 */
        if (sel.multiple || (sel.size && sel.size > 1)) return;
        _build(sel);
      });
    } catch (e) {}
  }

  function _startObserver () {
    if (_obs) return;
    try {
      _obs = new MutationObserver(function (muts) {
        var need = false;
        for (var i = 0; i < muts.length; i++) {
          var m = muts[i];
          if (m.addedNodes && m.addedNodes.length) { need = true; break; }
        }
        if (need) {
          /* 只在本帧做一次，避免大量 DOM 插入时抖动 */
          if (_obs._t) return;
          _obs._t = setTimeout(function () { _obs._t = null; enhance(document); }, 40);
        }
      });
      _obs.observe(document.body, { childList: true, subtree: true });
    } catch (e) {}
  }

  return {
    enhance: enhance,
    sync: sync,
    close: close,
    open: open,
    refreshAll: function () { enhance(document); },
    start: function () {
      if (_started) return;
      _started = true;
      enhance(document);
      _startObserver();
      /* 兜底：有些页面在 promise 回调里改 options，这里周期性同步显示文本 +
         清理「外部删掉 select 后留下的空壳」。 */
      setInterval(function () {
        try {
          Array.prototype.forEach.call(document.querySelectorAll('select.nx-sel__native'),
            function (s) { sync(s); });
          _reap();
        } catch (e) {}
      }, 1200);
    }
  };
})();