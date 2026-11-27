/* 战神飞投 · 投注引擎区适配器
   依据快照 战神飞投 - 算法 预测 自动投注 (1).mht 逐字对齐：
   - 12 张策略卡同屏全量渲染（真实页为单一 grid，非 Tab 过滤）
   - Tab 三个分组仅作高亮 + 滚动定位（真实页为 Flip 动画容器 data-flip-id）
   - 分组 / 卡名 / 顺序 / flip-id 全部取自快照
   常规玩法: 常规投注 / 跟开模式 / 跟投模式 / 算法大厅
   计划玩法: 智能预测 / 球类投注 / 长龙捕手 / 遗漏追号
   追号玩法: 规则引擎 / 多规则模式 / 均值策略 / 关联追号  */
(function (global) {
  'use strict';

  var CARDS = [
    { id:'regular',        g:'regular', name:'常规投注',   ico:'wand',     tags:['定投','平注','0 条内容','固定金额 未设'] },
    { id:'follow_draw',    g:'regular', name:'跟开模式',   ico:'layers',   tags:['跟开','大小','单双','龙虎','ABC球','平注'] },
    { id:'follow_bet',     g:'regular', name:'跟投模式',   ico:'users',    tags:['跟投','0 个任务','平注'] },
    { id:'algorithm_hall', g:'regular', name:'算法大厅',   ico:'brain',    tags:['同步大厅','平注','未选类型','固定金额 未设'] },
    { id:'smart_predict',  g:'plan',    name:'智能预测',   ico:'sparkles', tags:['未选类型','平注','全部齐备','固定金额 未设'] },
    { id:'ball_bet',       g:'plan',    name:'球类投注',   ico:'target',   tags:['0 个任务','0 个启用','A0 · B0 · C0'] },
    { id:'dragon_catcher', g:'plan',    name:'长龙捕手',   ico:'dragon',   tags:['未启用形态','平注','大小/单双/组合/龙虎合/边中','固定金额 未设'] },
    { id:'missing_chase',  g:'plan',    name:'遗漏追号',   ico:'search',   tags:['0 个任务','0 个启用','0 条内容','未配置'] },
    { id:'rule_engine',    g:'chase',   name:'规则引擎',   ico:'rule',     tags:['0 个任务','0 个启用','观察 0 条','下注 0 条'] },
    { id:'rule_pool',      g:'chase',   name:'多规则模式', ico:'layers',   tags:['0 个任务','0 条规则'] },
    { id:'mean_strategy',  g:'chase',   name:'均值策略',   ico:'sigma',    tags:['0 个任务','0 个启用','下注 0 条'] },
    { id:'corr_chase',     g:'chase',   name:'关联追号',   ico:'link',     tags:['出xx之后','平注','前5个','未配置'] }
  ];

  var ICONS = {
    wand:'<path d="m21.64 3.64-1.28-1.28a1.21 1.21 0 0 0-1.72 0L2.36 18.64a1.21 1.21 0 0 0 0 1.72l1.28 1.28a1.2 1.2 0 0 0 1.72 0L21.64 5.36a1.2 1.2 0 0 0 0-1.72"></path><path d="m14 7 3 3"></path>',
    layers:'<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"></path><path d="m22 12.5-8.58 3.91a2 2 0 0 1-1.66 0L2.6 12.5"></path>',
    users:'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"></path><circle cx="9" cy="7" r="4"></circle><path d="M22 21v-2a4 4 0 0 0-3-3.87"></path>',
    brain:'<path d="M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z"></path><path d="M12 5a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z"></path>',
    sparkles:'<path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z"></path>',
    target:'<circle cx="12" cy="12" r="10"></circle><circle cx="12" cy="12" r="6"></circle><circle cx="12" cy="12" r="2"></circle>',
    dragon:'<path d="M2 12h6l2-5 3 10 2-5h7"></path>',
    search:'<circle cx="11" cy="11" r="8"></circle><path d="m21 21-4.3-4.3"></path>',
    rule:'<path d="M9 11l3 3L22 4"></path><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"></path>',
    sigma:'<path d="M18 7V5a1 1 0 0 0-1-1H6l6 8-6 8h11a1 1 0 0 0 1-1v-2"></path>',
    link:'<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"></path><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"></path>'
  };

  function icon(k, cls) {
    return '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none"' +
      ' stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"' +
      ' class="' + (cls || '') + '" aria-hidden="true">' + (ICONS[k] || ICONS.wand) + '</svg>';
  }
  var CFG_ICON = '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none"' +
    ' stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"' +
    ' class="eng-cfg-icon" aria-hidden="true"><path d="M9.671 4.136a2.34 2.34 0 0 1 4.659 0 2.34 2.34 0 0 0 3.319 1.915 2.34 2.34 0 0 1 2.33 4.033 2.34 2.34 0 0 0 0 3.831 2.34 2.34 0 0 1-2.33 4.033 2.34 2.34 0 0 0-3.319 1.915 2.34 2.34 0 0 1-4.659 0 2.34 2.34 0 0 0-3.32-1.915 2.34 2.34 0 0 1-2.33-4.033 2.34 2.34 0 0 0 0-3.831A2.34 2.34 0 0 1 6.35 6.051a2.34 2.34 0 0 0 3.319-1.915"></path><circle cx="12" cy="12" r="3"></circle></svg>';

  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'"'})[c]; }); }

  function cardHTML(c) {
    var tags = c.tags.map(function (t, k) {
      return '<span class="eng-tag' + (k < 2 ? ' is-key' : '') + '">' + esc(t) + '</span>';
    }).join('');
    return '<div class="eng-slide" data-flip-id="' + c.id + '">' +
      '<article class="eng-strat" data-group="' + c.g + '" data-card="' + c.id + '">' +
        '<header class="eng-strat-head">' +
          '<div class="eng-strat-head-l">' +
            '<div class="eng-strat-ico">' + icon(c.ico, 'eng-strat-svg') + '</div>' +
            '<h3 class="eng-strat-name">' + esc(c.name) + '</h3>' +
          '</div>' +
          '<button type="button" role="switch" aria-checked="false" aria-label="' + esc(c.name) + ' 开关" class="tgl"><span class="tgl-dot"></span></button>' +
        '</header>' +
        '<div class="eng-strat-tags">' + tags + '</div>' +
        '<footer class="eng-strat-foot">' +
          '<span class="eng-strat-state">未启用</span>' +
          '<button type="button" class="eng-cfg" disabled>' + CFG_ICON + '<span>配置</span></button>' +
        '</footer>' +
      '</article>' +
    '</div>';
  }

  /* 全量渲染 12 卡（真实页为单一 grid，无 Tab 过滤） */
  function renderAll() {
    var grid = document.getElementById('engGrid');
    if (!grid) return 0;
    grid.innerHTML = CARDS.map(cardHTML).join('');
    return CARDS.length;
  }

  function renderTabs(active) {
    var bar = document.getElementById('engTabs');
    if (!bar) return;
    Array.prototype.forEach.call(bar.querySelectorAll('.eng-tab'), function (b) {
      b.classList.toggle('is-on', b.getAttribute('data-tab') === active);
    });
  }

  function countEnabled() {
    var n = 0;
    Array.prototype.forEach.call(document.querySelectorAll('#engGrid .eng-strat'), function (a) {
      var sw = a.querySelector('.tgl');
      if (sw && sw.getAttribute('aria-checked') === 'true') n++;
    });
    return n;
  }

  function updateTabCounts() {
    var en = {};
    Array.prototype.forEach.call(document.querySelectorAll('#engGrid .eng-strat'), function (a) {
      var sw = a.querySelector('.tgl');
      var g = a.getAttribute('data-group');
      en[g] = en[g] || 0;
      if (sw && sw.getAttribute('aria-checked') === 'true') en[g]++;
    });
    Array.prototype.forEach.call(document.querySelectorAll('#engTabs .eng-tab'), function (b) {
      var g = b.getAttribute('data-tab');
      var sp = b.querySelector('.eng-tab-cnt');
      if (sp) sp.textContent = '已启用:' + (en[g] || 0);
    });
  }

  var STATE = { tab: 'regular' };

  /* 点击分组 Tab：高亮 + 滚动到该组第一张卡 */
  function gotoGroup(g) {
    STATE.tab = g;
    renderTabs(g);
    var el = document.querySelector('#engGrid .eng-slide[data-flip-id="' + g + '"]') ||
             document.querySelector('#engGrid .eng-strat[data-group="' + g + '"]');
    if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  function boot() {
    if (!document.getElementById('engGrid')) return;
    /* 幂等：首次 boot 才渲染与绑监听；重复调用直接返回，
       否则会重写 grid.innerHTML 销毁已绑监听与已切换的开关状态。 */
    if (document.documentElement.dataset.engBound === '1') return;
    document.documentElement.dataset.engBound = '1';

    renderAll();
    renderTabs(STATE.tab);

    var tabs = document.getElementById('engTabs');
    if (tabs) {
      tabs.addEventListener('click', function (e) {
        var b = e.target.closest ? e.target.closest('.eng-tab') : null;
        if (!b) return;
        var g = b.getAttribute('data-tab');
        if (g) gotoGroup(g);
      });
    }
    var grid = document.getElementById('engGrid');
    if (grid) {
      grid.addEventListener('click', function (e) {
        var sw = e.target.closest ? e.target.closest('.tgl') : null;
        if (sw) {
          var on = sw.getAttribute('aria-checked') === 'true';
          sw.setAttribute('aria-checked', on ? 'false' : 'true');
          var art = sw.closest('.eng-strat');
          var st = art && art.querySelector('.eng-strat-state');
          if (st) { st.textContent = on ? '未启用' : '已启用'; st.classList.toggle('is-on', !on); }
          var cfg = art && art.querySelector('.eng-cfg');
          if (cfg) cfg.disabled = on;
          updateTabCounts();
        }
      });
    }
  }

  /* 兼容：脚本可能在 DOM 已就绪后才注入（如 SPA 动态挂载 / jsdom 校验），
     若 DOM 尚未解析完则等 DOMContentLoaded，否则立即启动。
     并在两个时机都兜底尝试一次 boot，避免 readyState 判定失效导致不渲染。 */
  function safeBoot() {
    try { boot(); } catch (e) {
      if (global.console && console.warn) console.warn('[TGEngine] boot failed:', e && e.message);
    }
  }
  if (document.getElementById('engGrid')) {
    /* 目标容器已存在：说明 DOM 已可用，直接启动（覆盖 SPA 动态注入 / jsdom 场景） */
    safeBoot();
  } else if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', safeBoot);
    if (global.setTimeout) global.setTimeout(safeBoot, 0);
  } else {
    safeBoot();
  }
  /* 对外暴露：宿主/校验脚本可在挂载后手动调用 boot / renderAll */
  global.TGEngine = {
    CARDS: CARDS,
    boot: safeBoot,
    renderAll: renderAll,
    renderTabs: renderTabs,
    gotoGroup: gotoGroup,
    countEnabled: countEnabled,
    STATE: STATE
  };
})(typeof window !== 'undefined' ? window : globalThis);