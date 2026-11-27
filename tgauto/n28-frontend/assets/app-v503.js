/* ============================================================
   app.js —— 主框架逻辑
   ------------------------------------------------------------
   哈希路由 SPA：#/overview  #/strategy  #/plan
               #/history  #/admin
   所有数据请求走 request()（见 mock.js），
   页面里不直接碰 Store，方便整层替换成真实 API。
   ============================================================ */

/* ---------- 小图标（内联 SVG，无 emoji） ---------- */
var IC = {
  grip: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/></svg>',
  list: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1"/><circle cx="3.5" cy="12" r="1"/><circle cx="3.5" cy="18" r="1"/></svg>',
  trend: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/></svg>',
  shield: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z"/><path d="M9 12l2 2 4-4"/></svg>',
  clock: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
  gear: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M19 12a7 7 0 0 0-.1-1.2l2-1.5-2-3.4-2.3 1a7 7 0 0 0-2-1.2L14.2 3h-4l-.4 2.5a7 7 0 0 0-2 1.2l-2.3-1-2 3.4 2 1.5A7 7 0 0 0 5 12c0 .4 0 .8.1 1.2l-2 1.5 2 3.4 2.3-1a7 7 0 0 0 2 1.2l.4 2.5h4l.4-2.5a7 7 0 0 0 2-1.2l2.3 1 2-3.4-2-1.5c.1-.4.1-.8.1-1.2z"/></svg>',
  user: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6 8-6s8 2 8 6"/></svg>',
  users: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.4 2.9-5.5 6.5-5.5s6.5 2.1 6.5 5.5"/><circle cx="17" cy="9" r="2.8"/><path d="M16 14.6c3 .2 5.5 2.1 5.5 5"/></svg>',
  moon: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 13.5A8.5 8.5 0 1 1 10.5 4a7 7 0 0 0 9.5 9.5z"/></svg>',
  sun:  '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M19.1 4.9L17 7M7 17l-2.1 2.1"/></svg>',
  refresh: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.6-6.4"/><path d="M21 3v6h-6"/></svg>',
  plus: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>',
  wallet: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="6" width="18" height="13" rx="1"/><path d="M16 12h3"/><path d="M3 9h18"/></svg>',
  hub: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 17.5h3M17.5 14v3.5M14 21h7"/></svg>',
  search: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M16.5 16.5L21 21"/></svg>',
  power: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v9"/><path d="M6.3 6.3a8 8 0 1 0 11.4 0"/></svg>',
  toggle: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="7" width="18" height="10" rx="5"/><circle cx="8" cy="12" r="3"/></svg>',
  chat: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 21l1.9-5.4A8 8 0 1 1 21 12z"/></svg>',
  menu: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M3 12h18M3 18h18"/></svg>',
  chart: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 20h18M6 16v-4M10 16V8M14 16v-6M18 16V5"/></svg>',
  target: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.2"/></svg>',
  follow: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12h2v6h4M15 17l5-2-2-4-3-2-1 2z"/><path d="M9 8.5A3.5 3.5 0 1 1 16 8a4 4 0 0 0-7 .5z"/></svg>',
  tool: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L4 17l3 3 5.3-5.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.4-2.4z"/></svg>',
  server: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="7" rx="1"/><rect x="3" y="13" width="18" height="7" rx="1"/><path d="M7 7.5h.01M7 16.5h.01M11 7.5h.01M11 16.5h.01"/></svg>',
  /* 【mk123】补上缺失的 bolt（之前引用 IC.bolt 会输出 undefined） */
  bolt: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M13 2L4.5 13H11l-1 9 8.5-11H12z"/></svg>',
  /* 【mk401】抢红包专用图标：泰达币（USDT）符号 ₮
     设计说明：外圈圆环 + 内部「₮」字形（Tether 标志）。
       顶横 y=8.1，竖笔 8.1→15.9，中横 y=11.7
       字高 7.8，中心正好落在 12（与圆环同心，不偏上不偏下）
       中横宽 6.4 < 顶横 8.8，比值 0.73，避免看成「工」字
     全站图标都是 stroke 描边（fill:none），这里同样只描边、不填充；
     外圈 r=9 与 IC.clock / IC.target 完全同半径，笔画也是同一条 1.5，
     所以在侧栏里与其它图标的视觉重量一致。 */
  usdt: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M7.6 8.1h8.8"/><path d="M12 8.1v7.8"/><path d="M8.8 11.7h6.4"/></svg>',
};

/* ============================================================
   【mk140】触屏 hover 粘滞根治（不再依赖 CSS 媒体查询）

   上一版（mk139）用 @media (hover:none) 在部分安卓浏览器上不生效：
   有些 WebView / Chrome 版本在「触摸屏 + 鼠标指针」混合的 UA 下
   仍然报告 hover:hover，媒体查询命中失败，抽屉里点过的项就一直高亮。

   这版改为「运行时判断 + 动态注入 <style>」：
     · 用 matchMedia('(hover:none)') 判断，再兜底 ontouchstart
     · 注入的 <style> 追加到 <head> 末尾 → 顺序必然在 style.css 之后
     · 选择器一律带 .sider / html 前缀做特异性兜底
   桌面鼠标（hover:hover 且无 touchstart）完全不注入，零影响。
   ============================================================ */
var TOUCH_FIX_CSS = [
  'html.touch-nohover .nav-item:hover{background:transparent;color:var(--muted)}',
  'html.touch-nohover .nav-item:hover svg{opacity:.75}',
  'html.touch-nohover .nav-item.nav-act:hover{background:transparent}',
  'html.touch-nohover .nav-item.danger-item:hover{color:var(--muted)}',
  'html.touch-nohover .sider-tg:hover{border-color:var(--line);background:var(--surface-2)}',
  'html.touch-nohover .sider-tg:hover .sider-tg__go{transform:none}',
  'html.touch-nohover .sider-tg--alt:hover{background:linear-gradient(96deg,#f5c542,#e8a91f);border-color:#d99f16}',
  'html.touch-nohover .sider .sider-brand:hover{border-color:var(--line);background:var(--surface)}',
  'html.touch-nohover .sider-acct:hover{border-color:var(--line);background:var(--surface-2)}',
  /* 卡片 / 统计块在触屏上也别留下 hover 阴影 */
  'html.touch-nohover .card:hover{border-color:var(--line)}',
  'html.touch-nohover .stat:hover{border-color:var(--line);transform:none}',
  'html.touch-nohover .hall-card:hover,html.touch-nohover .algo-card:hover{border-color:var(--line)}',
  /* 按压反馈（替代 hover 的手感） */
  'html.touch-nohover .nav-item:active{background:var(--sel)}',
  'html.touch-nohover .sider-tg:active{background:var(--hover);border-color:var(--line-strong)}',
  'html.touch-nohover .sider .sider-brand:active{background:var(--hover)}',
].join('\n');

function isTouchNoHover () {
  var noHover = false;
  try {
    noHover = window.matchMedia && window.matchMedia('(hover: none)').matches;
  } catch (e) {}
  /* 兜底：有触摸事件能力且屏幕偏小 → 也按触屏处理 */
  var hasTouch = ('ontouchstart' in window) ||
                 (navigator.maxTouchPoints > 0) ||
                 (navigator.msMaxTouchPoints > 0);
  if (!noHover && hasTouch) noHover = true;
  /* 但如果设备同时支持真正的 hover（带鼠标的混合设备大屏），就不注入 */
  try {
    if (noHover && window.matchMedia && window.matchMedia('(hover: hover)').matches &&
        Math.min(window.innerWidth, window.innerHeight) > 900) {
      noHover = false;
    }
  } catch (e) {}
  return !!noHover;
}

(function installTouchFix () {
  if (!isTouchNoHover()) return;
  try {
    document.documentElement.classList.add('touch-nohover');
    var st = document.createElement('style');
    st.id = 'mk140-touch-fix';
    st.appendChild(document.createTextNode(TOUCH_FIX_CSS));
    (document.head || document.documentElement).appendChild(st);
  } catch (e) {}
})();

/* ---------- 路由表 ---------- */
var ROUTES = {
  overview: { title: '总览',      desc: '账户余额、今日盈亏与最近下注', icon: IC.grip,   render: renderOverview },
  engine:   { title: '投注引擎',  desc: '引擎启停与运行状态', icon: IC.power, render: renderEngine },
  tg:        { title: 'TG 账号',  desc: '绑定 Telegram 账号、查询余额、管理投注窗口', icon: IC.chat, render: renderTg },
  history:  { title: '开奖历史',  desc: '开奖记录表格，期号与尾数筛选',           icon: IC.clock,  render: renderHistory },
  admin:    { title: '账号',      desc: '账号信息、改密与登录日志', icon: IC.user,  render: renderAdmin },
  plays:    { title: '投注配置',  desc: '12 玩法参数与下注配置（对接 tgauto）',   icon: IC.toggle, render: renderPlays },
  algo:     { title: '算法大厅',  desc: '计划预测：杀码/单双/大小/不定位，命中率与连挂',  icon: IC.chart,  render: renderAlgo },
  strategy: { title: '策略大厅',  desc: '策略列表与命中率（对接 tgauto 名人堂）',  icon: IC.target, render: renderStrategy },
  report:   { title: '自动报数',  desc: '把算法大厅杀组结果每期自动播报到指定群', icon: IC.bolt,   render: renderReport },
  redpacket: { title: '自动抢红包', desc: '在指定群里自动领取普通按钮红包（不处理任何验证码）', icon: IC.usdt, render: renderRedpacket },
  notice:   { title: '服务通知', desc: '接收 Telegram 官方服务通知（登录验证码）', icon: IC.bolt, render: renderServiceNotice },
  follow:   { title: '跟投模式',  desc: '自动跟注配置与统计（对接 tgauto follow）',icon: IC.follow, render: renderFollow },
  adminpanel: { title: '管理后台', desc: '用户管理、卡密系统、数据查看（仅管理员）', icon: IC.server, render: renderAdminPanel },
};

function parseHash () {
  var h = (location.hash || '#/overview').replace(/^#\//, '');
  if (!ROUTES[h]) h = 'overview';
  return h;
}

/* 【mk448】取消「免费版」概念：站点永久只有 VIP 版
   ------------------------------------------------------------------
   用户要求（原话）：
     「取消免费版这个功能，后台的话永久只有 VIP 版。如果用户没有充值 VIP
       或者是没有时长了，点开任何功能都会显示上一把小锁，提示卡密已到期，
       下面是输入卡密的页面」

   改法：
     · VIP_ONLY_ROUTES / VIP_LOCK_ROUTES 的区分全部作废
     · **所有业务页面**都要求「VIP 有效」，否则一律锁屏
     · plan 字段不再参与判断 —— 只看 vip_expire 是否还有效
       （历史数据里 plan='free'/None 的人很多，按 plan 判断会误锁/误放）
     · 不锁的只有：账号页（要能改密码、看自己的信息）、开奖历史（公开数据）
   ------------------------------------------------------------------ */
/* 【mk450】用户明确要求：这四个**不用 VIP 也能查看**
     投注配置 / 算法大厅 / 策略大厅 / TG 账号
   原因很实际：新用户进来先要能看见"有什么功能、算法长什么样"，
   一进站全是锁他不会充值，只会走人。
   真正的付费点不在这里，而在「投注引擎 / 自动报数 / 抢红包 / 跟投」——
   这些是**会自动花钱下注**的，到期必须停。
   ------------------------------------------------------------------ */
var VIP_LOCK_ROUTES = {
  /* 需要 VIP：会自动执行、会产生花费的 */
  engine: 1, report: 1, redpacket: 1, notice: 1, follow: 1,
  /* 总览里含余额/盈亏等运营数据，也锁 */
  overview: 1
};
/* 【mk450】无需 VIP，任何用户都能查看（含没充值 / 已到期） */
var VIP_FREE_ROUTES = {
  /* 自救 & 公开数据 */
  admin: 1, history: 1,
  /* 用户要求放开的四个 */
  plays: 1, algo: 1, strategy: 1, tg: 1
};

/* 【mk448 修复】VIP_STATE 声明必须保留 —— 上一版替换这段时误删了它，
   导致全站 JS 第一行就 `VIP_STATE is not defined`，锁屏彻底失效。 */
var VIP_STATE = {
  loaded: false, ok: true, expire: '', daysLeft: 0,
  isAdmin: false, plan: 'free', freeModeEnabled: true
};

function vipIsLocked (key) {
  if (VIP_FREE_ROUTES[key]) return false;
  if (VIP_STATE.isAdmin) return false;
  if (!VIP_STATE.loaded) return false;      // 状态未就绪先放行，避免误锁
  if (!VIP_LOCK_ROUTES[key]) return false;  // 非业务页不锁
  /* 【mk448】只看有效期，不看 plan */
  return !VIP_STATE.ok;
}

function renderVipLock (root, key) {
  var exp = VIP_STATE.expire || '';
  var title = (ROUTES[key] && ROUTES[key].title) || '该页面';
  /* 【mk448】统一文案：没有有效时长 → 一律「卡密已到期」
     分两种情况只是为了把到期时间告诉用户，语气统一。 */
  var msg;
  if (exp) {
    msg = '卡密已到期（到期时间 ' + esc(exp) + '），请兑换新卡密继续使用';
  } else {
    msg = '卡密已到期，请兑换卡密后使用';
  }
  root.innerHTML =
    '<div class="vip-lock">' +
      '<div class="vip-lock__icon">🔒</div>' +
      '<div class="vip-lock__title">' + esc(title) + '</div>' +
      '<div class="vip-lock__msg">' + esc(msg) + '</div>' +
      '<div class="vip-lock__box">' +
        '<div class="vip-lock__boxhd">兑换卡密</div>' +
        '<label class="fg"><span>卡密</span>' +
          '<input type="text" id="vlock-code" placeholder="XXXX-XXXX-XXXX-XXXX" autocomplete="off" spellcheck="false">' +
        '</label>' +
        '<div class="vip-lock__ft">' +
          '<span class="muted" id="vlock-msg"></span>' +
          '<button class="btn primary" id="vlock-go">立即激活</button>' +
        '</div>' +
      '</div>' +
      '<a class="vip-lock__link" href="#/admin">前往账号页查看详情 →</a>' +
    '</div>';
  var btn = document.getElementById('vlock-go');
  var inp = document.getElementById('vlock-code');
  var msgEl = document.getElementById('vlock-msg');
  function say(t, cls) {
    if (!msgEl) return;
    msgEl.textContent = t || '';
    msgEl.className = 'muted' + (cls ? ' ' + cls : '');
  }
  inp.oninput = function () {
    var v = String(inp.value || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
    var out = [];
    for (var i = 0; i < v.length && i < 16; i += 4) out.push(v.substr(i, 4));
    inp.value = out.join('-');
  };
  inp.onkeydown = function (e) { if (e.key === 'Enter') btn.click(); };
  btn.onclick = function () {
    var code = String(inp.value || '').trim().toUpperCase();
    if (!code) { say('请输入卡密', 'bad'); return; }
    btn.disabled = true;
    say('激活中…');
    request('/user/redeem', { method: 'POST', body: { code: code }, strict: true })
      .then(function (res) {
        btn.disabled = false;
        if (res && res.ok) {
          var d = (res.raw && res.raw.data) || {};
          say('激活成功' + (d.days ? '，会员 +' + d.days + ' 天' : ''), 'ok');
          toast('激活成功');
          /* 刷新 VIP 状态后重绘当前页 */
          loadVipState().then(function () { App.route(); });
        } else {
          say((res && res.error) || '激活失败', 'bad');
        }
      })
      .catch(function () { btn.disabled = false; say('网络错误，请重试', 'bad'); });
  };
}

/* 拉取 VIP 状态（登录后调用一次，兑换后刷新） */
function loadVipState () {
  return request('/user/info').then(function (res) {
    var u = (res && res.data) || {};
    var exp = u.vip_expire && u.vip_expire !== '—' ? u.vip_expire : '';
    VIP_STATE.expire = exp;
    VIP_STATE.ok = (u.vip_ok !== false) && !!exp;
    VIP_STATE.daysLeft = u.vip_days_left || 0;
    VIP_STATE.isAdmin = !!u.is_admin;
    VIP_STATE.plan = u.plan || 'free';
    VIP_STATE.freeModeEnabled = (u.free_mode_enabled !== false);
    VIP_STATE.loaded = true;
    return VIP_STATE;
  }).catch(function () {
    /* 请求失败：按免费版处理，绝不误锁 */
    VIP_STATE.plan = 'free';
    VIP_STATE.loaded = true;
    return VIP_STATE;
  });
}

/* ---------- 主题（固定纸白，不提供切换） ---------- */
var Theme = {
  get: function () { return 'light'; },
  apply: function () { document.documentElement.setAttribute('data-theme', 'light'); },
};

/* ---------- 登录门禁：未登录不渲染任何内容，直接进登录页 ---------- */
function isAuthPage () {
  return /login\.html|register\.html|password\.html/.test(location.pathname + location.hash);
}
function gotoLogin () {
  if (typeof onAuthExpired === 'function') { onAuthExpired(); return; }
  try { localStorage.removeItem('n28-token'); localStorage.removeItem('n28-user'); } catch (e) {}
  if (!isAuthPage()) location.replace('login.html');
}
function ensureAuth () {
  if (Auth.get()) return Promise.resolve(true);
  gotoLogin();
  return Promise.resolve(false);
}

/* ============================================================
   权限：管理员状态
   后端 /api/admin/* 全部有 require_admin 闸门（普通用户 403），
   前端这里再做一层：非管理员不显示「管理后台」入口，直连 hash 也会被挡。
   判定来源：/api/user/info 返回的 is_admin（后端 _user_public 提供）。
   ============================================================ */
var Perm = {
  isAdmin: false,       // 是否管理员（由后端确认，不信任本地存储）
  ready: false,         // 是否已完成一次判定
  _waiters: [],
  /* 拉取并缓存管理员身份；force=true 强制重查 */
  load: function (force) {
    if (this.ready && !force) return Promise.resolve(this.isAdmin);
    var self = this;
    return new Promise(function (resolve) {
      request('/user/info').then(function (res) {
        var d = (res && res.data) || {};
        self.isAdmin = !!(res && res.ok && d.is_admin);
        self.ready = true;
        resolve(self.isAdmin);
      }).catch(function () {
        self.isAdmin = false; self.ready = true; resolve(false);
      });
    });
  },
  /* 供导航构建时同步读取（未就绪时先按非管理员处理，随后 route 会重绘） */
  peek: function () { return this.isAdmin === true; },
  clear: function () { this.isAdmin = false; this.ready = false; },
};

/* ---------- 渲染助手 ---------- */
function el (html) {
  var t = document.createElement('template');
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}
/* ============================================================
   【UI】应用内确认框（替代浏览器原生 confirm）
   ------------------------------------------------------------
   为什么必须换掉原生 confirm：
     · 原生弹窗是浏览器绘制的，完全不受页面 CSS 控制 ——
       深色主题的站点里突然出现一个白色方框，视觉断裂很明显。
     · 各浏览器样式不统一（Chrome 白底方形、iOS Safari 圆角、
       微信内置浏览器又是另一套），无法保证体验一致。
     · 原生 confirm 会阻塞主线程，弹窗期间页面动画全部冻结。
     · 移动端还会把域名（如 127.0.0.1:8899）显示在标题上，很出戏。

   用法（需在 async 函数内）：if (await uiConfirm({...})) { ... }
   返回：Promise<boolean>
   ============================================================ */
function uiConfirm (opts) {
  opts = (typeof opts === 'string') ? { text: opts } : (opts || {});
  var title = opts.title || '请确认';
  var text = opts.text || '';
  var okText = opts.okText || '确定';
  var cancelText = opts.cancelText || '取消';
  /* danger=true：危险操作（删除/清空），确认按钮用红色 */
  var danger = !!opts.danger;

  return new Promise(function (resolve) {
    var done = false;
    /* 内联转义：避免依赖 esc（它在下方才定义，虽然运行期没问题，
       但自闭包模块化后容易踩坑） */
    function _esc (s) {
      return String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '"');
    }
    function finish (val) {
      if (done) return;
      done = true;
      try { if (dlg.open) dlg.close(); } catch (e) {}
      try { dlg.remove(); } catch (e) {}
      resolve(val);
    }

    var dlg = document.createElement('dialog');
    dlg.className = 'panel ui-confirm';
    /* 文案可能带 \n（原代码里的换行），拆成多行 <p> 保留分行效果 */
    var bodyHtml = String(text).split('\n').map(function (line) {
      return '<p class="ui-confirm__line">' + _esc(line) + '</p>';
    }).join('');

    dlg.innerHTML =
      '<div class="dlg-hd"><span>' + _esc(title) + '</span></div>' +
      '<div class="dlg-bd ui-confirm__bd">' + bodyHtml + '</div>' +
      '<div class="dlg-ft ui-confirm__ft">' +
        '<button class="btn ui-confirm__cancel" type="button"></button>' +
        '<button class="btn primary ui-confirm__ok" type="button"></button>' +
      '</div>';
    /* 按钮文字用 textContent 设置，彻底避免引号/尖括号转义问题 */
    dlg.querySelector('.ui-confirm__cancel').textContent = cancelText;
    var okBtn = dlg.querySelector('.ui-confirm__ok');
    okBtn.textContent = okText;
    if (danger) okBtn.classList.add('danger');

    document.body.appendChild(dlg);

    dlg.querySelector('.ui-confirm__cancel').onclick = function () { finish(false); };
    okBtn.onclick = function () { finish(true); };
    /* 点遮罩关闭 = 取消（和原生 confirm 的"点外部不关"不同，但更符合移动端习惯） */
    dlg.addEventListener('click', function (e) {
      if (e.target === dlg) finish(false);
    });
    /* ESC 关闭 → 取消。cancel 事件必须 preventDefault，否则 close 后我们收不到回调 */
    dlg.addEventListener('cancel', function (e) {
      e.preventDefault();
      finish(false);
    });
    dlg.addEventListener('close', function () { if (!done) finish(false); });

    if (dlg.showModal) { try { dlg.showModal(); } catch (e) { dlg.setAttribute('open', ''); } }
    else dlg.setAttribute('open', '');
    /* 焦点给「取消」：误触时更安全（危险操作尤其重要） */
    try { dlg.querySelector('.ui-confirm__cancel').focus(); } catch (e) {}
  });
}
function esc (s) { return U.esc(s); }

function skeleton (n) {
  var out = '';
  for (var i = 0; i < (n || 3); i++) out += '<span class="skel" style="width:' + (52 + Math.random() * 40) + '%"></span>';
  return '<div style="display:flex;flex-direction:column;gap:9px">' + out + '</div>';
}

function fmtDay (iso) {
  var d = new Date(iso);
  return d.getFullYear() + '-' + U.pad(d.getMonth() + 1) + '-' + U.pad(d.getDate());
}

function fmtTs (ts) {
  if (!ts) return '—';
  var d = new Date(Number(ts) * 1000);
  if (isNaN(d.getTime())) return String(ts);
  return d.getFullYear() + '-' + U.pad(d.getMonth() + 1) + '-' + U.pad(d.getDate()) +
    ' ' + U.pad(d.getHours()) + ':' + U.pad(d.getMinutes());
}

function uaLabel (ua) {
  ua = String(ua || '');
  if (!ua || ua === '\u2014') return '\u2014';
  var cli = ua.match(/^(curl|wget|python-requests|Go-http-client|okhttp)\/([0-9.]+)/i);
  if (cli) return cli[1].replace('python-', '') + ' ' + cli[2].split('.')[0];
  var os = '\u5176\u4ed6';
  if (/Android/i.test(ua)) { var m1 = ua.match(/Android ([0-9.]+)/i); os = 'Android' + (m1 ? ' ' + m1[1] : ''); }
  else if (/iPhone|iPad/i.test(ua)) os = 'iOS';
  else if (/Windows/i.test(ua)) os = 'Windows';
  else if (/Mac OS X|Macintosh/i.test(ua)) os = 'macOS';
  else if (/Linux/i.test(ua)) os = 'Linux';
  var br = '';
  var mb = ua.match(/(Edg|OPR|Firefox|Chrome|Safari)\/([0-9.]+)/i);
  var mv = ua.match(/Version\/([0-9.]+)/i);
  if (mb) {
    var n = mb[1].toLowerCase();
    var ver = (n === 'safari' && mv) ? mv[1] : mb[2];
    br = (n === 'edg' ? 'Edge' : n === 'opr' ? 'Opera' : n.charAt(0).toUpperCase() + n.slice(1)) + ' ' + ver.split('.')[0];
  }
  return br ? br + ' \u00b7 ' + os : os;
}


/* 开奖球 */
function ballsHTML (nums, sum) {
  var h = nums.map(function (n) { return '<span class="ball num">' + n + '</span>'; }).join('');
  return '<div class="balls">' + h + '<span class="ball ball-sum num">' + sum + '</span></div>';
}

/* ============================================================
   页面：总览
   ============================================================ */
function renderOverview (root) {
  root.innerHTML = '';

  /* 【mk144】总览推倒重来：主面板（余额大数字 + 状态）+ 三格条 + 最近下注 */
  /* 【mk361】「最近下注」整张卡一直不显示的根因：
     el() 的实现是 `template.content.firstElementChild` —— 只返回**第一个**根节点。
     原来这里一次性把 hero / sub / card 三个顶级 div 传给 el()，
     结果第 2、3 个被直接丢掉：三格条和「最近下注」卡从来没进过 DOM，
     所以页面上既没有注单列表，也没有 ov-bet-refresh 按钮
     （`document.getElementById('ov-bet-refresh').onclick` 于是抛
      Cannot set properties of null，把 renderOverview 整个打断）。
     现在拆成三次 appendChild，DOM 结构完全不变（仍是 root 的三个直接子元素）。 */

  /* ① 主面板：余额 + 今日盈亏 / 命中率 / 任务 */
  root.appendChild(el(
    '<div class="ov2-hero">' +
      '<div class="ov2-hero__bal">' +
        '<span class="ov2-hero__k">账户余额</span>' +
        '<span class="ov2-hero__v" id="ov-balance"><i class="skel" style="width:50%;height:26px;display:inline-block"></i></span>' +
        '<span class="ov2-hero__d" id="ov-bal-d">登录后实时同步</span>' +
      '</div>' +
      '<div class="ov2-hero__sep"></div>' +
      '<div class="ov2-hero__side">' +
        '<div class="ov2-hstat"><span class="k">今日盈亏</span>' +
          '<b class="v" id="ov-profit">—</b></div>' +
        '<div class="ov2-hstat"><span class="k">命中率</span>' +
          '<b class="v" id="ov-rate">—</b></div>' +
        '<div class="ov2-hstat"><span class="k">任务</span>' +
          '<b class="v" id="ov-tasks">—</b></div>' +
      '</div>' +
    '</div>'
  ));

  /* ② 副说明条 */
  root.appendChild(el(
    '<div class="ov2-sub" id="ov-sub-row">' +
      '<span class="ov2-sub__item" id="ov-profit-d">累计 0 笔投注</span>' +
      '<span class="ov2-sub__dot"></span>' +
      '<span class="ov2-sub__item" id="ov-rate-d">近 24 小时</span>' +
      '<span class="ov2-sub__dot"></span>' +
      '<span class="ov2-sub__item" id="ov-tasks-d">运行中 / 0 个任务</span>' +
    '</div>'
  ));

  /* ③ 最近下注（每期结算后自动刷新） */
  root.appendChild(el(
    '<div class="ov2-card mt">' +
      '<div class="ov2-card__hd">' +
        '<span class="rk-kind">注单</span>' +
        '<span class="ov2-card__t">最近下注</span>' +
        '<span class="ov2-card__sp"></span>' +
        '<span class="ov2-card__cnt" id="ov-bet-cnt"></span>' +
        '<button class="btn sm" id="ov-bet-refresh">刷新</button>' +
      '</div>' +
      '<div class="ov2-card__bd" id="ov-bet-bd">' + skeleton(3) + '</div>' +
    '</div>'
  ));

  /* 数据加载 —— 全走 request() */
  /* 【mk74】余额 = 启动时查到的真实余额 + 之后每期按盘口算出的净盈亏（后端合成）。
     这里改成「加载 + 每 10 秒自动刷新」，让余额跟着期号实时变，
     而不是只在进页面那一刻拉一次。切走页面自动停。 */
  function pullStats () {
    if (!document.getElementById('ov-balance')) return;
    request('/stats').then(function (res) {
      if (!res.ok) return;
      var s = res.data;
      var bEl = document.getElementById('ov-balance');
      if (!bEl) return;
      bEl.textContent = U.money(s.balance);
      /* 【mk156】副说明优先显示「余额查询状态」（查询中/成功/失败原因） */
      var bd = document.getElementById('ov-bal-d');
      if (bd) {
        var _bq = s.balanceQuery || null;
        var _st = _bq && _bq.status;
        if (_st === 'querying') {
          bd.textContent = '正在向投注群查询真实余额…';
          bd.className = 'ov2-hero__d is-querying';
        } else if (_st === 'ok') {
          bd.textContent = (s.baseBalance != null
            ? ('基准 ' + U.money(s.baseBalance) + ' + 本轮盈亏')
            : '余额已同步（真实查询）');
          bd.className = 'ov2-hero__d is-ok';
        } else if (_st === 'fail') {
          bd.textContent = '余额查询失败：' + (_bq.error || '未知原因');
          bd.className = 'ov2-hero__d is-fail';
        } else if (s.baseBalance != null) {
          bd.textContent = '基准 ' + U.money(s.baseBalance) + ' + 本轮盈亏';
          bd.className = 'ov2-hero__d';
        } else {
          bd.textContent = '点「启动引擎」自动查询真实余额';
          bd.className = 'ov2-hero__d';
        }
      }
      var p = document.getElementById('ov-profit');
      if (p) {
        p.textContent = (s.todayProfit >= 0 ? '+' : '') + U.fixed(s.todayProfit);
        p.className = 'v ' + (s.todayProfit >= 0 ? 'up' : 'down');
        var pd = document.getElementById('ov-profit-d');
        if (pd) pd.textContent = '累计 ' + s.todayRuns + ' 笔投注';
      }
      var rEl = document.getElementById('ov-rate');
      if (rEl) rEl.textContent = U.pct100(s.winRate);
      var tEl = document.getElementById('ov-tasks');
      if (tEl) {
        tEl.textContent = s.activeTasks;
        var td = document.getElementById('ov-tasks-d');
        if (td) td.textContent = '运行中 / ' + s.totalTasks + ' 个任务';
      }
    });
  }
  pullStats();
  if (_OV_STATS_TIMER) { clearInterval(_OV_STATS_TIMER); }
  _OV_STATS_TIMER = setInterval(function () {
    if (!document.getElementById('ov-balance')) { clearInterval(_OV_STATS_TIMER); _OV_STATS_TIMER = null; return; }
    if (document.hidden) return;
    pullStats();
  }, 10000);

  /* —— 最近下注：期号 / 下注内容 / 开奖结果 / 盈亏 —— */
  function paintRecentBets (data) {
    var bd = document.getElementById('ov-bet-bd');
    if (!bd) return;
    var list = (data && data.list) || [];
    /* 【mk361】顶部小计：条数 + 这段时间的净盈亏，方便一眼核对 */
    var cntEl = document.getElementById('ov-bet-cnt');
    if (cntEl) {
      if (!list.length) {
        cntEl.textContent = '';
      } else {
        var _sum = 0, _n = 0;
        for (var _i = 0; _i < list.length; _i++) {
          if (list[_i].status === 'pending') continue;
          _sum += Number(list[_i].profit || 0);
          _n++;
        }
        cntEl.textContent = '共 ' + list.length + ' 注' +
          (_n ? (' · 合计 ' + (_sum > 0 ? '+' : '') + U.fixed(_sum)) : '');
        cntEl.className = 'ov2-card__cnt ' + (_sum > 0 ? 'up' : (_sum < 0 ? 'down' : ''));
      }
    }
    if (!list.length) {
      bd.innerHTML = '<div class="empty">还没有下注记录</div>';
      return;
    }
    bd.innerHTML = list.map(function (x) {
      var pend = (x.status === 'pending');
      /* 【mk336】返本：中奖但只退本金，盈亏 0，显示成「返」 */
      var isRf = !!x.refund || x.status === 'refund';
      var draw = pend ? '未开奖' : ((x.draw || '—') + (x.sum == null ? '' : (' ' + x.sum)));
      var pf;
      if (pend) {
        pf = '<b class="ov2-row__pf pend">未开奖</b>';
      } else if (isRf) {
        /* 【mk361】返本明确显示「返本 0」，不再显示 +0.00 让人误以为是赢 */
        pf = '<b class="ov2-row__pf rf">返本</b>';
      } else {
        var v = Number(x.profit || 0);
        pf = '<b class="ov2-row__pf ' + (v > 0 ? 'pos' : (v < 0 ? 'neg' : '')) + '">' +
          (v > 0 ? '+' : '') + U.fixed(v) + '</b>';
      }
      /* 期号为空时用时间兜底显示，避免「第 — 期」 */
      var iss = x.issue || '';
      var issTxt = iss ? ('第 ' + iss + ' 期')
                       : (x.ts ? U.timeShort(x.ts) : '—');
      /* 【mk144】紧凑行式：左=期号/玩法/状态，右=盈亏大数字；下行=内容+开奖 */
      var _stTxt = pend ? '待开奖' : (isRf ? '返本' : (x.status === 'win' ? '赢' : '输'));
      var _stCls = pend ? 'is-pend' : (isRf ? 'is-rf' : (x.status === 'win' ? 'is-win' : 'is-lose'));
      /* 【mk361】下注额：有 stake 就显示，便于核对盈亏是否算对 */
      var _amt = '';
      if (x.stake != null && Number(x.stake) > 0) {
        _amt = '<i class="ov2-row__amt">' + U.fixed(Number(x.stake)) + '</i>';
      }
      return '<div class="ov2-row">' +
        '<div class="ov2-row__l">' +
          '<b class="ov2-row__iss">' + esc(issTxt) + '</b>' +
          '<span class="ov2-row__tag">' + esc(x.coreName || '下注') + '</span>' +
          '<span class="ov2-row__st ' + _stCls + '">' + _stTxt + '</span>' +
        '</div>' +
        pf +
        '<div class="ov2-row__bt">' +
          '<span class="ov2-row__bet">' + esc(x.betText || '—') +
            (x.killed ? (' <i class="ov2-row__kill">杀' + esc(x.killed) + '</i>') : '') + '</span>' +
          _amt +
          '<span class="ov2-row__sp"></span>' +
          '<span class="ov2-row__draw">开 ' + esc(draw) + '</span>' +
        '</div>' +
      '</div>';
    }).join('');
  }
  function pullRecentBets (cb) {
    request('/recent_bets').then(function (res) {
      if (res && res.ok) paintRecentBets(res.data);
      if (cb) cb(res);
    });
  }
  pullRecentBets();
  /* 跟着期号自动刷新；离开总览页自动停 */
  /* 【mk361】原来用 setInterval 且从不清理：切走页面后每 10 秒还会打一次接口，
     并且下一次进总览会再挂一个，越积越多（同页多次渲染 → 请求成倍增长）。
     改成引用计数式的单一定时器：每次渲染先清掉上一次的。 */
  if (_OV_BET_TIMER) { clearInterval(_OV_BET_TIMER); _OV_BET_TIMER = null; }
  _OV_BET_TIMER = setInterval(function () {
    if (!document.getElementById('ov-bet-bd')) {
      clearInterval(_OV_BET_TIMER);
      _OV_BET_TIMER = null;
      return;
    }
    if (document.hidden) return;
    pullRecentBets();
  }, 10000);
  var _ovRefresh = document.getElementById('ov-bet-refresh');
  if (_ovRefresh) _ovRefresh.onclick = function () {
    var bd = document.getElementById('ov-bet-bd');
    if (bd) bd.innerHTML = skeleton(3);
    pullRecentBets(function (res) {
      if (res && res.ok) toast('已刷新');
    });
  };

  /* 【mk140】进总览页弹「挂链接」公告（非强制，可点「我知道了」关闭） */
  setTimeout(function () { try { showPromoTip(); } catch (e) {} }, 400);
}

/* ============================================================
   【mk140】总览页公告：希望用户在主页挂一下推广链接
   说明：
     · 非强制 —— 用户点「我知道了」即可关掉，不阻止任何操作
     · 每次进入总览页都会弹（不记忆已读，保证曝光）
     · 两个频道链接任意挂一个即可，实在不方便挂链接就改用户名
   ============================================================ */
var PROMO_KEY = 'n28-promo-tip-muted';

function promoMuted () {
  try { return localStorage.getItem(PROMO_KEY) === '1'; } catch (e) { return false; }
}
function setPromoMuted (v) {
  try {
    if (v) localStorage.setItem(PROMO_KEY, '1');
    else localStorage.removeItem(PROMO_KEY);
  } catch (e) {}
}

function showPromoTip () {
  /* 已选「不再提示」→ 不再打扰；同一次会话内已弹过也不再重复 */
  if (promoMuted()) return;
  if (document.getElementById('promo-dlg')) return;
  var dlg = document.createElement('dialog');
  dlg.className = 'panel promo-dlg';
  dlg.id = 'promo-dlg';
  dlg.innerHTML =
    '<div class="dlg-hd promo-dlg__hd"><span>📣 帮个小忙，谢谢义父</span>' +
      '<button class="icon-btn" data-close title="关闭">✕</button></div>' +
    '<div class="dlg-bd">' +
      '<p class="promo-dlg__lead">希望能在你的主页挂一下我们的推广链接，' +
        '<b>两个随便挂一个就行</b> 👇</p>' +
      '<div class="promo-links">' +
        /* 【mk451】显示文字改成读变量，避免再出现「链接换了、文字还是旧的」 */
        '<a class="promo-link" href="' + OFFICIAL_CHANNEL_URL_2 + '" target="_blank" rel="noopener noreferrer">' +
          '<span class="promo-link__ico" aria-hidden="true"><img src="assets/img/tg-icon.png" alt=""></span>' +
          '<span class="promo-link__body"><b>' + OFFICIAL_CHANNEL_SHORT_2 + '</b><i>点击复制 / 前往</i></span>' +
          '<span class="promo-link__go" aria-hidden="true">↗</span>' +
        '</a>' +
        '<a class="promo-link" href="' + OFFICIAL_CHANNEL_URL + '" target="_blank" rel="noopener noreferrer">' +
          '<span class="promo-link__ico" aria-hidden="true"><img src="assets/img/tg-icon.png" alt=""></span>' +
          '<span class="promo-link__body"><b>' + OFFICIAL_CHANNEL_SHORT + '</b><i>点击复制 / 前往</i></span>' +
          '<span class="promo-link__go" aria-hidden="true">↗</span>' +
        '</a>' +
      '</div>' +
      '<p class="promo-dlg__alt">实在不方便挂链接的话，<b>用户名挂个「419飞投」</b>也可以 🙏</p>' +
      '<p class="promo-dlg__thanks">感谢各位义父了 ❤️</p>' +
      '<label class="promo-dlg__mute">' +
        '<input type="checkbox" id="promo-mute-ck">' +
        '<span>以后不再提示</span>' +
      '</label>' +
    '</div>' +
    '<div class="dlg-ft promo-dlg__ft">' +
      '<button class="btn primary" data-ok>我知道了</button>' +
    '</div>';
  document.body.appendChild(dlg);
  /* 点击链接名 → 复制到剪贴板（方便用户直接粘贴到主页） */
  Array.prototype.forEach.call(dlg.querySelectorAll('.promo-link'), function (a) {
    var nameEl = a.querySelector('.promo-link__body b');
    var raw = nameEl ? nameEl.textContent : '';
    a.addEventListener('click', function () {
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(raw);
          if (typeof toast === 'function') toast('已复制 ' + raw);
        } else if (typeof toast === 'function') {
          toast('已打开 Telegram：' + raw);
        }
      } catch (e) {}
    });
  });
  function closeIt () {
    try { dlg.close(); } catch (e) {}
    dlg.remove();
  }
  function okIt () {
    var ck = dlg.querySelector('#promo-mute-ck');
    if (ck && ck.checked) {
      setPromoMuted(true);
      if (typeof toast === 'function') toast('已设置：不再提示（可在「恢复安全提醒」旁恢复）');
    }
    closeIt();
  }
  dlg.querySelector('[data-close]').onclick = closeIt;
  dlg.querySelector('[data-ok]').onclick = okIt;
  dlg.addEventListener('click', function (e) { if (e.target === dlg) closeIt(); });
  if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
}
/* ============================================================
   【mk133】引擎页「投注账号」切换条（顶层，供 renderEngine / loadStats 共用）

   显示条件：已登录 TG 账号 > 1 且开启了「账号单独投注配置」。
   每个账号显示 TG 头像 + 名称，点一下切换当前投注账号。
   （mk131/mk132 的 bug：这段代码曾藏在内层 IIFE 里，
     renderEngine 在其外层作用域看不到 → ReferenceError 被
     try{}catch 静默吞掉，账号条永不渲染；且 CSS 的 display:flex
     覆盖了 [hidden]，导致空框常驻。）
   ============================================================ */
var ENG_SLOTS_CACHE = { loaded: false, slots: [] };

/* 把 TG 头像 URL 规整为可直接用于 <img> 的地址 */
function engAvatarUrl (u) {
  var s = String(u || '').trim();
  if (!s) return '';
  if (s.indexOf('http') === 0 || s.indexOf('data:') === 0) return s;
  return s.charAt(0) === '/' ? s : ('/' + s);
}

/* 取该账号的显示名（去掉 @ 前缀，避免与头像挤在一起） */
function engSlotName (it) {
  var a = it.account || {};
  var nm = a.first_name || a.username || a.phone_masked || a.phone || '';
  if (!nm) nm = '账号 ' + (Number(it.slot) + 1);
  return String(nm);
}

/* 同步刷新（由 renderEngine 的 loadStats 回调调用） */
function loadEngSlots () {
  var box = document.getElementById('eng-slots');
  if (!box) return;
  request('/api/tg/accounts').then(function (res) {
    var d = (res && res.ok && res.data) ? res.data : null;
    if (!d) { box.setAttribute('hidden', ''); box.innerHTML = ''; return; }
    ENG_SLOTS_CACHE.slots = (d.slots || []);
    request('/api/tg/multibet').then(function (mres) {
      var mb = (mres && mres.ok && mres.data) ? mres.data : { enabled: false, activeSlot: 0 };
      var logged = (d.slots || []).filter(function (x) { return x.authorized; });
      /* 只登录了 1 个账号、或「单独投注配置」没开 → 不显示 */
      if (logged.length < 2 || !mb.enabled) {
        box.setAttribute('hidden', '');
        box.innerHTML = '';
        return;
      }
      var cur = parseInt(window.__TG_SLOT || mb.activeSlot || 0, 10) || 0;
      /* 选中的账号若已失效，回落到第一个可用账号 */
      if (!logged.some(function (x) { return x.slot === cur; })) cur = logged[0].slot;
      /* 【mk137】改成与 TG 页卡头一致的纯头像样式（复用 .tg-hav 系列），
         不再用「头像 + 账号名 + 序号」的宽药丸 —— 名字被截断很难看 */
      box.innerHTML = '<span class="eng-slots-hd">投注账号</span>' +
        logged.map(function (it) {
          var a = it.account || {};
          var url = engAvatarUrl(a.avatar);
          var nm = engSlotName(it);
          var ini = String(nm).replace(/^@/, '').slice(0, 1).toUpperCase() || 'T';
          var img = url
            ? ('<img src="' + esc(url) + '" alt="" ' +
               'onerror="this.parentNode.classList.add(\'no-img\');this.remove();">')
            : '';
          return '<button type="button" class="tg-hav' + (it.slot === cur ? ' on' : '') +
            '" data-eslot="' + it.slot + '" title="' + esc(nm + (a.phone ? (' · ' + a.phone) : '')) +
            (it.slot === cur ? '（当前投注账号）' : '（点击切换）') + '">' +
            '<span class="tg-hav-av' + (url ? '' : ' no-img') + '">' + img +
              '<b>' + esc(ini) + '</b>' +
              '<i class="tg-hav-idx">' + (it.slot + 1) + '</i>' +
            '</span>' +
          '</button>';
        }).join('');
      box.removeAttribute('hidden');
    });
  });
}

/* 切换投注账号（顶层，方便被其它模块调用） */
function saveTgSlot (s) {
  try { localStorage.setItem('n28-tg-slot', String(s)); } catch (e) {}
}
function loadTgSlot () {
  try {
    var v = parseInt(localStorage.getItem('n28-tg-slot') || '0', 10);
    window.__TG_SLOT = isNaN(v) ? 0 : v;
  } catch (e) { window.__TG_SLOT = 0; }
}

/* 绑定账号条点击（只绑一次；renderEngine 会重建 DOM，故用事件委托挂在 document） */
(function bindEngSlots () {
  document.addEventListener('click', function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    var b = t.closest('#eng-slots button[data-eslot]');
    if (!b) return;
    var s = parseInt(b.getAttribute('data-eslot'), 10);
    if (isNaN(s)) return;
    if (String(s) === String(window.__TG_SLOT)) return;   /* 点的就是当前账号 */
    window.__TG_SLOT = s;
    request('/api/tg/multibet', { method: 'POST', strict: true,
      body: { activeSlot: s } }).then(function () {
      saveTgSlot(s);
      loadEngSlots();
      /* 【mk134】换投注账号后同步刷新统计（每个账号的窗口/记录不同） */
      try { if (typeof loadStats === 'function') loadStats(); } catch (e) {}
      if (typeof toast === 'function') toast('投注账号已切换到第 ' + (s + 1) + ' 个');
    });
  });
})();
loadTgSlot();

/* ============================================================
   页面：投注引擎（对接 tgauto：引擎启停 / 运行状态）
   ============================================================ */
function renderEngine (root) {
  root.innerHTML = '';

  /* 【mk143】引擎顶部卡重做：rk-bar 头 + 状态区 + rk-stats 网格 */
  root.appendChild(el(
    '<div class="nx-encard">' +
      '<div class="nx-encard__hd">' +
        '<span class="nx-encard__t">投注引擎</span>' +
        /* 【mk133】账号切换条放到卡头：以 TG 头像呈现当前投注账号 */
        '<div class="eng-slots" id="eng-slots" hidden></div>' +
        '<span class="nx-encard__sp"></span>' +
        '<button class="coin-mini" id="eng-coin-btn" title="切换投注货币">' +
          '<span class="coin-mini-k">货币</span><b id="eng-coin-cur">KK 币</b><i class="caret"></i>' +
        '</button>' +
        '<span class="tag" id="eng-state-tag">读取中…</span>' +
      '</div>' +
      '<div class="nx-encard__bd">' +
        '<div class="nx-enrow">' +
          '<div class="nx-enrow__info">' +
            '<h3 id="eng-state-text">引擎状态同步中…</h3>' +
            '<p class="muted" id="eng-state-sub"></p>' +
          '</div>' +
          '<div class="nx-enrow__acts">' +
            '<button class="btn sm" id="eng-odds-btn" title="设置盘口赔率（结算按此计算）">赔率</button>' +
            '<button class="btn primary" id="eng-start">' + IC.power + ' 启动引擎</button>' +
            '<button class="btn" id="eng-stop">停止</button>' +
          '</div>' +
        '</div>' +
        '<div id="eng-bal-box" hidden></div>' +
        '<div class="nx-enstats">' +
          '<div class="nx-enstat"><span class="k">今日投注</span><b class="v num" id="eng-bets">—</b></div>' +
          '<div class="nx-enstat"><span class="k">今日盈亏</span><b class="v num" id="eng-profit">—</b></div>' +
          '<div class="nx-enstat"><span class="k">总注数</span><b class="v num" id="eng-total">—</b></div>' +
          '<div class="nx-enstat"><span class="k">命中率</span><b class="v num" id="eng-rate">—</b></div>' +
        '</div>' +
      '</div>' +
    '</div>'
  ));

  var COIN_ORDER = ['KKCOIN', 'USDT', 'CNY', 'TRX'];
   var COIN_LABEL = { KKCOIN: 'KK 币', USDT: 'USDT', CNY: 'CNY', TRX: 'TRX' };
   /* 【mk114 优化③】货币 logo（用户提供的本地图标） */
   var COIN_ICON = {
     KKCOIN: 'assets/coin/kkcoin.png',
     USDT:   'assets/coin/usdt.svg',
     CNY:    'assets/coin/cny.svg',
     TRX:    'assets/coin/trx.png'
   };
   var curCoin = 'KKCOIN';

  var coinList = COIN_ORDER.slice();   // 后端支持的币种

  /* 迷你按钮上只显示当前币种 */
   function paintMini () {
     var b = document.getElementById('eng-coin-cur');
     if (b) b.textContent = (COIN_LABEL[curCoin] || curCoin);
     /* 【mk114 优化③】迷你按钮同步显示货币 logo */
     try {
       var btn = document.getElementById('eng-coin-btn');
       if (btn) {
         var img = btn.querySelector('.coin-mini-ic');
         var src = COIN_ICON[curCoin];
         if (src) {
           if (!img) {
             img = document.createElement('img');
             img.className = 'coin-mini-ic';
             img.alt = '';
             btn.insertBefore(img, btn.firstChild);
           }
           img.src = src;
         } else if (img) {
           img.parentNode.removeChild(img);
         }
       }
     } catch (e) {}
   }

  /* 弹窗：点一下选货币 */
  function openCoinDlg () {
    var dlg = document.createElement('dialog');
    dlg.className = 'panel';
    dlg.innerHTML =
      '<div class="dlg-hd"><span>选择投注货币</span>' +
        '<button class="icon-btn" data-close title="关闭">✕</button></div>' +
      '<div class="dlg-bd">' +
        '<div class="coin-pick">' +
          coinList.map(function (c) {
             var on = (c === curCoin);
             var _ic = COIN_ICON[c] || '';
             return '<button class="coin-opt' + (on ? ' on' : '') + '" data-coin="' + c + '" aria-pressed="' + on + '">' +
               (_ic ? '<img class="coin-opt-ic" src="' + _ic + '" alt="">' : '') +
               '<b>' + (COIN_LABEL[c] || c) + '</b>' +
               (c === 'KKCOIN' ? '<span>默认</span>' : '') +
               (on ? '<i>✓</i>' : '') +
             '</button>';
           }).join('') +
        '</div>' +
        '<p class="hint" style="margin-top:14px">引擎按所选币种计算注额。默认 KK 币。</p>' +
      '</div>';
    document.body.appendChild(dlg);

    function closeIt () { try { dlg.close(); } catch (e) {} dlg.remove(); }

    dlg.querySelector('[data-close]').onclick = closeIt;
    dlg.addEventListener('click', function (e) { if (e.target === dlg) closeIt(); });
    dlg.querySelectorAll('button[data-coin]').forEach(function (b) {
      b.onclick = function () {
        var c = b.dataset.coin;
        request('/settings/main_coin', { method: 'POST', strict: true, body: { coin: c } }).then(function (res) {
          if (!res.ok) { toast(res.error || '切换失败'); return; }
          curCoin = c;
          if (res.data && res.data.coins && res.data.coins.length) {
            coinList = COIN_ORDER.filter(function (x) {
              return res.data.coins.map(function (y) { return y.code; }).indexOf(x) >= 0;
            });
            if (!coinList.length) coinList = COIN_ORDER.slice();
          }
          paintMini();
          closeIt();
          toast('投注货币已切换为 ' + (COIN_LABEL[c] || c));
        });
      };
    });
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
  }

  function renderCoins (list) {
    if (list && list.length) {
      var codes = list.map(function (c) { return c.code; });
      var shown = COIN_ORDER.filter(function (c) { return codes.indexOf(c) >= 0; });
      if (shown.length) coinList = shown;
    }
    paintMini();
    var btn = document.getElementById('eng-coin-btn');
    if (btn) btn.onclick = openCoinDlg;
  }

  function loadCoin () {
    request('/settings/main_coin').then(function (res) {
      if (!res.ok || !res.data) {
        // 后端不可用时给个本地默认（KKCOIN），保证 UI 可用
        renderCoins(null);
        return;
      }
      var mc = (res.data.mainCoin || '').toUpperCase();
      curCoin = mc || 'KKCOIN';
      renderCoins(res.data.coins);
      /* 后端未设置过 -> 默认落库 KK 币 */
      if (!mc) {
        request('/settings/main_coin', { method: 'POST', strict: true, body: { coin: 'KKCOIN' } });
      }
    });
  }

  /* 【mk236】免费版判定提前到这里，供策略卡与后续卡片共用 */
  var _plan0 = String(VIP_STATE.plan || 'free');
  var _isFree0 = (_plan0 !== 'vip') && !VIP_STATE.isAdmin;
  /* —— 策略下注（二选一）：自带策略 / 自定义玩法 —— */
  /* 【mk236】免费版不渲染策略下注卡片（VIP 专属） */
  if (!_isFree0) root.appendChild(el(
    '<div class="card mt nx-chcard" id="sd-card" data-fold="1">' +
      '<div class="card-hd ch-hd">' +
        '<button class="ch-fold-btn" id="sd-expand" type="button" aria-expanded="false">' +
          '<span class="ch-caret" aria-hidden="true"></span>' +
          '<h3>策略下注</h3>' +
        '</button>' +
        '<span class="ch-brief" id="sd-brief"></span>' +
        '<div class="mode-sw" id="eng-master-wrap">' +
          '<span class="mode-sw-txt" id="eng-master-txt">关闭</span>' +
          '<button class="switch" id="eng-master-toggle" role="switch" aria-checked="false" title="策略下注总开关：自带策略 / 自定义玩法都从这里开关">' +
            '<span class="knob"></span><span class="sw-txt">关闭</span>' +
          '</button>' +
        '</div>' +
      '</div>' +
      '<div class="card-bd">' +
        '<div class="mode-bar">' +
          '<div class="seg" id="eng-mode">' +
            '<button class="seg-btn" data-mode="builtin">自带策略</button>' +
            '<button class="seg-btn" data-mode="custom">自定义玩法</button>' +
          '</div>' +
        '</div>' +
        '<div class="pane" id="eng-pane-builtin">' +
          '<div class="core-row">' +
            '<div class="core-left">' +
              '<span class="core-tag">核心策略</span>' +
              '<select class="core-sel" id="eng-core-sel" title="选择策略大厅里的策略"><option value="">加载中…</option></select>' +
            '</div>' +
            '<div class="core-right">' +
              '<span class="core-meta" id="eng-core-meta">—</span>' +
              '<button class="switch" id="eng-core-toggle" role="switch" aria-checked="false" title="是否开启该策略">' +
                '<span class="knob"></span><span class="sw-txt">关闭</span>' +
              '</button>' +
            '</div>' +
          '</div>' +
          '<p class="hint" id="eng-core-desc" style="margin-top:9px">从「策略大厅」选择一套马丁策略，开启后引擎按它的覆盖码与倍投阶梯下注。</p>' +
          '<div class="core-row eng-base-row" id="mart-base-row">' +
            '<div class="core-left">' +
              '<span class="core-tag" id="eng-core-base-tag">基础金额</span>' +
              '<input class="inp core-num" id="eng-core-base" type="number" min="1" step="1" value="2000" title="首期每码注额，后续各档按策略倍率自动放大">' +
            '</div>' +
            '<div class="core-right">' +
              '<span class="core-meta" id="eng-core-base-meta">—</span>' +
            '</div>' +
          '</div>' +
          /* 【mk454】伺机而动（全算法整合）专用：两个金额 */
          '<div id="hunter-box" hidden>' +
            '<div class="core-row">' +
              '<div class="core-left">' +
                '<span class="core-tag">杀组金额</span>' +
                '<input class="inp core-num" id="hunter-gamt" type="number" min="1" step="1" value="100" title="杀一组每注金额">' +
              '</div>' +
              '<div class="core-right"></div>' +
            '</div>' +
            '<div class="core-row">' +
              '<div class="core-left">' +
                '<span class="core-tag">ABC 金额</span>' +
                '<input class="inp core-num" id="hunter-aamt" type="number" min="1" step="1" value="100" title="A/B/C 球杀每注金额">' +
              '</div>' +
              '<div class="core-right"></div>' +
            '</div>' +
            /* 【mk457】连输触发次数：用户自定义（原来写死 4） */
            '<div class="core-row">' +
              '<div class="core-left">' +
                '<span class="core-tag">连输触发</span>' +
                '<input class="inp core-num" id="hunter-need" type="number" min="1" max="30" step="1" value="4" title="这条策略连续输多少次后才开始下注（1~30）">' +
              '</div>' +
              '<div class="core-right"><span class="core-meta" id="hunter-need-meta">—</span></div>' +
            '</div>' +
            '<p class="hint" id="hunter-info" style="margin-top:6px">—</p>' +
          '</div>' +
        '</div>' +
        '<div class="pane" id="eng-pane-custom" hidden>' +
          '<div class="cp-list" id="eng-cust-list"></div>' +
          '<button class="cp-add" id="eng-cust-add"><span class="cp-add-plus">＋</span>添加策略</button>' +
        '</div>' +
      '</div>' +
    '</div>'
  ));

  /* —— 自动追号：追一个和值，每期固定注额直到命中 —— */
  /* 【mk75】投注时机已迁到「投注配置」页（配置项归配置页） */
  /* 【mk234】免费版只渲染「自动追号」+「特殊杀组」两张卡，
     其余 VIP 卡片完全不渲染（不是隐藏，是不生成 DOM）。 */
  /* 【mk378】「常规投注」卡片已整体移除（用户要求：功能没用） */
  var _cards0 = _isFree0
    ? [renderChaseCard, renderPairCard]
    : [renderChaseCard, renderBetCard, renderPairCard, renderFollowCard, renderDragonCard, renderWaitCard];
  _cards0.forEach(function (fn) {
    try { fn(root); }
    catch (e) { if (window.console && console.error) console.error('[engine-card]', fn.name, e); }
  });
  /* 免费版提示条 */
  if (_isFree0) {
    var _tip0 = document.createElement('div');
    _tip0.className = 'free-tip';
    _tip0.innerHTML = '免费版仅开放「自动追号」和「特殊杀组」。' +
      '<a href="#/admin">升级 VIP</a> 解锁全部功能。';
    root.appendChild(_tip0);
  }

  /* —— 核心策略（策略大厅 → 引擎执行）：选择 + 是否开启 —— */
  var CORE = { list: [], cur: null };

  function coreMetaText (inst) {
    if (!inst) return '—';
    var R = { low: '低风险', medium: '中风险', high: '高风险' };
    var st = inst.status || {};
    /* 【mk113】高概率策略：功能与马丁完全不同，不走覆盖码/档位文案 */
    if (inst.uiType === 'highprob') {
      var p = [];
      p.push(R[inst.risk] || '低风险');
      var ev = inst.evView || {};
      if (ev.planLabel) p.push(ev.planLabel);
      if (ev.evTotal !== undefined && ev.evTotal !== null) {
        p.push('EV ' + (ev.evTotal >= 0 ? '+' : '') + Number(ev.evTotal).toFixed(2) + '%');
      }
      if (ev.winRate && ev.winRate.overall) p.push('盈利概率 ' + ev.winRate.overall);
      return p.join(' · ');
    }
    var pos = st.positions || {};
    var first = null;
    Object.keys(pos).forEach(function (k) { if (!first) first = pos[k]; });
    var parts = [];
    if (inst.risk) parts.push(R[inst.risk] || inst.risk);
    parts.push('覆盖 ' + (inst.cover || 7) + ' 码');
    if (first && first.level) parts.push('档 ' + first.level + '/' + ((st.levels || []).length || 5));
    if (first && first.cum) parts.push('累计亏 ' + U.money(first.cum));
    return parts.join(' · ');
  }

  function paintCore (inst) {
    var sel = document.getElementById('eng-core-sel');
    var btn = document.getElementById('eng-core-toggle');
    if (!sel || !btn) return;
    CORE.cur = inst || {};
    if (!CORE.list.length) {
      sel.innerHTML = '<option value="">（策略大厅暂无可选策略）</option>';
    } else {
      sel.innerHTML = CORE.list.map(function (it) {
        return '<option value="' + esc(it.id) + '"' +
          ((inst && inst.id === it.id) ? ' selected' : '') + '>' +
          esc(it.name) + '　by ' + esc(it.author || '') + '</option>';
      }).join('');
    }
    var on = !!(inst && inst.enabled);
    btn.classList.toggle('on', on);
    btn.setAttribute('aria-checked', on ? 'true' : 'false');
    btn.querySelector('.sw-txt').textContent = on ? '已开启' : '关闭';
    var meta = document.getElementById('eng-core-meta');
    if (meta) {
      meta.textContent = coreMetaText(inst) + (inst && inst.engineRunning ? ' · 引擎运行中' : '');
    }
    var desc = document.getElementById('eng-core-desc');
    if (desc) {
      if (inst && inst.uiType === 'highprob') {
        /* 【mk113】极简白话：只讲「押什么、多少、能赚多少」 */
        var ev = (inst && inst.evView) || {};
        var its = ev.items || [];
        var line = its.map(function (i) {
          return i.content + ' ' + U.money(i.amount);
        }).join(' ＋ ');
        desc.innerHTML = line
          ? ('每期就押这些：<b>' + esc(line) + '</b>，已知能赚 ' +
             (ev.evTotal >= 0 ? '+' : '') + Number(ev.evTotal || 0).toFixed(2) + '%' +
             (ev.winRate && ev.winRate.overall ? ('，十期里约 ' + Math.round(parseFloat(ev.winRate.overall) / 10) + ' 期是赚的') : '') + '。')
          : '正在按「顺子＋中」配比下注，资金与风控在下方设置。';
      } else {
        desc.textContent = (inst && inst.bsLine && inst.bsLine.note)
          ? inst.bsLine.note
          : '从「策略大厅」选择一套马丁策略，开启后引擎按它的覆盖码与倍投阶梯下注。';
      }
    }
    sel.disabled = false;
    paintBase (inst);
    sdPaintBrief();
    paintMaster();   /* 卡头总开关跟随自带策略开关状态 */
  }

  /* 自带策略：基础金额输入 + 实际阶梯预览 */
  function paintBase (inst) {
    inst = inst || {};
    var inp = document.getElementById('eng-core-base');
    var meta = document.getElementById('eng-core-base-meta');
    var tag = document.getElementById('eng-core-base-tag');
    var wrap = document.getElementById('eng-core-base-row');
    /* 【mk454】伺机而动（全算法整合）：不是马丁阶梯，换成两个金额输入 */
    if (inst.id === 'hunter_all') {
      paintHunter(inst);
      return;
    }
    var hb = document.getElementById('hunter-box');
    if (hb) hb.hidden = true;
    var baseRow = document.getElementById('mart-base-row');
    if (baseRow) baseRow.hidden = false;
    /* 【mk113】高概率策略：不用倍投阶梯，只显示「每期总投入」 */
    if (inst.uiType === 'highprob') {
      var ev = inst.evView || {};
      var total = 0;
      (ev.items || []).forEach(function (i) { total += Number(i.amount || 0); });
      if (tag) tag.textContent = '每期总投入';
      if (inp) { inp.style.display = 'none'; }
      if (meta) {
        meta.textContent = total > 0
          ? (U.money(total) + '（按本金比例自动算）')
          : '按本金比例自动算';
      }
      return;
    }
    if (tag) tag.textContent = '基础金额';
    if (inp) { inp.style.display = ''; }
    var base = inst.baseBet || (inst.status && inst.status.baseBet) || 2000;
    if (inp && document.activeElement !== inp) inp.value = base;
    if (meta) {
      var lv = (inst.status && inst.status.levels) || [];
      meta.textContent = lv.length
        ? ('阶梯 ' + lv.map(function (x) {
            var f = Math.round(parseFloat(x));
            return (f % 1 === 0) ? String(f) : x;
          }).join(' → ') + (lv.length > 5 ? ' …' : ''))
        : ('首期每码 ' + base);
    }
  }

  /* ========================================================================
     【mk454】伺机而动·全算法整合 的配置区
     用户只填两个金额：杀组金额 / abc 金额
     ======================================================================== */
  function paintHunter (inst) {
    var baseRow = document.getElementById('mart-base-row');
    if (baseRow) baseRow.hidden = true;
    var box = document.getElementById('hunter-box');
    if (!box) return;
    box.hidden = false;
    if (!CORE.hunter) {
      request('/hunter').then(function (res) {
        CORE.hunter = (res && res.data) || {};
        paintHunter(inst);
      });
      return;
    }
    bindHunterInputs();
    var h = CORE.hunter || {};
    var g = document.getElementById('hunter-gamt');
    var a = document.getElementById('hunter-aamt');
    var nd = document.getElementById('hunter-need');
    if (g && document.activeElement !== g) g.value = h.groupAmount != null ? h.groupAmount : 100;
    if (a && document.activeElement !== a) a.value = h.abcAmount != null ? h.abcAmount : 100;
    var need = clampNeed(h.triggerLose);
    if (nd && document.activeElement !== nd) nd.value = need;
    var ndMeta = document.getElementById('hunter-need-meta');
    if (ndMeta) ndMeta.textContent = '连输 ' + need + ' 次开始下注';
    var st = h.stats || {};
    var info = document.getElementById('hunter-info');
    if (info) {
      info.textContent = '共 ' + (h.lineCount || 0) + ' 条监控线 · 监听中 ' +
        (st.listening || 0) + ' · 下注中 ' + (st.betting || 0) +
        ' · 快触发 ' + (st.near || 0);
    }
    var desc = document.getElementById('eng-core-desc');
    if (desc) {
      desc.textContent = '监控算法大厅全部「杀一组」与「A/B/C 球杀 3 码」算法，'
        + '每条独立统计：连输 ' + need + ' 次开始下注，赢一次立即停；输了就下第 2 注（金额 ×2），'
        + '第 2 注仍输也停，然后继续监听。';
    }
  }

  /* 【mk457】连输触发次数：夹到 1~30，非法值回落 4 */
  function clampNeed (v) {
    var n = parseInt(v, 10);
    if (!isFinite(n) || n < 1) return 4;
    if (n > 30) return 30;
    return n;
  }

  /* 【mk454】绑定两个金额输入框（失焦/回车时保存） */
  function bindHunterInputs () {
    var g = document.getElementById('hunter-gamt');
    var a = document.getElementById('hunter-aamt');
    var nd = document.getElementById('hunter-need');
    if (g && !g._hBound) {
      g._hBound = true;
      g.onchange = function () { hunterSave({ groupAmount: parseFloat(g.value) || 0 }); };
      g.onblur = g.onchange;
    }
    if (a && !a._hBound) {
      a._hBound = true;
      a.onchange = function () { hunterSave({ abcAmount: parseFloat(a.value) || 0 }); };
      a.onblur = a.onchange;
    }
    /* 【mk457】连输触发次数：失焦/回车保存，非法值回填 */
    if (nd && !nd._hBound) {
      nd._hBound = true;
      nd.onchange = function () {
        var v = clampNeed(nd.value);
        nd.value = v;
        hunterSave({ triggerLose: v });
      };
      nd.onblur = nd.onchange;
    }
  }

  function loadCore () {
    request('/core/strategies').then(function (res) {
      var d = (res && res.data) || {};
      CORE.list = d.strategies || [];
      return request('/core/strategy').then(function (r2) {
        var inst = (r2 && r2.data) || {};
        var cat = CORE.list.filter(function (x) { return x.id === inst.id; })[0] || {};
        inst.risk = inst.risk || cat.risk;
        inst.name = inst.name || cat.name;
        paintCore(inst);
      });
    });
  }

  /* 【mk454】伺机而动：两个金额保存 */
  function hunterSave (patch) {
    request('/hunter', { method: 'POST', strict: true, body: patch }).then(function (res) {
      if (!res || !res.ok) { toast((res && res.error) || '保存失败'); return; }
      CORE.hunter = (res && res.data) || CORE.hunter;
      paintHunter(CORE.cur || {});
      /* 【mk457】改连输阈值时给出明确反馈，避免「以为没生效」 */
      if (patch && patch.triggerLose != null) {
        var _n = clampNeed((CORE.hunter || {}).triggerLose || patch.triggerLose);
        toast('已保存：连输 ' + _n + ' 次开始下注');
      } else {
        toast('已保存');
      }
    }).catch(function () { toast('网络错误'); });
  }

  function bindCore () {
    var sel = document.getElementById('eng-core-sel');
    var btn = document.getElementById('eng-core-toggle');
    if (!sel || !btn) return;
    sel.onchange = function () {
      var id = sel.value;
      if (!id) return;
      sel.disabled = true;
      request('/core/strategy', { method: 'POST', strict: true, body: { id: id } }).then(function (res) {
        sel.disabled = false;
        if (!res.ok) { toast(res.error || '选择失败'); return; }
        var cat = CORE.list.filter(function (x) { return x.id === id; })[0] || {};
        var inst = res.data || {};
        inst.risk = cat.risk; inst.name = cat.name;
        paintCore(inst);
        toast('已选择：' + (cat.name || id));
      });
    };
    btn.onclick = function () {
      var inst = CORE.cur || {};
      var want = !inst.enabled;
      btn.disabled = true;
      request('/core/strategy', { method: 'POST', strict: true, body: { enabled: want } }).then(function (res) {
        btn.disabled = false;
        if (!res.ok) { toast(res.error || '切换失败'); return; }
        var inst2 = res.data || {};
        var cat = CORE.list.filter(function (x) { return x.id === inst2.id; })[0] || {};
        inst2.risk = cat.risk; inst2.name = cat.name;
        paintCore(inst2);
        toast((cat.name || '核心策略') + (want ? ' 已开启' : ' 已关闭'));
      });
    };

    // 基础金额：改完回车/失焦即保存，引擎按它等比放大整条阶梯
    var baseInp = document.getElementById('eng-core-base');
    if (baseInp) {
      var saving = false;
      var doSave = function () {
        if (saving) return;
        var v = parseFloat(baseInp.value);
        if (!(v > 0)) { paintBase(CORE.cur); return; }
        saving = true;
        request('/core/strategy', { method: 'POST', strict: true, body: { baseBet: v } }).then(function (res) {
          saving = false;
          if (!res.ok) { toast(res.error || '保存失败'); return; }
          var inst = res.data || {};
          var cat = CORE.list.filter(function (x) { return x.id === inst.id; })[0] || {};
          inst.risk = cat.risk; inst.name = cat.name;
          CORE.cur = inst;
          paintBase(inst);
          toast('基础金额已设为 ' + v);
        });
      };
      baseInp.onchange = doSave;
      baseInp.onblur = doSave;
      baseInp.onkeydown = function (e) { if (e.key === 'Enter') { e.preventDefault(); doSave(); } };
    }
  }

  /* ============================================================
     策略下注（二选一）+ 自定义玩法
     ============================================================ */
  var MODE = 'builtin';
  var CUST = { kinds: [], list: [], selected: null, mode: 'builtin', master: false, cur: null };

  /* —— 策略下注：收起 / 展开（与下方各卡同一套 data-fold 契约）—— */
  var SD_OPEN_KEY = 'n28-sd-open';
  function sdIsOpen () {
    try { return localStorage.getItem(SD_OPEN_KEY) === '1'; } catch (e) { return false; }
  }
  function sdApplyFold () {
    var open = sdIsOpen();
    var c = document.getElementById('sd-card');
    if (c) c.classList.toggle('ch-fold', !open);
    var eb = document.getElementById('sd-expand');
    if (eb) {
      eb.setAttribute('aria-expanded', open ? 'true' : 'false');
      eb.title = open ? '收起策略设置' : '展开策略设置';
    }
    var bp = document.getElementById('sd-brief');
    if (bp) bp.hidden = open;
  }
  /* 摘要：当前用哪套 + 运行状态 */
  function sdBrief () {
    var bits = [(CUST.mode === 'custom' ? '自定义玩法' : '自带策略')];
    if (CUST.mode === 'custom') {
      bits.push((CUST.list || []).length + ' 条');
      bits.push(CUST.master ? '运行中' : '关闭');
    } else {
      var inst = (typeof CORE === 'object' && CORE && CORE.cur) ? CORE.cur : {};
      bits.push(inst.name ? inst.name : '未选策略');
      bits.push(inst.enabled ? '运行中' : '关闭');
    }
    return bits.join(' · ');
  }
  function sdPaintBrief () {
    var bp = document.getElementById('sd-brief');
    if (bp) bp.textContent = sdBrief();
    sdApplyFold();
  }

  function kindWords (kind) {
    var k = (CUST.kinds || []).filter(function (x) { return x.key === kind; })[0];
    return (k && k.words) || [];
  }

  function paintMode () {
    var box = document.getElementById('eng-mode');
    if (!box) return;
    box.querySelectorAll('button[data-mode]').forEach(function (b) {
      b.classList.toggle('on', b.dataset.mode === MODE);
    });
    var pb = document.getElementById('eng-pane-builtin');
    var pc = document.getElementById('eng-pane-custom');
    if (pb) pb.hidden = (MODE !== 'builtin');
    if (pc) pc.hidden = (MODE !== 'custom');
    // 总开关常显在卡头右侧：两种模式下都从这里开关
    var mw = document.getElementById('eng-master-wrap');
    if (mw) mw.hidden = false;
    paintMaster();
    sdPaintBrief();
  }

  /* 策略下注总开关：自带策略模式下 = core_strategy.enabled；自定义模式下 = CUST.master */
  function paintMaster () {
    var btn = document.getElementById('eng-master-toggle');
    if (!btn) return;
    var isCustom = (MODE === 'custom');
    var on;
    if (isCustom) {
      on = !!(CUST.master);
    } else {
      var inst = (typeof CORE === 'object' && CORE && CORE.cur) ? CORE.cur : {};
      on = !!(inst.enabled);
    }
    if (btn.disabled) btn.disabled = false;   /* 【mk141】任何一次重绘都确保开关可点 */
    btn.classList.toggle('on', on);
    btn.setAttribute('aria-checked', on ? 'true' : 'false');
    btn.querySelector('.sw-txt').textContent = on ? '已开启' : '关闭';
    btn.title = isCustom
      ? '自定义玩法总开关（多条策略同时运行）'
      : '自带策略总开关（开启后引擎按该策略下注）';
    var t = document.getElementById('eng-master-txt');
    if (t) t.textContent = on ? '运行中' : '关闭';
    sdPaintBrief();
  }

  function custMetaText (st) {
    if (!st) return '—';
    var lv = st.levels || [];
    if (st.exhausted) {
      return '已停投（连输 ' + st.lose + ' 期，超过上限）';
    }
    var parts = [];
    if (st.source && st.source.type === 'rkill' && st.resolved) {
      parts.push('随机杀号·' + (st.resolved.label || ''));
      parts.push('胜率 ' + (st.resolved.awardRate || 0) + '%');
      parts.push(st.itemCount + ' 码');
    } else {
      parts.push(st.kindLabel || '');
      parts.push(st.itemCount + ' 项');
    }
    if (lv.length > 1) {
      var tier = (st.lose || 0) % lv.length + 1;   // 循环：走完回第一档
      parts.push('第' + tier + '/' + lv.length + '档 ' + lv[tier - 1]);
    } else if (lv.length === 1) {
      parts.push('每期 ' + lv[0]);
    } else if (st.perRound) {
      parts.push('本期 ' + U.money(st.perRound));
    }
    if (st.lose) parts.push('连输 ' + st.lose);
    return parts.join(' · ');
  }

  function paintCustom (data) {
    data = data || {};
    CUST.kinds = data.kinds || CUST.kinds;
    CUST.list = data.plays || [];
    CUST.mode = data.mode || 'builtin';
    CUST.master = !!data.enabled;
    CUST.selected = data.selected || null;
    /* 【mk141】先刷新总开关 + 摘要，再渲染列表；容器缺失也不能让开关停在旧状态 */
    paintMaster();
    sdPaintBrief();
    var wrap = document.getElementById('eng-cust-list');
    if (!wrap) return;

    if (!CUST.list.length) {
      wrap.innerHTML = '<div class="cp-empty">还没有策略，点下面 ＋ 新建</div>';
    } else {
      wrap.innerHTML = CUST.list.map(function (p, i) {
        var desc = custMetaText(p);
        return '<div class="cp-item' + (CUST.master ? '' : ' off') + '" data-id="' + esc(p.id) + '">' +
          '<span class="cp-item-idx">' + (i + 1) + '</span>' +
          '<span class="cp-item-name">' + esc(p.name || '我的策略') + '</span>' +
          '<span class="cp-item-meta">' + esc(desc) + '</span>' +
          '<span class="cp-item-btns">' +
            '<button class="cp-ibtn" data-act="edit" data-id="' + esc(p.id) + '" title="编辑">✎</button>' +
            '<button class="cp-ibtn cp-ibtn-del" data-act="minus" data-id="' + esc(p.id) + '" title="删除">−</button>' +
          '</span>' +
        '</div>';
      }).join('');
    }
  }

  function loadCustom () {
    request('/core/custom').then(function (res) {
      if (!res.ok || !res.data) return;
      paintCustom(res.data);
      MODE = res.data.mode || 'builtin';
      paintMode();
    });
    request('/rkill/catalog').then(function (res) {
      if (res && res.ok && res.data) CUST.catalog = res.data;
    });
  }

  function postCustom (body, cb) {
    request('/core/custom', { method: 'POST', strict: true, body: body }).then(function (res) {
      if (!res || !res.ok) {
        /* 【mk141】失败必须原样报错，绝不能报成功 */
        toast((res && res.error) || '操作失败，请重试');
        if (cb) cb(null);
        return;
      }
      /* 【mk141】后端在 master=true 时会强制把 mode 切成 custom，前端必须跟上，
         否则下一次点开关会走错分支（表现为「点了没反应」） */
      try {
        var m2 = (res.data && res.data.mode) || '';
        if (m2 === 'custom' || m2 === 'builtin') MODE = m2;
      } catch (e) {}
      paintCustom(res.data);
      paintMode();
      if (cb) cb(res.data);
    }).catch(function () {
      toast('操作失败，请重试');
      if (cb) cb(null);
    });
  }

  function bindMode () {
    var eb = document.getElementById('sd-expand');
    if (eb) {
      eb.onclick = function () {
        var open = !sdIsOpen();
        try { localStorage.setItem(SD_OPEN_KEY, open ? '1' : '0'); } catch (e) {}
        sdApplyFold();
      };
    }
    sdApplyFold();
    var box = document.getElementById('eng-mode');
    if (!box) return;
    box.querySelectorAll('button[data-mode]').forEach(function (b) {
      b.onclick = function () {
        var m = b.dataset.mode;
        /* 【mk141】不再「同模式直接 return」：本地 MODE 一旦与后端漂移，点了会毫无反应 */
        postCustom({ mode: m }, function (d) {
          if (!d) return;                 /* 失败：postCustom 已 toast 真实错误 */
          MODE = m;
          paintMode();
          toast('策略下注：' + (m === 'custom' ? '自定义玩法' : '自带策略'));
        });
      };
    });
  }

  function _lvText (ch) {
    ch = ch || {};
    var lv = (ch.levels || []).filter(function (x) { return parseFloat(x) > 0; });
    if (lv.length) return lv.join(',');
    return '';
  }

  function openCustEditor (play) {
    var isNew = !play;
    var p = play ? JSON.parse(JSON.stringify(play)) : {
      name: '我的策略', kind: 'base', amount: 100, items: [],
      source: { type: 'rkill', filter: 'auto' },
      chase: { enabled: true, mode: 'custom', value: 2, maxLose: 5, triggerLose: 1, levels: [] }   /* 【mk88】连输后加码默认开启 */
    };
    if (!p.items) p.items = [];
    if (!p.source || p.source.type !== 'rkill') p.source = { type: 'rkill', filter: 'auto' };
    if (!p.amount) p.amount = (p.items && p.items[0] && p.items[0].amount) || 100;
    if (!p.chase) p.chase = { enabled: true, mode: 'double', value: 2, maxLose: 5, triggerLose: 1 };   /* 【mk88】兜底同样默认开启 */

    var dlg = document.createElement('dialog');
    dlg.className = 'panel wide';
    dlg.innerHTML =
      '<div class="dlg-hd"><span>' + (isNew ? '新建自定义策略' : '编辑：' + esc(p.name)) + '</span>' +
        '<button class="icon-btn" data-close title="关闭">✕</button></div>' +
      '<div class="dlg-bd">' +
        '<label class="fld"><span>自定义算法名称</span>' +
          '<input class="inp" id="cp-name" value="' + esc(p.name) + '" maxlength="24" placeholder="例如：A杀1码跟最优"></label>' +
        '<div class="fld"><span>数据来源</span>' +
          '<div class="seg" id="cp-src">' +
            '<button class="seg-btn on" data-src="rkill" type="button">随机杀号</button>' +
          '</div>' +
        '</div>' +
        '<div class="fld" id="cp-plan-box">' +
          '<label class="fld inline"><span>系列选择</span>' +
            '<select class="inp" id="cp-ser"><option value="">选择系列</option></select></label>' +
          '<label class="fld inline"><span>玩法选择</span>' +
            '<select class="inp" id="cp-pos"><option value="">请先选择系列</option></select></label>' +
          '<label class="fld inline"><span>筛选方式</span>' +
            '<select class="inp" id="cp-filter"></select></label>' +
          /* 【mk124】第二个窗口按需出现：胜率最高→期数；自定义算法→算法；连胜最高→不出 */
          '<label class="fld inline" id="cp-period-wrap" style="display:none"><span>统计期数</span>' +
            '<select class="inp" id="cp-period">' +
              '<option value="rate20">近 20 期</option>' +
              '<option value="rate50">近 50 期</option>' +
              '<option value="rate100">近 100 期</option>' +
            '</select></label>' +
          /* 【mk90】选「自定义算法」时才显示：用户自己挑算法 */
          '<label class="fld inline" id="cp-algo-wrap" style="display:none"><span>算法</span>' +
            '<select class="inp" id="cp-algo"></select></label>' +
          '<div class="cp-prev" id="cp-prev">' +
            '<div class="cp-prev-hd">当前算法取到的计划</div>' +
            '<div class="cp-prev-bd"><span class="cp-prev-empty">选择系列与玩法后自动显示</span></div>' +
          '</div>' +
        '</div>' +
        '<div class="fld"><span>倍投</span>' +
          '<div class="cp-chase">' +
            /* 【mk88】「连输后加码」复选框已删：永久开启 */
            '<label class="fld inline" id="cp-ch-mode-wrap"><span>方式</span>' +
              '<select class="inp" id="cp-ch-mode">' +
                '<option value="custom">自定义阶梯</option>' +
                '<option value="double">翻倍</option>' +
                '<option value="fixed">固定加成</option>' +
              '</select></label>' +
            '<label class="fld inline" id="cp-base-wrap"><span>首期金额</span>' +
              '<input class="inp" id="cp-base" type="number" min="1" step="1" value="' + (p.amount || 1000) + '"></label>' +
            '<label class="fld inline" id="cp-ch-val-wrap"><span id="cp-ch-vl">倍率</span>' +
              '<input class="inp" id="cp-ch-val" type="number" step="0.1" min="1" value="' + (p.chase.value || 2) + '"></label>' +
            '<label class="fld inline" id="cp-ch-max-wrap"><span>最大单注下注金额</span>' +
              '<input class="inp" id="cp-ch-max" type="number" step="1" min="0" value="' + (p.chase.maxStake || '') + '" placeholder="0 / 留空 = 不限"></label>' +
            '<label class="fld" id="cp-ch-lv-wrap"><span>下注金额阶梯（逗号分隔）</span>' +
              '<input class="inp" id="cp-ch-lv" value="' + esc(_lvText(p.chase)) + '" placeholder="1000,2000,3000,4000,5000"></label>' +
            '<p class="hint cp-lv-tip" id="cp-ch-lv-tip">输完最后一档自动回到第一档，循环下注，不停投。</p>' +
          '</div>' +
          '<p class="hint" id="cp-ch-prev"></p>' +
        '</div>' +
      '</div>' +
      '<div class="dlg-ft"><button class="btn" data-close>取消</button>' +
        '<button class="btn primary" id="cp-save">保存</button></div>';
    document.body.appendChild(dlg);

    function closeIt () { try { dlg.close(); } catch (e) {} dlg.remove(); }
    dlg.querySelectorAll('[data-close]').forEach(function (b) { b.onclick = closeIt; });
    /* —— 数据来源：算法大厅（玩法由计划决定，不再手动填单） —— */
    var CAT = CUST.catalog || { series: [], sorts: [] };

    function paintSer () {
      var ser = dlg.querySelector('#cp-ser');
      ser.innerHTML = '<option value="">选择系列</option>' + (CAT.series || []).map(function (x) {
        return '<option value="' + esc(x.key) + '">' + esc(x.label) + '</option>';
      }).join('');
      var f = dlg.querySelector('#cp-filter');
      /* 【mk123】筛选方式 = 模式（胜率最高/连胜最高/自定义），与引擎内保持同一套语义 */
      var _mh = '';
      _mh += '<option value="rate">胜率最高</option>';
      _mh += '<option value="hit">连胜最高</option>';
      _mh += '<option value="custom">自定义算法</option>';
      f.innerHTML = _mh;
      /* 【mk124】存储值 rate20/50/100|hitmax|custom → 回填模式与期数 */
      var _sf = _splitFilter((p.source && p.source.filter) || '');
      f.value = _sf.mode;
      var _pd = dlg.querySelector('#cp-period');
      if (_pd && _sf.param) _pd.value = _sf.param;
      /* 【mk90】算法下拉：选「自定义算法」时显示，用户自己挑 */
      var al = dlg.querySelector('#cp-algo');
      if (al) {
        /* 【mk122】用统一的分区块渲染（自动档 / 自定义） */
        var _co = (CAT.algos || []).map(function (x) {
          return { key: x.key, label: x.label + (x.kind === 'group' ? '（杀组）' : ''),
                   group: x.group || (x.kind === 'group' ? 'custom' : 'custom') };
        });
        al.innerHTML = _algoOptsHtml(_co, (p.source && p.source.algo) || '');
      }
      paintAlgo();
      if (p.source && p.source.series) {
        ser.value = p.source.series;
        paintPos();
      } else {
        paintPrev();
      }
    }

    /* 【mk90/mk124】筛选方式 = 模式：
       rate(胜率最高) → 显示期数下拉；custom(自定义算法) → 显示算法下拉；hit(连胜最高) → 都不显示 */
    function paintAlgo () {
      var w = dlg.querySelector('#cp-algo-wrap');
      var pw = dlg.querySelector('#cp-period-wrap');
      var f = dlg.querySelector('#cp-filter');
      if (!f) return;
      var v = f.value;
      if (w) w.style.display = (v === 'custom') ? '' : 'none';
      if (pw) pw.style.display = (v === 'rate') ? '' : 'none';
    }

    function paintPos () {
      var ser = dlg.querySelector('#cp-ser').value;
      var pos = dlg.querySelector('#cp-pos');
      var g = (CAT.series || []).filter(function (x) { return x.key === ser; })[0];
      if (!g) {
        pos.innerHTML = '<option value="">请先选择系列</option>';
        paintPrev();
        return;
      }
      pos.innerHTML = '<option value="">选择玩法</option>' + (g.positions || []).map(function (x) {
        return '<option value="' + esc(x.position) + '">' + esc(x.label) +
          (x.count ? '（' + x.count + ' 条）' : '') + '</option>';
      }).join('');
      if (p.source && p.source.position) {
        var keep = (g.positions || []).filter(function (x) { return x.position === p.source.position; })[0];
        if (keep) pos.value = p.source.position;
      }
      paintPrev();
    }

    function paintPrev () {
      var box = dlg.querySelector('#cp-prev');
      if (!box) return;
      var bd = box.querySelector('.cp-prev-bd');
      var pp = dlg.querySelector('#cp-pos').value;
      var ft = dlg.querySelector('#cp-filter').value || 'rate';
      /* 【mk90】自定义算法 → 用用户选的算法；最高胜率 → 后端自动取最优 */
      var _al = dlg.querySelector('#cp-algo');
      var pick = (ft === 'custom' && _al && _al.value) ? _al.value : '';
      if (!pp) {
        bd.innerHTML = '<span class="cp-prev-empty">选择系列与玩法后自动显示</span>';
        return;
      }
      bd.innerHTML = '<span class="cp-prev-empty">读取中…</span>';
      request('/rkill/hall' + (pick ? ('?algo=' + encodeURIComponent(pick)) : '')).then(function (res) {
        if (!res || !res.ok) {
          bd.innerHTML = '<span class="cp-prev-empty">' +
            esc((res && res.error) || '取不到杀号') + '</span>';
          return;
        }
        var list = (res.data && res.data.list) || [];
        var row = list.filter(function (x) { return x.position === pp; })[0];
        if (!row) {
          bd.innerHTML = '<span class="cp-prev-empty">该玩法不在随机杀号里</span>';
          return;
        }
        var sp = row.spec || {};
        var its = (sp.items || []).map(function (x) { return x.content; });
        var isGroup = !!row.group;
        bd.innerHTML =
          '<div class="cp-prev-row">' +
            '<b>' + esc(row.label || pp) + '</b>' +
            '<span class="cp-prev-tag">' + esc(isGroup ? '杀组·' + esc(row.algoName || '') : '随机杀号') + '</span>' +
            '<span class="cp-prev-tag">杀 ' + esc(row.prediction || '-') + '</span>' +
            '<span class="cp-prev-tag on">胜率 ' + esc(String(row.awardRate == null ? '-' : row.awardRate)) + '%</span>' +
            '<span class="cp-prev-tag">连中 ' + (row.curLg || 0) + ' / 连挂 ' + (row.curLz || 0) + '</span>' +
          '</div>' +
          (sp.note ? '<div class="cp-prev-note">' + esc(sp.note) + '</div>' : '') +
          (its.length
            ? ('<div class="cp-prev-items">本期投注 ' + its.length + ' 项：' +
                esc(its.slice(0, 12).join(' ')) + (its.length > 12 ? ' …' : '') + '</div>')
            : '<div class="cp-prev-note">该玩法暂不支持自动填单</div>');
      });
    }

    dlg.querySelector('#cp-ser').onchange = paintPos;
    dlg.querySelector('#cp-pos').onchange = paintPrev;
    dlg.querySelector('#cp-filter').onchange = function () { paintAlgo(); paintPrev(); };
    var _pdSel = dlg.querySelector('#cp-period');
    if (_pdSel) _pdSel.onchange = function () { paintPrev(); };
    var _alSel = dlg.querySelector('#cp-algo');
    if (_alSel) _alSel.onchange = function () { paintPrev(); };
    paintSer();
    var chMode = dlg.querySelector('#cp-ch-mode');   /* 【mk88】复选框已删，加码视为永久开启 */
    var lvInp = dlg.querySelector('#cp-ch-lv');
    var baseInp = dlg.querySelector('#cp-base');
    var valInp = dlg.querySelector('#cp-ch-val');
    var maxInp = dlg.querySelector('#cp-ch-max');

    if (p.chase && p.chase.mode) { chMode.value = p.chase.mode; }

    /* 阶梯 = 每期实际下注金额；中文逗号/顿号/分号自动转英文逗号 */
    function normLv (txt) {
      return String(txt || '').replace(/[\uff0c\u3001\uff1b;]/g, ',');
    }
    function parseLv () {
      return normLv(lvInp.value).split(',')
        .map(function (x) { return parseFloat(String(x).trim()); })
        .filter(function (x) { return x > 0; });
    }
    function baseAmt () { return parseFloat(baseInp.value) || 0; }
    function maxStake () { return parseFloat(maxInp.value) || 0; }   // 0 = 不限
    function money (v) {
      v = Math.round(parseFloat(v) * 100) / 100;
      return (v % 1 === 0) ? String(v) : v.toFixed(2);
    }

    /* 专属字段：只显示当前方式用得上的（加码永久开启，不再受复选框控制） */
    function chSync () {
      var m = chMode.value;
      dlg.querySelector('#cp-ch-mode-wrap').style.display = '';
      var isLv = (m === 'custom');
      dlg.querySelector('#cp-base-wrap').style.display = isLv ? 'none' : '';
      dlg.querySelector('#cp-ch-val-wrap').style.display = isLv ? 'none' : '';
      dlg.querySelector('#cp-ch-max-wrap').style.display = isLv ? 'none' : '';
      dlg.querySelector('#cp-ch-lv-wrap').style.display = isLv ? '' : 'none';
      dlg.querySelector('#cp-ch-lv-tip').style.display = isLv ? '' : 'none';
      dlg.querySelector('#cp-ch-vl').textContent = (m === 'fixed') ? '加成' : '倍率';
      chPrev();
    }

    function chPrev () {
      var box = dlg.querySelector('#cp-ch-prev');
      if (!box) return;
      var m = chMode.value;
      var lv = parseLv();
      var b = baseAmt();
      var v = parseFloat(valInp.value) || 2;
      var cap = maxStake();
      var raw = [];
      if (m === 'custom') {
        if (!lv.length) { box.textContent = '请填写下注金额阶梯，例如 1000,2000,3000'; return; }
        var lvt = lv.slice(0, 8).map(function (x, i) {
          return '第' + (i + 1) + '期 ' + money(x);
        }).join(' \u2192 ') + (lv.length > 8 ? ' …' : '');
        box.textContent = '输一期进一档，共 ' + lv.length + ' 档：' + lvt +
          ' \u2192 回到第1档循环；不停投。';
        return;
      } else if (m === 'fixed') {
        if (!b) { box.textContent = '请填写首期金额'; return; }
        raw.push(b);
        for (var i = 1; i < 12; i++) raw.push(b * (1 + v));
      } else {
        if (!b) { box.textContent = '请填写首期金额'; return; }
        for (var j = 0; j < 12; j++) raw.push(b * Math.pow(v, j));
      }
      // 按单注金额封顶截断
      var seq = [], cut = false;
      for (var k = 0; k < raw.length; k++) {
        if (cap > 0 && raw[k] > cap) { cut = true; break; }
        seq.push(raw[k]);
      }
      if (!seq.length) {
        box.textContent = '首期 ' + money(raw[0]) + ' 已超过单注上限 ' + money(cap) + '，不会下注。';
        return;
      }
      var show = seq.slice(0, 8);
      var txt = show.map(function (x, i) { return '第' + (i + 1) + '期 ' + money(x); }).join(' \u2192 ');
      if (seq.length > 8) txt += ' …';
      var tail = cut ? ('；单注超 ' + money(cap) + ' 即停投') : ('；共 ' + seq.length + ' 档');
      box.textContent = '首期 ' + money(b) + '，输一期加码：' + txt + tail;
    }

    lvInp.oninput = function () {
      var n = normLv(lvInp.value);
      if (n !== lvInp.value) {
        var pos = lvInp.selectionStart;
        lvInp.value = n;
        try { lvInp.setSelectionRange(pos, pos); } catch (e) {}
      }
      chPrev();
    };
    chMode.onchange = chSync;   /* 【mk88】chOn.onchange 已随复选框删除 */
    [baseInp, valInp, maxInp].forEach(function (el) { if (el) el.oninput = chPrev; });
    chSync();



    dlg.querySelector('#cp-save').onclick = function () {
      var pp = dlg.querySelector('#cp-pos').value;
      if (!pp) { toast('请选择系列与玩法'); return; }
      var m = dlg.querySelector('#cp-ch-mode').value;
      var on = true;   /* 【mk88】加码永久开启，复选框已删 */
      var lv = parseLv();
      var b = baseAmt();
      if (m === 'custom' && !lv.length) { toast('请填写下注金额阶梯，例如 1000,2000,3000'); return; }
      if (m !== 'custom' && !b) { toast('请填写首期金额'); return; }
      var cap = (m === 'custom') ? 0 : (parseFloat(dlg.querySelector('#cp-ch-max').value) || 0);
      var body = {
        name: dlg.querySelector('#cp-name').value.trim() || '我的策略',
        amount: (m === 'custom' && lv.length) ? lv[0] : b,
        kind: 'base',
        items: [],
        source: {
          type: 'rkill',
          series: dlg.querySelector('#cp-ser').value,
          position: pp,
          /* 【mk123】filter 存模式；algo 存参数（期数 / 具体算法） */
          filter: (function () {
            var fv = dlg.querySelector('#cp-filter').value;
            if (fv === 'rate') {
              var pd2 = dlg.querySelector('#cp-period');
              return (pd2 && pd2.value) || 'rate100';
            }
            if (fv === 'hit') return 'hitmax';
            return 'custom';
          })(),
          algo: (function () {
            var fv = dlg.querySelector('#cp-filter').value;
            var av = dlg.querySelector('#cp-algo');
            return (fv === 'custom' && av) ? (av.value || '') : '';
          })()
        },
        chase: {
          enabled: on,
          mode: m,
          levels: lv,
          value: parseFloat(dlg.querySelector('#cp-ch-val').value) || 2,
          triggerLose: 1,
          maxLose: (m === 'custom' && lv.length) ? 999999 : 11,   // 阶梯=循环不限
          maxStake: cap
        }
      };
      if (play) body.id = play.id;
      postCustom({ save: body }, function (d) {
        if (d) { closeIt(); toast('已保存：' + body.name); }
      });
    };

    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
  }

  function bindCustom () {
    var bAdd = document.getElementById('eng-cust-add');
    var wrap = document.getElementById('eng-cust-list');
    var masterBtn = document.getElementById('eng-master-toggle');

    // ＋ 添加策略（可加多条）
    if (bAdd) bAdd.onclick = function () { openCustEditor(null); };

    // 策略框里的「编辑 / −」用事件代理
    if (wrap) wrap.addEventListener('click', async function (e) {
      var t = e.target.closest ? e.target.closest('button[data-act]') : null;
      if (!t) return;
      var act = t.dataset.act;
      var pid = t.dataset.id;
      var p = (CUST.list || []).filter(function (x) { return String(x.id) === String(pid); })[0];
      if (act === 'edit') {
        if (!p) { toast('找不到该策略'); return; }
        openCustEditor(p);
      } else if (act === 'minus') {
        if (!p) return;
        if (!await uiConfirm({ title: '删除自定义玩法', text: '确认删除「' + (p.name || '') + '」？', okText: '删除', danger: true })) return;
        postCustom({ delete: pid }, function () { toast('已删除'); });
      }
    });

    // 总开关（多条策略同时运行）
    if (masterBtn) masterBtn.onclick = function () {
      /* 【mk141】总开关：两种模式都从这里开；失败必须报失败，不能假报成功 */
      if (MODE === 'custom') {
        var want = !CUST.master;
        masterBtn.disabled = true;
        postCustom({ master: want }, function (d) {
          masterBtn.disabled = false;
          /* 【mk141】无论成败都按真实状态重绘，杜绝「显示的和实际的不一致」 */
          paintMaster();
          if (!d) return;                 /* 失败：真实原因已由 postCustom 弹出 */
          paintMode();
          toast(want ? '自定义玩法已开启，多条策略同时运行' : '自定义玩法已关闭');
        });
        return;
      }
      /* 自带策略模式：直接开关 core_strategy.enabled */
      var inst = (CORE.cur || {});
      var on = !inst.enabled;
      masterBtn.disabled = true;
      /* 【mk141】兜底：任何异常/超时都不能让开关永久变灰（用户看到的就是「点不动」） */
      var _guard = setTimeout(function () {
        try { masterBtn.disabled = false; } catch (e) {}
      }, 20000);
      try {
        request('/core/strategy', { method: 'POST', strict: true, body: { enabled: on } })
          .then(function (res) {
            clearTimeout(_guard);
            masterBtn.disabled = false;
            if (!res || !res.ok) { toast((res && res.error) || '切换失败'); return; }
            var inst2 = res.data || {};
            var cat = CORE.list.filter(function (x) { return x.id === inst2.id; })[0] || {};
            inst2.risk = cat.risk; inst2.name = cat.name;
            CORE.cur = inst2;
            paintCore(inst2);
            paintMaster();
            toast('自带策略' + (on ? '已开启' : '已关闭'));
            try { loadStats(); } catch (e) {}
          })
          .catch(function () {
            clearTimeout(_guard);
            masterBtn.disabled = false;
            toast('切换失败，请重试');
          });
      } catch (e) {
        clearTimeout(_guard);
        masterBtn.disabled = false;
        toast('切换失败，请重试');
      }
    };
  }

  /* —— 盘口赔率设置弹窗 —— */
  var ODDS_DATA = null;

  function oddsGroupRows (gk, gl, items) {
    var keys = Object.keys(items);
    var cells = keys.map(function (k) {
      return '<label class="od-cell"><span class="od-k">' + esc(k) + '</span>' +
        '<input class="od-in num" type="number" step="0.01" min="0" ' +
        'data-g="' + esc(gk) + '" data-k="' + esc(k) + '" value="' + esc(String(items[k])) + '"></label>';
    }).join('');
    var body = '<div class="od-cells">' + cells + '</div>';
    // 项多的组（单球/和值）折叠，避免弹窗过长
    if (keys.length > 8) {
      return '<details class="od-grp"><summary><span>' + esc(gl) + '</span>' +
        '<span class="od-cnt">' + keys.length + ' 项</span></summary>' + body + '</details>';
    }
    return '<div class="od-grp"><div class="od-grp-hd">' + esc(gl) + '</div>' + body + '</div>';
  }

  

function renderOddsDlg (d) {
    var box = document.getElementById('odds-body');
    if (!box) return;
    /* 【mk339】方块的第二行显示「返本规则」而不是赔率数字 ——
       用户最关心的是「这套盘口什么情况返本」，赔率数字在下面逐项就能看到。 */
    var RULE_SHORT = {
      wangpan: '不返本',
      wp197:   '不返本',
      n20:     '13/14 返本',
      m20:     '13/14 返本',
      n28:     '13/14·对子·顺子·豹子',
      m28:     '13/14·对子·顺子·豹子',
      n32:     '13/14·球0/9'
    };
    var presets = (d.presets || []).map(function (p) {
      return '<button type="button" class="od-pre' + (p.key === d.preset ? ' on' : '') +
        '" data-preset="' + esc(p.key) + '" title="' + esc(p.rule || '') + '">' +
        '<b>' + esc(p.label) + '</b>' +
        '<span class="od-pre-sub">' + esc(RULE_SHORT[p.key] || ('大小单双 ' + p.base)) + '</span>' +
      '</button>';
    }).join('');

    var rows = (d.groups || []).map(function (g) {
      return oddsGroupRows(g.key, g.label, (d.odds || {})[g.key] || {});
    }).join('');

    box.innerHTML =
      '<div class="od-sec-hd">盘口预设<span class="muted">点一套直接套用全部赔率</span></div>' +
      '<div class="od-preset">' + presets + '</div>' +
      '<div class="od-rule">' + esc(d.rule || '') + '</div>' +
      '<div class="od-sec-hd">逐项赔率<span class="muted">' +
        (d.customized ? '已自定义（与预设不同）' : '与所选预设一致') + '</span></div>' +
      '<div class="od-groups">' + rows + '</div>';

    box.querySelectorAll('button[data-preset]').forEach(function (b) {
      b.onclick = function () {
        box.querySelectorAll('button[data-preset]').forEach(function (x) { x.classList.remove('on'); });
        b.classList.add('on');
        var cur = b.dataset.preset;
        request('/odds', { method: 'POST', strict: true, body: { preset: cur } }).then(function (res) {
          if (!res.ok) { toast(res.error || '切换失败'); return; }
          ODDS_DATA = res.data;
          renderOddsDlg(res.data);
          toast('已套用「' + res.data.presetLabel + '」');
        });
      };
    });
  }

  function openOddsDlg () {
    var dlg = document.getElementById('odds-dlg');
    if (dlg) { dlg.hidden = false; return; }
    dlg = el(
      '<div class="od-mask" id="odds-dlg">' +
        '<div class="od-panel">' +
          '<div class="od-hd"><span>盘口赔率设置</span>' +
            '<span class="od-hd-sub">结算与盈亏按此赔率计算</span>' +
            '<button class="icon-btn" data-od-close title="关闭">✕</button>' +
          '</div>' +
          '<div class="od-body" id="odds-body">' + skeleton(4) + '</div>' +
          '<div class="od-ft">' +
            '<button class="btn" data-od-reset>重置为预设默认</button>' +
            '<span class="spacer"></span>' +
            '<button class="btn" data-od-close>取消</button>' +
            '<button class="btn primary" id="odds-save">保存</button>' +
          '</div>' +
        '</div>' +
      '</div>');
    document.body.appendChild(dlg);

    dlg.querySelectorAll('[data-od-close]').forEach(function (b) {
      b.onclick = function () { dlg.hidden = true; };
    });
    dlg.addEventListener('click', function (e) { if (e.target === dlg) dlg.hidden = true; });

    var resetBtn = dlg.querySelector('[data-od-reset]');
    if (resetBtn) resetBtn.onclick = function () {
      request('/odds', { method: 'POST', strict: true, body: { reset: 1 } }).then(function (res) {
        if (!res.ok) { toast(res.error || '重置失败'); return; }
        ODDS_DATA = res.data;
        renderOddsDlg(res.data);
        toast('已重置为预设默认赔率');
      });
    };

    var saveBtn = dlg.querySelector('#odds-save');
    if (saveBtn) saveBtn.onclick = function () {
      var odds = {};
      dlg.querySelectorAll('.od-in').forEach(function (inp) {
        var g = inp.dataset.g, k = inp.dataset.k;
        var v = parseFloat(inp.value);
        if (!(v >= 0)) return;
        if (!odds[g]) odds[g] = {};
        odds[g][k] = v;
      });
      saveBtn.disabled = true;
      request('/odds', { method: 'POST', strict: true, body: { odds: odds } }).then(function (res) {
        saveBtn.disabled = false;
        if (!res.ok) { toast(res.error || '保存失败'); return; }
        ODDS_DATA = res.data;
        renderOddsDlg(res.data);
        toast('赔率已保存，结算按新值计算');
      });
    };

    request('/odds').then(function (res) {
      if (!res.ok) {
        document.getElementById('odds-body').innerHTML =
          '<div class="empty">' + esc(res.error || '读取赔率失败') + '</div>';
        return;
      }
      ODDS_DATA = res.data;
      renderOddsDlg(res.data);
    });
  }

  function bindOdds () {
    var b = document.getElementById('eng-odds-btn');
    if (b) b.onclick = openOddsDlg;
  }

  /* —— 查余额（卡头按钮）—— */
  function bindBalance () {
    var btn = document.getElementById('eng-bal-btn');
    var box = document.getElementById('eng-bal-box');
    if (!btn || !box) return;
    btn.onclick = function () {
      btn.disabled = true;
      var old = btn.textContent;
      btn.textContent = '查询中…';
      box.hidden = false;
      box.innerHTML = '<div class="empty">已向投注群发送「余额」，等待机器人回复…</div>';
      request('/tg/query_balance', { method: 'POST', strict: true, body: { wait: 15 } }).then(function (res) {
        btn.disabled = false;
        btn.textContent = old;
        if (!res.ok) {
          box.innerHTML = '<div class="empty">' + esc(res.error || '查询失败') + '</div>';
          return;
        }
        var d = res.data || {};
        var rows = '<div class="ov-draw-bd">' +
          '<div class="ov-task-row"><span>余额</span><b class="num">' +
            esc(d.main_amount != null ? d.main_amount : '—') + ' ' + esc(d.main_coin || d.main || '') + '</b></div>' +
          '<div class="ov-task-row"><span>账号</span><b>' + esc(d.nick || '—') + '</b></div>' +
          '<div class="ov-task-row"><span>群</span><b>' + esc(d.target || '—') + '</b></div>';
        if (d.balances && typeof d.balances === 'object') {
          Object.keys(d.balances).forEach(function (k) {
            rows += '<div class="ov-task-row"><span>' + esc(k) + '</span><b class="num">' + esc(d.balances[k]) + '</b></div>';
          });
        }
        rows += '</div>';
        box.innerHTML = '<div class="eng-bal-card">' + rows +
          '<button class="icon-btn eng-bal-x" title="关闭">✕</button></div>';
        var x = box.querySelector('.eng-bal-x');
        if (x) x.onclick = function () { box.hidden = true; box.innerHTML = ''; };
        if (d.main_amount != null) toast('余额 ' + d.main_amount + ' ' + (d.main_coin || ''));
      });
    };
  }

  /* —— 读取引擎状态 + 统计 —— */

  loadStats();
  loadCoin();
  loadCore();
  bindCore();
  /* 【mk131】「查余额」按钮已删除（余额查询保留在 TG 账号页） */
  bindOdds();
  loadCustom();
  bindMode();
  bindCustom();

  /* 【mk156】启动后轮询余额查询进展：查询中 -> 成功/失败，实时刷总览 + toast */
  function pollStartBalance () {
    if (window.__BAL_POLL_T) { clearInterval(window.__BAL_POLL_T); window.__BAL_POLL_T = null; }
    var n = 0, last = '';
    function tick () {
      n++;
      request('/stats').then(function (res) {
        if (!res.ok) { stop(); return; }
        var s = res.data || {};
        var bq = s.balanceQuery || {};
        var st = bq.status || '';
        if (st === 'ok') {
          stop();
          toast('余额已同步：' + U.money(s.balance) + '（真实查询）');
          loadStats();
        } else if (st === 'fail') {
          stop();
          toast('余额查询失败：' + (bq.error || '未知原因'));
          loadStats();
        } else if (st === 'querying') {
          if (n === 1) toast('正在向投注群查询真实余额…');
        }
        if (st !== last) { last = st; loadStats(); }
      });
      if (n >= 15) stop();      /* 15 × 3s = 45s 上限 */
    }
    function stop () {
      if (window.__BAL_POLL_T) { clearInterval(window.__BAL_POLL_T); window.__BAL_POLL_T = null; }
    }
    tick();
    window.__BAL_POLL_T = setInterval(tick, 3000);
  }

  /* —— 启动：需要显式确认（对接 tgauto 的 confirm 安全闸） —— */
  function doStart (btn) {
    btn.disabled = true; btn.textContent = '启动中…';
    request('/betting/start', { method: 'POST', strict: true, body: { confirm: 1 } }).then(function (res) {
      btn.disabled = false; btn.innerHTML = IC.power + ' 启动引擎';
      if (res.ok) {
        var _m = (res.raw && res.raw.msg) || '引擎已启动';
        toast(_m);
        loadStats();
        /* 【mk156】启动会触发后台真实余额查询 —— 这里主动轮询，把
           「查询中 → 成功/失败」的进展实时反映到总览，并在结束时 toast。
           后端最长重试 3 次（9s/10s/10s + 间隔 1.5s），所以轮询到 ~45s。 */
        pollStartBalance();
      } else {
        toast(res.error || (res.raw && res.raw.msg) || '启动失败');
      }
    });
  }


  /* 【mk338】启动入口：先过盘口确认关（可在投注配置页关闭） */
  document.getElementById('eng-start').onclick = function () {
    var btn = this;
    if (oddsGateSkip()) { doStart(btn); return; }
    showOddsGate(function (confirmed) {
      if (confirmed) doStart(btn);
    });
  };
  document.getElementById('eng-stop').onclick = function () {
    var btn = this; btn.disabled = true;
    request('/betting/stop', { method: 'POST', strict: true, body: {} }).then(function (res) {
      btn.disabled = false;
      if (res.ok) { toast('引擎已停止'); loadStats(); }
      else toast(res.error || '停止失败');
    });
  };

}

/* 【mk350】盘口确认 + 盘口赔率弹窗：三个函数原来缩进在 renderEngine() 内部，
   导致：
     ① 只有 renderEngine 作用域能访问，投注配置页 / 引擎启动按钮调用时全部
        ReferenceError: oddsGateSkip is not defined；
     ② renderPlays() 执行到 renderOddsGateCard() 就抛异常中断，
        后面的 pcEnhanceFold() 从来没执行过 ——
        这才是「投注配置页 7 张卡片都没有折叠三角」的真正原因（CSS/选择器都是对的）。
   现提升为顶层函数，函数体一行未改。 */
/* ============================================================
   【mk338】启动引擎前的「盘口确认」关
   ------------------------------------------------------------
   为什么需要：盈亏要按盘口返本规则算。不同盘口返本条件不同
     · 网盘 / 1.97  → 不返本
     · 2.0 系        → 只有 13/14 返本
     · 2.8 系        → 13/14 + 对子 + 顺子 + 豹子
     · 3.2          → 13/14 + 任一球 0/9
   如果用户没确认就启动，算出来的盈亏可能和实际派彩对不上。
   所以启动前弹一次，让用户明确当前用哪套盘口。

   在「投注配置」页有开关可以关掉这个强制（skip）。
   ============================================================ */
var ODDS_GATE_KEY = 'n28-odds-gate-skip';

function oddsGateSkip () {
  try { return localStorage.getItem(ODDS_GATE_KEY) === '1'; } catch (e) { return false; }
}
function setOddsGateSkip (v) {
  try {
    if (v) localStorage.setItem(ODDS_GATE_KEY, '1');
    else localStorage.removeItem(ODDS_GATE_KEY);
  } catch (e) {}
}

/* 弹出盘口选择框。callback(confirmed) —— 用户点「用这个盘口启动」传 true */
function showOddsGate (callback) {
  var old = document.getElementById('odgate-dlg');
  if (old) old.parentNode.removeChild(old);

  var dlg = document.createElement('div');
  dlg.className = 'odgate-mask';
  dlg.id = 'odgate-dlg';
  dlg.innerHTML =
    '<div class="odgate-box">' +
      '<div class="odgate-hd">' +
        '<b>确认本次盘口</b>' +
        '<span class="odgate-sub">盈亏按所选盘口的返本规则结算</span>' +
      '</div>' +
      '<div class="odgate-bd" id="odgate-list">' +
        '<div class="muted" style="padding:14px 0">读取盘口…</div>' +
      '</div>' +
      '<div class="odgate-ft">' +
        '<span class="muted" id="odgate-cur"></span>' +
        '<span class="spacer"></span>' +
        '<button class="btn" id="odgate-cancel">取消</button>' +
        '<button class="btn primary" id="odgate-ok" disabled>启动</button>' +
      '</div>' +
    '</div>';
  document.body.appendChild(dlg);

  var picked = null;
  var cur = null;

  function close (ok) {
    if (dlg.parentNode) dlg.parentNode.removeChild(dlg);
    if (typeof callback === 'function') callback(!!ok);
  }

  document.getElementById('odgate-cancel').onclick = function () { close(false); };
  document.getElementById('odgate-ok').onclick = function () {
    if (!picked) return;
    var btn = this;
    btn.disabled = true;
    btn.textContent = '保存中…';
    /* 先落盘所选盘口，再回调启动 */
    request('/odds', { method: 'POST', strict: true, body: { preset: picked } })
      .then(function (res) {
        if (res && res.ok) {
          close(true);
        } else {
          btn.disabled = false;
          btn.textContent = '启动';
          toast((res && (res.error || (res.raw && res.raw.msg))) || '保存盘口失败');
        }
      }).catch(function () {
        btn.disabled = false;
        btn.textContent = '启动';
        toast('保存盘口失败');
      });
  };

  /* 读盘口列表 */
  request('/odds').then(function (res) {
    if (!res || !res.ok || !res.data) return;
    var d = res.data;
    cur = d.preset;
    picked = d.preset;
    var RULES = {
      wangpan: '不返本', wp197: '不返本',
      n20: '13/14 返本', m20: '13/14 返本',
      n28: '13/14 + 对子/顺子/豹子 返本', m28: '13/14 + 对子/顺子/豹子 返本',
      n32: '13/14 + 任一球 0/9 返本'
    };
    var list = (d.presets || []).map(function (p) {
      var on = (p.key === picked);
      return '<button type="button" class="odgate-item' + (on ? ' on' : '') +
        '" data-k="' + esc(p.key) + '">' +
        '<span class="odgate-item__t">' + esc(p.label) + '</span>' +
        '<span class="odgate-item__r">' + esc(RULES[p.key] || p.rule || '') + '</span>' +
      '</button>';
    }).join('');
    var box = document.getElementById('odgate-list');
    if (!box) return;
    box.innerHTML = '<div class="odgate-grid">' + list + '</div>';
    var c = document.getElementById('odgate-cur');
    if (c) c.textContent = '当前：' + (d.presetLabel || d.preset || '—');
    document.getElementById('odgate-ok').disabled = false;

    Array.prototype.forEach.call(box.querySelectorAll('.odgate-item'), function (b) {
      b.onclick = function () {
        picked = b.getAttribute('data-k');
        Array.prototype.forEach.call(box.querySelectorAll('.odgate-item'), function (x) {
          x.classList.toggle('on', x === b);
        });
      };
    });
  }).catch(function () {
    var box = document.getElementById('odgate-list');
    if (box) box.innerHTML = '<div class="muted" style="padding:14px 0">盘口读取失败，请稍后重试</div>';
  });
}

/* ============================================================
   页面：开奖历史
   ============================================================ */
/* ============================================================
   【mk82】安全提醒弹窗（TG 账号页 · 每次打开绑定 TG 时提示）
   文案来源：官方最新版（资金防护再升级）
   要求：每次打开 TG 账号页都弹，不记忆「已读」
   ============================================================ */
var SAFE_TIPS = [
  { icon: '⚠️', html: '盗号盗 KK 频发。<b>登录多个设备的、使用多个飞投的（包括这边的飞投），请直接踢出所有设备，再操作</b>。挂号一定要用小号，大号作为备用号找回。' },
  { icon: '1️⃣', html: '<b>绑定 Google 验证器（2FA）</b>：防范盗号风险。', link: { text: '点我查看教程', url: 'https://t.me/pc28_419ft/37' } },
  { icon: '2️⃣', html: '<b>绑定备用账号</b>：防止主号/投注号被封导致资金无法提取。', link: { text: '点我查看教程', url: 'https://t.me/pc28_419ft/38' } }
];

/* 【mk451】官方频道入口：换成用户指定的两个
     频道一  https://t.me/siyaojiu      419飞投交流群（supergroup）
     频道二  https://t.me/pc28_419ft    419飞投频道（channel）
   这两个跟机器人发卡校验的 REQUIRED_CHATS 是同一组，保持一致。 */
var OFFICIAL_CHANNEL_URL = 'https://t.me/siyaojiu';
var OFFICIAL_CHANNEL_SHORT = '@siyaojiu';
var OFFICIAL_CHANNEL_NAME = '419飞投交流群';
/* 第二个官方频道（抽屉底部双入口） */
var OFFICIAL_CHANNEL_URL_2 = 'https://t.me/pc28_419ft';
var OFFICIAL_CHANNEL_SHORT_2 = '@pc28_419ft';
var OFFICIAL_CHANNEL_NAME_2 = '419飞投频道';

/* 【mk119】「以后不再提示」：勾选后写入 localStorage，之后不再弹。
   用户可在 TG 账号页底部「重置安全提醒」恢复。 */
var SAFE_TIP_MUTE_KEY = 'n28-safe-tip-muted';

function safeTipMuted () {
  try { return localStorage.getItem(SAFE_TIP_MUTE_KEY) === '1'; } catch (e) { return false; }
}
function setSafeTipMuted (v) {
  try {
    if (v) localStorage.setItem(SAFE_TIP_MUTE_KEY, '1');
    else localStorage.removeItem(SAFE_TIP_MUTE_KEY);
  } catch (e) {}
}

function showSafeTip () {
  /* 已勾选「不再提示」→ 直接跳过 */
  if (safeTipMuted()) return;
  var dlg = document.createElement('dialog');
  dlg.className = 'panel safe-dlg';
  dlg.innerHTML =
    '<div class="dlg-hd safe-dlg__hd"><span>🛡️ 资金防护再升级</span>' +
      '<button class="icon-btn" data-close title="关闭">✕</button></div>' +
    '<div class="dlg-bd">' +
      '<p class="safe-dlg__lead">‼️ 请务必完成以下设置，避免资金损失 👇</p>' +
      '<ul class="safe-dlg__list">' +
        SAFE_TIPS.map(function (t) {
          return '<li><span class="safe-ico">' + t.icon + '</span><span>' + t.html +
            (t.link ? ' <a class="safe-link" href="' + t.link.url + '" target="_blank" rel="noopener">' + t.link.text + '</a>' : '') +
            '</span></li>';
        }).join('') +
      '</ul>' +
      '<p class="safe-dlg__warn"><b>‼️ 挂机号必须绑定谷歌验证器</b>，避免盗号产生不必要的误会</p>' +
      '<p class="safe-dlg__help">👉 还不会操作？<br>请及时联系 KK 钱包官方客服寻求帮助：' +
        '<a class="safe-kf" href="https://t.me/douya" target="_blank" rel="noopener">@douya</a></p>' +
        /* 【mk120】勾选框放进内容区末尾（不放底栏，避免左边留大片空白） */
        '<label class="safe-dlg__mute">' +
          '<input type="checkbox" id="safe-mute-ck">' +
          '<span>以后不再提示</span>' +
        '</label>' +
    '</div>' +
    '<div class="dlg-ft safe-dlg__ft">' +
      '<button class="btn primary" data-ok>我知道了</button>' +
    '</div>';
  document.body.appendChild(dlg);
  function closeIt () {
    /* 点「我知道了」时按勾选状态记忆；点「✕」/ 遮罩关闭则不改变设置 */
    try { dlg.close(); } catch (e) {}
    dlg.remove();
  }
  function okIt () {
    var ck = dlg.querySelector('#safe-mute-ck');
    if (ck && ck.checked) {
      setSafeTipMuted(true);
      toast('已设置：不再提示安全提醒（可在 TG 账号页恢复）');
    }
    closeIt();
  }
  dlg.querySelector('[data-close]').onclick = closeIt;
  dlg.querySelector('[data-ok]').onclick = okIt;
  dlg.addEventListener('click', function (e) { if (e.target === dlg) closeIt(); });
  if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
}

/* ============================================================
   页面：TG 账号（绑定 / 余额 / 投注窗口，对接 tgauto /api/tg/*）
   ============================================================ */
function renderTg (root) {
  root.innerHTML = '';
  /* 【mk82】每次打开 TG 账号页都弹安全提醒（不记忆已读，符合官方要求） */
  try { showSafeTip(); } catch (e) {}
  /* 两步视图：未登录 -> 仅登录卡；已登录 -> 账号卡 + 投注窗口卡 */
  var tgGate = el('<div id="tg-gate" class="tg-gate">正在检查 Telegram 登录状态…</div>');
  var tgLoginView = el('<div id="tg-login-view" hidden></div>');
  var tgMainView = el('<div id="tg-main-view" hidden></div>');

  /* —— 顶部：账号状态 + 余额 —— */
  /* 【mk143】TG 账号卡重做：rk 语言（头像主区 + rk-stats 信息行） */
  tgMainView.appendChild(el(
    '<div class="nx-tgcard">' +
      '<div class="card-hd tg-hd"><h3>Telegram 账号</h3>' +
        /* 【mk135】卡头直接排列 TG 头像，点一下即切换投注账号 */
        '<div class="tg-head-accts" id="tg-accounts"></div>' +
        /* 【mk136】「＋」紧跟在账号头像后面（原来是推到最右，观感割裂） */
        '<button class="tg-add-btn" id="tg-add-account" title="添加 TG 账号（最多 3 个）" aria-label="添加 TG 账号" aria-expanded="false">' + IC.plus + '</button>' +
        '<span class="spacer"></span>' +
        '<span class="tag" id="tg-state-tag">读取中…</span></div>' +
      '<div class="nx-tgcard__bd">' +
        /* 【mk132】点卡头「＋」后出现：账号添加入口（卡片式，不再是虚线框） */
        '<div class="tg-add-row" id="tg-add-row" hidden>' +
          '<span class="tg-add-ico" aria-hidden="true">' + IC.plus + '</span>' +
          '<span class="tg-add-txt">' +
            '<b>添加 TG 账号</b>' +
            '<i id="tg-add-hint">—</i>' +
          '</span>' +
          '<button class="btn primary sm" id="tg-add-do">添加账号</button>' +
        '</div>' +
        '<div class="nx-tgmain">' +
          '<span class="tg-avatar" id="tg-acct-avatar"><i>' + IC.user + '</i></span>' +
          '<div class="tg-acct-meta"><h3 id="tg-acct-name">未绑定</h3>' +
          '<p class="muted" id="tg-acct-sub">登录 Telegram 账号后即可自动下注 / 查余额。</p></div>' +
          '<div class="nx-tgmain__acts">' +
            '<button class="btn sm" id="tg-reconnect">' + IC.refresh + ' 刷新状态</button>' +
            '<button class="btn primary sm" id="tg-query-bal">查询余额</button>' +
            '<button class="btn sm danger" id="tg-logout" title="退出 Telegram 账号，退出后需重新登录">退出账号</button>' +
          '</div>' +
        '</div>' +
        '<div class="nx-tgstats" id="tg-balance-grid">' +
          '<div class="nx-tgstat"><span class="k">绑定时间</span><b class="v" id="tg-bound-at">—</b></div>' +
          '<div class="nx-tgstat"><span class="k">最近登录</span><b class="v" id="tg-last-login">—</b></div>' +
          '<div class="nx-tgstat"><span class="k">投注窗口</span><b class="v" id="tg-window-count">—</b></div>' +
        '</div>' +
        /* 【mk131】多账号时才出现：账号单独投注配置开关 */
        '<div class="tg-multi-row" id="tg-multibet-row" hidden>' +
          '<div class="tg-multi-txt"><b>账号单独投注配置</b>' +
            '<span>开启后每个 TG 账号有各自的投注窗口与投注参数</span></div>' +
          '<button class="switch" id="tg-multibet-sw" role="switch" aria-checked="false">' +
            '<span class="knob"></span></button>' +
        '</div>' +
        '<div class="mt" id="tg-balance-result"></div>' +
        '<p class="hint">余额查询会向指定投注群发送 / 余额 指令并读取机器人回复，需 TG 已登录且窗口已配置。</p>' +
      '</div>' +
    '</div>'
  ));

  /* 【mk139】删掉「官方频道」入口卡 —— 抽屉底部已有「官方频道一 / 二」，重复了 */
  /* 【mk119】底部：恢复安全提醒（勾了「不再提示」后可从这里找回） */
  tgMainView.appendChild(el(
    '<div class="safe-reset mt">' +
      '<button class="btn sm" id="safe-reset-btn" title="恢复「打开 TG 账号页时弹出安全提醒」">' + IC.refresh + ' 恢复安全提醒</button>' +
      '<span class="safe-reset__hint" id="safe-reset-hint"></span>' +
    '</div>'
  ));
  /* 同步按钮状态文案 */
  (function bindSafeReset () {
    var btn = document.getElementById('safe-reset-btn');
    var hint = document.getElementById('safe-reset-hint');
    function paint () {
      var muted = safeTipMuted();
      if (hint) hint.textContent = muted ? '当前：已关闭安全提醒' : '当前：每次进本页会提示';
      if (btn) btn.disabled = !muted;
    }
    if (btn) {
      btn.onclick = function () {
        if (!safeTipMuted()) { toast('安全提醒当前是开启的'); return; }
        setSafeTipMuted(false);
        paint();
        toast('已恢复：下次进入本页会再次提示');
        try { showSafeTip(); } catch (e) {}
      };
    }
    paint();
  })();
  /* 【mk143】投注窗口卡重做：rk-bar 工具行 + rk-stats 列表 */
  tgMainView.appendChild(el(
    '<div class="nx-tgcard mt">' +
      '<div class="card-hd"><h3>投注窗口</h3>' +
        '<span class="muted" id="tg-win-owner">自动下注的群 / 频道 / 机器人</span></div>' +
      '<div class="nx-tgcard__bd">' +
        '<div class="rk-bar" style="margin-bottom:10px">' +
          '<div class="rk-bar__row">' +
            '<input class="nx-in" id="tg-win-target" placeholder="群链接 / @username / 群ID">' +
            '<input class="nx-in" id="tg-win-name" placeholder="窗口名称（留空自动取群名）">' +
            '<span class="rk-bar__sp"></span>' +
            '<button class="btn primary sm" id="tg-win-add">' + IC.plus + ' 添加</button>' +
          '</div>' +
        '</div>' +
        '<div id="tg-win-preview" class="win-preview" hidden></div>' +
        '<div id="tg-window-list">' + skeleton(3) + '</div>' +
      '</div>' +
    '</div>'
  ));

  /* —— TG 登录（扫码 / 手机验证码）—— 未登录时的唯一内容 —— */
  /* 【mk132】添加新账号时的提示条（修 B1：原 tg-login-hint 元素不存在，设置无效） */
  tgLoginView.appendChild(el(
    '<div class="tg-add-banner" id="tg-add-banner" hidden>' +
      '<span class="tg-add-banner__ico" aria-hidden="true">' + IC.plus + '</span>' +
      '<span class="tg-add-banner__txt">' +
        '<b id="tg-add-banner-t">正在添加账号</b>' +
        '<i id="tg-add-banner-s"></i>' +
      '</span>' +
      '<button class="btn sm" id="tg-add-cancel">返回</button>' +
    '</div>'
  ));
  tgLoginView.appendChild(el(
    '<div class="card">' +
      '<div class="card-hd"><h3>登录 Telegram</h3><span class="muted">扫码 或 手机验证码</span></div>' +
      '<div class="card-bd">' +
        '<div class="seg" id="tg-login-tab" style="margin-bottom:14px">' +
          '<button class="active" data-t="qr">扫码登录</button>' +
          '<button data-t="code">手机验证码</button>' +
        '</div>' +
        /* 扫码面板 */
        '<div id="tg-login-qr">' +
          '<div class="qr-login" style="display:flex;gap:18px;align-items:flex-start;flex-wrap:wrap">' +
            '<div style="flex:none">' +
              '<div id="tg-qr-box" style="width:180px;height:180px;border:1px solid var(--line-strong);border-radius:6px;display:grid;place-items:center;background:#fff;overflow:hidden">' +
                '<span class="muted" style="font-size:12px">点「开始扫码」生成二维码</span>' +
              '</div>' +
              '<div class="mt8" style="display:flex;gap:6px">' +
                '<button class="btn sm" id="tg-qr-start">' + IC.power + ' 开始扫码</button>' +
                '<button class="btn sm" id="tg-qr-refresh">刷新</button>' +
              '</div>' +
            '</div>' +
            '<div style="flex:1;min-width:180px">' +
              '<p class="muted" style="margin:12px 0 6px">用手机 Telegram → 设置 → 设备 → 扫描二维码。登录后会话保存在后端，下次自动保持。</p>' +
              '<div id="tg-qr-state" class="muted">未开始</div>' +
              '<div id="tg-qr-2fa" class="mt8" style="display:none">' +
                '<label style="margin:0 0 6px">二级密码（两步验证）</label>' +
                '<div class="toolbar" style="gap:6px">' +
                  '<input type="password" id="tg-qr-2fa-input" placeholder="输入二级密码" style="width:180px">' +
                  '<button class="btn sm" id="tg-qr-2fa-ok">确认</button>' +
                '</div>' +
              '</div>' +
            '</div>' +
          '</div>' +
        '</div>' +
        /* 验证码面板 */
        '<div id="tg-login-code" style="display:none">' +
          '<label style="margin:0 0 6px">手机号（不含区号）</label>' +
          '<div style="display:flex;gap:6px;align-items:flex-start;flex-wrap:wrap">' +
            '<div class="cc-pick" id="cc-pick">' +
              '<button type="button" class="cc-pick__btn" id="cc-btn"><span id="cc-label" class="num">+86</span><i class="cc-caret"></i></button>' +
              '<div class="cc-pick__pop" id="cc-pop" hidden>' +
                '<div class="cc-pick__search"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M16.5 16.5L21 21"/></svg>' +
                '<input type="text" id="cc-query" placeholder="搜索 区号 / 国家 / ISO（如 86、中国、CN）" autocomplete="off"></div>' +
                '<div class="cc-pick__list" id="cc-list"></div>' +
              '</div>' +
            '</div>' +
            '<input id="tg-code-phone" inputmode="numeric" placeholder="13800138000" style="width:160px" autocomplete="tel-national">' +
            '<button class="btn sm" id="tg-code-send">发送验证码</button>' +
          '</div>' +
          '<div id="tg-code-step2" class="mt8" style="display:none">' +
            '<label style="margin:0 0 6px">验证码</label>' +
            '<div class="toolbar" style="gap:6px"><input id="tg-code-input" placeholder="Telegram 下发的 5 位码" style="width:180px">' +
            '<button class="btn primary sm" id="tg-code-verify">登录</button></div>' +
            '<div id="tg-code-2fa" class="mt8" style="display:none">' +
              '<label style="margin:0 0 6px">二级密码（两步验证）</label>' +
              '<div class="toolbar" style="gap:6px"><input type="password" id="tg-code-2fa-input" style="width:180px" placeholder="输入二级密码">' +
              '<button class="btn sm" id="tg-code-2fa-ok">确认</button></div>' +
            '</div>' +
          '</div>' +
          '<div id="tg-code-msg" class="mt8 hint"></div>' +
        '</div>' +
      '</div>' +
    '</div>'
  ));

  root.appendChild(tgGate);
  root.appendChild(tgLoginView);
  root.appendChild(tgMainView);

  var authInfo = null;   // {acc, windows, ...}
  var tgLoggedIn = null;   // null=未知 / false=未登录 / true=已登录

  /* 视图切换：登录态决定显示哪一组卡片 */
  function applyTgView () {
    tgGate.hidden = (tgLoggedIn !== null);
    tgLoginView.hidden = (tgLoggedIn !== false);
    tgMainView.hidden = (tgLoggedIn !== true);
  }

  /* —— 加载账号 + 窗口 —— */
  function loadBoth () {
    var accReq = request('/tg/account');
    var winReq = request('/tg/bet_window/list');
    var multiReq = request('/api/tg/accounts');
    Promise.all([accReq, winReq, multiReq]).then(function (rs) {
      var acc = rs[0].ok ? rs[0].data : null;
      var wins = rs[1].ok ? rs[1].data : null;
      tgLoggedIn = !!acc;
      applyTgView();
      /* 【mk132】登录成功（acc 非空）→ 收掉「正在添加」提示条并复位状态 */
      if (acc) { TG_NEW_SLOT = -1; paintAddBanner(-1); }
      TG_ACCTS = (rs[2] && rs[2].ok && rs[2].data) ? rs[2].data : null;
      paintAccounts();
      if (acc) {
        document.getElementById('tg-state-tag').textContent = '已登录';
        document.getElementById('tg-state-tag').className = 'tag ok';
        document.getElementById('tg-acct-name').textContent = '@' + (acc.username || acc.phone || acc.first_name || 'TG');
        document.getElementById('tg-acct-sub').textContent =
          (acc.first_name || '') + ' ' + (acc.last_name || '') + ' · ' + (acc.phone || '');
        /* 【mk97】TG 账号头像（同步到 TG 页 + 顶栏用户区） */
        setTgAvatar(acc.avatar, (acc.first_name || '') + (acc.last_name || ''), acc.username || acc.phone || 'TG');
        document.getElementById('tg-bound-at').textContent = acc.bound_at || '—';
        document.getElementById('tg-last-login').textContent = acc.last_login || '—';
      } else {
        document.getElementById('tg-state-tag').textContent = '未绑定';
        document.getElementById('tg-state-tag').className = 'tag';
        document.getElementById('tg-acct-name').textContent = '未绑定账号';
        document.getElementById('tg-acct-sub').textContent = '登录 Telegram 后即可自动下注 / 查余额。';
        setTgAvatar('', '', '');
      }
      /* 【mk134】窗口卡头标注是哪个账号的窗口，避免误以为是全局的 */
      try {
        var _wo = document.getElementById('tg-win-owner');
        if (_wo) {
          var _cur = (TG_ACCTS && TG_ACCTS.slots || []).filter(function (x) {
            return x.slot === TG_ACTIVE_SLOT;
          })[0];
          _wo.textContent = _cur
            ? ('第 ' + (TG_ACTIVE_SLOT + 1) + ' 个账号的窗口')
            : '自动下注的群 / 频道 / 机器人';
        }
      } catch (e) {}
      if (Array.isArray(wins)) {
        document.getElementById('tg-window-count').textContent = wins.length;
        renderWins(wins);
      } else {
        document.getElementById('tg-window-count').textContent = '—';
        document.getElementById('tg-window-list').innerHTML = '<div class="empty">无法读取投注窗口（后端未启动 / 未登录）</div>';
      }
    });
  }
  /* 【mk131】多账号：槽位列表 + 「＋」添加 + 单独投注开关 */
  var TG_ACCTS = null;
  var TG_ACTIVE_SLOT = 0;
  var TG_NEW_SLOT = -1;     /* 「＋」选中的新账号槽位；-1 = 未在添加 */
  var TG_MULTI = false;
  var TG_MAX = 3;
  function acctName (it) {
    var a = it.account || {};
    return '@' + (a.username || a.phone || a.first_name || ('账号' + (it.slot + 1)));
  }
  function acctSub (it) {
    var a = it.account || {};
    var bits = [];
    if (a.first_name || a.last_name) bits.push((a.first_name || '') + (a.last_name || ''));
    if (a.phone) bits.push(a.phone);
    if (!bits.length) bits.push(it.authorized ? '已登录' : '会话待验证');
    return bits.join(' · ');
  }
  /* 【mk134】清空 TG 页所有「随账号变化」的面板，切换账号时先调一次 */
  function resetTgPanels () {
    var ids = ['tg-acct-avatar', 'tg-acct-name', 'tg-acct-sub',
               'tg-state-tag', 'tg-bound-at', 'tg-last-login',
               'tg-window-count', 'tg-window-list', 'tg-balance-result'];
    ids.forEach(function (id) {
      var n = document.getElementById(id);
      if (!n) return;
      if (id === 'tg-window-list') { n.innerHTML = '<div class="empty">正在读取该账号的投注窗口…</div>'; return; }
      if (id === 'tg-window-count' || id === 'tg-bound-at' || id === 'tg-last-login') { n.textContent = '—'; return; }
      if (id === 'tg-state-tag') { n.textContent = '切换中…'; n.className = 'tag'; return; }
      if (id === 'tg-acct-name') { n.textContent = '读取中…'; return; }
      if (id === 'tg-acct-sub') { n.textContent = '正在读取该账号信息…'; return; }
      if (id === 'tg-acct-avatar') { n.innerHTML = IC.user; return; }
      n.innerHTML = '';
    });
  }
  /* 【mk135】卡头账号头像组：点一下即切换投注账号；非主账号右上角 ✕ 可移除 */
  function paintAccounts () {
    var box = document.getElementById('tg-accounts');
    if (!box) return;
    var d = TG_ACCTS;
    if (!d || !d.slots) { box.innerHTML = ''; return; }
    TG_MAX = d.max || 3;
    /* 【mk138】★ 千万不要在这里写 TG_MULTI = !!d.multi！
       d.multi 的含义是「本用户有多个已登录账号」，
       TG_MULTI 的含义是「账号单独投注配置是否已开启」—— 两回事。
       之前混用导致每次重渲染（loadBoth / 切账号 / 刷新）都把开关强行打开，
       用户点关闭 → 后端确实存了 false → 但页面一重绘又变回开。
       TG_MULTI 现在只由 /api/tg/multibet 的返回值决定。 */
    var slots = d.slots || [];
    var logged = slots.filter(function (x) { return x.authorized; });
    /* 【mk132】修 B3：只要存在「非主槽位」的账号就列出，否则
       主账号未登录 + 新加的账号已登录时列表会被隐藏，用户既看不到也删不掉。 */
    var hasExtra = slots.some(function (x) {
      return x.slot > 0 && (x.hasSession || x.authorized);
    });
    /* 只有主账号一个 → 卡头不摆头像（没有切换意义，保持干净） */
    if (logged.length <= 1 && !hasExtra) {
      box.innerHTML = '';
    } else {
      var shown = slots.filter(function (x) {
        return x.slot === 0 ? x.authorized : (x.hasSession || x.authorized);
      });
      box.innerHTML = shown.map(function (it) {
        var a = it.account || {};
        var url = engAvatarUrl(a.avatar);
        var nm = engSlotName(it);
        var ini = String(nm).replace(/^@/, '').slice(0, 1).toUpperCase() || 'T';
        var on = (it.slot === TG_ACTIVE_SLOT);
        var tip = nm + (a.phone ? (' · ' + a.phone) : '') +
          (it.authorized ? (on ? '（当前投注账号）' : '（点击切换）') : '（未登录完成）') +
          (it.slot === 0 ? '' : ' · 长按移除');
        var img = url
          ? ('<img src="' + esc(url) + '" alt="" ' +
             'onerror="this.parentNode.classList.add(\'no-img\');this.remove();">')
          : '';
        return '<button type="button" class="tg-hav' + (on ? ' on' : '') +
            (it.authorized ? '' : ' pending') + '" data-tslot="' + it.slot + '"' +
            ' title="' + esc(tip) + '">' +
            '<span class="tg-hav-av' + (url ? '' : ' no-img') + '">' + img +
              '<b>' + esc(ini) + '</b>' +
              '<i class="tg-hav-idx">' + (it.slot + 1) + '</i>' +
            '</span>' +
          '</button>';
      }).join('');
    }
    /* 「＋」按钮：没有空槽位就禁用（以后端 canAdd 为准） */
    var canAdd = (d.canAdd !== undefined) ? !!d.canAdd : (logged.length < TG_MAX);
    var addBtn = document.getElementById('tg-add-account');
    if (addBtn) {
      addBtn.disabled = !canAdd;
      addBtn.title = canAdd ? '添加 TG 账号' : ('已达上限（' + TG_MAX + ' 个 TG 账号）');
    }
    /* 没有空槽位 → 收起添加行 */
    var addRow = document.getElementById('tg-add-row');
    if (addRow && !canAdd) {
      addRow.hidden = true;
      if (addBtn) { addBtn.classList.remove('open'); addBtn.setAttribute('aria-expanded', 'false'); }
    }
    paintAddRow();
    /* 【mk138】「账号单独投注配置」开关：只有「已登录账号数 > 1」时才给用户看 */
    var row = document.getElementById('tg-multibet-row');
    if (row) row.hidden = !(logged.length > 1);
    var sw = document.getElementById('tg-multibet-sw');
    if (sw) {
      sw.classList.toggle('on', TG_MULTI);
      sw.setAttribute('aria-checked', TG_MULTI ? 'true' : 'false');
    }
  }
  function loadMultibet () {
    request('/api/tg/multibet').then(function (res) {
      if (res && res.ok && res.data) {
        TG_MULTI = !!res.data.enabled;
        TG_ACTIVE_SLOT = Number(res.data.activeSlot) || 0;
        var sw = document.getElementById('tg-multibet-sw');
        if (sw) {
          sw.classList.toggle('on', TG_MULTI);
          sw.setAttribute('aria-checked', TG_MULTI ? 'true' : 'false');
        }
        paintAccounts();
      }
    });
  }
  function saveMultibet (on) {
    request('/api/tg/multibet', { method: 'POST', strict: true,
      body: { enabled: !!on, activeSlot: TG_ACTIVE_SLOT } }).then(function (res) {
      if (res && res.ok) {
        /* 以后端返回为准（避免本地与后端不一致）*/
        if (res.data && typeof res.data.enabled !== 'undefined') {
          TG_MULTI = !!res.data.enabled;
        } else {
          TG_MULTI = !!on;
        }
        var sw = document.getElementById('tg-multibet-sw');
        if (sw) { sw.classList.toggle('on', TG_MULTI); sw.setAttribute('aria-checked', TG_MULTI ? 'true' : 'false'); }
        /* 【mk138】开关变了 → 引擎页卡头的账号切换行要立刻跟着出现/消失 */
        try { if (typeof loadEngSlots === 'function') loadEngSlots(); } catch (e) {}
        if (typeof toast === 'function') toast(TG_MULTI ? '已开启账号单独投注配置' : '已关闭账号单独投注配置');
      } else {
        if (typeof toast === 'function') toast((res && res.error) || '保存失败');
      }
    });
  }

  /* 【mk97】把 TG 头像同步到「TG 页账号卡」和「顶栏用户区」；
     无头像（或未登录）时回落到首字母/默认图标，不出现破图。 */
  function setTgAvatar (url, name, fallbackTxt) {
    var box = document.getElementById('tg-acct-avatar');
    var chipAv = document.getElementById('user-chip-av');
    var initials = (name || fallbackTxt || 'TG').trim().slice(0, 2) || 'TG';
    if (url) {
      var full = (url.indexOf('http') === 0) ? url : url;
      if (box) {
        box.innerHTML = '<img src="' + esc(full) + '" alt="" onerror="this.parentNode.innerHTML=\'<i>' + IC.user + '</i>\'">';
        box.classList.add('has-img');
      }
      if (chipAv) {
        chipAv.innerHTML = '<img src="' + esc(full) + '" alt="" onerror="this.parentNode.textContent=\'' + esc(initials) + '\'">';
        chipAv.classList.add('has-img');
      }
    } else {
      if (box) { box.innerHTML = '<i>' + IC.user + '</i>'; box.classList.remove('has-img'); }
      if (chipAv) { chipAv.textContent = initials; chipAv.classList.remove('has-img'); }
    }
  }
  window.__setTgAvatar = setTgAvatar;   /* 【mk117】保留：TG 页头像刷新入口 */
  function renderWins (wins) {
    var box = document.getElementById('tg-window-list');
    if (!wins.length) { box.innerHTML = '<div class="empty">暂无投注窗口，先添加上面一个</div>'; return; }
    box.innerHTML = wins.map(function (w) {
      var on = w.enabled !== false;
      var nm = w.name || w.title || ('窗口' + w.id);
      var sub = esc(w.target || w.username || w.id || '') + (w.is_main ? ' · 主窗口' : '');
      /* 【mk97】群头像：有 avatar 用图，否则用群名前两个字兜底 */
      var av = w.avatar
        ? '<span class="win-av has-img"><img src="' + esc(w.avatar) + '" alt=""></span>'
        : '<span class="win-av">' + esc(String(nm).slice(0, 2)) + '</span>';
      return '<div class="admin-user-row win-row">' +
        av +
        '<div class="win-meta"><div class="a-name">' + esc(nm) +
          (on ? '<span class="tag ok">启用</span>' : '<span class="tag">停用</span>') + '</div>' +
        '<div class="a-sub">' + sub + '</div></div>' +
        '<div class="a-acts">' +
          '<button class="btn sm" data-wid="' + esc(w.id) + '" data-act="toggle">' + (on ? '停用' : '启用') + '</button>' +
          '<button class="btn sm danger" data-wid="' + esc(w.id) + '" data-act="del">移除</button>' +
        '</div>' +
      '</div>';
    }).join('');
    box.querySelectorAll('button[data-act=toggle]').forEach(function (b) {
      b.onclick = function () {
        var w = wins.filter(function (x) { return String(x.id) === String(b.dataset.wid); })[0];
        request('/tg/bet_window/toggle', { method: 'POST', strict: true, body: { id: b.dataset.wid, enabled: w.enabled === false } })
          .then(function () { toast('窗口状态已更新'); loadBoth(); });
      };
    });
    box.querySelectorAll('button[data-act=del]').forEach(function (b) {
      b.onclick = function () {
        request('/tg/bet_window/del', { method: 'POST', strict: true, body: { id: b.dataset.wid } })
          .then(function () { toast('窗口已移除'); loadBoth(); });
      };
    });
  }

  /* —— 添加窗口 —— */
  /* 【mk97】输入群链接后自动解析：预览群名 + 群头像，用户不必手填名称 */
  var _resolveTimer = null;
  function doResolvePreview () {
    var tgt = document.getElementById('tg-win-target').value.trim();
    var box = document.getElementById('tg-win-preview');
    if (!tgt) { box.hidden = true; box.innerHTML = ''; return; }
    box.hidden = false;
    box.innerHTML = '<span class="win-av">…</span><div class="win-meta"><div class="a-name">解析中…</div>' +
      '<div class="a-sub">正在从 Telegram 读取群名称与头像</div></div>';
    request('/tg/resolve', { method: 'POST', strict: true, body: { target: tgt } }).then(function (res) {
      if (!res.ok) {
        box.innerHTML = '<span class="win-av">?</span><div class="win-meta"><div class="a-name">未解析到群信息</div>' +
          '<div class="a-sub">' + esc(res.error || res.msg || '可直接点「添加」，稍后自动补齐') + '</div></div>';
        return;
      }
      var d = res.data || {};
      var nm = d.name || d.username || tgt;
      var av = d.avatar
        ? '<span class="win-av has-img"><img src="' + esc(d.avatar) + '" alt=""></span>'
        : '<span class="win-av">' + esc(String(nm).slice(0, 2)) + '</span>';
      box.innerHTML = av +
        '<div class="win-meta"><div class="a-name">' + esc(nm) + '<span class="tag ok">已识别</span></div>' +
        '<div class="a-sub">' + esc((d.kind || '') + (d.username ? ' · @' + d.username : '') +
          (d.members ? ' · ' + d.members + ' 人' : '')) + '</div></div>';
      /* 名称留空时自动填入群名 */
      var nameEl = document.getElementById('tg-win-name');
      if (nameEl && !nameEl.value.trim() && d.name) nameEl.value = d.name;
    });
  }
  var tgtEl = document.getElementById('tg-win-target');
  if (tgtEl) {
    tgtEl.addEventListener('input', function () {
      clearTimeout(_resolveTimer);
      _resolveTimer = setTimeout(doResolvePreview, 700);
    });
    tgtEl.addEventListener('blur', doResolvePreview);
    tgtEl.addEventListener('keydown', function (e) { if (e.key === 'Enter') doResolvePreview(); });
  }
  document.getElementById('tg-win-add').onclick = function () {
    var name = document.getElementById('tg-win-name').value.trim();
    var target = document.getElementById('tg-win-target').value.trim();
    if (!target) { toast('请填写群链接 / 用户名 / id'); return; }
    request('/tg/bet_window/add', {
      method: 'POST', strict: true,
      body: { name: name || undefined, target: target, username: target.replace('@', '') },
    }).then(function (res) {
      document.getElementById('tg-win-name').value = '';
      document.getElementById('tg-win-target').value = '';
      var pv = document.getElementById('tg-win-preview');
      if (pv) { pv.hidden = true; pv.innerHTML = ''; }
      toast(res.ok ? '窗口已添加' : (res.error || '添加失败'));
      loadBoth();
    });
  };

  /* —— 查询余额 —— */
  document.getElementById('tg-query-bal').onclick = function () {
    var btn = this; btn.disabled = true; btn.textContent = '查询中…';
    var box = document.getElementById('tg-balance-result');
    box.innerHTML = skeleton(2);
    request('/tg/query_balance', { method: 'POST', strict: true, body: { wait: 12 } }).then(function (res) {
      btn.disabled = false; btn.textContent = '查询余额';
      if (!res.ok) { box.innerHTML = '<div class="empty">' + esc(res.error || '查询失败') + '</div>'; return; }
      var d = res.data || {};
      var rows = '<div class="ov-draw-bd">' +
        '<div class="ov-task-row"><span>币种</span><b class="num">' + esc(d.main_coin || d.main || '—') + '</b></div>' +
        '<div class="ov-task-row"><span>余额</span><b class="num">' + esc(d.main_amount != null ? d.main_amount : '—') + '</b></div>' +
        '<div class="ov-task-row"><span>所属</span><b>' + esc(d.nick || '—') + '</b></div>' +
      '</div>';
      if (d.balances && typeof d.balances === 'object') {
        rows += '<div class="mt8">' + Object.keys(d.balances).map(function (k) {
          return '<div class="ov-task-row"><span>'+esc(k)+'</span><b class="num">'+esc(d.balances[k])+'</b></div>';
        }).join('') + '</div>';
      }
      box.innerHTML = rows;
    });
  };

  /* —— 刷新状态（重新拉窗口 / 账号） —— */
  document.getElementById('tg-reconnect').onclick = function () { loadBoth(); toast('已刷新'); };
  /* 【mk132】账号添加入口 ================================================= */
  /* 取下一个可用槽位（不含主账号 slot 0）。
     优先用后端给的 freeSlot；后端没给时按「已授权」判断，
     修 B4：不再把「有 session 文件但从未登录成功」的空壳当占用。 */
  function pickFreeSlot () {
    var d = TG_ACCTS || {};
    if (d.freeSlot !== undefined && d.freeSlot !== null) return Number(d.freeSlot);
    var used = {};
    (d.slots || []).forEach(function (x) { if (x.authorized) used[x.slot] = 1; });
    for (var i = 1; i < (d.max || 3); i++) { if (!used[i]) return i; }
    return -1;
  }
  /* 刷新添加行里的提示文案与按钮态 */
  function paintAddRow () {
    var d = TG_ACCTS || {};
    var max = d.max || 3;
    var n = (d.slots || []).filter(function (x) { return x.authorized; }).length;
    var free = pickFreeSlot();
    var canAdd = (d.canAdd !== undefined) ? !!d.canAdd : (free >= 0 && n < max);
    var doBtn = document.getElementById('tg-add-do');
    if (doBtn) { doBtn.disabled = !canAdd; doBtn.textContent = '添加账号'; }
    var hint = document.getElementById('tg-add-hint');
    if (hint) {
      hint.textContent = canAdd
        ? ('当前 ' + n + ' / ' + max + ' 个，还可添加 ' + (max - n) + ' 个')
        : ('已达上限（最多 ' + max + ' 个），请先移除一个');
    }
  }
  /* 登录页顶部的「正在添加第 N 个账号」提示条 */
  function paintAddBanner (slot) {
    var b = document.getElementById('tg-add-banner');
    if (!b) return;
    var on = (slot !== null && slot !== undefined && slot >= 0);
    b.hidden = !on;
    if (!on) return;
    var t = document.getElementById('tg-add-banner-t');
    if (t) t.textContent = '正在添加第 ' + (slot + 1) + ' 个 TG 账号';
    var s = document.getElementById('tg-add-banner-s');
    if (s) s.textContent = '登录成功后自动加入账号列表（最多 ' + ((TG_ACCTS && TG_ACCTS.max) || 3) + ' 个）';
  }
  /* 卡头「＋」：展开 / 收起添加行 */
  document.getElementById('tg-add-account').onclick = function () {
    var row = document.getElementById('tg-add-row');
    if (!row) return;
    var willOpen = row.hidden;
    row.hidden = !willOpen;
    this.classList.toggle('open', willOpen);
    this.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
    if (willOpen) paintAddRow();
  };
  /* 「添加账号」：占一个空槽位并进登录视图（带提示条，可返回） */
  document.getElementById('tg-add-do').onclick = function () {
    var free = pickFreeSlot();
    var max = (TG_ACCTS && TG_ACCTS.max) || 3;
    if (free < 0) { toast('已达上限（' + max + ' 个 TG 账号）'); return; }
    TG_NEW_SLOT = free;
    window.__TG_SLOT = free;
    tgLoggedIn = false;
    paintAddBanner(free);
    applyTgView();
    toast('请登录第 ' + (free + 1) + ' 个 TG 账号');
  };
  /* 取消添加 → 回到账号页并恢复原来的投注账号 */
  document.getElementById('tg-add-cancel').onclick = function () {
    TG_NEW_SLOT = -1;
    window.__TG_SLOT = TG_ACTIVE_SLOT || 0;
    tgLoggedIn = null;
    paintAddBanner(-1);
    applyTgView();
    loadBoth();
    toast('已取消添加账号');
  };
  /* 【mk131/136】卡头账号：点击切换投注账号；长按 0.6s 移除（不再放 ✕，避免误触） */
  (function bindAccts () {
    var box = document.getElementById('tg-accounts');
    if (!box) return;
    var pressT = null, longFired = false, pX = 0, pY = 0;

    async function removeTgSlot (sl) {
      if (!await uiConfirm({ title: '移除 TG 账号', text: '确认移除第 ' + (sl + 1) + ' 个 TG 账号？\n会同时删除本地登录凭证，账号不可恢复。', okText: '移除', danger: true })) return;
      request('/api/tg/account/slot/del', { method: 'POST', strict: true, body: { slot: sl } })
        .then(function (res) {
          toast(res && res.ok ? '账号已移除' : ((res && res.error) || '移除失败'));
          if (window.__TG_SLOT === sl) window.__TG_SLOT = 0;
          loadBoth();
        });
    }
    function clearPress () {
      if (pressT) { clearTimeout(pressT); pressT = null; }
    }
    /* 长按 0.6 秒 → 移除该账号（仅非主账号） */
    box.addEventListener('pointerdown', function (ev) {
      var t = ev.target;
      if (!t || !t.closest) return;
      var it = t.closest('[data-tslot]');
      if (!it) return;
      var sl = parseInt(it.getAttribute('data-tslot'), 10);
      if (isNaN(sl) || sl === 0) return;      /* 主账号不能被移除 */
      clearPress();
      longFired = false;
      pX = ev.clientX; pY = ev.clientY;
      pressT = setTimeout(function () {
        pressT = null;
        longFired = true;
        it.classList.add('pressing');
        try { if (navigator.vibrate) navigator.vibrate(20); } catch (e) {}
        setTimeout(function () { it.classList.remove('pressing'); }, 220);
        removeTgSlot(sl);
      }, 600);
    });
    box.addEventListener('pointerup', clearPress);
    box.addEventListener('pointercancel', clearPress);
    box.addEventListener('pointerleave', clearPress);
    /* 手指滑动超过 12px → 认为是在滚动，取消长按 */
    box.addEventListener('pointermove', function (ev) {
      if (!pressT) return;
      if (Math.abs(ev.clientX - pX) + Math.abs(ev.clientY - pY) > 12) clearPress();
    });

    box.addEventListener('click', function (ev) {
      var t = ev.target;
      if (!t || !t.closest) return;
      /* 长按刚触发过 → 这一次 click 只用来吞掉，不切换 */
      if (longFired) { longFired = false; return; }
      var item = t.closest('[data-tslot]');
      if (item) {
        var s2 = parseInt(item.getAttribute('data-tslot'), 10);
        if (isNaN(s2) || s2 === TG_ACTIVE_SLOT) return;
        TG_ACTIVE_SLOT = s2;
        window.__TG_SLOT = s2;
        /* 【mk134】切换账号：先清空旧账号的界面信息（窗口/绑定/登录时间），
           否则新账号数据回来前会短暂显示上一个账号的内容，看起来"没变" */
        resetTgPanels();
        paintAccounts();
        /* 切账号后落盘 + 重载该账号自己的窗口/绑定信息 */
        request('/api/tg/multibet', { method: 'POST', strict: true,
          body: { activeSlot: s2, enabled: TG_MULTI } }).then(function () {
          loadBoth();
          if (typeof toast === 'function') toast('已切换到第 ' + (s2 + 1) + ' 个账号');
        });
      }
    });
  })();
  /* 【mk131】账号单独投注配置开关 */
  (function bindMultiSw () {
    var sw = document.getElementById('tg-multibet-sw');
    if (!sw) return;
    sw.onclick = function () { saveMultibet(!TG_MULTI); };
  })();

  /* —— 退出 Telegram 账号 —— */
  document.getElementById('tg-logout').onclick = async function () {
    if (!await uiConfirm({ title: '退出 Telegram 账号', text: '确认退出 Telegram 账号？\n退出后需重新登录才能配置投注窗口与自动下注。', okText: '退出', danger: true })) return;
    var btn = this; btn.disabled = true;
    request('/tg/disconnect', { method: 'POST', strict: true, body: {} }).then(function (res) {
      btn.disabled = false;
      if (res.ok) {
        toast('已退出 Telegram 账号');
        stopQrPoll();
        tgLoggedIn = null;                 /* 先回到"检查中"，再由 loadBoth 判定 */
        applyTgView();
        var rb = document.getElementById('tg-balance-result');
        if (rb) rb.innerHTML = '';
      } else {
        toast(res.error || '退出失败');
      }
      loadBoth();
    });
  };

  /* ============ TG 登录交互（扫码 / 验证码） ============ */
  var qrTimer = null;

  /* tab 切换 */
  (function () {
    var tab = document.getElementById('tg-login-tab');
    if (!tab) return;
    tab.querySelectorAll('button').forEach(function (b) {
      b.onclick = function () {
        tab.querySelectorAll('button').forEach(function (x) { x.classList.remove('active'); });
        b.classList.add('active');
        var t = b.dataset.t;
        document.getElementById('tg-login-qr').style.display = t === 'qr' ? '' : 'none';
        document.getElementById('tg-login-code').style.display = t === 'code' ? '' : 'none';
        if (t === 'qr') stopQrPoll();
      };
    });
  })();

  function setQrState (txt, cls) {
    var s = document.getElementById('tg-qr-state');
    if (!s) return;
    s.textContent = txt;
    s.className = (cls ? 'tag ' + cls : 'muted');
  }
  function stopQrPoll () {
    if (qrTimer) { clearInterval(qrTimer); qrTimer = null; }
  }

  /* 扫码：开始 */
  document.getElementById('tg-qr-start').onclick = function () {
    var btn = this; btn.disabled = true; btn.innerHTML = '生成中…';
    setQrState('正在生成二维码…');
    request('/tg/qr_login', { method: 'POST', strict: true, body: {} }).then(function (res) {
      btn.disabled = false; btn.innerHTML = IC.power + ' 开始扫码';
      if (!res.ok) { setQrState(res.error || '二维码生成失败', 'bad'); return; }
      showQr();
      startQrPoll();
    });
  };
  /* 扫码：刷新 */
  document.getElementById('tg-qr-refresh').onclick = function () {
    request('/tg/qr_recreate', { method: 'POST', strict: true, body: {} }).then(function (res) {
      toast(res.ok ? '二维码已刷新' : (res.error || '刷新失败'));
      showQr();
      startQrPoll();
    });
  };
  function showQr () {
    var box = document.getElementById('tg-qr-box');
    if (!box) return;
    /* <img> 无法带 Authorization 头，后端 _current_user() 支持 ?token= ，
       必须带上，否则多用户下会去默认用户(admin)的 worker 找二维码 → 404。
       旧版只有 admin 一个用户时恰好对上，多用户后才会暴露。 */
    var tk = (window.Auth && Auth.get && Auth.get()) || '';
    var src = CONFIG.tgautoBase + '/api/tg/qr_image?t=' + Date.now() +
      (tk ? '&token=' + encodeURIComponent(tk) : '');
    box.innerHTML = '<img src="' + src + '" ' +
      'style="width:100%;height:100%;object-fit:cover" alt="TG 登录二维码">';
  }
  function startQrPoll () {
    stopQrPoll();
    setQrState('等待扫码…');
    qrTimer = setInterval(function () {
      request('/tg/qr_status', { method: 'GET' }).then(function (res) {
        if (!res.ok || !res.data) return;
        var d = res.data;
        var st = d.status || '';
        if (st === 'scanned') { setQrState('已扫码，请到手机确认登录…', 'warn'); }
        else if (st === 'connected' || d.authorized) {
          stopQrPoll();
          setQrState('登录成功！', 'ok');
          document.getElementById('tg-qr-box').innerHTML = '<span style="color:#22c55e;font-size:40px">✓</span>';
          /* 【mk238】扫码登录成功后重绘整页 */
          setTimeout(function () { App.route(); }, 600);
          /* 登录后重新进入本页会直接落到主视图，无需停留在登录卡 */
        } else if (st === 'need_2fa') {
          stopQrPoll();
          setQrState('需要二级密码', 'warn');
          document.getElementById('tg-qr-2fa').style.display = '';
        }
      });
    }, 1500);
  }
  document.getElementById('tg-qr-2fa-ok').onclick = function () {
    var pwd = document.getElementById('tg-qr-2fa-input').value;
    if (!pwd) { toast('请输入二级密码'); return; }
    request('/tg/qr_2fa', { method: 'POST', strict: true, body: { password: pwd } }).then(function (res) {
      if (res.ok) {
        setQrState('二级密码验证通过，登录成功！', 'ok');
        document.getElementById('tg-qr-2fa').style.display = 'none';
        /* 【mk238】扫码 2FA 通过后重绘整页 */
        setTimeout(function () { App.route(); }, 600);
      } else {
        toast(res.error || '二级密码错误');
      }
    });
  };

  /* 验证码登录 */
  function codeMsg (txt, cls) {
    var el = document.getElementById('tg-code-msg');
    if (el) {
      /* 投递方式说明可能带换行，用 innerHTML + white-space:pre-line 呈现 */
      el.textContent = txt;
      el.style.whiteSpace = 'pre-line';
      /* err=红（失败） / warn=黄（限流等稍后再试） / ok=绿（成功） / 其他=灰 */
      el.style.color = cls === 'err' ? 'var(--bad)'
                     : (cls === 'warn' ? 'var(--warn, #d9822b)'
                     : (cls === 'ok' ? 'var(--ok, #2f9e44)' : 'var(--muted)'));
    }
  }
  /* 发送按钮倒计时：防止连点触发 Telegram 限流 */
  var _sendTimer = null;
  function _startSendCooldown (sec) {
    var btn = document.getElementById('tg-code-send');
    if (!btn) return;
    sec = Math.max(0, Math.floor(Number(sec) || 0));
    if (_sendTimer) { clearInterval(_sendTimer); _sendTimer = null; }
    var label = btn.getAttribute('data-label') || '发送验证码';
    btn.setAttribute('data-label', label);
    btn.disabled = true;
    var left = sec;
    btn.textContent = left > 0 ? (left + ' 秒后可重发') : '发送验证码';
    if (left <= 0) { btn.disabled = false; return; }
    _sendTimer = setInterval(function () {
      left -= 1;
      if (left <= 0) {
        clearInterval(_sendTimer); _sendTimer = null;
        btn.disabled = false;
        btn.textContent = label;
      } else {
        btn.textContent = left + ' 秒后可重发';
      }
    }, 1000);
  }

  /* 初始化可搜索区号下拉（全球 255 条，默认 +86） */
  var curCC = '+86';
  /* 号码规范化：去掉空格/连字符/括号，并去掉本地写法常见的前导 0。
     （印尼号本地写作 081313580948，直接拼 +62 会变成 +620813... -> 无效） */
  function normPhoneNumber (raw) {
    var d = String(raw || '').replace(/[\s\-()（）]/g, '');
    d = d.replace(/^\+/, '');
    d = d.replace(/^0+/, '');
    return d;
  }
  /* 拼接完整号码（区号 + 号码），供显示与发送 */
  function fullPhone (cc, raw) {
    var c = String(cc || '').trim();
    if (c.charAt(0) !== '+') c = '+' + c;
    return c + normPhoneNumber(raw);
  }
  (function () {
    var pick = document.getElementById('cc-pick');
    if (!pick) return;
    var btn = document.getElementById('cc-btn');
    var pop = document.getElementById('cc-pop');
    var listBox = document.getElementById('cc-list');
    var queryEl = document.getElementById('cc-query');
    var list = window.CC_LIST || [];

    function render (q) {
      q = (q || '').trim().toLowerCase();
      var out = list.filter(function (c) {
        if (!q) return true;
        return c[0].indexOf(q) >= 0 || c[1].toLowerCase().indexOf(q) >= 0 || c[2].toLowerCase().indexOf(q) >= 0;
      });
      listBox.innerHTML = out.map(function (c) {
        var act = c[0] === curCC ? ' is-active' : '';
        return '<button type="button" class="cc-pick__opt' + act + '" data-cc="' + c[0] + '" data-name="' + c[2] + '">' +
          '<span class="cc-pick__code num">' + c[0] + '</span>' +
          '<span class="cc-pick__name">' + c[1] + ' · ' + c[2] + '</span></button>';
      }).join('') || '<div class="cc-pick__empty">无匹配地区</div>';
      listBox.querySelectorAll('.cc-pick__opt').forEach(function (o) {
        o.onclick = function () {
          curCC = o.dataset.cc;
          document.getElementById('cc-label').textContent = curCC;
          pop.hidden = true;
        };
      });
    }

    btn.onclick = function (e) { e.stopPropagation(); pop.hidden = !pop.hidden; if (!pop.hidden) { queryEl.value = ''; render(''); queryEl.focus(); } };
    queryEl.oninput = function () { render(queryEl.value); };
    render('');
    /* 点击外部关闭 */
    document.addEventListener('click', function (e) { if (!pick.contains(e.target)) pop.hidden = true; });
  })();
  document.getElementById('tg-code-send').onclick = function () {
    var cc = curCC.trim();
    var rawInp = document.getElementById('tg-code-phone').value;
    var number = normPhoneNumber(rawInp);
    if (!number) { toast('请输入手机号'); return; }
    /* 把规范化结果写回输入框，用户能看到实际发出去的号码 */
    if (rawInp.trim() !== number) {
      document.getElementById('tg-code-phone').value = number;
    }
    var full = fullPhone(cc, number);
    /* 长度粗校验：E.164 为 +[区号][号码]，总长 8~16 位数字 */
    var digits = full.replace(/\D/g, '');
    if (digits.length < 7 || digits.length > 15) {
      codeMsg('号码长度不对（' + full + '，共 ' + digits.length + ' 位）。请确认区号是否选对（当前 ' + cc + '）。', 'err');
      return;
    }
    var btn = this; btn.disabled = true; btn.textContent = '发送中…';
    codeMsg('正在发送验证码到 ' + full + ' …');
    /* 对齐 tgauto：phone=区号+号码，code=区号，number=号码 */
    request('/tg/send_code', { method: 'POST', strict: true, body: { phone: full, code: cc, number: number } }).then(function (res) {
      btn.disabled = false; btn.textContent = '发送验证码';
      if (res.ok) {
        /* 【关键】把 Telegram 实际使用的投递方式显示出来。
           对已注册过 TG 的号码，TG 默认把码发到「已登录的 TG App」而不是短信，
           用户一直等短信就会误以为收不到。这里直接说明码去了哪。 */
        var _okraw = res.raw || {};
        var _okdata = _okraw.data || {};
        var _label = _okdata.code_type_label || '';
        codeMsg('验证码已发送。' + (_label ? '\n投递方式：' + _label : ''), 'ok');
        /* 成功也进入冷却：立刻再点只会让 TG 限流变严 */
        _startSendCooldown(45);
        document.getElementById('tg-code-step2').style.display = '';
      } else {
        /* need_wait：Telegram 限流（SendCodeUnavailable / FloodWait）。
           属于「稍后再试」，不是程序故障 -> 用 warn 样式 + 明确指引。
           adapt() 错误分支把后端原始字段放在 raw 里，所以从这里取。 */
        var _raw = res.raw || {};
        var _tip = res.error || _raw.msg || '发送失败';
        if (_raw.need_wait) {
          /* 有 remain 说明是本地冷却（按钮做倒计时）；否则是 TG 限流 */
          if (_raw.remain > 0) {
            _startSendCooldown(_raw.remain);
            codeMsg(_tip, 'warn');
          } else {
            codeMsg(_tip + '（这属于 Telegram 限流，等待后重试即可）', 'warn');
          }
        } else {
          codeMsg(_tip, 'err');
        }
      }
    });
  };
  document.getElementById('tg-code-verify').onclick = function () {
    var code = document.getElementById('tg-code-input').value.trim();
    if (!code) { toast('请输入验证码'); return; }
    var btn = this; btn.disabled = true;
    request('/tg/verify_code', { method: 'POST', strict: true, body: { code: code } }).then(function (res) {
      btn.disabled = false;
      if (res.ok) {
        codeMsg('登录成功！');
        /* 【mk238】登录成功后重绘整页，直接落到已登录视图 */
        setTimeout(function () { App.route(); }, 600);
      } else if (res.raw && res.raw.code === 2) {
        codeMsg('需要二级密码', 'warn');
        document.getElementById('tg-code-2fa').style.display = '';
      } else {
        codeMsg(res.error || '验证码错误', 'err');
      }
    });
  };
  document.getElementById('tg-code-2fa-ok').onclick = function () {
    var pwd = document.getElementById('tg-code-2fa-input').value;
    if (!pwd) { toast('请输入二级密码'); return; }
    request('/tg/verify_2fa', { method: 'POST', strict: true, body: { password: pwd } }).then(function (res) {
      if (res.ok) {
        codeMsg('登录成功！');
        document.getElementById('tg-code-2fa').style.display = 'none';
        /* 【mk238】二级密码通过后重绘整页 */
        setTimeout(function () { App.route(); }, 600);
      } else {
        codeMsg(res.error || '二级密码错误', 'err');
      }
    });
  };
  loadBoth();
  /* 【mk131】多账号：初始化时读取「单独投注配置」开关与当前激活账号 */
  loadMultibet();
  paintAddBanner(-1);
  try {
    TG_ACTIVE_SLOT = parseInt(window.__TG_SLOT || 0, 10) || 0;
  } catch (e) { TG_ACTIVE_SLOT = 0; }
  window.__TG_SLOT = TG_ACTIVE_SLOT;
}
/* ============================================================
   页面：开奖历史
============================================================ */
function renderHistory (root) {
  root.innerHTML = '';

  /* ---------- 顶部：筛选条（与主 UI 同款一体式面板） ---------- */
  root.appendChild(el(
    '<div class="hs-bar">' +
      '<div class="hs-bar__row">' +
        '<div class="hs-search">' +
          '<span class="hs-search__ico">' + IC.search + '</span>' +
          '<input id="his-kw" placeholder="搜索期号">' +
        '</div>' +
        '<div class="hs-tails" id="his-tails"></div>' +
        '<span class="hs-bar__sp"></span>' +
        '<select id="his-kind"><option value="">全部形态</option>' +
          '<option value="bs">大小</option><option value="oe">单双</option>' +
          '<option value="combo">组合</option><option value="lh">龙虎</option>' +
        '</select>' +
        '<button class="btn sm" id="his-refresh">' + IC.refresh + ' 刷新</button>' +
      '</div>' +
    '</div>'
  ));

  /* ---------- 长龙预测卡片 ---------- */
  root.appendChild(el(
    '<div class="card mt" id="hs-dragon">' +
      '<div class="card-hd">' +
        '<h3>长龙预测</h3>' +
        '<span class="muted" id="hs-dragon-sub">读取中…</span>' +
      '</div>' +
      '<div class="card-bd" id="hs-dragon-bd">' + skeleton(3) + '</div>' +
    '</div>'
  ));

  /* ---------- 开奖记录卡片 ---------- */
  root.appendChild(el(
    '<div class="card list-card mt">' +
      '<div class="card-hd"><h3>开奖记录</h3><span class="muted num" id="his-count">—</span></div>' +
      '<div class="table-wrap" id="his-body">' + skeleton(6) + '</div>' +
    '</div>'
  ));

  var shown = 40;
  var _hisCache = [];
  var _hisFilter = { kw: '', tail: '', kind: '' };

  /* ============ 长龙预测渲染 ============ */
  function shapeClass (dim, v) {
    /* 统一形态配色：大/单/龙/边 → 暖色；小/双/虎/中 → 冷色 */
    var warm = { '大': 1, '单': 1, '龙': 1, '边': 1, '大单': 1, '大双': 1 };
    var cold = { '小': 1, '双': 1, '虎': 1, '中': 1, '小单': 1, '小双': 1 };
    if (warm[v]) return 'warm';
    if (cold[v]) return 'cold';
    return '';
  }
  function drawDragon () {
    var bd = document.getElementById('hs-dragon-bd');
    var sub = document.getElementById('hs-dragon-sub');
    if (!bd) return;
    request('/api/dragon/analyze').then(function (res) {
      if (!res.ok || !res.data) {
        bd.innerHTML = '<div class="empty">长龙数据读取失败' +
          '<div class="code">' + esc((res && res.error) || 'ERROR') + '</div></div>';
        if (sub) sub.textContent = '—';
        return;
      }
      var d = res.data;
      if (sub) sub.textContent = '预测期 ' + (d.issue || '—') + ' · 基于已开 ' + (d.basedOn || '—') +
        ' · 样本 ' + (d.rows || 0) + ' 期';
      var drags = d.dragons || [];
      var dims = d.dims || [];
      var html = '';

      /* ① 长龙榜：达标（连开 >= 2 期）的形态 */
      if (drags.length) {
        html += '<div class="hs-sec-title">当前长龙（同一形态连续开出）</div>';
        html += '<div class="hs-dragons">' + drags.map(function (x) {
          var sc = shapeClass(x.dim, x.value);
          var lvlCls = x.level === 'extreme' ? 'lv-x' : (x.level === 'long' ? 'lv-l' :
                       (x.level === 'mid' ? 'lv-m' : 'lv-s'));
          /* 续/断概率条 */
          var fr = Number(x.followRate || 0);
          var hasS = Number(x.samples || 0) >= 5;
          var bar = hasS
            ? '<div class="hs-bar2"><i style="width:' + fr + '%"></i></div>' +
              '<div class="hs-bar2-txt"><span>续 ' + fr.toFixed(1) + '%</span>' +
              '<span>断 ' + Number(x.breakRate || 0).toFixed(1) + '%</span></div>'
            : '<div class="hs-bar2-txt muted">同长度历史样本 ' + (x.samples || 0) + ' 次，不足以判断</div>';
          return '<div class="hs-dragon' + (x.level === 'extreme' || x.level === 'long' ? ' is-hot' : '') + '">' +
            '<div class="hs-dragon__hd">' +
              '<span class="hs-lvl ' + lvlCls + '">' + esc(x.levelText) + '</span>' +
              '<span class="hs-dim">' + esc(x.dimName) + '</span>' +
              '<span class="hs-val ' + sc + '">' + esc(x.value) + '</span>' +
              '<span class="hs-len"><b>' + x.len + '</b> 连</span>' +
            '</div>' +
            '<div class="hs-dragon__note">' + esc(x.note) + '</div>' +
            bar +
            '<div class="hs-dragon__next' + (x.next ? '' : ' is-na') + '">' + esc(x.nextText) + '</div>' +
            '<div class="hs-dragon__trend">' + (x.recent || []).slice(-16).map(function (v) {
              return '<i class="hs-cell ' + shapeClass(x.dim, v) + (v === x.value ? ' is-cur' : '') + '" title="' + esc(v) + '">' + esc(v) + '</i>';
            }).join('') + '</div>' +
          '</div>';
        }).join('') + '</div>';
      } else {
        html += '<div class="hs-sec-title">当前长龙（同一形态连续开出）</div>' +
          '<div class="empty" style="padding:20px 14px">当前没有连开 2 期以上的形态，都是跳龙' +
          '<div class="code">NO DRAGON</div></div>';
      }

      /* ② 全维度状态：连开长度 + 历史极值 + 续断倾向 */
      if (dims.length) {
        html += '<div class="hs-sec-title mt">各形态当前状态</div>';
        html += '<div class="hs-dims">' + dims.map(function (x) {
          var sc = shapeClass(x.dim, x.value);
          var ratio = x.maxEver ? Math.min(100, Math.round(x.len * 100 / x.maxEver)) : 0;
          return '<div class="hs-dim-row">' +
            '<span class="hs-dim-name">' + esc(x.dimName) + '</span>' +
            '<span class="hs-val sm ' + sc + '">' + esc(x.value) + '</span>' +
            '<span class="hs-dim-len">连 <b>' + x.len + '</b> 期</span>' +
            '<span class="hs-dim-max">史最长 ' + x.maxEver + '</span>' +
            '<div class="hs-dim-track" title="当前 ' + x.len + ' / 历史最长 ' + x.maxEver + '"><i style="width:' + ratio + '%"></i></div>' +
            '<span class="hs-dim-next">' + esc(x.nextText) + '</span>' +
          '</div>';
        }).join('') + '</div>';
      }

      html += '<p class="hs-tip">说明：大小按和值 ≥14 记大；单双按和值奇偶；龙虎按 A 球与 C 球大小；' +
        '边中按和值 10~17 记边。“续/断”= 历史上该形态连到当前期数时，下一期继续 vs 反转的比例。</p>';
      bd.innerHTML = html;
    });
  }

  /* ============ 开奖记录渲染 ============ */
  function draw () {
    request('/market/history').then(function (res) {
      var body = document.getElementById('his-body');
      if (!body) return;
      if (!res.ok) { body.innerHTML = '<div class="empty">加载失败</div>'; return; }
      _hisCache = res.data || [];
      applyFilter();
    });
  }
  function shapeOf (d) {
    var s = Number(d.sum) || 0;
    var bs = s >= 14 ? '大' : '小';
    var oe = s % 2 ? '单' : '双';
    return { bs: bs, oe: oe, combo: bs + oe, s: s };
  }
  function applyFilter () {
    var body = document.getElementById('his-body');
    if (!body) return;
    var f = _hisFilter;
    var list = _hisCache.filter(function (d) {
      if (f.kw && String(d.nbr).indexOf(f.kw) < 0) return false;
      if (f.tail !== '' && String(d.tail) !== f.tail) return false;
      if (f.kind) {
        var sh = shapeOf(d);
        var lh = '';
        try { lh = (Number(d.numbers[0]) > Number(d.numbers[2])) ? '龙' : ((Number(d.numbers[0]) < Number(d.numbers[2])) ? '虎' : '合'); } catch (e) {}
        if (f.kind === 'bs' && !sh.bs) return false;
        if (f.kind === 'oe' && !sh.oe) return false;
        if (f.kind === 'combo' && !sh.combo) return false;
        if (f.kind === 'lh' && !lh) return false;
      }
      return true;
    });
    var total = list.length;
    var cnt = document.getElementById('his-count');
    if (cnt) cnt.textContent = total + ' 条';
    if (!total) { body.innerHTML = '<div class="empty">无匹配记录<div class="code">EMPTY</div></div>'; return; }
    var take = Math.min(shown, total);

    body.innerHTML =
      '<table class="table hs-table">' +
        '<thead><tr>' +
          '<th>期号</th><th>时间</th><th>号码</th>' +
          '<th class="n">和值</th><th class="n">尾数</th>' +
          '<th>形态</th>' +
        '</tr></thead>' +
        '<tbody>' + list.slice(0, take).map(function (d) {
          var sh = shapeOf(d);
          var lh = '—';
          try {
            var a = Number(d.numbers[0]), c = Number(d.numbers[2]);
            lh = a > c ? '龙' : (a < c ? '虎' : '合');
          } catch (e) {}
          return '<tr>' +
            '<td class="num hs-nbr">' + esc(d.nbr) + '</td>' +
            '<td class="muted num">' + esc(U.timeHM(d.time)) + '</td>' +
            '<td><div class="balls">' + (d.numbers || []).map(function (n) {
              return '<span class="ball num">' + esc(n) + '</span>';
            }).join('') + '</div></td>' +
            '<td class="n num">' + esc(d.sum) + '</td>' +
            '<td class="n"><span class="tag num">' + esc(d.tail) + '</span></td>' +
            '<td class="hs-shapes">' +
              '<i class="hs-cell ' + shapeClass('bs', sh.bs) + '">' + sh.bs + '</i>' +
              '<i class="hs-cell ' + shapeClass('oe', sh.oe) + '">' + sh.oe + '</i>' +
              '<i class="hs-cell">' + lh + '</i>' +
            '</td>' +
          '</tr>';
        }).join('') + '</tbody>' +
      '</table>';

    if (take < total) {
      var more = el('<div class="pager"><button class="btn sm" id="his-more">加载更多（剩 ' + (total - take) + ' 条）</button></div>');
      more.querySelector('#his-more').onclick = function () { shown += 40; applyFilter(); };
      body.appendChild(more);
    } else if (total > 40) {
      body.appendChild(el('<div class="pager"><span class="muted">已全部加载（' + total + ' 条）</span></div>'));
    }
  }

  /* 尾数快选（点击胶囊，比下拉快） */
  (function buildTails () {
    var box = document.getElementById('his-tails');
    if (!box) return;
    var html = '<button class="hs-tail is-on" data-t="">全部</button>';
    for (var t = 0; t <= 9; t++) html += '<button class="hs-tail" data-t="' + t + '">' + t + '</button>';
    box.innerHTML = html;
    box.querySelectorAll('.hs-tail').forEach(function (b) {
      b.onclick = function () {
        box.querySelectorAll('.hs-tail').forEach(function (o) { o.classList.remove('is-on'); });
        b.classList.add('is-on');
        _hisFilter.tail = b.dataset.t;
        shown = 40;
        applyFilter();
      };
    });
  })();

  document.getElementById('his-kw').oninput = function () {
    _hisFilter.kw = this.value.trim();
    shown = 40;
    applyFilter();
  };
  document.getElementById('his-kind').onchange = function () {
    _hisFilter.kind = this.value;
    shown = 40;
    applyFilter();
  };
  document.getElementById('his-refresh').onclick = function () {
    shown = 40;
    draw();
    drawDragon();
    toast('已刷新');
  };
  draw();
  drawDragon();
}

/* ============================================================
   页面：用户管理（管理员）
   ============================================================ */
/* ============================================================
   组件：自动追号（和值追号）
   接口：GET/POST /api/chase
   ============================================================ */
var _CH_TIMER = null;
/* 【mk74】总览页 /stats 自动刷新计时器（余额实时跟随盈亏变化） */
var _OV_STATS_TIMER = null;
/* 【mk361】总览页「最近下注」自动刷新计时器
   （原来用匿名 setInterval 无法清理，导致切页后仍在轮询、重复进页面会叠加） */
var _OV_BET_TIMER = null;

function renderChaseCard (root) {
  if (document.getElementById('ch-card')) return;
  if (_CH_TIMER) { clearInterval(_CH_TIMER); _CH_TIMER = null; }

  var card = el(
    '<div class="card mt nx-chcard" id="ch-card" data-fold="1">' +
      '<div class="card-hd ch-hd">' +
        '<button class="ch-fold-btn" id="ch-expand" type="button" aria-expanded="false">' +
          '<span class="ch-caret" aria-hidden="true"></span>' +
          '<h3>自动追号</h3>' +
        '</button>' +
        '<span class="ch-brief" id="ch-brief"></span>' +
        '<div class="mode-sw">' +
          '<span class="mode-sw-txt" id="ch-sw-txt">关闭</span>' +
          '<button class="switch" id="ch-toggle" role="switch" aria-checked="false" title="自动追号开关">' +
            '<span class="knob"></span><span class="sw-txt">关闭</span>' +
          '</button>' +
        '</div>' +
      '</div>' +
      '<div class="card-bd" id="ch-body">' +
        '<div class="ch-pick">' +
          '<div class="ch-pick-hd">' +
            '<span>追号数字（和值 0-27，可多选，点一下加/减）</span>' +
            '<b id="ch-cur">—</b>' +
          '</div>' +
          '<div class="ch-chips" id="ch-chips"></div>' +
          '<div class="ch-pick-ft">' +
            '<span class="muted" id="ch-pick-sum"></span>' +
            '<span class="spacer"></span>' +
            '<button class="ch-mini" id="ch-cold" type="button">选冷号（遗漏前5）</button>' +
            '<button class="ch-mini" id="ch-reset" type="button">重置</button>' +
          '</div>' +
        '</div>' +
        '<div class="nx-rows">' +
          '<label class="nx-row" id="ch-amt-row"><span class="nx-row__k">每期单注金额</span>' +
            '<input class="nx-row__in" id="ch-amt" type="text" inputmode="decimal" placeholder="如 1000"></label>' +
          /* 【mk421】步涨（取代原「高级追号」）
             语义：连续 N 期不中，就固定涨一个金额，加法累加（不是翻倍）。
               投注 10 · 40 期没中涨 10
                 → 第 1~40 期 10，第 41~80 期 20，第 81~120 期 30 … */
          '<label class="nx-row"><span class="nx-row__k">步涨</span>' +
            '<div class="mode-sw">' +
              '<span class="mode-sw-txt" id="ch-mg-txt">关闭</span>' +
              '<button class="switch sm" id="ch-mg-sw" role="switch" aria-checked="false" title="开启后按「多少期不中」固定涨金额">' +
                '<span class="knob"></span>' +
              '</button>' +
            '</div>' +
          '</label>' +
'<div class="ch-mg-box" id="ch-mg-box" hidden>' +
            /* 【mk423】「默认值」那两行 + 阶梯预览已删除（用户要求）：
               现在只有「逐个和值」，每个号各自设「期涨」。
               后端的 mgEvery/mgStep 仍作为「留空时的回落值」保留。 */
            '<div class="ch-mg-per" id="ch-mg-per"></div>' +
          '</div>' +
          /* 【mk88】「命中后」开关：行式（标签左、开关右） */
          '<label class="nx-row"><span class="nx-row__k">命中后继续追下一轮</span>' +
            '<div class="mode-sw ch-stop-sw">' +
              '<span class="mode-sw-txt" id="ch-stop-txt">追到直停</span>' +
              '<button class="switch sm" id="ch-stop-sw" role="switch" aria-checked="false" title="开启后命中将继续追下一轮；关闭则命中即停">' +
                '<span class="knob"></span>' +
              '</button>' +
            '</div>' +
          '</label>' +
          /* 【mk90】「最多追（期，0=不限）」输入框已删：追号不限期数 */
        '</div>' +
        '<div class="ch-meta" id="ch-meta">加载中…</div>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);

  var CH = { data: null, busy: false, nums: [], om: null };

/* 【mk423】步涨：连续 N 期不中，固定涨一个金额（加法）。
     所有参数都在「逐个和值」里按号设置，没有全局默认行。
     后端字段：martingale(bool) / mgPer{num:{every,step}} / mgEvery / mgStep（回落值） */
  function paintMartingale (d) {
    var sw = document.getElementById('ch-mg-sw');
    if (!sw) return;
    var txt = document.getElementById('ch-mg-txt');
    var box = document.getElementById('ch-mg-box');
    var on = !!d.martingale;
    sw.classList.toggle('on', on);
    sw.setAttribute('aria-checked', on ? 'true' : 'false');
    if (txt) txt.textContent = on ? '开启' : '关闭';
    if (box) box.hidden = !on;
    if (!on) return;
    paintMgPer(d);
  }

  /* 【mk422】逐个和值单独设步涨。
     只给「已选中的和值」渲染行；没填的跟随上面的默认值。 */
  function paintMgPer (d) {
    var box = document.getElementById('ch-mg-per');
    if (!box) return;
    var nums = (d.numbers || []).slice().sort(function (a, b) { return a - b; });
    if (!nums.length) { box.innerHTML = ''; return; }
    var per = d.mgPer || {};
    var gEvery = d.mgEvery || 40;
    var gStep = (d.mgStep == null ? 10 : d.mgStep);
    var now = {};
    (d.mgNow || []).forEach(function (x) { now[String(x.number)] = x; });
    box.innerHTML =
      '<div class="ch-mg-per-hd">' +
        '<span>逐个和值</span>' +
        '<span class="muted">留空 = 跟默认（' + gEvery + '期 / 涨' + money(gStep) + '）</span>' +
      '</div>' +
      nums.map(function (n) {
        var c = per[String(n)] || {};
        var nw = now[String(n)] || {};
        var effE = (c.every == null || c.every === '') ? '' : c.every;
        var effS = (c.step == null || c.step === '') ? '' : c.step;
        var customized = (effE !== '' || effS !== '');
        return '<div class="ch-mg-prow' + (customized ? ' is-cus' : '') + '" data-n="' + n + '">' +
          '<b class="ch-mg-pn">' + n + '</b>' +
          '<input class="nx-row__in ch-mg-pinp" data-perfield="every" data-n="' + n + '" ' +
            'type="text" inputmode="numeric" value="' + esc(effE) + '" placeholder="' + esc(gEvery) + '">' +
          '<span class="ch-mg-pk">期涨</span>' +
          '<input class="nx-row__in ch-mg-pinp" data-perfield="step" data-n="' + n + '" ' +
            'type="text" inputmode="decimal" value="' + esc(effS) + '" placeholder="' + esc(gStep) + '">' +
          '<span class="ch-mg-pk">元</span>' +
          '<span class="ch-mg-pnow">' + (nw.amount != null ? ('现 ' + money(nw.amount)) : '') + '</span>' +
          '</div>';
      }).join('');
  }
  var chipsBox = document.getElementById('ch-chips');
  for (var i = 0; i <= 27; i++) {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'ch-chip';
    b.dataset.n = String(i);
    b.innerHTML = '<span class="ch-chip-n">' + i + '</span>' +
                  '<span class="ch-chip-om">—</span>';
    b.title = '追和值 ' + i;
    chipsBox.appendChild(b);
  }

  function money (v) {
    v = Number(v) || 0;
    return v.toLocaleString('zh-CN', { maximumFractionDigits: 2 });
  }
  function signed (v) { return (v > 0 ? '+' : '') + money(v); }

  /* ---------------- 折叠 ---------------- */
  var OPEN_KEY = 'n28-ch-open';
  function isOpen () {
    try { return localStorage.getItem(OPEN_KEY) === '1'; } catch (e) { return false; }
  }
  function applyFold () {
    var open = isOpen();
    var c = document.getElementById('ch-card');
    if (c) c.classList.toggle('ch-fold', !open);
    var eb = document.getElementById('ch-expand');
    if (eb) {
      eb.setAttribute('aria-expanded', open ? 'true' : 'false');
      eb.title = open ? '收起追号设置' : '展开追号设置';
    }
    var bp = document.getElementById('ch-brief');
    if (bp) bp.hidden = open;
  }

  /* ---------------- 摘要 ---------------- */
  function brief (d) {
    var st = d.state || {};
    var ns = (d.numbers || []).map(Number);
    var bits = [];
    if (!ns.length) bits.push('未选数字');
    else if (ns.length <= 4) bits.push('和值' + ns.join('/'));
    else bits.push('和值' + ns.length + '个');
    /* 满盘 + 追到直停：每期必命中，开一期即停，摘要里点明，避免误以为「自己乱关」 */
    var _allPicked = (ns.length >= (d.maxPick || 28));
    if (_allPicked && d.stopMode === 'stop_on_win') bits.push('必中即停');
    bits.push(money(d.amount || 0) + '/注');
    if (ns.length > 1) bits.push('每期共' + money(d.amountTotal || 0));
    bits.push(d.stopMode === 'always' ? '一直追' : '追到直停');
    if (st.rounds) bits.push('已追' + st.rounds + '期');
    var pf = Number(st.profit || 0);
    bits.push('盈亏' + (pf > 0 ? '+' : '') + (pf % 1 === 0 ? pf : pf.toFixed(2)));
    if (!d.enabled) {
      var m = { hit_stopped: '已命中停止', round_limit: '达期数上限', manual_stopped: '已停止' };
      if (m[st.status]) bits.push(m[st.status]);
    }
    return bits.join(' · ');
  }

  /* ---------------- 遗漏 ---------------- */
  function omVal (n) {
    var om = CH.om;
    if (!om || !om.values) return null;
    var v = om.values[String(n)];
    if (v == null && om.values[n] !== undefined) v = om.values[n];
    if (v == null) return null;
    v = Number(v);
    return isNaN(v) ? null : v;
  }
  /* 样本内从未开出：只知下界，不是精确值 */
  function omNever (n) {
    var om = CH.om;
    if (!om) return false;
    var arr = om.never || [];
    for (var i = 0; i < arr.length; i++) if (Number(arr[i]) === Number(n)) return true;
    return false;
  }
  /* 理论平均多少期开一次 */
  function omAvgGap (n) {
    var om = CH.om;
    if (!om || !om.avgGap) return null;
    var v = om.avgGap[String(n)];
    if (v == null && om.avgGap[n] !== undefined) v = om.avgGap[n];
    if (v == null) return null;
    v = Number(v);
    return isNaN(v) ? null : v;
  }
  function omText (n) {
    if (omNever(n)) return '≥' + ((CH.om && CH.om.total) || 0);
    var v = omVal(n);
    return v == null ? '—' : String(v);
  }
  function paintOmission () {
    var om = CH.om;
    /* 遗漏只显示在数字 chip 上（下方不再单列一块，避免重复占空间） */
    chipsBox.querySelectorAll('.ch-chip').forEach(function (c) {
      var n = Number(c.dataset.n);
      var v = omVal(n);
      var sp = c.querySelector('.ch-chip-om');
      if (!om || !om.values) {
        if (sp) sp.textContent = '—';
        c.title = '和值 ' + n;
        return;
      }
      var tx = omText(n);
      if (sp) sp.textContent = (tx === '—' ? '—' : (tx + (omNever(n) ? '' : '期')));
      var gp = omAvgGap(n);
      c.title = '和值 ' + n + (omNever(n)
        ? ('：样本 ' + ((om && om.total) || 0) + ' 期内未开出')
        : ((v == null) ? '' : ('：已 ' + v + ' 期未开')))
        + (gp ? ('（理论平均 ' + gp + ' 期开一次）') : '');
    });
  }

  /* ---------------- 主体渲染 ---------------- */
  function paint () {
    var d = CH.data;
    if (!d) return;
    var st = d.state || {};
    var on = !!d.enabled;
    CH.nums = (d.numbers || []).map(Number);
    if (d.omission) CH.om = d.omission;

    var bp = document.getElementById('ch-brief');
    if (bp) bp.textContent = brief(d);
    applyFold();

    var tg = document.getElementById('ch-toggle');
    tg.classList.toggle('on', on);
    tg.setAttribute('aria-checked', on ? 'true' : 'false');
    document.getElementById('ch-sw-txt').textContent = on ? '追号中' : '关闭';
    tg.querySelector('.sw-txt').textContent = on ? '追号中' : '关闭';
    document.getElementById('ch-card').classList.toggle('ch-off', !on);

    document.getElementById('ch-cur').textContent = CH.nums.length
      ? ('已选 ' + CH.nums.length + ' 个：' + CH.nums.join(' / '))
      : '未选';
    /* 【防闪/防打断】正在输入时不覆盖输入框，否则光标会跳走、
       而且用户刚打的字会被服务端旧值顶掉（看起来就是「闪一下」）。 */
    var _chAmtEl = document.getElementById('ch-amt');
    if (_chAmtEl && document.activeElement !== _chAmtEl) {
      _chAmtEl.value = d.amount || '';
    }
    /* 【mk223】渲染高级追号区 */
    paintMartingale(d);
    /* 【mk88】命中后开关：on=一直追 / off=追到直停 */
    var ssw = document.getElementById('ch-stop-sw');
    var stx = document.getElementById('ch-stop-txt');
    if (ssw) {
      var always = (d.stopMode === 'always');
      ssw.classList.toggle('on', always);
      ssw.setAttribute('aria-checked', always ? 'true' : 'false');
      if (stx) stx.textContent = always ? '一直追' : '追到直停';
    }
    /* 【mk90】ch-max（最多追期数）输入框已删，不再回填 */

    var ps = document.getElementById('ch-pick-sum');
    if (!CH.nums.length) {
      ps.textContent = '点上方数字选择（可多选）';
    } else if (CH.nums.length === 1) {
      ps.textContent = '每期投 ' + money(d.amount) + '（1 个数字）';
    } else {
      ps.textContent = '单注 ' + money(d.amount) + ' × ' + CH.nums.length +
        ' = 每期共 ' + money(d.amountTotal) + '（中任意一个即命中）';
    }

    chipsBox.querySelectorAll('.ch-chip').forEach(function (c) {
      c.classList.toggle('on', CH.nums.indexOf(Number(c.dataset.n)) >= 0);
    });
    paintOmission();

    /* 统计条 */
    var bits = [];
    var ex = d.expect || {};
    if (CH.nums.length === 1) {
      bits.push('赔率 <b>' + (d.odds ? d.odds : '未设置') + '</b>');
      if (d.odds && d.amount) {
        bits.push('命中一注 <b>+' + money(d.amount * (d.odds - 1)) + '</b>');
      }
    } else {
      bits.push('追 <b>' + CH.nums.length + '</b> 个数字');
      if (ex.items) {
        var valid = ex.items.filter(function (x) { return x.odds; });
        bits.push('赔率 <b>' + (valid.length
          ? (valid[0].odds === valid[valid.length - 1].odds
              ? valid[0].odds
              : (valid[0].odds + '~' + valid[valid.length - 1].odds))
          : '未设置') + '</b>');
      }
    }
    bits.push('已追 <b>' + (st.rounds || 0) + '</b> 期');
    bits.push('投入 <b>' + money(st.totalBet || 0) + '</b>');
    bits.push('本轮盈亏 <b class="' + ((st.profit || 0) > 0 ? 'pos' : ((st.profit || 0) < 0 ? 'neg' : '')) + '">' +
      signed(st.profit || 0) + '</b>');
    if (st.remaining != null) bits.push('剩余 <b>' + st.remaining + '</b> 期');
    document.getElementById('ch-meta').innerHTML = bits.join('<span class="ch-dot">·</span>');

  }

  /* ---------------- 数据 ---------------- */
  function pull (cb) {
    /* SWR：有缓存立刻渲染（秒开），后台刷新后原地更新 */
    SWR.fetch('/chase', {}, function (fresh) {
      if (fresh && fresh.ok && fresh.data) { CH.data = fresh.data; paint(); }
    }).then(function (res) {
      if (res && res.ok && res.data) { CH.data = res.data; paint(); }
      if (cb) cb(res);
    });
  }
  function push (body, quiet) {
    if (CH.busy) return;
    CH.busy = true;
    var sw = document.getElementById('ch-toggle');
    if (sw) sw.disabled = true;
    request('/chase', { method: 'POST', body: body, strict: true }).then(function (res) {
      CH.busy = false;
      if (sw) sw.disabled = false;
      if (res && res.ok) {
        if (res.data) { CH.data = res.data; paint(); }
        if (res.raw && res.raw.engineStarted) {
          toast('自动追号已开启，引擎已自动启动');
          try { loadStats(); } catch (e) {}
        } else if (!quiet) toast((res.raw && res.raw.msg) || '已保存');
      } else {
        toast((res && res.error) || '保存失败');
        pull();
      }
    });
  }

  /* 【mk420】倍投开关 + 参数输入 */
  (function bindMg () {
    var sw = document.getElementById('ch-mg-sw');
    if (sw) {
      sw.onclick = function () {
        var on = !(CH.data && CH.data.martingale);
        push({ martingale: on });
      };
    }
    var box = document.getElementById('ch-mg-box');
    if (!box) return;
    /* 【mk423】全局默认行的输入框已删除，只保留「逐个和值」的 change 处理 */
    /* 【mk422】逐个和值的步涨：留空 = 删掉覆盖、回到默认
         ⚠ 必须把同一行的另一个字段也带上：
           后端 push 成功后会重绘整块，用户刚在 every 里填的值
           会随着重绘从输入框消失；如果这次只传 step，
           every 就被当成「没配」→ 覆盖丢了。
           所以这里读同一行两个框的当前值，一起提交。 */
    box.addEventListener('change', function (e) {
      var inp = e.target;
      if (!inp || !inp.getAttribute) return;
      if (!inp.getAttribute('data-perfield')) return;
      var n = parseInt(inp.getAttribute('data-n'), 10);
      if (isNaN(n)) return;
      var row = inp.closest('.ch-mg-prow');
      var one = { number: n };
      ['every', 'step'].forEach(function (f) {
        var el2 = row ? row.querySelector('[data-perfield="' + f + '"]') : null;
        var rv = el2 ? String(el2.value || '').trim() : '';
        if (rv === '') {
          one[f] = null;
        } else {
          var vv = parseFloat(rv.replace(/[^0-9.]/g, ''));
          one[f] = isNaN(vv) || vv < 0 ? null : vv;
        }
      });
      /* 两个都空 = 这行完全跟默认，直接删掉该号的覆盖 */
      if (one.every === null && one.step === null) {
        one.every = null;
        one.step = null;
      }
      push({ mgOne: one });
    });
  })();
  /* ---------------- 事件 ---------------- */
  function toggleNum (n) {
    var list = CH.nums.slice();
    var idx = list.indexOf(n);
    if (idx >= 0) {
      if (list.length <= 1) { toast('至少要保留一个和值'); return; }
      list.splice(idx, 1);
    } else {
      list.push(n);
    }
    list.sort(function (a, b) { return a - b; });
    push({ numbers: list }, true);
  }

  document.getElementById('ch-expand').onclick = function () {
    var open = !isOpen();
    try { localStorage.setItem(OPEN_KEY, open ? '1' : '0'); } catch (e) {}
    applyFold();
  };
  chipsBox.onclick = function (e) {
    var b = (e.target && e.target.closest) ? e.target.closest('.ch-chip') : null;
    if (!b) return;
    toggleNum(Number(b.dataset.n));
  };
  document.getElementById('ch-cold').onclick = function () {
    /* 【性能】遗漏值不再随摘要一起下发（那要等外部站点约 3 秒）。
       点这个按钮时才按需拉取，并给个"读取中"提示。 */
    if (!CH.om || !CH.om.values) {
      toast('正在读取遗漏数据…');
      request('/api/chase?omission=1', { strict: true }).then(function (res) {
        if (res && res.ok && res.data && res.data.omission) {
          CH.om = res.data.omission;
          document.getElementById('ch-cold').onclick();
        } else {
          toast('遗漏数据暂时不可用');
        }
      });
      return;
    }
    var arr = [];
    for (var k = 0; k <= 27; k++) {
      var v = omVal(k);
      arr.push([k, v == null ? -1 : v]);
    }
    arr.sort(function (a, b) { return b[1] - a[1]; });
    var pick = arr.slice(0, 5).map(function (x) { return x[0]; });
    pick.sort(function (a, b) { return a - b; });
    push({ numbers: pick }, true);
    toast('已选遗漏最久的 5 个：' + pick.join('/'));
  };
  document.getElementById('ch-reset').onclick = function () {
    push({ numbers: [13] }, true);
  };
  /* 【mk88】命中后开关：切换 stopMode（on=always，off=stop_on_win） */
  document.getElementById('ch-stop-sw').onclick = function () {
    var on = !this.classList.contains('on');
    push({ stopMode: on ? 'always' : 'stop_on_win' });
  };
  function cnFix (el2, dec) {
    var v = String(el2.value || '').replace(/[，、；;]/g, '').replace(/[^0-9.]/g, '');
    if (!dec) v = v.replace(/\./g, '');
    else { var parts = v.split('.'); v = parts.length > 1 ? parts[0] + '.' + parts.slice(1).join('') : v; }
    el2.value = v;
  }
  /* 【mk90】只保留 ch-amt；ch-max（最多追期数）已删 */
  (function () {
    var el2 = document.getElementById('ch-amt');
    if (!el2) return;
    el2.oninput = function () { cnFix(el2, true); };
    el2.onchange = function () {
      var v = parseFloat(el2.value);
      if (isNaN(v) || v < 0) { el2.value = CH.data ? CH.data.amount : ''; return; }
      push({ amount: v });
    };
  })();
  document.getElementById('ch-toggle').onclick = async function () {
    var want = !(CH.data && CH.data.enabled);
    if (!want) {
      if (!await uiConfirm({ title: '关闭自动追号', text: '本期已下的注仍会照常结算。', okText: '关闭' })) return;
    }
    document.getElementById('ch-sw-txt').textContent = '保存中…';
    push({ enabled: want });
  };

  applyFold();
  pull();
  _CH_TIMER = setInterval(function () {
    if (!document.getElementById('ch-card')) { clearInterval(_CH_TIMER); _CH_TIMER = null; return; }
    if (!CH.busy) request('/chase').then(function (res) {
      if (res && res.ok && res.data) { CH.data = res.data; paint(); }
    });
  }, 15000);
}

/* ============================================================
   杀组算法卡：大小 / 单双 / 组合盘，可手选或对接算法大厅杀组，带倍投
   ============================================================ */
/* 【mk122】算法下拉分区块渲染：
   group=auto → 「算法大厅 · 实时」；group=custom → 「自定义算法」。
   同一 select 只能选一项，optgroup 让两类一眼可分。 */
/* 【mk123】双下拉：模式 + 参数（按需出现）
   mode=rate   → 显示期数下拉（20/50/100）
   mode=hit    → 不显示第二个（连胜最高无需参数）
   mode=custom → 显示具体算法下拉
   返回值：[模式下拉HTML, 参数下拉HTML 或 '']
*/
/* 【mk124】存储值 → (模式, 参数)：rate20/50/100 → (rate, 原值)；hitmax → (hit,'')；其余 → (custom, algo)。
   与后端 random_kill.split_mode 保持一致。 */
function loadStats () {
  /* 【修复】统计统一走 /stats（与总览同源，含后台引擎下的注）
     【SWR】缓存直出：进页面立即显示上次的统计，后台刷新后原地更新。 */
  SWR.fetch('/stats', {}, _paintStats).then(_paintStats);
}
function _paintStats (res) {
  var d = (res && res.data) || {};
  var setTxt = function (id, v) { var n = document.getElementById(id); if (n) n.textContent = v; };
    /* 兼容两种命名，避免统计显示 0/— */
    var _todayRuns = (d.todayRuns != null ? d.todayRuns : d.today_bets);
    var _todayProfit = (d.todayProfit != null ? d.todayProfit : d.today_profit);
    var _winRate = (d.winRate != null ? d.winRate : d.win_rate);
    /* winRate 后端返回 0-100，老接口可能给 0-1，做一次归一 */
    if (_winRate != null && Number(_winRate) <= 1 && Number(_winRate) > 0) {
      _winRate = Number(_winRate) * 100;
    }
    setTxt('eng-bets', _todayRuns != null ? _todayRuns : '—');
    var pf = document.getElementById('eng-profit');
    if (pf) {
      pf.textContent = _todayProfit != null ? ((_todayProfit >= 0 ? '+' : '') + U.fixed(_todayProfit)) : '—';
      pf.className = 'v num ' + ((_todayProfit || 0) >= 0 ? 'up' : 'down');
    }
    setTxt('eng-total', d.total != null ? d.total : '—');
    setTxt('eng-rate', _winRate != null ? U.pct100(_winRate) : '—');
    var running = !!(d.engineRunning != null ? d.engineRunning : d.running);
    var tag = document.getElementById('eng-state-tag');
    if (tag) {
      tag.textContent = running ? '运行中' : '已停止';
      tag.className = 'tag ' + (running ? 'ok' : '');
    }
    /* 【mk78】自动停止（止盈/止损/期数/回撤…）时把原因显示出来，
       否则用户只看到「已停止」，会以为是自己误操作或程序坏了。 */
    var _stopR = d.stoppedReason;
    if (!running && _stopR) {
      setTxt('eng-state-text', '已自动停止：' + _stopR);
    } else {
      setTxt('eng-state-text', running ? '引擎运行中' : '引擎已停止');
    }
    /* 【mk131】副标题：未启动时给一句提示，启动后显示运行说明 */
    setTxt('eng-state-sub', running ? '引擎按已配置策略自动执行。' : '引擎未运行，点「启动引擎」开始。');
    var st = document.getElementById('eng-start');
    if (st) st.disabled = running;
    var sp = document.getElementById('eng-stop');
    if (sp) sp.disabled = !running;
    /* 【mk131】多账号 + 开了「单独投注配置」→ 顶部显示账号切换条 */
    try { loadEngSlots(); } catch (e) {}
    /* 核心策略/自定义策略档位随结算变化，一并刷新 */
    try { loadCore(); } catch (e) {}
    try { loadCustom(); } catch (e) {}
}
function _splitFilter (v) {
  var x = String(v == null ? '' : v).trim();
  if (x === 'rate20' || x === 'rate50' || x === 'rate100') return { mode: 'rate', param: x };
  if (x === 'hitmax' || x === 'hit') return { mode: 'hit', param: '' };
  if (x === '' || x === 'auto' || x === 'rate' || x === 'best') return { mode: 'rate', param: 'rate100' };
  if (x === 'custom') return { mode: 'custom', param: '' };
  return { mode: 'custom', param: x };
}

function _modePairHtml (g, keyPrefix) {
  var modes = g.uiModes || [];
  var curMode = g.algoMode || 'rate';
  var curParam = g.algoParam || '';
  /* 【mk124】uiModes 缺失时只回退 options（调用方已自带 <select> 外壳，
     旧版回传完整 select 会造成嵌套 select）。 */
  if (!modes.length) {
    return ['<option value="rate"' + (curMode === 'rate' ? ' selected' : '') + '>胜率最高</option>' +
      '<option value="hit"' + (curMode === 'hit' ? ' selected' : '') + '>连胜最高</option>' +
      '<option value="custom"' + (curMode === 'custom' ? ' selected' : '') + '>自定义算法</option>', ''];
  }
  var mHtml = modes.map(function (m) {
    return '<option value="' + esc(m.key) + '"' +
      (m.key === curMode ? ' selected' : '') + '>' + esc(m.label) + '</option>';
  }).join('');
  var cur = modes.filter(function (m) { return m.key === curMode; })[0] || {};
  var ps = cur.params || [];
  /* 连胜最高（paramType=null）或没有参数 → 不出现第二个窗口 */
  if (!ps.length || !cur.paramType) return [mHtml, ''];
  var pHtml = ps.map(function (p) {
    return '<option value="' + esc(p.key) + '"' +
      (p.key === curParam ? ' selected' : '') + '>' + esc(p.label) + '</option>';
  }).join('');
  return [mHtml, pHtml];
}

function _algoOptsHtml (opts, cur) {
  var autoL = [], customL = [], otherL = [];
  (opts || []).forEach(function (o) {
    var g = o.group || 'custom';
    if (g === 'auto') autoL.push(o);
    else if (g === 'custom') customL.push(o);
    else otherL.push(o);
  });
  function one (o, sel) {
    return '<option value="' + esc(o.key) + '"' + (sel ? ' selected' : '') + '>' +
      esc(o.label) + '</option>';
  }
  var hit = false;
  var html = '';
  if (autoL.length) {
    html += '<optgroup label="算法大厅 · 实时自动选">' + autoL.map(function (o) {
      var sel = (!hit && o.key === cur);
      if (sel) hit = true;
      return one(o, sel);
    }).join('') + '</optgroup>';
  }
  if (customL.length) {
    html += '<optgroup label="自定义算法">' + customL.map(function (o) {
      var sel = (!hit && o.key === cur);
      if (sel) hit = true;
      return one(o, sel);
    }).join('') + '</optgroup>';
  } else {
    /* 【mk265】没收藏任何算法时：插一条禁用提示，并让它保持选中，
       避免浏览器自动跳到「算法大厅·实时自动选」的第一项（看起来像跳到胜率）。 */
    var _hintSel = (!hit && !cur);
    if (_hintSel) hit = true;
    html += '<optgroup label="自定义算法">' +
      '<option value="" disabled' + (_hintSel ? ' selected' : '') + '>' +
      '请先去算法大厅收藏一个算法</option></optgroup>';
  }
  if (otherL.length) {
    html += otherL.map(function (o) {
      var sel = (!hit && o.key === cur);
      if (sel) hit = true;
      return one(o, sel);
    }).join('');
  } else {
    /* 【mk265】与28 组为空时同样给提示 */
    html += '<optgroup label="与28算法">' +
      '<option value="" disabled>请先去算法大厅收藏一个与28算法</option></optgroup>';
  }
  return html;
}

var _BT_TIMER = null;


/* ============================================================
   【mk315】2.8伺机 内嵌区块（只出现在组合盘任务里）
   ------------------------------------------------------------
   2.8 模式的返本条件 = 和值13/14 + 对子 + 顺子 + 豹子。
   这四类开出时注单只退本金（白玩一期），真正分输赢的只有「杂」。
   伺机：连开 N 次「杂」→ 开始下注；开出回本类型 → 本轮结束。
   数据来源于 R28 全局状态（/api/r28），但开关落在每个组合盘任务上：
   该任务开启 2.8伺机 → 该任务在监听中不出单，下注中才出单。
   ============================================================ */
function r28Block (g, tid) {
  /* 只给组合盘（combo）显示。combo2/bs/oe 等不涉及「杂」概念 */
  if (String(g.key) !== 'combo') return '';
  var r = g.r28 || {};
  var on = !!r.enabled;
  var dis = on ? '' : ' disabled';
  var phase = r.phase === 'betting' ? '下注中' : '监听中';
  var streak = Number(r.miscStreak || 0);
  var trig = Number(r.trigger || 3);
  var ld = r.lastDraw || null;

  var head = '<span class="bt-r28__state' + (r.phase === 'betting' ? ' is-bet' : '') + '"' +
      (on ? '' : ' hidden') + '>' + phase + '</span>' +
    '<span class="bt-r28__meta">' +
      (!on ? '关闭：不做杂期伺机'
        : (r.phase === 'betting'
          ? ('已下 ' + Number(r.bets || 0) + ' 期')
          : ('连开 ' + streak + '/' + trig + ' 杂'))) +
    '</span>';

  var last = ld
    ? ('<span class="bt-r28__last">上期 ' + esc(String(ld.sum)) + ' ' +
        (ld.isRefund ? esc(ld.why) : '杂') + '</span>')
    : '';

  return '<div class="bt-r28" data-btr28box="' + tid + '">' +
    '<div class="bt-amrow">' +
      '<span class="bt-amrow__k">2.8伺机</span>' +
      '<button class="switch sm' + (on ? ' on' : '') + '" type="button" data-btr28="' + tid + '"' +
        ' role="switch" aria-checked="' + (on ? 'true' : 'false') + '"' +
        ' title="连开 N 次杂才下注；开出回本类型本轮结束"><span class="knob"></span></button>' +
      head +
    '</div>' +
    '<div class="bt-r28row"' + (on ? '' : ' hidden') + '>' +
      '<label class="bt-field">' +
        '<span class="bt-field__k">连开几次杂</span>' +
        '<input class="bt-field__in" type="text" inputmode="numeric" data-btr28trig="' + tid + '"' +
          ' value="' + (on ? trig : '') + '" placeholder="3" title="连续开出多少次杂才开始下注">' +
      '</label>' +
    '</div>' +
    /* 上期开奖：容器始终存在，内容由增量更新填充（否则关闭→开启后没有落点） */
    '<div class="bt-r28last"' + (on && last ? '' : ' hidden') + '>' + (on && last ? last : '') + '</div>' +
  '</div>';
}

function renderBetCard (root) {
  if (document.getElementById('bt-card')) return;
  if (_BT_TIMER) { clearInterval(_BT_TIMER); _BT_TIMER = null; }

  var card = el(
    '<div class="card mt nx-chcard" id="bt-card" data-fold="1">' +
      '<div class="card-hd ch-hd">' +
        '<button class="ch-fold-btn" id="bt-expand" type="button" aria-expanded="false">' +
          '<span class="ch-caret" aria-hidden="true"></span>' +
          '<h3>杀组算法</h3>' +
        '</button>' +
        '<span class="ch-brief" id="bt-brief"></span>' +
        '<div class="mode-sw">' +
          '<span class="mode-sw-txt" id="bt-sw-txt">关闭</span>' +
          '<button class="switch" id="bt-toggle" role="switch" aria-checked="false" title="杀组算法开关">' +
            '<span class="knob"></span><span class="sw-txt">关闭</span>' +
          '</button>' +
        '</div>' +
      '</div>' +
      '<div class="card-bd" id="bt-body">' +
        '<div class="bt-groups" id="bt-groups"></div>' +
        '<button class="wt-add" id="bt-add" type="button">＋ 添加任务</button>' +
        /* 【任务化】维度选择面板（默认隐藏，点添加时展开） */
        '<div class="bt-dimsel" id="bt-dimsel" hidden>' +
          '<div class="bt-dimsel__hd">选择要监控的盘口</div>' +
          '<div class="bt-dimsel__list" id="bt-dimsel-list"></div>' +
          '<button class="wt-add" id="bt-dimsel-cancel" type="button">取消</button>' +
        '</div>' +
        /* 【任务化】底部这几块全局信息已删除：
           · bt-meta    总体统计条（每注/注数/盈亏）
           · bt-preview 本期注单（各板块预览已在自己卡里）
           · bt-last    最近一期结果
           · bt-hint    底部说明文字
           原因：金额/倍投/注单/战绩都已下沉到每个任务卡内部，
           这里再放一份全局汇总既重复又占地方，而且容易与卡内数据不一致。 */
      '</div>' +
    '</div>'
  );
  root.appendChild(card);


  var BT = { data: null, busy: false, open: null, _lastGroups: null };

  function money (v) {
    v = Number(v) || 0;
    return v.toLocaleString('zh-CN', { maximumFractionDigits: 2 });
  }
  function signed (v) { return (v > 0 ? '+' : '') + money(v); }

  var OPEN_KEY = 'n28-bt-open';
  function isOpen () {
    try { return localStorage.getItem(OPEN_KEY) === '1'; } catch (e) { return false; }
  }
  function applyFold () {
    var open = isOpen();
    var c = document.getElementById('bt-card');
    if (c) c.classList.toggle('ch-fold', !open);
    var eb = document.getElementById('bt-expand');
    if (eb) {
      eb.setAttribute('aria-expanded', open ? 'true' : 'false');
      eb.title = open ? '收起下注设置' : '展开下注设置';
    }
    var bp = document.getElementById('bt-brief');
    if (bp) bp.hidden = open;
  }

  function brief (d) {
    var st = d.state || {};
    var gs = (d.groups || []).filter(function (g) { return g.enabled; });
    var bits = [];
    if (!gs.length) bits.push('未选组');
    else bits.push(gs.map(function (g) {
      return g.label;   /* 【mk91】全部算法下注，不再显示「(杀组)」后缀 */
    }).join('+'));
    if (gs.length) {
      var desc = gs.map(function (g) {
        var wb = g.willBet || [];
        if (!wb.length) return g.label + ':—';
        /* 【mk153】多杀值用 + 连接展示 */
        var _k = String(g.killed || '?').split('+').filter(function (x) { return x; }).join('+');
        return '杀' + _k + '→下' + wb.join('/');
      }).join(' · ');
      bits.push(desc);
    }
    bits.push(money(d.perBetNow || d.perBet || 0) + '/注');
    if ((d.betCount || 0) > 1) bits.push('每期共' + money(d.amountTotal || 0));
    if ((d.chase || {}).enabled) {
      bits.push((d.chase.factor) + '倍' + (st.level ? ('·' + st.level + '档') : ''));
    }
    var pf = Number(st.profit || 0);
    bits.push('盈亏' + (pf > 0 ? '+' : '') + (pf % 1 === 0 ? pf : pf.toFixed(2)));
    if (!d.enabled) {
      var m = { manual_stopped: '已停止' };
      if (m[st.status]) bits.push(m[st.status]);
    }
    return bits.join(' · ');
  }

  /* ---------------- 渲染三组：全部算法下注（【mk91】手选模式已移除） ---------------- */
  function groupHtml (g) {
    var picks = g.picks || [];
    var willBet = g.willBet || [];
    var killed = g.killed;
    /* 【mk153】多杀值（杀双组：「大单+小双」）拆开匹配，chips 高亮才不会漏 */
    var _klist = String(killed || '').split('+').filter(function (x) { return x; });
    var chips = (g.items || []).map(function (it) {
      var c = it.content;
      var on = (willBet.indexOf(c) >= 0);
      var isKilled = (_klist.indexOf(c) >= 0);
      var cls = 'bt-chip' + (on ? ' on' : '') + (isKilled ? ' killed' : '');
      return '<button type="button" class="' + cls + '" disabled' +
        ' title="' + esc(c + (it.odds ? (' 赔率 ' + it.odds) : '') + '（由算法自动决定）') + '">' +
        esc(c) + (it.odds ? ('<i>' + it.odds + '</i>') : '') +
        (isKilled ? '<em>杀</em>' : '') + '</button>';
    }).join('');
    var note = g.killed
      ? ('杀「' + esc(_klist.join(' + ')) + '」→ 下 ' + (willBet.length ? esc(willBet.join('/')) : '无'))
      : '算法暂时取不到杀值，可在算法大厅点刷新';
    /* 【mk122】自动模式 → 显示本轮实时选中的具体算法与指标 */
    var pk = g.picked || {};
    var liveTip = '';
    if (g.algoAuto && pk.algo) {
      var mt = (g.algoAuto.metric === 'hit')
        ? ('连中 ' + Number(pk.curLg || 0))
        : ('胜率 ' + Number(pk.awardRate20 != null && g.algoAuto.lookback === 20
            ? pk.awardRate20 : pk.awardRate || 0).toFixed(1) + '%');
      liveTip = '<p class="bt-live">' + IC.bolt + esc(g.algoAuto.label) +
        ' → 实时选中 <b>' + esc(pk.algoName || pk.algo) + '</b>（' + esc(mt) + '）</p>';
    }
    /* 【mk123】双下拉：模式（胜率最高/连胜最高/自定义）+ 参数（按需出现） */
    var _mp = _modePairHtml(g, g.key);
    var modeHtml = _mp[0], paramHtml = _mp[1];
    /* 【mk150】组卡改 rk 语言：左强调线 + 顶部一行（开关|组名|状态） + chips
       【任务化】每条任务有唯一 id（同一维度只能有一条），
       所有交互元素改用 data-tid=<id>，避免用 key 导致误操作。 */
    var _tid = esc(g.id || g.key);
    var _tname = esc(g.name || g.label);
    var _tst = g.state || {};
    /* 【任务化】每注金额：完全下沉到本板块，必填。
       不再有「跟随全局」概念，每个板块独立设置、互不影响。 */
    var _amtVal = (g.amount != null && Number(g.amount) > 0) ? Number(g.amount) : '';
    /* 【折叠】记住每个任务的展开/收起状态（localStorage，刷新后保持） */
    var _fold = false;
    try { _fold = localStorage.getItem('bt-fold:' + g.id) === '1'; } catch (e) {}
    return '<div class="bt-group rk-card' + (g.enabled ? ' on is-group' : '') +
        (_fold ? ' bt-folded' : '') + '" data-tid="' + _tid + '">' +
      '<div class="rk-card__top bt-gtop" data-bthead="' + _tid + '">' +
        /* 折叠三角：与伺机而动/追号卡同款 .ch-caret */
        '<button class="bt-caret-btn" type="button" data-btfold="' + _tid + '"' +
          ' title="展开/收起本板块" aria-expanded="' + (_fold ? 'false' : 'true') + '">' +
          '<span class="ch-caret"></span></button>' +
        '<button class="switch sm' + (g.enabled ? ' on' : '') + '" type="button" data-btg="' + _tid + '" role="switch" aria-checked="' + (g.enabled ? 'true' : 'false') + '" title="本任务开关：' + _tname + (g.enabled ? '（已开启）' : '（已关闭）') + '">' +
          '<span class="knob"></span></button>' +
        '<b class="bt-gname">' + _tname + '</b>' +
        '<span class="bt-gdim">' + esc(g.label) + '</span>' +
        '<span class="rk-kind' + (g.enabled ? ' is-on' : '') + '">' + (g.enabled ? '参与' : '停用') + '</span>' +
        '<span class="bt-gsp"></span>' +
        /* 收起时显示一行摘要，不展开也知道在跑什么 */
        '<span class="bt-gsum">' + (_amtVal ? (esc(String(_amtVal)) + ' 一注') : '') + '</span>' +
        '<button class="ch-mini bt-btn bt-btn--del" type="button" data-btdel="' + _tid + '" title="删除任务">✕</button>' +
      '</div>' +
      '<div class="bt-body">' +
      /* 【折叠必需】内层包装：grid-template-rows 0fr 只能压缩一个子元素，
         所以全部内容必须包在 .bt-body-in 里，否则收起时完全不生效。 */
      '<div class="bt-body-in">' +
      /* 【任务化】该板块自己的每注金额（必填） */
      '<div class="bt-amrow">' +
        '<span class="bt-amrow__k">每注</span>' +
        '<input class="bt-amrow__in" type="text" inputmode="decimal" data-btamt="' + _tid + '"' +
          ' value="' + (_amtVal ? esc(String(_amtVal)) : '') + '"' +
          ' placeholder="输入金额" title="本板块每注金额（可与其他板块不同）">' +
      '</div>' +
      /* 【任务化】该板块自己的倍投 + 单注上限。
         改成「每个字段独立一行、标签在左、输入框在右」的结构，
         避免两个小输入框挤在一行导致标签被截断（变成只有一个字）。 */
      (function () {
        var c = g.chase || {};
        var con = !!c.enabled;
        var dis = con ? '' : ' disabled';
        return '<div class="bt-chasebox">' +
          '<div class="bt-amrow">' +
            '<span class="bt-amrow__k">倍投</span>' +
            '<button class="switch sm' + (con ? ' on' : '') + '" type="button" data-btchase="' + _tid + '"' +
              ' role="switch" aria-checked="' + (con ? 'true' : 'false') + '"' +
              ' title="本板块倍投开关"><span class="knob"></span></button>' +
            '<span class="bt-chasehint">' + (con ? '连挂后按倍数递增' : '关闭：每期固定金额') + '</span>' +
          '</div>' +
          '<div class="bt-chaserow2"' + (con ? '' : ' hidden') + '>' +
            '<label class="bt-field">' +
              '<span class="bt-field__k">倍数</span>' +
              '<input class="bt-field__in" type="text" inputmode="decimal" data-btfactor="' + _tid + '"' +
                ' value="' + (con ? esc(String(c.factor || 2)) : '') + '"' +
                ' placeholder="2" title="如 2 表示每挂一期翻倍">' +
            '</label>' +
            '<label class="bt-field">' +
              '<span class="bt-field__k">最多升几档</span>' +
              '<input class="bt-field__in" type="text" inputmode="numeric" data-btmaxlv="' + _tid + '"' +
                ' value="' + (con ? esc(String(c.maxLevel || 0)) : '') + '"' +
                ' placeholder="5" title="最多升到第几档就停">' +
            '</label>' +
          '</div>' +
          '<div class="bt-amrow">' +
            '<span class="bt-amrow__k">单注上限</span>' +
            '<input class="bt-amrow__in" type="text" inputmode="decimal" data-btmaxstake="' + _tid + '"' +
              ' value="' + (Number(c.maxStake || 0) > 0 ? esc(String(c.maxStake)) : '') + '"' +
              ' placeholder="留空或 0 = 不限" title="该板块每注金额的封顶值">' +
          '</div>' +
        '</div>';
      })() +
      /* 【mk315】2.8伺机（只组合盘） */
      r28Block(g, _tid) +
      '<div class="bt-algo-row">' +
        '<select class="bt-algo bt-algo--mode" data-algomode="' + _tid + '" title="先选模式：胜率最高 / 连胜最高 / 自定义">' +
          modeHtml +
        '</select>' +
        (paramHtml
          ? ('<select class="bt-algo bt-algo--param" data-algoparam="' + _tid + '" title="选择参数">' + paramHtml + '</select>')
          : '') +
      '</div>' +
      '<div class="bt-chips">' + chips + '</div>' +
      '<p class="bt-note">' + note + '</p>' +
      liveTip +
      '<p class="bt-tstat">已投 ' + Number(_tst.bets || 0) + ' 期 · 盈亏 ' +
        ((Number(_tst.profit || 0) > 0) ? '+' : '') + Number(_tst.profit || 0).toFixed(2) +
        (Number(_tst.level || 0) > 0 ? (' · 第 ' + Number(_tst.level) + ' 档') : '') +
      '</p>' +
      '</div>' +   /* /.bt-body-in */
      '</div>' +   /* /.bt-body（折叠时整块收起） */
    '</div>';
  }

  /* 【防闪】用新数据就地更新已有 DOM，不重建。
     只改「会变的东西」：开关态、金额、倍投参数、chips 高亮、杀值文案、统计行。
     输入框正在编辑时不覆盖它的值，避免打断用户输入。 */
  function btApplyQuiet (list) {
    var box = document.getElementById('bt-groups');
    if (!box) return;
    (list || []).forEach(function (g) {
      var el = box.querySelector('.bt-group[data-tid="' + g.id + '"]');
      if (!el) return;

      el.classList.toggle('on', !!g.enabled);
      el.classList.toggle('is-group', !!g.enabled);

      var sw = el.querySelector('[data-btg]');
      if (sw) {
        sw.classList.toggle('on', !!g.enabled);
        sw.setAttribute('aria-checked', g.enabled ? 'true' : 'false');
      }
      var kind = el.querySelector('.rk-kind');
      if (kind) {
        kind.textContent = g.enabled ? '\u53c2\u4e0e' : '\u505c\u7528';
        kind.classList.toggle('is-on', !!g.enabled);
      }

      var amt = el.querySelector('[data-btamt]');
      if (amt && document.activeElement !== amt) {
        amt.value = (g.amount != null && Number(g.amount) > 0) ? String(Number(g.amount)) : '';
      }

      var c = g.chase || {};
      var csw = el.querySelector('[data-btchase]');
      if (csw) {
        csw.classList.toggle('on', !!c.enabled);
        csw.setAttribute('aria-checked', c.enabled ? 'true' : 'false');
      }
      var hint = el.querySelector('.bt-chasehint');
      if (hint) hint.textContent = c.enabled ? '\u8fde\u6302\u540e\u6309\u500d\u6570\u9012\u589e' : '\u5173\u95ed\uff1a\u6bcf\u671f\u56fa\u5b9a\u91d1\u989d';
      var crow = el.querySelector('.bt-chaserow2');
      if (crow) {
        if (c.enabled) crow.removeAttribute('hidden');
        else crow.setAttribute('hidden', '');
      }
      var fEl = el.querySelector('[data-btfactor]');
      if (fEl && document.activeElement !== fEl) {
        fEl.value = c.enabled ? String(c.factor || 2) : '';
      }
      var lvEl = el.querySelector('[data-btmaxlv]');
      if (lvEl && document.activeElement !== lvEl) {
        lvEl.value = c.enabled ? String(c.maxLevel || 0) : '';
      }
      var msEl = el.querySelector('[data-btmaxstake]');
      if (msEl && document.activeElement !== msEl) {
        msEl.value = (Number(c.maxStake || 0) > 0) ? String(Number(c.maxStake)) : '';
      }
      /* 【mk316】2.8伺机：增量更新开关态 + 提示文字 + 输入行显隐。
         之前漏了这段 → 点开关后 push 成功但 paint 走增量分支，
         r28 区块不刷新，看起来像"点不动、没出现新东西"。 */
      var r28 = g.r28 || null;
      if (r28) {
        var rsw = el.querySelector('[data-btr28]');
        if (rsw) {
          rsw.classList.toggle('on', !!r28.enabled);
          rsw.setAttribute('aria-checked', r28.enabled ? 'true' : 'false');
        }
        /* 状态徽标 + 摘要 */
        var stEl = el.querySelector('.bt-r28__state');
        var metaEl = el.querySelector('.bt-r28__meta');
        var on28 = !!r28.enabled;
        var ph = (r28.phase === 'betting') ? '下注中' : '监听中';
        if (stEl) {
          stEl.textContent = ph;
          stEl.classList.toggle('is-bet', r28.phase === 'betting');
          if (on28) stEl.removeAttribute('hidden');
          else stEl.setAttribute('hidden', '');
        }
        if (metaEl) {
          if (!on28) {
            metaEl.textContent = '关闭：不做杂期伺机';
          } else if (r28.phase === 'betting') {
            metaEl.textContent = '已下 ' + Number(r28.bets || 0) + ' 期';
          } else {
            metaEl.textContent = '连开 ' + Number(r28.miscStreak || 0) + '/' + Number(r28.trigger || 3) + ' 杂';
          }
        }
        /* 连开次数输入行 */
        var rrow = el.querySelector('.bt-r28row');
        if (rrow) {
          if (on28) rrow.removeAttribute('hidden');
          else rrow.setAttribute('hidden', '');
        }
        var rtrig = el.querySelector('[data-btr28trig]');
        if (rtrig && document.activeElement !== rtrig) {
          rtrig.value = on28 ? String(r28.trigger || 3) : '';
        }
        /* 上期开奖：容器始终存在，按需显隐 + 填内容 */
        var rlast = el.querySelector('.bt-r28last');
        if (rlast) {
          if (on28 && r28.lastDraw) {
            rlast.removeAttribute('hidden');
            rlast.innerHTML = '<span class="bt-r28__last">上期 ' + esc(String(r28.lastDraw.sum)) + ' ' +
              (r28.lastDraw.isRefund ? esc(r28.lastDraw.why || '') : '杂') + '</span>';
          } else {
            rlast.setAttribute('hidden', '');
            rlast.innerHTML = '';
          }
        }
      }
      var willBet = g.willBet || [];
      var klist = String(g.killed || '').split('+').filter(function (x) { return x; });
      Array.prototype.forEach.call(el.querySelectorAll('.bt-chip'), function (chip) {
        var txt = (chip.textContent || '').replace(/\u6740$/, '').replace(/[0-9.]+$/, '').trim();
        chip.classList.toggle('on', willBet.indexOf(txt) >= 0);
        chip.classList.toggle('killed', klist.indexOf(txt) >= 0);
      });

      var note = el.querySelector('.bt-note');
      if (note) {
        if (g.killed) {
          note.textContent = '\u6740\u300c' + klist.join(' + ') + '\u300d\u2192 \u4e0b ' +
            (willBet.length ? willBet.join('/') : '\u65e0');
        } else {
          note.textContent = '\u7b97\u6cd5\u6682\u65f6\u53d6\u4e0d\u5230\u6740\u503c\uff0c\u53ef\u5728\u7b97\u6cd5\u5927\u5385\u70b9\u5237\u65b0';
        }
      }

      var stt = g.state || {};
      var stat = el.querySelector('.bt-tstat');
      if (stat) {
        var pf = Number(stt.profit || 0);
        stat.textContent = '\u5df2\u6295 ' + Number(stt.bets || 0) + ' \u671f \u00b7 \u76c8\u4e8f ' +
          (pf > 0 ? '+' : '') + pf.toFixed(2) +
          (Number(stt.level || 0) > 0 ? (' \u00b7 \u7b2c ' + Number(stt.level) + ' \u6863') : '');
      }
    });
  }


  function paint () {
    var d = BT.data;
    if (!d) return;
    var st = d.state || {};
    var on = !!d.enabled;

    var bp = document.getElementById('bt-brief');
    if (bp) bp.textContent = brief(d);
    applyFold();

    var tg = document.getElementById('bt-toggle');
    tg.classList.toggle('on', on);
    tg.setAttribute('aria-checked', on ? 'true' : 'false');
    document.getElementById('bt-sw-txt').textContent = on ? '下注中' : '关闭';
    tg.querySelector('.sw-txt').textContent = on ? '下注中' : '关闭';
    document.getElementById('bt-card').classList.toggle('ch-off', !on);

    /* 【防闪核心】列表只在「结构真的变了」时才重建：
       · 任务数量变化（新增/删除）
       · 任务顺序变化
       · 某个任务的维度（key）变了
       其余情况（改金额、改倍投、改算法、开关切换、状态刷新…）
       一律走 btApplyQuiet() 就地改文本/属性，不重建 DOM。
       这样输入框不会失焦、不会重播动画、视觉上完全不闪。 */
    var _newList = d.groups || [];
    var _oldList = BT._lastGroups || [];
    var _needRebuild = (_newList.length !== _oldList.length);
    if (!_needRebuild) {
      for (var _i = 0; _i < _newList.length; _i++) {
        if (String(_newList[_i].id) !== String(_oldList[_i] && _oldList[_i].id)) {
          _needRebuild = true;
          break;
        }
      }
    }
    if (_needRebuild) {
      document.getElementById('bt-groups').innerHTML = _newList.map(groupHtml).join('');
    } else {
      btApplyQuiet(_newList);
    }
    BT._lastGroups = _newList;

    /* 【任务化】倍投/单注上限已下沉到每个任务卡，这里不再操作全局控件 */

    /* 【任务化】底部全局统计条 / 本期注单 / 最近一期 / 提示文字 均已移除：
       这些信息现在都在每个任务卡内部各自展示，全局再放一份既重复又占地方。 */
  }

  /* ---------------- 请求 ---------------- */
  function pull (cb) {
    /* SWR：缓存直出 + 后台刷新 */
    SWR.fetch('/bet', {}, function (fresh) {
      if (fresh && fresh.ok && fresh.data) { BT.data = fresh.data; paint(); }
    }).then(function (res) {
      if (res && res.ok && res.data) {
        BT.data = res.data;
        if (!isOpen() && res.data.groups) {
          /* 折叠态也刷新摘要 */
        }
        paint();
      }
      if (cb) cb(res);
    });
  }
  /* 【mk273】busy 时不丢弃请求，改为排队最后一次。
     原来 `if (BT.busy) return;` 会把「切自定义算法」的请求直接丢掉，
     导致界面切了但后端没变，下次 pull() 又跳回胜率最高。 */
  var _btPending = null;
  function push (body, quiet) {
    if (BT.busy) {
      /* 排队：多次点击只保留最后一次，避免堆积 */
      _btPending = { body: body, quiet: quiet };
      return;
    }
    BT.busy = true;
    var sw = document.getElementById('bt-toggle');
    if (sw) sw.disabled = true;
    request('/bet', { method: 'POST', body: body, strict: true }).then(function (res) {
      BT.busy = false;
      if (sw) sw.disabled = false;
      if (res && res.ok) {
        if (res.data) { BT.data = res.data; paint(); }
        if (res.raw && res.raw.engineStarted) {
          toast('杀组算法已开启，引擎已自动启动');
          try { loadStats(); } catch (e) {}
        } else if (!quiet) toast((res.raw && res.raw.msg) || '已保存');
      } else {
        toast((res && res.error) || '保存失败');
        pull();
      }
      /* 处理排队的请求 */
      if (_btPending) {
        var _p = _btPending;
        _btPending = null;
        setTimeout(function () { push(_p.body, _p.quiet); }, 0);
      }
    })['catch'](function () {
      BT.busy = false;
      if (sw) sw.disabled = false;
      if (_btPending) {
        var _p2 = _btPending;
        _btPending = null;
        setTimeout(function () { push(_p2.body, _p2.quiet); }, 0);
      }
    });
  }

  /* ---------------- 事件 ---------------- */
  document.getElementById('bt-expand').onclick = function () {
    var open = !isOpen();
    try { localStorage.setItem(OPEN_KEY, open ? '1' : '0'); } catch (e) {}
    applyFold();
  };

  /* 【任务化】添加任务：先弹维度选择，让用户自己选要监控哪个盘口 */
  var btAddBtn = document.getElementById('bt-add');
  var btDimSel = document.getElementById('bt-dimsel');
  var btDimList = document.getElementById('bt-dimsel-list');

  function _btRenderDimSel () {
    if (!btDimList) return;
    var avail = (BT.data || {}).availableDims || [];
    if (!avail.length) {
      btDimList.innerHTML = '<div class="bt-dimsel__empty">所有盘口都已添加过了<br>' +
        '如需新增，请先删除一个不用的任务</div>';
      return;
    }
    btDimList.innerHTML = avail.map(function (x) {
      return '<button class="bt-dimsel__it" type="button" data-dimkey="' + esc(x.key) + '">' +
        esc(x.label) + '</button>';
    }).join('');
  }

  if (btAddBtn) btAddBtn.onclick = function () {
    if (!BT.data) return;
    var cur = (BT.data || {}).groups || [];
    if (cur.length >= ((BT.data || {}).maxTasks || 30)) {
      if (typeof toast === 'function') toast('任务数已达上限');
      return;
    }
    _btRenderDimSel();
    if (btDimSel) btDimSel.hidden = false;
    btAddBtn.hidden = true;
  };

  if (btDimSel) btDimSel.onclick = function (e) {
    var t = e.target;
    if (!t || !t.closest) return;
    if (t.closest('#bt-dimsel-cancel')) {
      btDimSel.hidden = true;
      if (btAddBtn) btAddBtn.hidden = false;
      return;
    }
    var it = t.closest('[data-dimkey]');
    if (it) {
      var k = it.getAttribute('data-dimkey');
      btDimSel.hidden = true;
      if (btAddBtn) btAddBtn.hidden = false;
      push({ action: 'add', key: k }, true);
    }
  };

  /* 【任务化】每个板块自己的每注金额（必填，不能为空） */
  var btGroupsBox = document.getElementById('bt-groups');
  if (btGroupsBox) btGroupsBox.addEventListener('change', function (e) {
    var s = e.target;
    if (!s || !s.getAttribute) return;
    var tid = s.getAttribute('data-btamt');
    if (!tid) return;
    var raw = String(s.value || '').trim();
    if (raw === '') {
      if (typeof toast === 'function') toast('请填写每注金额');
      pull();          /* 还原成原值 */
      return;
    }
    var v = parseFloat(raw);
    if (isNaN(v) || v <= 0) {
      if (typeof toast === 'function') toast('每注金额必须大于 0');
      pull();
      return;
    }
    push({ action: 'update', id: tid, amount: v }, true);
  });

  /* 【任务化】每个板块自己的倍投 / 单注上限 */
  if (btGroupsBox) btGroupsBox.addEventListener('change', function (e) {
    var s = e.target;
    if (!s || !s.getAttribute) return;
    var tid, val, body;
    /* 倍数 */
    tid = s.getAttribute('data-btfactor');
    if (tid) {
      var f = parseFloat(s.value);
      if (isNaN(f) || f < 1) { if (typeof toast === 'function') toast('倍数不能小于 1'); pull(); return; }
      push({ action: 'update', id: tid, chase: { factor: f } }, true);
      return;
    }
    /* 最多升几档 */
    tid = s.getAttribute('data-btmaxlv');
    if (tid) {
      var ml = parseInt(s.value, 10);
      if (isNaN(ml) || ml < 0) { if (typeof toast === 'function') toast('档位不能为负'); pull(); return; }
      push({ action: 'update', id: tid, chase: { maxLevel: ml } }, true);
      return;
    }
    /* 单注上限 */
    tid = s.getAttribute('data-btmaxstake');
    if (tid) {
      var raw2 = String(s.value || '').trim();
      var ms = raw2 === '' ? 0 : parseFloat(raw2);
      if (isNaN(ms) || ms < 0) { if (typeof toast === 'function') toast('单注上限无效'); pull(); return; }
      push({ action: 'update', id: tid, chase: { maxStake: ms } }, true);
      return;
    }
    /* 【mk315】2.8伺机 连开次数 */
    tid = s.getAttribute('data-btr28trig');
    if (tid) {
      var tv = parseInt(s.value, 10);
      if (isNaN(tv) || tv < 1) { if (typeof toast === 'function') toast('连开次数至少 1'); pull(); return; }
      push({ action: 'update', id: tid, r28: { trigger: tv } }, true);
      return;
    }
  });

  /* 倍投开关（点击，不是 change） */
  if (btGroupsBox) btGroupsBox.addEventListener('click', function (e) {
    var t = e.target;
    if (!t || !t.closest) return;

    /* 【折叠】优先处理折叠按钮，避免被其它分支吞掉 */
    var fb = t.closest('[data-btfold]');
    if (fb) {
      var fid = fb.getAttribute('data-btfold');
      var card = btGroupsBox.querySelector('.bt-group[data-tid="' + fid + '"]');
      if (!card) return;
      var willFold = !card.classList.contains('bt-folded');
      card.classList.toggle('bt-folded', willFold);
      fb.setAttribute('aria-expanded', willFold ? 'false' : 'true');
      try { localStorage.setItem('bt-fold:' + fid, willFold ? '1' : '0'); } catch (e2) {}
      return;
    }

    var sw = t.closest('[data-btchase]');
    if (sw) {
      var tid = sw.getAttribute('data-btchase');
      var g = ((BT.data || {}).groups || []).filter(function (x) { return x.id === tid; })[0];
      if (!g) return;
      var cur = !!(g.chase || {}).enabled;
      /* 即时反馈 */
      sw.classList.toggle('on', !cur);
      sw.setAttribute('aria-checked', (!cur) ? 'true' : 'false');
      push({ action: 'update', id: tid, chase: { enabled: !cur } }, true);
      return;
    }
    /* 【mk315】2.8伺机开关（组合盘任务内） */
    var r28sw = t.closest('[data-btr28]');
    if (r28sw) {
      var tid28 = r28sw.getAttribute('data-btr28');
      var g28 = ((BT.data || {}).groups || []).filter(function (x) { return x.id === tid28; })[0];
      if (!g28) return;
      var cur28 = !!((g28.r28 || {}).enabled);
      r28sw.classList.toggle('on', !cur28);
      r28sw.setAttribute('aria-checked', (!cur28) ? 'true' : 'false');
      push({ action: 'update', id: tid28, r28: { enabled: !cur28 } }, true);
      return;
    }
  });

  document.getElementById('bt-groups').onclick = async function (e) {
    /* 【任务化】每条任务用 id 标识。点击优先级：删除 → 开关。 */
    var t = e.target;
    if (!t || !t.closest) return;

    /* 删除任务（必须放在开关之前，否则会被开关分支吞掉） */
    var del = t.closest('button[data-btdel]');
    if (del) {
      var did = del.getAttribute('data-btdel');
      var dg = ((BT.data || {}).groups || []).filter(function (x) { return x.id === did; })[0];
      if (!dg) return;
      if (!await uiConfirm({ title: '删除任务',
        text: '删除任务「' + (dg.name || dg.label) + '」？\n已下的注仍会照常结算。',
        okText: '删除', danger: true })) return;
      push({ action: 'del', id: did }, true);
      return;
    }

    var sw = t.closest('button[data-btg]');
    if (!sw) return;
    var tid = sw.dataset.btg;
    var g = ((BT.data || {}).groups || []).filter(function (x) { return x.id === tid; })[0];
    if (!g) return;
    push({ action: 'update', id: tid, enabled: !g.enabled }, true);
  };
  document.getElementById('bt-groups').onchange = function (e) {
    var s = e.target;
    if (!s || !s.dataset) return;
    /* 【mk123】模式下拉：切换后立即本地重绘第二个下拉，不整个刷新 */
    var mk = s.dataset.algomode;
    if (mk) {
      var g = ((BT.data || {}).groups || []).filter(function (x) { return x.id === mk; })[0];
      if (g) {
        if (s.value === 'hit') {
          /* 连胜最高：无需参数，直接提交并隐掉第二个窗口 */
          _btLocalMode(g, 'hit', '');
          push({ action: 'update', id: mk, algoMode: 'hit', algoParam: '' }, true);
          return;
        }
        if (s.value === 'rate') {
          var ps = ((g.uiModes || []).filter(function (m) { return m.key === 'rate'; })[0] || {}).params || [];
          var pv = (ps[0] || {}).key || 'rate100';
          _btLocalMode(g, 'rate', pv);
          push({ action: 'update', id: mk, algoMode: 'rate', algoParam: pv }, true);
          return;
        }
        /* 自定义：出算法下拉，默认选第一个具体算法（非自动档） */
        var au = ((g.uiModes || []).filter(function (m) { return m.key === 'custom'; })[0] || {}).params || [];
        var av = (au[0] || {}).key || '';
        /* 【mk272】没收藏任何算法时：提示并回退到「胜率最高」。
           原来 av 为空仍调 _btLocalMode 把界面切到 custom 但不提交，
           pullAlgo() 拉回后端值（rate）→ 看起来像「自己跳回胜率」。 */
        if (!av) {
          toast('请先去「算法大厅」收藏一个算法，再选自定义算法');
          var _rps = ((g.uiModes || []).filter(function (m) { return m.key === 'rate'; })[0] || {}).params || [];
          var _rpv = (_rps[0] || {}).key || 'rate100';
          _btLocalMode(g, 'rate', _rpv);
          return;
        }
        _btLocalMode(g, 'custom', av);
        push({ action: 'update', id: mk, algoMode: 'custom', algoParam: av }, true);
        return;
      }
      return;
    }
    /* 【mk123】参数下拉：期数 / 具体算法 */
    var pk = s.dataset.algoparam;
    if (pk) {
      var g2 = ((BT.data || {}).groups || []).filter(function (x) { return x.id === pk; })[0] || {};
      var md = g2.algoMode || 'rate';
      _btLocalMode(g2, md, s.value);
      push({ action: 'update', id: pk, algoMode: md, algoParam: s.value }, true);
      return;
    }
    /* 兼容旧协议 */
    if (s.dataset.btalgo) {
      var body = { action: 'update', id: '' };
      body.id = s.dataset.btalgo; body.algo = s.value;
      push(body, true);
    }
  };

  /* 【mk123】本地即时切换：不整页重绘，只更新该组的 mode/param 并重置第二个下拉 DOM。
     用户选完模式马上就能看到第二个窗口变化（无需等回包）。 */
  function _btLocalMode (g, mode, param) {
    g.algoMode = mode;
    g.algoParam = param || '';
    /* 【mk317】修复：原来用 [data-g="..."] 选择，但任务卡上的属性是 data-tid，
       选择器永远匹配不到 → _btLocalMode 一进来就 return，
       表现就是「切到胜率最高，下面那个自定义算法的下拉框还在」。
       现在用 data-tid（与渲染处一致），并在 bt-groups 容器内查找，
       避免多个任务时命中错的那一张卡。 */
    var box = document.getElementById('bt-groups');
    var wrap = (box ? box.querySelector('.bt-group[data-tid="' + g.id + '"]') : null) ||
               document.querySelector('.bt-group[data-tid="' + g.id + '"]') ||
               document.querySelector('.bt-group[data-g="' + g.key + '"]');
    if (!wrap) return;
    var _mp2 = _modePairHtml(g, g.key);
    var sel = wrap.querySelector('select[data-algomode]');
    if (sel) sel.innerHTML = _mp2[0];
    var oldP = wrap.querySelector('select[data-algoparam]');
    if (oldP) oldP.parentNode.removeChild(oldP);
    if (_mp2[1]) {
      var psel = document.createElement('select');
      psel.className = 'bt-algo bt-algo--param';
      /* 【mk468 关键修复】这里必须用 g.id，不能用 g.key！
        线上 bug（用户：切换算法切换几次就弹「找不到该任务」）：
          这里原来写的是 setAttribute('data-algoparam', g.key)
          → 重绘出的第二个下拉框 data-algoparam = "combo"
          → onchange 里 var pk = s.dataset.algoparam 拿到 "combo"
          → push({ action:'update', id: 'combo', ... })
          → 后端 tasks[].id 是 "bt-combo"，严格相等匹配不上
          → 返回「找不到该任务」

        为什么"切几次才出现"：第一次切换时用的是页面渲染时的原 select
        （那个带的是正确 id），只有在 _btLocalMode 里
        重建出来的 select 才带错 key —— 所以第二、三次切才炸。
        与卡片根节点 data-tid 保持一致，统一用 g.id。
        */
      psel.setAttribute('data-algoparam', g.id || g.key);
      psel.title = '选择参数';
      psel.innerHTML = _mp2[1];
      if (sel && sel.parentNode) sel.parentNode.insertBefore(psel, sel.nextSibling);
    }
  }

  /* 【任务化】全局倍投 / 单注上限控件已移除，逻辑下沉到每个任务卡。
     这里只保留通用的数字输入净化函数，供其它模块复用。 */
  function cnFix (el2, dec) {
    var v = String(el2.value || '').replace(/[，、；;]/g, '').replace(/[^0-9.]/g, '');
    if (!dec) v = v.replace(/\./g, '');
    else { var parts = v.split('.'); v = parts.length > 1 ? parts[0] + '.' + parts.slice(1).join('') : v; }
    el2.value = v;
  }
  document.getElementById('bt-toggle').onclick = async function () {
    var want = !(BT.data && BT.data.enabled);
    if (!want) {
      if (!await uiConfirm({ title: '关闭杀组算法', text: '本期已下的注仍会照常结算。', okText: '关闭' })) return;
    }
    document.getElementById('bt-sw-txt').textContent = '保存中…';
    push({ enabled: want });
  };

  applyFold();
  pull();
  _BT_TIMER = setInterval(function () {
    if (!document.getElementById('bt-card')) { clearInterval(_BT_TIMER); _BT_TIMER = null; return; }
    if (!BT.busy) request('/bet').then(function (res) {
      if (res && res.ok && res.data) { BT.data = res.data; paint(); }
    });
  }, 15000);
}


/* ============================================================
   组件：投注时机（距开奖多少秒触发下发）
   ------------------------------------------------------------
   用户反馈「为什么必须倒计时才下？早下不是更好吗」。
   旧逻辑把下注时机压在封盘线附近（距开奖仅 30s），网络一慢
   或被 TG 限流就直接错过封盘。现在语义统一为「距开奖 N 秒触发」，
   调大 = 更早下，默认 150s（上期开奖后约 60 秒即下）。
   ============================================================ */
function renderStopWinLossCard (root, opts) {
  opts = opts || {};
  if (document.getElementById('swl-card')) return;
  /* 【mk78】止盈止损：累计净盈亏达到阈值 → 引擎自动停止投注。
     后端 engine_core.check_stop_conditions 早已实现判定（每 tick 检查），
     但此前没有任何前端入口 → 用户根本配不了。这里补上。
     止盈：profit >= spValue  → 停
     止损：profit <= -slValue → 停
     两个可独立开关。停止后引擎页会显示具体原因。 */
  var card = el(
    '<div class="card pc-card" id="swl-card">' +
      '<div class="card-hd"><h3>止盈止损</h3><span class="spacer"></span>' +
        '<span class="ch-brief" id="swl-brief">读取中…</span></div>' +
      '<div class="card-bd">' +
        /* —— 止盈 —— */
        '<div class="fg"><span>止盈</span>' +
          '<div class="seg seg-sm" id="swl-sp-seg">' +
            '<button type="button" class="seg-btn" data-v="0">关闭</button>' +
            '<button type="button" class="seg-btn" data-v="1">开启</button>' +
          '</div>' +
          '<span class="fg-sub" id="swl-sp-tip"></span>' +
        '</div>' +
        '<label class="fg" id="swl-sp-wrap" hidden><span>盈利达到</span>' +
          '<input id="swl-sp-val" type="text" inputmode="decimal" placeholder="例如 1000"></label>' +
        /* —— 止损 —— */
        '<div class="fg"><span>止损</span>' +
          '<div class="seg seg-sm" id="swl-sl-seg">' +
            '<button type="button" class="seg-btn" data-v="0">关闭</button>' +
            '<button type="button" class="seg-btn" data-v="1">开启</button>' +
          '</div>' +
          '<span class="fg-sub" id="swl-sl-tip"></span>' +
        '</div>' +
        '<label class="fg" id="swl-sl-wrap" hidden><span>亏损达到</span>' +
          '<input id="swl-sl-val" type="text" inputmode="decimal" placeholder="例如 500"></label>' +
        '<p class="hint" id="swl-hint">加载中…</p>' +
        '<div class="pc-actions">' +
          '<button class="btn primary" id="swl-save">保存</button>' +
        '</div>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);
  var SW = { sp: false, spv: '', sl: false, slv: '', busy: false };

  function paintSeg () {
    [['swl-sp-seg', SW.sp], ['swl-sl-seg', SW.sl]].forEach(function (pair) {
      var seg = document.getElementById(pair[0]);
      if (!seg) return;
      Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
        b.classList.toggle('active', (b.getAttribute('data-v') === '1') === !!pair[1]);
      });
    });
  }
  function paintFields () {
    ['sp', 'sl'].forEach(function (k) {
      var w = document.getElementById('swl-' + k + '-wrap');
      var on = (k === 'sp') ? SW.sp : SW.sl;
      if (w) { if (on) { w.removeAttribute('hidden'); } else { w.setAttribute('hidden', ''); } }
      var inp = document.getElementById('swl-' + k + '-val');
      if (inp && on) inp.value = (k === 'sp') ? SW.spv : SW.slv;
    });
  }
  function paintTip () {
    var t1 = document.getElementById('swl-sp-tip');
    if (t1) t1.textContent = SW.sp ? '赚够自动停止' : '关闭：不因盈利停止';
    var t2 = document.getElementById('swl-sl-tip');
    if (t2) t2.textContent = SW.sl ? '亏够自动停止' : '关闭：不因亏损停止';
  }
  function paintHint (msg, kind) {
    var h = document.getElementById('swl-hint');
    var brief = document.getElementById('swl-brief');
    var bits = [];
    if (SW.sp) bits.push('止盈 ' + (SW.spv || '—'));
    if (SW.sl) bits.push('止损 ' + (SW.slv || '—'));
    if (brief) brief.textContent = bits.length ? bits.join(' / ') : '已关闭';
    if (!h) return;
    if (msg) { h.textContent = msg; h.style.color = (kind === 'err' ? '#f87171' : '#34d399'); return; }
    h.style.color = '';
    if (!SW.sp && !SW.sl) {
      h.textContent = '当前：不自动停止，引擎会一直跑到你手动停止或余额不足。';
      return;
    }
    var segs = [];
    if (SW.sp) segs.push('累计盈利达到 ' + SW.spv + ' 时停止');
    if (SW.sl) segs.push('累计亏损达到 ' + SW.slv + ' 时停止');
    h.textContent = '当前：' + segs.join('；') + '。按「本轮」累计净盈亏计算（引擎每次启动重新计数）。';
  }
  function paintAll () { paintSeg(); paintFields(); paintTip(); paintHint(); }

  [['swl-sp-seg', 'sp'], ['swl-sl-seg', 'sl']].forEach(function (pair) {
    var seg = document.getElementById(pair[0]);
    if (!seg) return;
    Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
      b.onclick = function () {
        SW[pair[1]] = (b.getAttribute('data-v') === '1');
        paintAll();
      };
    });
  });
  ['sp', 'sl'].forEach(function (k) {
    var inp = document.getElementById('swl-' + k + '-val');
    if (!inp) return;
    inp.oninput = function () {
      if (k === 'sp') SW.spv = this.value; else SW.slv = this.value;
      paintHint();
    };
  });
  function load () {
    request('/settings/stopwinloss').then(function (res) {
      if (!res || !res.ok || !res.data) { paintHint('读取失败，请稍后重试', 'err'); return; }
      var d = res.data;
      SW.sp = !!d.spEnabled;
      SW.sl = !!d.slEnabled;
      SW.spv = (Number(d.spValue || 0) > 0) ? String(Number(d.spValue)) : '';
      SW.slv = (Number(d.slValue || 0) > 0) ? String(Number(d.slValue)) : '';
      paintAll();
    });
  }
  document.getElementById('swl-save').onclick = function () {
    if (SW.busy) return;
    var body = { spEnabled: SW.sp, slEnabled: SW.sl };
    if (SW.sp) {
      var a = parseFloat(document.getElementById('swl-sp-val').value);
      if (isNaN(a) || a <= 0) { paintHint('请填写有效的止盈金额（大于 0）', 'err'); return; }
      body.spValue = a;
    }
    if (SW.sl) {
      var b = parseFloat(document.getElementById('swl-sl-val').value);
      if (isNaN(b) || b <= 0) { paintHint('请填写有效的止损金额（大于 0）', 'err'); return; }
      body.slValue = b;
    }
    SW.busy = true;
    request('/settings/stopwinloss', { method: 'POST', strict: true, body: body }).then(function (res) {
      SW.busy = false;
      if (!res || !res.ok) { paintHint((res && res.error) || '保存失败', 'err'); return; }
      var d = (res.data) || {};
      SW.sp = !!d.spEnabled; SW.sl = !!d.slEnabled;
      SW.spv = (Number(d.spValue || 0) > 0) ? String(Number(d.spValue)) : '';
      SW.slv = (Number(d.slValue || 0) > 0) ? String(Number(d.slValue)) : '';
      paintAll();
      paintHint('已保存，下次判定起生效');
      if (typeof toast === 'function') toast('止盈止损已保存');
    });
  };
  load();
}
function renderAutoDelCard (root, opts) {
  opts = opts || {};
  if (document.getElementById('ad-card')) return;
  /* 【mk77】消息自毁：发单成功后 N 秒自动撤回。
     目的：减少投注群内留痕，降低新账号（权重低）被风控/封号的风险。
     后端 mk72 早已实现 autoDelMin/autoDelMax + schedule_self_destruct，
     但此前没有任何前端入口 → 功能一直是死的。这里补上开关。
     默认 3 秒（用户指定），可选 3/5/10/20。关闭时不发送自毁指令。 */
  var plain = opts.plain !== false;
  var card = el(
    '<div class="card pc-card" id="ad-card">' +
      '<div class="card-hd"><h3>消息自毁</h3><span class="spacer"></span>' +
        '<span class="ch-brief" id="ad-brief">读取中…</span></div>' +
      '<div class="card-bd" id="ad-body">' +
        '<div class="fg"><span>自毁</span>' +
          '<div class="seg seg-sm" id="ad-seg">' +
            '<button type="button" class="seg-btn" data-v="0">关闭</button>' +
            '<button type="button" class="seg-btn" data-v="1">开启</button>' +
          '</div>' +
          '<span class="fg-sub" id="ad-tip"></span>' +
        '</div>' +
        '<label class="fg" id="ad-sec-wrap" hidden><span>销毁延时（秒）</span>' +
          '<input id="ad-sec" type="text" inputmode="numeric" placeholder="3"></label>' +
        '<div class="tm-quick" id="ad-quick"></div>' +
        '<p class="hint" id="ad-hint">加载中…</p>' +
        '<div class="pc-actions">' +
          '<button class="btn primary" id="ad-save">保存</button>' +
        '</div>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);
  var AD = { on: false, sec: 3, min: 3, max: 20, busy: false };
  var QUICK = [
    { v: 3,  t: '3s 推荐' },
    { v: 5,  t: '5s' },
    { v: 10, t: '10s' },
    { v: 20, t: '20s' }
  ];
  function paintTip () {
    var t = document.getElementById('ad-tip');
    if (t) t.textContent = AD.on ? '发单后自动撤回该条消息' : '关闭：消息保留在群里';
  }
  function paintFields () {
    var w = document.getElementById('ad-sec-wrap');
    if (w) { if (AD.on) { w.removeAttribute('hidden'); } else { w.setAttribute('hidden', ''); } }
    var s = document.getElementById('ad-sec');
    if (s && AD.on) s.value = AD.sec;
  }
  function paintSeg () {
    var seg = document.getElementById('ad-seg');
    if (!seg) return;
    Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
      b.classList.toggle('active', (b.getAttribute('data-v') === '1') === !!AD.on);
    });
  }
  function paintQuick () {
    var box = document.getElementById('ad-quick');
    if (!box) return;
    if (!AD.on) { box.innerHTML = ''; return; }
    box.innerHTML = QUICK.map(function (q) {
      var on = (Number(q.v) === Number(AD.sec));
      return '<button type="button" class="tm-chip' + (on ? ' on' : '') +
             '" data-v="' + q.v + '" aria-pressed="' + on + '">' + q.t + '</button>';
    }).join('');
    Array.prototype.forEach.call(box.querySelectorAll('.tm-chip'), function (b) {
      b.onclick = function () {
        AD.sec = Number(b.getAttribute('data-v'));
        document.getElementById('ad-sec').value = AD.sec;
        paintQuick(); paintHint();
      };
    });
  }
  function paintHint (msg, kind) {
    var h = document.getElementById('ad-hint');
    var brief = document.getElementById('ad-brief');
    if (brief) brief.textContent = AD.on ? ('发单 ' + AD.sec + 's 后自毁') : '已关闭';
    if (!h) return;
    if (msg) {
      h.textContent = msg;
      h.style.color = (kind === 'err' ? '#f87171' : '#34d399');
      return;
    }
    h.style.color = '';
    h.textContent = AD.on
      ? ('当前：每期投注消息发出后约 ' + AD.sec + ' 秒自动撤回。'
         + '撤回可减少群内留痕，新账号权重低时更不易被风控。')
      : '当前：消息发出后不做处理（保留在群内）。开启后建议 3 秒。';
  }
  function paintAll () { paintSeg(); paintFields(); paintQuick(); paintTip(); paintHint(); }

  var seg = document.getElementById('ad-seg');
  if (seg) {
    Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
      b.onclick = function () {
        AD.on = (b.getAttribute('data-v') === '1');
        paintAll();
      };
    });
  }
  var secEl = document.getElementById('ad-sec');
  if (secEl) {
    secEl.oninput = function () {
      var v = parseInt(this.value, 10);
      if (!isNaN(v)) { AD.sec = v; paintQuick(); paintHint(); }
    };
  }
  function load () {
    request('/settings/autodel').then(function (res) {
      if (!res || !res.ok || !res.data) { paintHint('读取失败，请稍后重试', 'err'); return; }
      var d = res.data;
      AD.on = !!d.enabled;
      AD.min = Number(d.min || 3);
      AD.max = Number(d.max || 20);
      AD.sec = Number(d.autoDelMax || d.autoDelMin || 3) || 3;
      paintAll();
    });
  }
  document.getElementById('ad-save').onclick = function () {
    if (AD.busy) return;
    var body = { enabled: AD.on };
    if (AD.on) {
      var v = parseInt(document.getElementById('ad-sec').value, 10);
      if (isNaN(v) || v < 3 || v > 20) { paintHint('请输入 3~20 之间的秒数', 'err'); return; }
      body.sec = v;
      AD.sec = v;
    }
    AD.busy = true;
    request('/settings/autodel', { method: 'POST', strict: true, body: body }).then(function (res) {
      AD.busy = false;
      if (!res || !res.ok) { paintHint((res && res.error) || '保存失败', 'err'); return; }
      paintAll();
      paintHint('已保存，下期起生效');
      if (typeof toast === 'function') toast(AD.on ? ('消息自毁已开启（' + AD.sec + ' 秒）') : '消息自毁已关闭');
    });
  };
  load();
}
function renderTimingCard (root, opts) {
  opts = opts || {};
  if (document.getElementById('tm-card')) return;
  /* 【mk75】从「引擎页」迁到「投注配置页」：
       引擎页是「开关/状态」的地方，投注时机是「配置项」，
       放投注配置页更符合心智；且投注配置页原本就是空壳（“更新优化中”）。
       opts.plain=true 时不带折叠（配置页直接铺开）。 */
  var plain = !!opts.plain;
  var card = el(
    '<div class="card pc-card' + (plain ? '' : ' mt') + '" id="tm-card"' + (plain ? '' : ' data-fold="1"') + '>' +
      (plain
        ? '<div class="card-hd"><h3>投注时机</h3><span class="spacer"></span>' +
            '<span class="ch-brief" id="tm-brief">读取中…</span></div>'
        : '<div class="card-hd ch-hd">' +
            '<button class="ch-fold-btn" id="tm-expand" type="button" aria-expanded="false">' +
              '<span class="ch-caret" aria-hidden="true"></span>' +
              '<h3>投注时机</h3>' +
            '</button>' +
            '<span class="ch-brief" id="tm-brief">读取中…</span>' +
          '</div>') +
      '<div class="card-bd" id="tm-body">' +
        '<label class="fg"><span>距开奖提前（秒）</span>' +
          '<input id="tm-sec" type="text" inputmode="numeric" placeholder="150"></label>' +
        '<div class="tm-quick" id="tm-quick"></div>' +
        '<p class="hint" id="tm-hint">加载中…</p>' +
        '<div class="pc-actions">' +
          '<button class="btn primary" id="tm-save">保存</button>' +
        '</div>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);

  var TM = { cur: 150, min: 5, max: 195, busy: false };
  var QUICK = [
    { v: 180, t: '180s 最早' },
    { v: 150, t: '150s 推荐' },
    { v: 120, t: '120s' },
    { v: 60,  t: '60s 较晚' }
  ];

  function paintQuick () {
    var box = document.getElementById('tm-quick');
    if (!box) return;
    box.innerHTML = QUICK.map(function (q) {
      var on = (Number(q.v) === Number(TM.cur));
      return '<button type="button" class="tm-chip' + (on ? ' on' : '') +
             '" data-v="' + q.v + '" aria-pressed="' + on + '">' + q.t + '</button>';
    }).join('');
    Array.prototype.forEach.call(box.querySelectorAll('.tm-chip'), function (b) {
      b.onclick = function () {
        document.getElementById('tm-sec').value = b.getAttribute('data-v');
        TM.cur = Number(b.getAttribute('data-v'));
        paintQuick();
        paintHint();
      };
    });
  }

  function paintHint (msg, kind) {
    var h = document.getElementById('tm-hint');
    var brief = document.getElementById('tm-brief');
    if (brief) brief.textContent = '距开奖 ' + TM.cur + 's 下发';
    if (!h) return;
    if (msg) {
      h.textContent = msg;
      h.style.color = (kind === 'err' ? '#f87171' : '#34d399');
      return;
    }
    h.style.color = '';
    var after = 210 - Number(TM.cur);
    h.textContent = '当前：距下期开奖还剩 ' + TM.cur +
      ' 秒时下发（约等于上期开奖后 ' + after + ' 秒）。' +
      '调大 = 下得更早，留更多时间给多群发送和限流重试。';
  }

  function load () {
    request('/settings/timing').then(function (res) {
      if (!res || !res.ok || !res.data) {
        paintHint('读取失败，请稍后重试', 'err');
        return;
      }
      TM.cur = Number(res.data.preBetSec || 150);
      TM.min = Number(res.data.min || 5);
      TM.max = Number(res.data.max || 195);
      document.getElementById('tm-sec').value = TM.cur;
      paintQuick();
      paintHint();
    });
  }

  var _tmExp = document.getElementById('tm-expand');
  if (_tmExp) {
    _tmExp.onclick = function () {
      var b = document.getElementById('tm-body');
      var willOpen = b.hasAttribute('hidden');
      if (willOpen) { b.removeAttribute('hidden'); } else { b.setAttribute('hidden', ''); }
      this.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
    };
  }
  document.getElementById('tm-sec').oninput = function () {
    var v = parseInt(this.value, 10);
    if (!isNaN(v)) { TM.cur = v; paintQuick(); paintHint(); }
  };
  document.getElementById('tm-save').onclick = function () {
    if (TM.busy) return;
    var v = parseInt(document.getElementById('tm-sec').value, 10);
    if (isNaN(v) || v < TM.min || v > TM.max) {
      paintHint('请输入 ' + TM.min + '~' + TM.max + ' 之间的秒数', 'err');
      return;
    }
    TM.busy = true;
    request('/settings/timing', { method: 'POST', strict: true, body: { preBetSec: v } }).then(function (res) {
      TM.busy = false;
      if (!res || !res.ok) {
        paintHint((res && res.error) || '保存失败', 'err');
        return;
      }
      TM.cur = v;
      paintQuick();
      paintHint('已保存，下期起生效');
      if (typeof toast === 'function') toast('投注时机已保存');
    });
  };

  load();
}

/* ============================================================
   长龙捕手卡片（引擎页，位于「跟投模式」下方）
   逻辑与历史页「长龙预测」同源：找出同一形态连续开出的龙，
   龙长达到阈值就顺势押这条龙继续。
   后端 dragon_store.py：/api/dragon（配置）、/api/dragon/scan（只读龙势）
   ============================================================ */
function renderDragonCard (root) {
  if (document.getElementById('drg-card')) return;
  if (window._DRG_TIMER) { clearInterval(window._DRG_TIMER); window._DRG_TIMER = null; }
  var card = el(
    '<div class="card mt nx-chcard" id="drg-card" data-fold="1">' +
      '<div class="card-hd ch-hd">' +
        '<button class="ch-fold-btn" id="drg-expand" type="button" aria-expanded="false">' +
          '<span class="ch-caret" aria-hidden="true"></span>' +
          '<h3>长龙捕手</h3>' +
        '</button>' +
        '<span class="ch-brief" id="drg-brief">读取中…</span>' +
        '<div class="mode-sw">' +
          '<span class="mode-sw-txt" id="drg-sw-txt">关闭</span>' +
          '<button class="switch" id="drg-toggle" role="switch" aria-checked="false" title="长龙捕手开关">' +
            '<span class="knob"></span>' +
          '</button>' +
        '</div>' +
      '</div>' +
      '<div class="card-bd" id="drg-body">' +
        '<p class="drg-lead" id="drg-lead">按启用的形态与阈值自动捕捉，成型的龙才出手。</p>' +
        /* 【mk419】追什么龙：五个维度多选（大小/单双/组合/龙虎/边中） */
        '<div class="drg-dims" id="drg-dims"></div>' +
        '<div class="nx-rows">' +
          '<label class="nx-row"><span class="nx-row__k">金额</span>' +
            '<input class="nx-row__in" id="drg-amt" type="text" inputmode="decimal" placeholder="如 100"></label>' +
          /* 【mk417】四种形态：各自开关 + 阈值（取代原来的单一「最低追几龙」） */
        '</div>' +
        '<div class="drg-pats" id="drg-pats"></div>' +
        '<div class="nx-rows">' +
          '<div class="nx-row"><span class="nx-row__k">反倍投</span>' +
            '<div class="nx-row__ctl">' +
              '<div class="seg seg-sm nx-seg" id="drg-chase-seg">' +
                '<button type="button" class="seg-btn" data-v="0">关闭</button>' +
                '<button type="button" class="seg-btn" data-v="1">开启</button>' +
              '</div>' +
              '<span class="fg-sub" id="drg-chase-tip"></span>' +
            '</div>' +
          '</div>' +
          '<label class="nx-row" data-chase-field hidden><span class="nx-row__k">连胜倍数</span>' +
            '<input class="nx-row__in" id="drg-factor" type="text" inputmode="decimal" placeholder="2">' +
            '<span class="fg-sub" id="drg-rev-tip">赢一次 × 倍数，输一次回到基础注</span></label>' +
          '<label class="nx-row" data-chase-field hidden><span class="nx-row__k">最多连乘几档</span>' +
            '<input class="nx-row__in" id="drg-maxlv" type="text" inputmode="numeric" placeholder="5"></label>' +
          '<label class="nx-row" data-chase-field hidden><span class="nx-row__k">单注上限</span>' +
            '<input class="nx-row__in" id="drg-maxstake" type="text" inputmode="decimal" placeholder="0=不限"></label>' +
        '</div>' +
        '<div class="drg-stat" id="drg-stat"></div>' +
        '<p class="hint" id="drg-hint">加载中…</p>' +
        /* 【mk418】「刷新龙势」按钮已删除：龙势列表没了，这个按钮也就没意义了 */
        '<div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap">' +
          '<button class="btn primary" id="drg-save">保存</button>' +
        '</div>' +
      '</div>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);

  /* 【mk148】大简化：任何龙都追 + 只填金额 + 反倍投 */
  var DRG = {
    on: false,
    betAmount: 100,
    minLen: 2,
    chase: { enabled: false, factor: 2, maxLevel: 5, maxStake: 0, model: 'reverse' },
    data: null, busy: false
  };

  /* 折叠：与其它卡片同一套 data-fold/ch-fold 契约 */
  var DRG_OPEN_KEY = 'n28-drg-open';
  function drgIsOpen () {
    try { return localStorage.getItem(DRG_OPEN_KEY) === '1'; } catch (e) { return false; }
  }
  function drgApplyFold () {
    var open = drgIsOpen();
    var c = document.getElementById('drg-card');
    if (c) c.classList.toggle('ch-fold', !open);
    var eb = document.getElementById('drg-expand');
    if (eb) {
      eb.setAttribute('aria-expanded', open ? 'true' : 'false');
      eb.title = open ? '收起设置' : '展开设置';
    }
    var bp = document.getElementById('drg-brief');
    if (bp) bp.hidden = open;
  }

  function segHtml (id, opts, cur) {
    return (opts || []).map(function (o) {
      return '<button type="button" class="seg-btn' + (o.v === cur ? ' active' : '') +
        '" data-v="' + esc(o.v) + '">' + esc(o.label) + '</button>';
    }).join('');
  }

  /* 【mk148】只剩「反倍投」一个分段开关 */
  function paintSegs () {
    var cs = document.getElementById('drg-chase-seg');
    if (cs) {
      Array.prototype.forEach.call(cs.querySelectorAll('.seg-btn'), function (b) {
        b.classList.toggle('active', (b.getAttribute('data-v') === '1') === !!DRG.chase.enabled);
      });
    }
    var tip = document.getElementById('drg-chase-tip');
    if (tip) {
      tip.textContent = DRG.chase.enabled
        ? ('连赢加注 ×' + DRG.chase.factor + '，输一次回基础注')
        : '关闭（固定注额）';
    }
    var cf = document.querySelectorAll('#drg-card [data-chase-field]');
    Array.prototype.forEach.call(cf, function (n) { n.hidden = !DRG.chase.enabled; });
  }

  function paintSwitch () {
    var sw = document.getElementById('drg-toggle');
    if (sw) {
      /* 【mk142】关键：必须切 on 类，滑块位移/配色全靠它。
         之前只设了 aria-checked 和文字 → 开关永远显示「关闭」 */
      sw.classList.toggle('on', !!DRG.on);
      sw.setAttribute('aria-checked', DRG.on ? 'true' : 'false');
      sw.disabled = false;
    }
    var t = document.getElementById('drg-sw-txt');
    if (t) t.textContent = DRG.on ? '运行中' : '关闭';
    var c = document.getElementById('drg-card');
    if (c) c.classList.toggle('ch-off', !DRG.on);
  }

  function paintStat (st) {
    var box = document.getElementById('drg-stat');
    if (!box) return;
    if (!st) { box.innerHTML = ''; return; }
    var pf = Number(st.profit || 0);
    box.innerHTML =
      '<div><span>下注</span><b class="num">' + (st.bets || 0) + '</b></div>' +
      '<div><span>命中</span><b class="num up">' + (st.hits || 0) + '</b></div>' +
      '<div><span>连挂</span><b class="num">' + (st.lose || 0) + '</b></div>' +
      '<div><span>盈亏</span><b class="num ' + (pf > 0 ? 'up' : (pf < 0 ? 'down' : '')) + '">' +
        pf.toFixed(2) + '</b></div>';
  }

  var DIM_NAME = { bs: '大小', oe: '单双', combo: '组合', lh: '龙虎', edge: '边中' };

/* 【mk419】追什么龙：五个维度多选。
     不选 = 一个都不追（不出手），全选 = 五个都追。
     注意：后端 _active_dims 里 dims 为空原本会「扫描全部」，
     那和全选就没区别了，用户没法表达「都不追」。这里前端强制至少要有选择，
     后端也改成空=不出手（见 dragon_store._active_dims）。 */
  function paintDims () {
    var box = document.getElementById('drg-dims');
    if (!box) return;
    var all = { bs: '大小龙', oe: '单双龙', combo: '组合龙', lh: '龙和虎', edge: '边中' };
    var cur = (DRG.dims && DRG.dims.length) ? DRG.dims : Object.keys(all);
    box.innerHTML = '<div class="drg-dims-t">追什么龙<span class="muted">勾选要参与捕捉的玩法（全不选则不出手）</span></div>' +
      '<div class="drg-dims-box">' +
      Object.keys(all).map(function (k) {
        var on = cur.indexOf(k) >= 0;
        return '<button type="button" class="drg-dim' + (on ? ' on' : '') + '" data-dim="' + k + '">' +
          esc(all[k]) + '</button>';
      }).join('') +
      '</div>';
  }

  function paintBrief () {
    var b = document.getElementById('drg-brief');
    if (!b) return;
    var d = DRG.data;
    var part = '任何龙 · 连开 ≥' + (DRG.minLen || 2) + ' 期即追';
    if (DRG.chase && DRG.chase.enabled) part += ' · 反倍投 ×' + DRG.chase.factor;
    if (d && d.betText) part += ' · ' + d.betText;
    else if (d && !d.betCount) part += ' · 暂无龙';
    b.textContent = part;
  }

  function paintHint (msg, kind) {
    var h = document.getElementById('drg-hint');
    if (!h) return;
    if (msg) { h.textContent = msg; h.style.color = (kind === 'err' ? '#f87171' : '#34d399'); return; }
    h.style.color = '';
    var d = DRG.data;
    if (!d) { h.textContent = '正在读取…'; return; }
    if (d.betCount) {
      h.textContent = (DRG.on ? '本期出手：' : '按当前配置本期会押：') + d.betText +
        '（共 ' + d.amountTotal + '）';
    } else if (d.notes && d.notes.length) {
      h.textContent = d.notes.join('；');
    } else {
      h.textContent = '当前没有达到阈值的龙，本期不出手。可下调「最小龙长」。';
    }
  }

  function fill (d) {
    if (!d) return;
    DRG.data = d;
    DRG.on = !!d.enabled;
    DRG.betAmount = Number(d.betAmount || 0);
    if (d.chase) DRG.chase = d.chase;
    if (!DRG.chase.model) DRG.chase.model = 'reverse';
    DRG.minLen = Number(d.minLen || 2);
    if (DRG.minLen < 2) DRG.minLen = 2;
    /* 【mk417】四种形态配置 */
    DRG.patterns = d.patterns || null;
    DRG.patternList = d.patternList || [];
    /* 【mk419】追什么龙（维度多选） */
    DRG.dims = (d.dims && d.dims.length) ? d.dims.slice() : ['bs', 'oe', 'combo', 'lh', 'edge'];
    var set = function (id, v) { var n = document.getElementById(id); if (n) n.value = v; };
    set('drg-amt', DRG.betAmount);
    set('drg-factor', DRG.chase.factor);
    set('drg-maxlv', DRG.chase.maxLevel);
    set('drg-maxstake', DRG.chase.maxStake);
    paintDims();
    paintPatterns();
    paintSegs(); paintSwitch(); paintStat(d.state || null);
    paintBrief(); paintHint();
  }

  /* 【mk417】四种形态配置区：每行一个开关 + 阈值输入 */
  function paintPatterns () {
    var box = document.getElementById('drg-pats');
    if (!box) return;
    var pats = DRG.patterns || {};
    var list = (DRG.patternList && DRG.patternList.length) ? DRG.patternList : [
      { key: 'loop', name: '循环连出', desc: '同内容连续 N 期开出' },
      { key: 'alt', name: '交替连出', desc: 'A B A B 循环' },
      { key: 'abb', name: 'ABB 循环', desc: 'A B B A B B 循环' },
      { key: 'odds', name: '赔率循环', desc: '多 token 大循环' }
    ];
    box.innerHTML = '<div class="drg-pats-t">捕捉形态<span class="muted">启用的形态在 count ≥ 阈值时才触发</span></div>' +
      list.map(function (p) {
        var cfg = pats[p.key] || { on: false, need: 2 };
        var on = !!cfg.on;
        return '<div class="drg-pat' + (on ? ' on' : '') + '" data-pat="' + esc(p.key) + '">' +
          '<div class="drg-pat-l">' +
            '<b>' + esc(p.name) + '</b>' +
            '<i>' + esc(p.desc) + '</i>' +
          '</div>' +
          '<input class="drg-pat-need inp" type="text" inputmode="numeric" ' +
            'data-patneed="' + esc(p.key) + '" value="' + esc(String(cfg.need || 2)) + '" ' +
            'placeholder="2">' +
          '<button class="switch drg-pat-sw' + (on ? ' on' : '') + '" type="button" ' +
            'role="switch" aria-checked="' + (on ? 'true' : 'false') + '" ' +
            'data-patsw="' + esc(p.key) + '" title="启用该形态">' +
            '<span class="knob"></span></button>' +
        '</div>';
      }).join('');
  }

  function load () {
    /* SWR：缓存直出 + 后台刷新 */
    SWR.fetch('/api/dragon', {}, function (fresh) {
      if (fresh && fresh.ok && fresh.data) fill(fresh.data);
    }).then(function (res) {
      if (!res || !res.ok || !res.data) { paintHint('读取失败，请稍后重试', 'err'); return; }
      fill(res.data);
    });
  }

  /* 分段选择器事件（事件委托，避免重绘后丢绑定） */
  card.addEventListener('click', function (ev) {
    /* 【mk419】维度多选按钮 */
    var pdim = ev.target && ev.target.closest ? ev.target.closest('[data-dim]') : null;
    if (pdim && card.contains(pdim)) {
      ev.preventDefault();
      var dk = pdim.getAttribute('data-dim');
      var on2 = !pdim.classList.contains('on');
      pdim.classList.toggle('on', on2);
      /* 同步进 DRG.dims，保存时直接取 */
      DRG.dims = DRG.dims || [];
      var idx = DRG.dims.indexOf(dk);
      if (on2 && idx < 0) DRG.dims.push(dk);
      if (!on2 && idx >= 0) DRG.dims.splice(idx, 1);
      return;
    }
    /* 【mk417】先处理形态开关 */
    var psw = ev.target && ev.target.closest ? ev.target.closest('[data-patsw]') : null;
    if (psw && card.contains(psw)) {
      ev.preventDefault();
      var on = !psw.classList.contains('on');
      psw.classList.toggle('on', on);
      psw.setAttribute('aria-checked', on ? 'true' : 'false');
      var row = psw.closest('.drg-pat');
      if (row) row.classList.toggle('on', on);
      return;
    }
    var b = ev.target && ev.target.closest ? ev.target.closest('.seg-btn') : null;
    if (!b || !card.contains(b)) return;
    var seg = b.parentNode;
    var v = b.getAttribute('data-v');
    if (!seg || !v) return;
    if (seg.id === 'drg-chase-seg') {
      DRG.chase.enabled = (v === '1');
    } else { return; }
    paintSegs(); paintBrief(); paintHint();
  });

  document.getElementById('drg-toggle').onclick = function () {
    if (DRG.busy) return;
    var willOn = !DRG.on;
    DRG.busy = true;
    var _sw = document.getElementById('drg-toggle');
    if (_sw) _sw.disabled = true;
    /* 【mk142】兜底：任何异常都不能让按钮永久变灰（用户看到的会是「点不动」） */
    var _g = setTimeout(function () {
      DRG.busy = false;
      var b = document.getElementById('drg-toggle');
      if (b) b.disabled = false;
    }, 20000);
    /* 写操作必须 strict：非 strict 时超时会被 mock 静默兜底成假成功 */
    request('/api/dragon', { method: 'POST', strict: true, body: { enabled: willOn } }).then(function (res) {
      clearTimeout(_g);
      DRG.busy = false;
      if (_sw) _sw.disabled = false;
      if (!res || !res.ok) {
        paintHint((res && res.error) || '切换失败，请重试', 'err');
        load();
        return;
      }
      if (res.data) fill(res.data);
      if (typeof toast === 'function') toast(willOn ? '长龙捕手已开启' : '长龙捕手已关闭');
    }).catch(function () {
      clearTimeout(_g);
      DRG.busy = false;
      if (_sw) _sw.disabled = false;
      paintHint('切换失败，请重试', 'err');
    });
  };

  /* 【mk419】收集勾选中的维度 */
  function collectDims () {
    var box = document.getElementById('drg-dims');
    if (!box) return [];
    var out = [];
    Array.prototype.forEach.call(box.querySelectorAll('[data-dim]'), function (b) {
      if (b.classList.contains('on')) out.push(b.getAttribute('data-dim'));
    });
    return out;
  }

  /* 【mk417】收集四种形态的开关与阈值 */
  function collectPatterns () {
    var out = {};
    var box = document.getElementById('drg-pats');
    if (!box) return out;
    Array.prototype.forEach.call(box.querySelectorAll('[data-pat]'), function (row) {
      var k = row.getAttribute('data-pat');
      var sw = row.querySelector('[data-patsw]');
      var inp = row.querySelector('[data-patneed]');
      var on = !!(sw && sw.classList.contains('on'));
      var need = parseInt(inp ? inp.value : '2', 10);
      if (isNaN(need) || need < 2) need = 2;
      if (need > 30) need = 30;
      if (k === 'abb') {
        /* ABB 以 3 为一组，向上取整到 3 的倍数 */
        need = Math.max(3, Math.ceil(need / 3) * 3);
        if (inp && String(need) !== inp.value) inp.value = String(need);
      }
      out[k] = { on: on, need: need };
    });
    return out;
  }

  document.getElementById('drg-save').onclick = function () {
    if (DRG.busy) return;
    function num (id, dflt) {
      var v = parseInt((document.getElementById(id) || {}).value, 10);
      return isNaN(v) ? dflt : v;
    }
    function flt (id, dflt) {
      var v = parseFloat((document.getElementById(id) || {}).value);
      return isNaN(v) ? dflt : v;
    }
    /* 【mk417】只提交金额 + 反倍投 + 四种形态；其余后端内置 */
    var _amt = flt('drg-amt', 100);
    var body = {
      betAmount: _amt,
      betCombo: Math.round(_amt * 0.5 * 100) / 100,
      patterns: collectPatterns(),
      /* 【mk419】追什么龙：只提交勾选中的维度 */
      dims: collectDims(),
      chase: {
        enabled: !!DRG.chase.enabled,
        factor: flt('drg-factor', 2),
        maxLevel: num('drg-maxlv', 5),
        maxStake: flt('drg-maxstake', 0),
        model: 'reverse'
      }
    };
    DRG.busy = true;
    request('/api/dragon', { method: 'POST', strict: true, body: body }).then(function (res) {
      DRG.busy = false;
      if (!res || !res.ok) { paintHint((res && res.error) || '保存失败', 'err'); return; }
      if (res.data) fill(res.data);
      paintHint('已保存', 'ok');
      if (typeof toast === 'function') toast('长龙捕手配置已保存');
    });
  };

  /* 【mk418】「刷新龙势」按钮已删除，对应事件一并移除 */
  document.getElementById('drg-expand').onclick = function () {
    var open = !drgIsOpen();
    try { localStorage.setItem(DRG_OPEN_KEY, open ? '1' : '0'); } catch (e) {}
    drgApplyFold();
  };

  /* 【mk149】最低追几龙：实时同步 */
  var _mlEl = document.getElementById('drg-minlen');
  if (_mlEl) _mlEl.oninput = function () {
    var v = parseInt(this.value, 10);
    if (!isNaN(v) && v >= 2) { DRG.minLen = v; paintBrief(); }
  };
  var _factorEl = document.getElementById('drg-factor');
  if (_factorEl) _factorEl.oninput = function () {
    var v = parseFloat(this.value);
    if (!isNaN(v) && v >= 1) { DRG.chase.factor = v; paintSegs(); }
  };

  drgApplyFold();
  load();
  if (window._DRG_TIMER) clearInterval(window._DRG_TIMER);
  window._DRG_TIMER = setInterval(function () {
    if (!document.getElementById('drg-card')) {
      if (window._DRG_TIMER) { clearInterval(window._DRG_TIMER); window._DRG_TIMER = null; }
      return;
    }
    if (document.hidden || DRG.busy) return;
    request('/api/dragon', { strict: true }).then(function (res) {
      if (res && res.ok && res.data) { DRG.data = res.data; paintStat(res.data.state || null); paintHint(); }
    });
  }, 30000);
}

function renderWaitCard (root) {
  if (document.getElementById('wt-card')) return;
  if (window._WT_TIMER) { clearInterval(window._WT_TIMER); window._WT_TIMER = null; }
  /* 伺机而动下注
     指定一个算法 → 它连挂 N 次 → 开始下注
     停止方式二选一：输一次就停 / 下满 N 注就停
     多任务并存，每条独立监控/下注/结算 */

  var card = el(
    '<div class="card mt nx-chcard" id="wt-card" data-fold="1">' +
      '<div class="card-hd ch-hd">' +
        '<button class="ch-fold-btn" id="wt-expand" type="button" aria-expanded="false">' +
          '<span class="ch-caret" aria-hidden="true"></span>' +
          '<h3>伺机而动</h3>' +
        '</button>' +
        '<span class="ch-brief" id="wt-brief"></span>' +
        '<div class="mode-sw">' +
          '<span class="mode-sw-txt" id="wt-sw-txt">关闭</span>' +
          '<button class="switch" id="wt-toggle" role="switch" aria-checked="false" title="伺机而动总开关">' +
            '<span class="knob"></span><span class="sw-txt">关闭</span>' +
          '</button>' +
        '</div>' +
      '</div>' +
      '<div class="card-bd" id="wt-body">' +
        '<div class="wt-list" id="wt-list"></div>' +
        '<button class="wt-add" id="wt-add" type="button">＋ 添加任务</button>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);

  var WT = { data: null, plays: [], busy: false, on: false, scrolling: false };
  var OPEN_KEY = 'n28-wt-open';
  var FOLD_KEY = 'n28-wt-fold3';

  /* ---- 折叠 ---- */
  function isOpen () {
    try { return localStorage.getItem(OPEN_KEY) === '1'; } catch (e) { return true; }
  }
  function applyFold () {
    var open = isOpen();
    var c = document.getElementById('wt-card');
    if (c) c.classList.toggle('ch-fold', !open);
    var eb = document.getElementById('wt-expand');
    if (eb) {
      eb.setAttribute('aria-expanded', open ? 'true' : 'false');
      eb.title = open ? '收起设置' : '展开设置';
    }
    var bp = document.getElementById('wt-brief');
    if (bp) bp.hidden = open;
  }
  function foldMap () {
    try {
      var v = JSON.parse(localStorage.getItem(FOLD_KEY) || '{}');
      return (v && typeof v === 'object') ? v : {};
    } catch (e) { return {}; }
  }
  function isFolded (id) { return !!foldMap()[id]; }
  function setFolded (id, on) {
    var m = foldMap();
    if (on) { m[id] = 1; } else { delete m[id]; }
    try { localStorage.setItem(FOLD_KEY, JSON.stringify(m)); } catch (e) {}
  }

  /* ---- 工具 ---- */
  function n (v, d) { var x = Number(v); return isFinite(x) ? x : (d || 0); }
  function wtMoney (v) {
    var x = n(v, 0);
    return (x === Math.floor(x)) ? String(x) : x.toFixed(2);
  }

  /* ---- 下拉选项 ---- */
  function posOpts (cur) {
    var gs = (WT.data && WT.data.positionGroups) || [];
    if (!gs.length) return '<option value="">加载中…</option>';
    return gs.map(function (g) {
      return '<optgroup label="' + esc(g.label) + '">' +
        (g.positions || []).map(function (p) {
          return '<option value="' + esc(p.key) + '"' +
            (p.key === cur ? ' selected' : '') + '>' + esc(p.label) + '</option>';
        }).join('') + '</optgroup>';
    }).join('');
  }
  function algoOpts (cur, own) {
    var ls = (own && own.length) ? own : ((WT.data && WT.data.algoOptions) || []);
    if (!ls.length) return '<option value="">加载中…</option>';
    return ls.map(function (o) {
      return '<option value="' + esc(o.key) + '"' +
        (o.key === cur ? ' selected' : '') + '>' + esc(o.label) + '</option>';
    }).join('');
  }

  /* ---- 单条任务 ---- */
  function playHtml (p) {
    var m = p.monitor || {};
    var st = p.state || {};
    var betting = (m.phase === 'betting');
    var folded = isFolded(p.id);
    var need = n(p.triggerLose, 1);
    var fail = n(m.failStreak, 0);
    var winS = n(m.winStreak, 0);
    var rb = n(st.roundBets, 0);
    var maxBets = n(p.maxBets, 1);
    var isMax = (p.stopMode === 'max_bets');

    /* 一句话状态（跟其他卡片的 ch-brief 同风格） */
    var line = betting
      ? (isMax
          ? ('下注中 · 本轮 ' + rb + '/' + maxBets + ' 注')
          : ('下注中 · 已连赢 ' + winS + ' 次'))
      : ('连挂 ' + fail + '/' + need + ' 次');

    /* 下注内容文案 */
    var willBet = p.willBet || [];
    var betTxt = willBet.length
      ? (willBet.slice(0, 6).join('/') + (willBet.length > 6 ? '…' : '') +
         ' · ' + willBet.length + '注 × ' + wtMoney(p.amount) + ' = ' + wtMoney(p.amountTotal))
      : '算法杀号暂不可用';

    var statBits = ['已投 ' + n(st.bets, 0) + ' 期'];
    var pf = n(st.profit, 0);
    statBits.push('盈亏 ' + (pf > 0 ? '+' : '') + wtMoney(pf));

    return '<div class="wt-item' + (p.enabled ? ' on' : '') +
        (folded ? ' folded' : '') + '" data-id="' + esc(p.id) + '">' +

      /* 标题行：与其它卡片的 ch-hd 完全一致的做法 */
      '<div class="wt-item__hd" data-head="' + esc(p.id) + '">' +
        '<button class="wt-caret-btn" data-fold="' + esc(p.id) + '" title="展开/收起">' +
          '<span class="ch-caret"></span></button>' +
        '<input class="wt-name" data-name="' + esc(p.id) + '" value="' + esc(p.name) + '"' +
          ' maxlength="20" title="改名字">' +
        '<span class="wt-badge' + (betting ? ' bet' : '') + '">' +
          (betting ? '下注中' : '监听中') + '</span>' +
        '<span class="wt-line">' + esc(line) + '</span>' +
        '<span class="spacer"></span>' +
        '<button class="ch-mini wt-btn" data-reset="' + esc(p.id) + '" title="复位到监听">↺</button>' +
        '<button class="ch-mini wt-btn wt-btn--del" data-del="' + esc(p.id) + '" title="删除">✕</button>' +
      '</div>' +

      /* 主体：全部用 nx-rows / nx-row，与自动追号卡一致。
         .wt-bd-in 这一层是折叠动画必需的包装：折叠靠 grid-template-rows
         0fr↔1fr 过渡，而这个技巧要求容器「只有一个子元素」，
         否则多出来的子元素会落在隐式行里、永远不折叠。 */
      '<div class="wt-item__bd">' +
        '<div class="wt-bd-in">' +
        '<div class="nx-rows">' +
          '<label class="nx-row"><span class="nx-row__k">监控位置</span>' +
            '<select class="nx-row__in" data-pos="' + esc(p.id) + '">' +
              posOpts(p.position) + '</select></label>' +
          '<label class="nx-row"><span class="nx-row__k">监控算法</span>' +
            '<select class="nx-row__in" data-algo="' + esc(p.id) + '">' +
              algoOpts(p.algo, p.algoOptions) + '</select></label>' +
          '<label class="nx-row"><span class="nx-row__k">连挂 N 次</span>' +
            '<input class="nx-row__in" data-n="' + esc(p.id) + '" type="text" inputmode="numeric"' +
              ' value="' + esc(p.triggerLose) + '"></label>' +
          '<label class="nx-row"><span class="nx-row__k">每注金额</span>' +
            '<input class="nx-row__in" data-amt="' + esc(p.id) + '" type="text" inputmode="decimal"' +
              ' value="' + esc(p.amount) + '"></label>' +
          /* 停止方式：开关样式（关=输一次就停 / 开=下满 N 注就停） */
          /* 【结构修复】这一行必须是 div 而不是 label。
           因为内部放的是 <button>（点击切换），而 <label> 的语义是
           「关联表单控件」—— 点击 label 会把点击转发给内部首个可交互元素，
           造成事件被二次处理甚至吞掉，表现为「按钮点不动」。
           其它行放的是 input/select，用 label 是对的；这一行不是。 */
          '<div class="nx-row"><span class="nx-row__k">输一次就停</span>' +
            '<div class="mode-sw wt-mode-sw">' +
              '<span class="mode-sw-txt">' + (isMax ? '下满 N 注停' : '输一次就停') + '</span>' +
              /* 【修复点不动的 bug】
                 原来这里有两个问题：
                 ① 缺 type="button" —— <button> 默认是 submit，在某些
                    容器/表单上下文里点击会被当作提交而丢事件。
                 ② 按钮外层是 <label> —— 点击 label 会「激活其内部第一个
                    可交互控件」，导致事件被 label 再转发一次；
                    Chrome 上表现为点了没反应或触发两次。
                 处理：补 type="button"，并在 data-mode 处理里对
                 按钮点击做 preventDefault + stopPropagation，切断 label 转发。 */
              '<button class="switch sm' + (isMax ? ' on' : '') + '" type="button" data-mode="' + esc(p.id) + '"' +
                ' role="switch" aria-checked="' + (isMax ? 'true' : 'false') + '"' +
                ' title="关闭：下注中输一次就停；开启：下满 N 注才停">' +
                '<span class="knob"></span></button>' +
            '</div></div>' +
          /* 开启后才有意义，默认隐藏 */
          '<label class="nx-row"' + (isMax ? '' : ' hidden') + '><span class="nx-row__k">最多下注</span>' +
            '<input class="nx-row__in" data-maxbets="' + esc(p.id) + '" type="text" inputmode="numeric"' +
              ' value="' + esc(p.maxBets) + '"></label>' +
        '</div>' +

        /* 预览 + 战绩：沿用 ch-meta 风格的一行灰字。
           注意：注释行末尾**不能**再有 + 号！
           上一版这里是 `/* ... *\/ +`，导致下一行的字符串被当成
           一元正号运算 Number('<div class="wt-meta">') → NaN，
           那个 NaN 被拼进 HTML 里，界面上就多出一行字面量 "NaN"。
           （这正是用户截图里 NaN 的来源） */
        '<div class="wt-meta">' +
          '<div class="wt-meta__row">' +
            '<span class="wt-meta__k">本期跟算法</span>' +
            '<b class="wt-meta__v">' + esc(betTxt) + '</b>' +
          '</div>' +
          (p.killed
            ? '<div class="wt-meta__row">' +
                '<span class="wt-meta__k">算法杀</span>' +
                '<b class="wt-meta__v wt-meta__v--kill">' + esc(p.killed) + '</b></div>'
            : '') +
          '<div class="wt-meta__row">' +
            '<span class="wt-meta__k">' + esc(statBits.join(' · ')) + '</span>' +
            '<span class="spacer"></span>' +
            (m.lastStopReason
              ? '<span class="wt-meta__stop">' + esc(m.lastStopReason) + '</span>'
              : '') +
          '</div>' +
        '</div>' +
        '</div>' +   /* /.wt-bd-in */
      '</div>' +
    '</div>';
  }

  /* ---- 渲染 ---- */
  function paint () {
    var d = WT.data || {};
    WT.on = !!d.enabled;
    WT.plays = d.plays || [];

    var sw = document.getElementById('wt-toggle');
    if (sw) {
      sw.classList.toggle('on', WT.on);
      sw.setAttribute('aria-checked', WT.on ? 'true' : 'false');
      var t = sw.querySelector('.sw-txt');
      if (t) t.textContent = WT.on ? '开启' : '关闭';
    }
    var st = document.getElementById('wt-sw-txt');
    if (st) st.textContent = WT.on ? '运行中' : '关闭';

    var brief = document.getElementById('wt-brief');
    if (brief) {
      var betN = WT.plays.filter(function (p) { return p.monitor && p.monitor.phase === 'betting'; }).length;
      var onN = WT.plays.filter(function (p) { return p.enabled; }).length;
      brief.textContent = WT.plays.length
        ? (onN + '/' + WT.plays.length + ' 启用' + (betN ? ' · ' + betN + ' 个下注中' : ''))
        : '未添加任务';
    }

    var box = document.getElementById('wt-list');
    if (box) {
      box.innerHTML = WT.plays.length
        ? WT.plays.map(playHtml).join('')
        : '<div class="wt-empty">还没有任务，点下面「＋ 添加任务」</div>';
      /* 任务条目滚入视口时从中心放大弹出（每个只播一次） */
      try {
        if (window.Reveal) Reveal.observe(box, '.wt-item', 'sm', 35);
      } catch (e) {}
    }
    var c = document.getElementById('wt-card');
    if (c) c.classList.toggle('ch-off', !WT.on);
  }

  /* ---- 网络 ---- */
  function load (quiet) {
    /* SWR：缓存直出 + 后台刷新 */
    SWR.fetch('/api/wait', {}, function (fresh) {
      if (fresh && fresh.ok && fresh.data && !quiet) {
        WT.data = fresh.data;
        if (typeof loadQuiet === 'function') { try { loadQuiet(); } catch (e) {} }
        else { paint(); }
      }
    }).then(function (res) {
      if (!res || !res.ok || !res.data) return;
      WT.data = res.data;
      paint();
    });
  }
  /* 轮询专用：只更新数据与少量文本，绝不重建 DOM。
     原实现每 15 秒 paint() 一次，innerHTML 全量替换会让所有卡片
     重新播一遍入场动画（肉眼就是滑动时「弹一下」），并且会丢失
     输入焦点、重置滚动位置。

     @param {boolean} force  true=用户主动操作触发，跳过「正在滑动」守卫。
       为什么需要：点开关本身就会触发 touchstart/touchend，
       于是 WT.scrolling 在 160ms 内都是 true。若此时被守卫拦住，
       loadQuiet 直接 return，界面就不会更新 ——
       表现为「点了开关，但最多下注行不出现」。
       轮询（被动）仍要守卫，避免打断用户手势；主动操作不该被拦。 */
  function loadQuiet (force) {
    /* 用户正在滑动时跳过本次刷新，避免任何 DOM 变动打断手势。
       但 force=true（用户刚点了东西）时不跳过。 */
    if (WT.scrolling && !force) return;
    request('/api/wait', { strict: true }).then(function (res) {
      if (!res || !res.ok || !res.data) return;
      applyQuiet(res);
    })['catch'](function () {});
  }

  /* 把「用已有数据做原地更新」抽出来，供两处复用：
     · loadQuiet：轮询后更新
     · push：保存成功后直接用 POST 返回的数据更新（不必再请求一次） */
  function applyQuiet (res) {
    var oldPlays = WT.plays || [];
    WT.data = res.data;
    WT.plays = res.data.plays || [];

    /* 数量变了才重建（新增/删除必须重建，否则 DOM 对不上） */
    if (oldPlays.length !== WT.plays.length) {
      paint();
      return;
    }

    /* 否则逐个原地更新文本，不动结构 */
    var box = document.getElementById('wt-list');
    if (!box) return;
    WT.plays.forEach(function (p) {
      var el = box.querySelector('.wt-item[data-id="' + p.id + '"]');
      if (!el) return;
      var m = p.monitor || {};
      var st = p.state || {};
      var betting = (m.phase === 'betting');
      var need = n(p.triggerLose, 1);
      var fail = n(m.failStreak, 0);
      var winS = n(m.winStreak, 0);
      var rb = n(st.roundBets, 0);
      var maxBets = n(p.maxBets, 1);
      var isMax = (p.stopMode === 'max_bets');

      /* 徽章 */
      var badge = el.querySelector('.wt-badge');
      if (badge) {
        badge.textContent = betting ? '下注中' : '监听中';
        badge.classList.toggle('bet', betting);
      }
      /* 一行状态 */
      var line = el.querySelector('.wt-line');
      if (line) {
        line.textContent = betting
          ? (isMax ? ('下注中 \u00b7 \u672c\u8f6e ' + rb + '/' + maxBets + ' \u6ce8')
                   : ('\u4e0b\u6ce8\u4e2d \u00b7 \u5df2\u8fde\u8d62 ' + winS + ' \u6b21'))
          : ('\u8fde\u6302 ' + fail + '/' + need + ' \u6b21');
      }
      /* 统计 */
      var meta = el.querySelector('.wt-meta');
      if (meta) {
        var rows = meta.querySelectorAll('.wt-meta__row');
        var last = rows[rows.length - 1];
        if (last) {
          var k = last.querySelector('.wt-meta__k');
          if (k) {
            k.textContent = '\u5df2\u6295 ' + n(st.bets, 0) + ' \u671f \u00b7 \u76c8\u4e8f ' +
              (n(st.profit, 0) > 0 ? '+' : '') + wtMoney(n(st.profit, 0));
          }
        }
        /* 【mk453 关键修复】「本期跟算法 / 算法杀」这两行也必须原地刷新。
           原实现只更新了最后一行的统计，把上面这两行漏了 ——
           而 push() 保存成功后走的就是 applyQuiet（不重建 DOM），
           于是：切了「监控位置」（比如 杀组合 → A球杀3码），
           位置下拉变了、后端 willBet 也变了，
           但预览那行还停留在旧的「大双/小单 · 2注」不动。
           —— 用户报的就是这个 bug。 */
        var wantBet = (p.willBet && p.willBet.length)
          ? (p.willBet.slice(0, 6).join('/') +
             (p.willBet.length > 6 ? '…' : '') +
             ' · ' + p.willBet.length + '注 × ' + wtMoney(p.amount) +
             ' = ' + wtMoney(p.amountTotal))
          : '算法杀号暂不可用';
        var betRow = meta.querySelector('.wt-meta__row');
        if (betRow) {
          var bv = betRow.querySelector('.wt-meta__v');
          if (bv && bv.textContent !== wantBet) bv.textContent = wantBet;
        }
        /* 「算法杀」行：有值显示、没值移除 */
        var killRow = meta.querySelector('.wt-meta__v--kill');
        if (p.killed) {
          if (killRow) {
            if (killRow.textContent !== String(p.killed)) {
              killRow.textContent = String(p.killed);
            }
          } else {
            /* 原来没有这一行（上一条是空的），补一行 */
            if (betRow && betRow.parentNode) {
              var kr = document.createElement('div');
              kr.className = 'wt-meta__row';
              var kk = document.createElement('span');
              kk.className = 'wt-meta__k';
              kk.textContent = '算法杀';
              var kv = document.createElement('b');
              kv.className = 'wt-meta__v wt-meta__v--kill';
              kv.textContent = String(p.killed);
              kr.appendChild(kk);
              kr.appendChild(kv);
              betRow.parentNode.insertBefore(kr, betRow.nextSibling);
            }
          }
        } else if (killRow && killRow.parentNode) {
          killRow.parentNode.removeChild(killRow.parentNode);
        }
      }
      /* 启用态 */
      el.classList.toggle('on', !!p.enabled);

      /* 【mk416】位置 / 算法两个下拉必须跟着数据走。
         原来这里只更新徽章、统计、开关，把这两个 select 完全漏了：
           · 切「监控位置」后，后端已经按新位置算好了新的可选算法
             （组杀和数字杀号是两套库），但前端下拉还是旧的选项，
             所以「监控算法」看起来纹丝不动 —— 用户说的就是这个 bug。
           · 反过来后端自动纠正了 algo（原算法在新位置不可用），
             前端也不会显示新值，界面和数据就脱节了。 */
      (function syncSelects () {
        var posSel = el.querySelector('select[data-pos]');
        if (posSel && p.position !== undefined && !posSel.dataset.busy) {
          if (posSel.value !== String(p.position)) posSel.value = String(p.position);
        }
        var algoSel = el.querySelector('select[data-algo]');
        if (algoSel && !algoSel.dataset.busy) {
          /* 算法选项列表可能变了（换位置后可用算法不同），整段重建 */
          var wantOpts = algoOpts(p.algo, p.algoOptions);
          if (algoSel.dataset.sig !== String(wantOpts).length + '|' + wantOpts) {
            algoSel.innerHTML = wantOpts;
            algoSel.dataset.sig = String(wantOpts).length + '|' + wantOpts;
          }
          if (p.algo !== undefined && algoSel.value !== String(p.algo)) {
            algoSel.value = String(p.algo);
          }
        }
      })();

      /* 停止方式开关必须同步（否则点了开关 UI 不更新） */
      var mSw = el.querySelector('[data-mode]');
      if (mSw) {
        mSw.classList.toggle('on', isMax);
        mSw.setAttribute('aria-checked', isMax ? 'true' : 'false');
        var swTxt = el.querySelector('.wt-mode-sw .mode-sw-txt');
        if (swTxt) swTxt.textContent = isMax ? '\u4e0b\u6ee1 N \u6ce8\u505c' : '\u8f93\u4e00\u6b21\u5c31\u505c';
        /* 「最多下注」行的显隐跟着模式走 */
        var maxInput = el.querySelector('[data-maxbets]');
        if (maxInput) {
          var maxRowEl = maxInput.closest('.nx-row');
          if (maxRowEl) {
            if (isMax) maxRowEl.removeAttribute('hidden');
            else maxRowEl.setAttribute('hidden', '');
          }
          if (document.activeElement !== maxInput) {
            maxInput.value = String(maxBets);
          }
        }
      }
    });

    /* 卡头摘要与开关 */
    var sw = document.getElementById('wt-toggle');
    if (sw) {
      WT.on = !!res.data.enabled;
      sw.classList.toggle('on', WT.on);
      sw.setAttribute('aria-checked', WT.on ? 'true' : 'false');
    }
    var brief = document.getElementById('wt-brief');
    if (brief) {
      var betN = WT.plays.filter(function (x) { return x.monitor && x.monitor.phase === 'betting'; }).length;
      var onN = WT.plays.filter(function (x) { return x.enabled; }).length;
      brief.textContent = WT.plays.length
        ? (onN + '/' + WT.plays.length + ' \u542f\u7528' + (betN ? ' \u00b7 ' + betN + ' \u4e2a\u4e0b\u6ce8\u4e2d' : ''))
        : '\u672a\u6dfb\u52a0\u4efb\u52a1';
    }
  }


  function push (body, cb, quiet) {
    if (WT.busy) return;
    WT.busy = true;
    request('/api/wait', { method: 'POST', strict: true, body: body }).then(function (res) {
      WT.busy = false;
      if (!res || !res.ok) {
        if (typeof toast === 'function') toast((res && res.error) || '操作失败');
        load(true);
        return;
      }
      /* 【修复「点一下闪一下」】
         原来成功后调 paint()，而 paint() 用 innerHTML 全量重建整个任务列表：
           · 所有卡片的 DOM 被销毁重建 → 入场动画重播一次 → 视觉上「闪一下」
           · 输入框焦点丢失、滚动位置重置
           · 展开/收起状态要重新套用
         现在改为按情况处理：
           · 任务数量变化（新增/删除）→ 必须重建，走 paint()
           · 数量不变（改开关/金额/模式）→ 走 loadQuiet()，只改文本不动结构 */
      var prevCount = (WT.plays || []).length;
      if (res.data) {
        WT.data = res.data;
        var nextCount = (res.data.plays || []).length;
        if (prevCount !== nextCount) {
          paint();                  /* 数量变了，结构必须重建 */
        } else {
          WT.plays = res.data.plays || [];
          /* force=true：这是用户主动操作的结果，必须立即反映到界面。
             不能因为刚才那一下点击触发了 touchstart（WT.scrolling=true）
             就被守卫拦掉，否则「最多下注」行不会跟着弹出。 */
          loadQuiet(true);
        }
      }
      if (res.raw && res.raw.engineStarted) {
        if (typeof toast === 'function') toast('伺机而动已开启，引擎已自动启动');
        try { loadStats(); } catch (e) {}
      } else if (!quiet) {
        if (typeof toast === 'function') toast((res.raw && res.raw.msg) || '已保存');
      }
      if (cb) cb(res);
    })['catch'](function () {
      WT.busy = false;
    });
  }

  /* ---- 事件 ---- */
  document.getElementById('wt-toggle').onclick = async function () {
    var want = !WT.on;
    if (!want && !await uiConfirm({ title: '关闭伺机而动', text: '本期已下的注仍会照常结算。', okText: '关闭' })) return;
    push({ enabled: want }, function () {
      if (typeof toast === 'function') toast(want ? '已开启' : '已关闭');
    }, true);
  };
  document.getElementById('wt-add').onclick = function () {
    if (WT.plays.length >= 30) { toast('最多 30 个任务'); return; }
    push({ action: 'add', name: '任务' + (WT.plays.length + 1) }, function () {
      if (typeof toast === 'function') toast('已添加任务');
    });
  };
  document.getElementById('wt-expand').onclick = function () {
    var open = !isOpen();
    try { localStorage.setItem(OPEN_KEY, open ? '1' : '0'); } catch (e) {}
    applyFold();
  };

  var box = document.getElementById('wt-list');
  if (!box) return;

  /* 点击：删除优先 */
  box.addEventListener('click', async function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;

    var del = t.closest('[data-del]');
    if (del) {
      var did = del.getAttribute('data-del');
      var dp = WT.plays.filter(function (x) { return x.id === did; })[0];
      if (!await uiConfirm({ title: '删除任务', text: '删除任务' + (dp ? '「' + dp.name + '」' : '') + '？\n已下的注仍会照常结算。', okText: '删除', danger: true })) return;
      push({ action: 'del', id: did }, function () {
        if (typeof toast === 'function') toast('已删除');
      });
      return;
    }

    var rst = t.closest('[data-reset]');
    if (rst) {
      push({ action: 'reset', id: rst.getAttribute('data-reset') }, function () {
        if (typeof toast === 'function') toast('已复位到监听');
      });
      return;
    }

    /* 停止方式开关：关=输一次就停，开=下满 N 注就停 */
    var mdSw = t.closest('[data-mode]');
    if (mdSw) {
      /* 【修复点不动】开关按钮套在 <label> 里，浏览器会把点击
         「转发给 label 内的首个可交互控件」，造成事件被二次处理或吞掉。
         这里显式阻止默认行为与冒泡，确保只按我们这一条逻辑走。 */
      if (ev.preventDefault) ev.preventDefault();
      if (ev.stopPropagation) ev.stopPropagation();

      var mid = mdSw.getAttribute('data-mode');
      var mp = WT.plays.filter(function (x) { return x.id === mid; })[0];
      if (!mp) return;
      var nextMode = (mp.stopMode === 'max_bets') ? 'one_loss' : 'max_bets';

      /* 【即时反馈】先本地切换外观，再发请求。
         否则要等后端返回才有变化，网络慢时看起来就像「点了没反应」。 */
      var willBeMax = (nextMode === 'max_bets');
      mdSw.classList.toggle('on', willBeMax);
      mdSw.setAttribute('aria-checked', willBeMax ? 'true' : 'false');
      var mSwTxt = mdSw.parentNode ? mdSw.parentNode.querySelector('.mode-sw-txt') : null;
      if (mSwTxt) mSwTxt.textContent = willBeMax ? '下满 N 注停' : '输一次就停';

      push({ action: 'update', id: mid, stopMode: nextMode }, null, true);
      return;
    }
    var fd = t.closest('[data-fold]');
    if (fd) {
      var fid = fd.getAttribute('data-fold');
      var wasFolded = isFolded(fid);
      var willFold = !wasFolded;
      setFolded(fid, willFold);
      /* 只改这一张卡，不重绘整个列表（否则会重启动画、滚动跳位） */
      var cardEl = box.querySelector('.wt-item[data-id="' + fid + '"]');
      if (cardEl) {
        /* 折叠动画完全由 CSS 的 grid-template-rows 过渡负责。
           【性能】动画期间临时挂 wt-animating 提升合成层，让浏览器
           把它当独立图层处理，减少整页重绘；动画一结束立刻摘掉，
           避免每张卡常驻图层（手机上图层多了反而更卡）。 */
        cardEl.classList.add('wt-animating');
        cardEl.classList.toggle('folded', willFold);
        clearTimeout(cardEl._wtAnimT);
        cardEl._wtAnimT = setTimeout(function () {
          cardEl.classList.remove('wt-animating');
        }, 260);   /* 略大于最长时长 190ms，确保过渡真的结束 */
      }
      return;
    }
  });

  /* 变更：下拉 + 输入 */
  box.addEventListener('change', function (ev) {
    var s = ev.target;
    if (!s || !s.getAttribute) return;
    var v;
    if ((v = s.getAttribute('data-pos')))    { push({ action: 'update', id: v, position: s.value }, null, true); return; }
    if ((v = s.getAttribute('data-algo')))   { push({ action: 'update', id: v, algo: s.value }, null, true); return; }
    if ((v = s.getAttribute('data-n')))      { push({ action: 'update', id: v, triggerLose: parseInt(s.value, 10) || 1 }, null, true); return; }
    if ((v = s.getAttribute('data-amt')))    { push({ action: 'update', id: v, amount: parseFloat(s.value) || 0 }, null, true); return; }
    if ((v = s.getAttribute('data-maxbets'))){ push({ action: 'update', id: v, maxBets: parseInt(s.value, 10) || 1 }, null, true); return; }
    if ((v = s.getAttribute('data-name')))   { push({ action: 'update', id: v, name: s.value }); return; }
  });

  applyFold();
  load();

  /* 滑动手势期间标记 scrolling，结束时恢复（避免刷新打断手势/引起跳动） */
  (function bindScrollGuard () {
    var _t = null;
    function onMove () {
      WT.scrolling = true;
      if (_t) clearTimeout(_t);
      _t = setTimeout(function () { WT.scrolling = false; }, 120);
    }
    window.addEventListener("scroll", onMove, { passive: true });
    document.addEventListener("touchmove", onMove, { passive: true });
    document.addEventListener("touchstart", function () { WT.scrolling = true; }, { passive: true });
    document.addEventListener("touchend", function () {
      if (_t) clearTimeout(_t);
      _t = setTimeout(function () { WT.scrolling = false; }, 160);
    }, { passive: true });
  })();

  window._WT_TIMER = setInterval(function () {
    if (!document.getElementById('wt-card')) {
      if (window._WT_TIMER) { clearInterval(window._WT_TIMER); window._WT_TIMER = null; }
      return;
    }
    if (document.hidden || WT.busy) return;
    var ae = document.activeElement;
    if (ae && ae.closest && ae.closest('#wt-list') &&
        (ae.tagName === 'INPUT' || ae.tagName === 'SELECT')) return;
    /* 轮询只刷新数据，不重建 DOM（重建会重播入场动画，肉眼就是「弹一下」） */
    loadQuiet();
  }, 15000);
}

function renderFollowCard (root) {
  if (document.getElementById('fw-card')) return;
  if (window._FW_TIMER) { clearInterval(window._FW_TIMER); window._FW_TIMER = null; }
  /* 【mk80】跟投模式（引擎页，位于「特殊杀组」下方）
     需求：输入指定群聊 + 指定用户 → 自动抓取该用户的下注内容与金额 →
           原样 1:1 跟着下（他下多少我下多少）。
     后端 follow_watch.py 早已完整实现（实时事件监听 + 金额复制），
     但前端只有「该功能正在更新优化中」占位 → 用户根本用不了。这里补上。
     注意：对方下注消息多为阅后即焚，只有实时事件监听能在删除前截获。 */
  var card = el(
    '<div class="card mt nx-chcard" id="fw-card" data-fold="1">' +
      '<div class="card-hd ch-hd">' +
        '<button class="ch-fold-btn" id="fw-expand" type="button" aria-expanded="false">' +
          '<span class="ch-caret" aria-hidden="true"></span>' +
          '<h3>跟投模式</h3>' +
        '</button>' +
        '<span class="ch-brief" id="fw-brief">读取中…</span>' +
        '<div class="mode-sw">' +
          '<span class="mode-sw-txt" id="fw-sw-txt">关闭</span>' +
          '<button class="switch" id="fw-toggle" role="switch" aria-checked="false">' +
            '<span class="knob"></span></button>' +
        '</div>' +
      '</div>' +
      '<div class="card-bd" id="fw-body">' +
        '<p class="fw-lead">输入要跟的群和用户，对方下什么就跟着下什么（金额 1:1 一致）。</p>' +
        '<div class="nx-rows">' +
          '<label class="nx-row"><span class="nx-row__k">监控群</span>' +
            '<input class="nx-row__in" id="fw-group" type="text" placeholder="群链接或 @用户名"></label>' +
          '<label class="nx-row"><span class="nx-row__k">监控用户</span>' +
            '<input class="nx-row__in" id="fw-user" type="text" placeholder="@用户名"></label>' +
          '<div class="nx-row"><span class="nx-row__k">跟投金额</span>' +
            '<div class="seg seg-sm nx-seg nx-row__seg" id="fw-mode-seg">' +
              '<button type="button" class="seg-btn" data-v="ratio">1:1 一致</button>' +
              '<button type="button" class="seg-btn" data-v="multiple">按比例</button>' +
            '</div>' +
          '</div>' +
          '<label class="nx-row" id="fw-ratio-wrap" style="display:none"><span class="nx-row__k">比例（%）</span>' +
            '<input class="nx-row__in" id="fw-ratio" type="text" inputmode="numeric" placeholder="100"></label>' +
        '</div>' +
        '<div class="fw-stat" id="fw-stat"></div>' +
        '<p class="hint" id="fw-hint">加载中…</p>' +
        '<div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap">' +
          '<button class="btn" id="fw-test">测试抓取</button>' +
          '<button class="btn primary" id="fw-save">保存</button>' +
        '</div>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);
  var FW = { on: false, mode: 'ratio', ratio: 100, busy: false };

  /* 【mk81】折叠：与「特殊杀组」同一套 data-fold/ch-fold 契约 */
  var FW_OPEN_KEY = 'n28-fw-open';
  function fwIsOpen () {
    try { return localStorage.getItem(FW_OPEN_KEY) === '1'; } catch (e) { return false; }
  }
  function fwApplyFold () {
    var open = fwIsOpen();
    var c = document.getElementById('fw-card');
    if (c) c.classList.toggle('ch-fold', !open);
    var eb = document.getElementById('fw-expand');
    if (eb) {
      eb.setAttribute('aria-expanded', open ? 'true' : 'false');
      eb.title = open ? '收起设置' : '展开设置';
    }
    var bp = document.getElementById('fw-brief');
    if (bp) bp.hidden = open;
  }

  function paintMode () {
    var seg = document.getElementById('fw-mode-seg');
    if (seg) {
      Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
        b.classList.toggle('active', b.getAttribute('data-v') === FW.mode);
      });
    }
    var w = document.getElementById('fw-ratio-wrap');
    /* 【mk81】原用 hidden 属性，被 .fw-fg{display:flex} 覆盖导致 1:1 时仍显示 → 改用 display 直控 */
    if (w) { w.style.display = (FW.mode === 'multiple') ? '' : 'none'; }
  }
  function paintSwitch () {
    var sw = document.getElementById('fw-toggle');
    if (sw) {
      /* 【mk142】同 drg：漏了 on 类导致开关永远显示「关闭」 */
      sw.classList.toggle('on', !!FW.on);
      sw.setAttribute('aria-checked', FW.on ? 'true' : 'false');
      sw.disabled = false;
    }
    var t = document.getElementById('fw-sw-txt');
    if (t) t.textContent = FW.on ? '运行中' : '关闭';
    var c = document.getElementById('fw-card');
    if (c) c.classList.toggle('ch-off', !FW.on);
  }
  function paintStat (st) {
    var box = document.getElementById('fw-stat');
    if (!box) return;
    if (!st) { box.innerHTML = ''; return; }
    box.innerHTML =
      '<div><span>命中</span><b class="num up">' + (st.hits || 0) + '</b></div>' +
      '<div><span>已跟出</span><b class="num">' + (st.sent || 0) + '</b></div>' +
      '<div><span>跳过</span><b class="num">' + (st.skipped || 0) + '</b></div>' +
      '<div><span>错误</span><b class="num' + ((st.errors || 0) > 0 ? ' down' : '') + '">' +
        (st.errors || 0) + '</b></div>';
  }
  function paintHint (msg, kind) {
    var h = document.getElementById('fw-hint');
    if (!h) return;
    if (msg) { h.textContent = msg; h.style.color = (kind === 'err' ? '#f87171' : '#34d399'); return; }
    h.style.color = '';
    var g = (document.getElementById('fw-group') || {}).value || '';
    var u = (document.getElementById('fw-user') || {}).value || '';
    if (!g || !u) { h.textContent = '请填写监控群与监控用户，对方下注后会 1:1 跟着下。'; return; }
    h.textContent = FW.on
      ? ('正在监听 ' + g + ' 群里的 ' + u + '，他下多少就跟着下多少。')
      : '配置已填好，打开右上角开关开始跟投。';
  }
  function paintBrief () {
    var b = document.getElementById('fw-brief');
    if (!b) return;
    var g = (document.getElementById('fw-group') || {}).value || '';
    var u = (document.getElementById('fw-user') || {}).value || '';
    b.textContent = (g && u) ? (u + ' · ' + (FW.mode === 'ratio' ? '1:1' : (FW.ratio + '%')))
                             : '未配置';
  }

  var seg = document.getElementById('fw-mode-seg');
  if (seg) {
    Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
      b.onclick = function () { FW.mode = b.getAttribute('data-v'); paintMode(); paintBrief(); paintHint(); };
    });
  }
  ['fw-group', 'fw-user'].forEach(function (id) {
    var n = document.getElementById(id);
    if (n) n.oninput = function () { paintHint(); paintBrief(); };
  });
  var rEl = document.getElementById('fw-ratio');
  if (rEl) rEl.oninput = function () {
    var v = parseInt(this.value, 10);
    if (!isNaN(v)) { FW.ratio = v; paintBrief(); }
  };

  function fill (d) {
    var t = ((d && d.tasks) || [])[0] || {};
    var g = document.getElementById('fw-group');
    var u = document.getElementById('fw-user');
    if (g) g.value = t.group || '';
    if (u) u.value = t.user || '';
    FW.mode = (t.mode === 'multiple') ? 'multiple' : 'ratio';
    FW.ratio = Number(t.ratio || 100) || 100;
    if (rEl) rEl.value = FW.ratio;
    FW.on = !!(d && d.enabled);
    paintMode(); paintSwitch(); paintStat((d && d.stats) || null);
    paintBrief(); paintHint();
  }
  function load () {
    /* SWR：缓存直出 + 后台刷新 */
    SWR.fetch('/follow/config', {}, function (fresh) {
      if (fresh && fresh.ok && fresh.data) fill(fresh.data);
    }).then(function (res) {
      if (!res || !res.ok || !res.data) { paintHint('读取失败，请稍后重试', 'err'); return; }
      fill(res.data);
    });
  }
  function statsTick () {
    if (!document.getElementById('fw-card')) {
      if (window._FW_TIMER) { clearInterval(window._FW_TIMER); window._FW_TIMER = null; }
      return;
    }
    if (document.hidden) return;
    request('/follow/stats').then(function (res) {
      if (res && res.ok && res.data) paintStat(res.data);
    });
  }

  document.getElementById('fw-toggle').onclick = function () {
    if (FW.busy) return;
    var willOn = !FW.on;
    if (willOn) {
      var g = (document.getElementById('fw-group').value || '').trim();
      var u = (document.getElementById('fw-user').value || '').trim();
      if (!g || !u) { paintHint('请先填写监控群和监控用户', 'err'); return; }
    }
    FW.busy = true;
    /* 【mk104】关键修复：必须 strict（原来漏了）。
       原因：非 strict 时「后端超时」会被 mock 静默兜底成假成功
       → 前端把开关置为「运行中」，但后端根本没收到请求、磁盘也没写
       → 用户看到「开了但不跟投、开关自己还弹回去」。
       现在超时会明确报错，绝不假装成功。 */
    request('/follow/toggle', { method: 'POST', strict: true, body: { on: willOn } }).then(function (res) {
      if (!res || !res.ok) {
        FW.busy = false;
        paintHint((res && res.error) || '切换失败，请重试', 'err');
        /* 状态存疑 → 回读服务端真实值，避免界面与服务端不一致 */
        load();
        return;
      }
      /* 切换成功后再回读一次配置，以服务端为准（防并发/防假成功） */
      request('/follow/config', { strict: true }).then(function (r2) {
        FW.busy = false;
        if (r2 && r2.ok && r2.data) {
          fill(r2.data);
        } else {
          FW.on = willOn;
          paintSwitch(); paintHint();
        }
        if (typeof toast === 'function') toast(FW.on ? '跟投已开启' : '跟投已关闭');
      });
    }).catch(function () {
      /* 【mk142】异常兜底：不能卡在「保存中…」 */
      FW.busy = false;
      paintHint('切换失败，请重试', 'err');
    });
  };
  document.getElementById('fw-save').onclick = function () {
    if (FW.busy) return;
    var g = (document.getElementById('fw-group').value || '').trim();
    var u = (document.getElementById('fw-user').value || '').trim();
    if (!g) { paintHint('请填写监控群（群链接或 @用户名）', 'err'); return; }
    if (!u) { paintHint('请填写监控用户（@用户名）', 'err'); return; }
    var body = {
      group: g, user: u, mode: FW.mode,
      ratio: FW.mode === 'multiple'
        ? (parseInt(document.getElementById('fw-ratio').value, 10) || 100)
        : 100,
      enabled: FW.on
    };
    FW.busy = true;
    request('/follow/save', { method: 'POST', strict: true, body: body }).then(function (res) {
      FW.busy = false;
      if (!res || !res.ok) { paintHint((res && res.error) || '保存失败', 'err'); return; }
      paintBrief(); paintHint('已保存' + (FW.on ? '，监听进行中' : ''));
      if (typeof toast === 'function') toast('跟投配置已保存');
    });
  };
  document.getElementById('fw-expand').onclick = function () {
    var open = !fwIsOpen();
    try { localStorage.setItem(FW_OPEN_KEY, open ? '1' : '0'); } catch (e) {}
    fwApplyFold();
  };
  document.getElementById('fw-test').onclick = function () {
    if (FW.busy) return;
    var g = (document.getElementById('fw-group').value || '').trim();
    var u = (document.getElementById('fw-user').value || '').trim();
    if (!g || !u) { paintHint('请先填写监控群和监控用户', 'err'); return; }
    FW.busy = true;
    paintHint('正在抓取最近一条下注…');
    /* 【mk83】extract 需要真读 TG 历史消息，可能耗时较长：
       ① 传 strict，避免超时被 mock 静默吞掉（原来超时回退 mock → 提示「没读取到消息」误导用户）
       ② 传 long，前端用更长超时（45s）等后端真实结果 */
    request('/follow/extract', { method: 'POST', strict: true, long: true, body: { group: g, user: u, limit: 200 } }).then(function (res) {
      FW.busy = false;
      if (!res || !res.ok) { paintHint((res && res.error) || '未抓取到有效下注', 'err'); return; }
      var d = res.data || {};
      var txt = d.text || d.bet || '';
      paintHint('抓取成功：' + (d.issue ? ('期号 ' + d.issue + ' · ') : '') + txt, 'ok');
    });
  };

  fwApplyFold();
  load();
  if (window._FW_TIMER) clearInterval(window._FW_TIMER);
  window._FW_TIMER = setInterval(statsTick, 10000);
}

function renderPairCard (root) {
  if (document.getElementById('pair-card')) return;
  if (_PAIR_TIMER) { clearInterval(_PAIR_TIMER); _PAIR_TIMER = null; }
  var card = el(
    '<div class="card mt nx-chcard" id="pair-card" data-fold="1">' +
      '<div class="card-hd ch-hd">' +
        '<button class="ch-fold-btn" id="pair-expand" type="button" aria-expanded="false">' +
          '<span class="ch-caret" aria-hidden="true"></span>' +
          '<h3>特殊杀组</h3>' +
        '</button>' +
        '<span class="ch-brief" id="pair-brief"></span>' +
        '<div class="mode-sw">' +
          '<span class="mode-sw-txt" id="pair-sw-txt">关闭</span>' +
          '<button class="switch" id="pair-toggle" role="switch" aria-checked="false" title="特殊杀组开关">' +
            '<span class="knob"></span><span class="sw-txt">关闭</span>' +
          '</button>' +
        '</div>' +
      '</div>' +
      '<div class="card-bd" id="pair-body">' +
        '<p class="pair-lead" id="pair-lead" hidden>杀组取自「算法大厅」当期杀值 → 自动同下两注（一注组合 + 一注单双），无需手选</p>' +
        '<div class="pair-grid" id="pair-grid"></div>' +
        '<div class="pair-line" id="pair-line"></div>' +
        '<div class="pair-tip" id="pair-tip" hidden></div>' +
        '<div class="nx-rows">' +
          '<label class="nx-row"><span class="nx-row__k">单双注金额</span>' +
            '<input class="nx-row__in" id="pair-amt" type="text" inputmode="decimal" placeholder="如 100"></label>' +
          '<label class="nx-row"><span class="nx-row__k">组合注金额</span>' +
            '<input class="nx-row__in" id="pair-camt" type="text" inputmode="decimal" placeholder="如 50">' +
            '<span class="fg-sub" id="pair-ctip"></span></label>' +
          '<div class="nx-row"><span class="nx-row__k">倍投</span>' +
            '<div class="nx-row__ctl">' +
              '<div class="seg seg-sm nx-seg" id="pair-chase-seg">' +
                '<button type="button" class="seg-btn" data-v="0">关闭</button>' +
                '<button type="button" class="seg-btn" data-v="1">开启</button>' +
              '</div>' +
              '<span class="fg-sub" id="pair-chase-tip"></span>' +
            '</div>' +
          '</div>' +
          '<label class="nx-row" data-chase-field hidden><span class="nx-row__k">倍数</span>' +
            '<input class="nx-row__in" id="pair-factor" type="text" inputmode="decimal" placeholder="2"></label>' +
          '<label class="nx-row" data-chase-field hidden><span class="nx-row__k">最多升几档</span>' +
            '<input class="nx-row__in" id="pair-maxlv" type="text" inputmode="numeric" placeholder="5"></label>' +
          '<label class="nx-row"><span class="nx-row__k">单注上限</span>' +
            '<input class="nx-row__in" id="pair-maxstake" type="text" inputmode="decimal" placeholder="0=不限">' +
            '<span class="fg-sub" id="pair-maxstake-tip"></span></label>' +
          /* 【mk315】2.8伺机：连开 N 次杂才下注；开出回本类型本轮结束 */
          '<div class="nx-row"><span class="nx-row__k">2.8伺机</span>' +
            '<div class="nx-row__ctl">' +
              '<div class="mode-sw">' +
                '<button class="switch sm" id="pair-r28-sw" role="switch" aria-checked="false" title="连开 N 次杂才下注；开出回本类型本轮结束">' +
                  '<span class="knob"></span></button>' +
              '</div>' +
              '<span class="fg-sub" id="pair-r28-tip">关闭：不做杂期伺机</span>' +
            '</div>' +
          '</div>' +
          '<label class="nx-row" id="pair-r28-trig-row" hidden><span class="nx-row__k">连开几次杂</span>' +
            '<input class="nx-row__in" id="pair-r28-trig" type="text" inputmode="numeric" placeholder="3"></label>' +
        '</div>' +
        '<div class="bt-meta" id="pair-meta">加载中…</div>' +
        '<div class="bt-preview" id="pair-preview"></div>' +
        '<div class="ch-last" id="pair-last" hidden></div>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);

  var PD = { data: null, busy: false, hall: null };
  var _PG_KEY = '';
  var ALGO_LB = { random: '随机杀组', hot: '热组追杀', cold: '冷组回杀', flip: '反转追杀', streak: '连开追杀' };

  function money (v) {
    v = Number(v) || 0;
    return v.toLocaleString('zh-CN', { maximumFractionDigits: 2 });
  }
  function signed (v) { return (v > 0 ? '+' : '') + money(v); }

  var OPEN_KEY = 'n28-pair-open';
  function isOpen () {
    try { return localStorage.getItem(OPEN_KEY) === '1'; } catch (e) { return false; }
  }
  function applyFold () {
    var open = isOpen();
    var c = document.getElementById('pair-card');
    if (c) c.classList.toggle('ch-fold', !open);
    var eb = document.getElementById('pair-expand');
    if (eb) {
      eb.setAttribute('aria-expanded', open ? 'true' : 'false');
      eb.title = open ? '收起设置' : '展开设置';
    }
    var bp = document.getElementById('pair-brief');
    if (bp) bp.hidden = open;
  }

  function brief (d) {
    var st = d.state || {};
    var bits = [];
    var k = d.killed || '—';
    bits.push('杀 ' + k);
    if ((d.willBet || []).length === 2) bits.push('同下 ' + d.willBet.join(' + '));
    /* 【mk122】自动模式 → 显示实时选中的具体算法；自定义 → 显示所选算法 */
    var _pk = d.picked || {};
    var _an = d.algoName || ALGO_LB[d.algo] || '默认';
    if (d.algoAuto && _pk.algoName) {
      _an = d.algoAuto.label + '→' + _pk.algoName;
    }
    bits.push('算法大厅·' + _an);
    bits.push('组合' + money(d.amountCombo || d.betCombo || 0) + '/单双' + money(d.amountOE || d.betOE || 0));
    if ((d.chase || {}).enabled) bits.push(d.chase.factor + '倍');
    var pf = Number(st.profit || 0);
    bits.push('盈亏' + (pf > 0 ? '+' : '') + (pf % 1 === 0 ? pf : pf.toFixed(2)));
    return bits.join(' · ');
  }

  /* 只读展示：当前杀组来自算法大厅，无手选项 */

  function paint () {
    var d = PD.data;
    if (!d) return;
    var st = d.state || {};
    var on = !!d.enabled;
    var ch = d.chase || {};

    var bp = document.getElementById('pair-brief');
    if (bp) bp.textContent = brief(d);
    applyFold();

    var tg = document.getElementById('pair-toggle');
    tg.classList.toggle('on', on);
    tg.setAttribute('aria-checked', on ? 'true' : 'false');
    document.getElementById('pair-sw-txt').textContent = on ? '运行中' : '关闭';
    tg.querySelector('.sw-txt').textContent = on ? '运行中' : '关闭';
    document.getElementById('pair-card').classList.toggle('ch-off', !on);

    /* 杀值取自算法大厅（不可手选），但「用哪个算法」由用户自己挑 */
    var grid = document.getElementById('pair-grid');
    var hall = PD.hall || null;
    var kk = (hall && hall.prediction) || d.killed || '—';
    var curAlgo = d.algo || '';
    var gk = curAlgo + '|' + kk;
    if (gk !== _PG_KEY) {
      _PG_KEY = gk;
      /* 【mk123】双下拉：模式（胜率最高/连胜最高/自定义）+ 参数（按需出现） */
      var _pg = {
        key: 'pair', uiModes: d.uiModes || [],
        algoMode: d.algoMode || 'rate', algoParam: d.algoParam || ''
      };
      var _pmp = _modePairHtml(_pg, 'pair');
      var pairParamBox = _pmp[1]
        ? ('<select id="pair-algo-param" class="pair-algo" data-algoparam="pair" title="选择参数">' + _pmp[1] + '</select>')
        : '';
      /* 【mk150】杀值 hero：算法选择一行 + 当期杀值大数字 */
      grid.innerHTML =
        '<div class="pd-hero">' +
          '<div class="pd-hero__l">' +
            '<div class="pd-hero__cur">' +
              '<span class="pd-hero__k">当前杀组</span>' +
              '<b class="pd-hero__an" id="pair-cur-algo">—</b>' +
              '<span class="pd-hero__mt" id="pair-cur-metric"></span>' +
            '</div>' +
            '<div class="pd-hero__sel">' +
              '<select id="pair-algo" class="pair-algo" data-algomode="pair" title="先选模式：胜率最高 / 连胜最高 / 自定义">' + _pmp[0] + '</select>' +
              pairParamBox +
            '</div>' +
          '</div>' +
          '<div class="pd-hero__sep"></div>' +
          '<div class="pd-hero__r">' +
            '<span class="pd-hero__k">当期杀</span>' +
            '<b class="pd-hero__v" id="pair-kill-val">' + esc(kk) + '</b>' +
          '</div>' +
        '</div>';
    }

    /* 【mk151】当前杀组：实际在用的那个算法（自动模式每期会变，所以每次 paint 都刷） */
    var _ca = document.getElementById('pair-cur-algo');
    if (_ca) {
      var _pk = d.picked || {};
      var _an = (d.algoAuto && _pk.algoName) ? _pk.algoName : (d.algoName || '');
      _ca.textContent = _an || '—';
      _ca.title = (d.algoAuto && d.algoAuto.label) ? ('自动模式：' + d.algoAuto.label) : (_an || '');
      var _mt = document.getElementById('pair-cur-metric');
      if (_mt) {
        var _mm = '';
        if (d.algoAuto && _pk.algo) {
          _mm = (d.algoAuto.metric === 'hit')
            ? ('连中 ' + Number(_pk.curLg || 0))
            : ('胜率 ' + Number(_pk.awardRate20 != null && d.algoAuto.lookback === 20
                ? _pk.awardRate20 : (_pk.awardRate || 0)).toFixed(1) + '%');
        }
        _mt.textContent = _mm;
      }
    }

    /* 同下两注 + 覆盖 */
    var wb = d.willBet || [];
    var line = document.getElementById('pair-line');
    if (wb.length === 2) {
      /* 【mk150】同下两注：改成两格 rk 卡片 */
      line.innerHTML =
        '<div class="pd-two">' +
          '<div class="pd-two__cell rk-card">' +
            '<span class="rk-kind">下注一</span>' +
            '<b class="pd-two__v">' + esc(wb[0]) + '</b>' +
          '</div>' +
          '<div class="pd-two__cell rk-card">' +
            '<span class="rk-kind">下注二</span>' +
            '<b class="pd-two__v">' + esc(wb[1]) + '</b>' +
          '</div>' +
        '</div>' +
        '<div class="pd-foot">' +
          '<span class="pd-foot__i">覆盖 <b>' + esc((d.cover || []).join('/')) + '</b></span>' +
          '<span class="pd-foot__i is-kill">等价杀 <b>' + esc(d.killed || '—') + '</b></span>' +
        '</div>';
    } else {
      line.innerHTML = '<span class="muted">算法大厅杀组取不到（可在算法大厅点刷新）</span>';
    }

    document.getElementById('pair-amt').value = (d.betOE == null ? (d.perBet || '') : d.betOE);
    document.getElementById('pair-camt').value = (d.betCombo == null ? '' : d.betCombo);
    var rc = d.ratioCheck || {};
    var ct = document.getElementById('pair-ctip');
    if (ct) ct.textContent = rc.ok ? '50%（符合建议）' : ('建议 ' + money(rc.suggest || 0));
    var tip = document.getElementById('pair-tip');
    if (tip) {
      var okR = !!rc.ok;
      tip.hidden = false;
      tip.className = 'pair-tip' + (okR ? ' ok' : ' warn');
      tip.innerHTML = '<span class="pair-tip-i">' + (okR ? '✓' : '!') + '</span>' +
        '<span class="pair-tip-t">' + esc(rc.text || '') + '</span>' +
        (okR ? '' : '<button type="button" class="ch-mini" id="pair-apply-suggest">按建议设为 ' + money(rc.suggest || 0) + '</button>');
    }
    pairPaintChase(!!ch.enabled);
    document.getElementById('pair-factor').value = ch.factor || 2;
    document.getElementById('pair-maxlv').value = (ch.maxLevel == null ? 5 : ch.maxLevel);
    document.getElementById('pair-maxstake').value = ch.maxStake || 0;

    var bits = [];
    bits.push('单双注 <b>' + money(d.amountOE || 0) + '</b>');
    bits.push('组合注 <b>' + money(d.amountCombo || 0) + '</b>');
    bits.push('注数 <b>' + (d.betCount || 0) + '</b>');
    bits.push('每期共 <b>' + money(d.amountTotal || 0) + '</b>');
    bits.push('已投 <b>' + (st.bets || 0) + '</b> 期');
    if (ch.enabled) bits.push('档位 <b class="' + (st.level > 0 ? 'neg' : '') + '">' + (st.level || 0) + '</b>/' + (ch.maxLevel || 0));
    bits.push('连挂 <b>' + (st.lose || 0) + '</b>');
    bits.push('本轮盈亏 <b class="' + ((st.profit || 0) > 0 ? 'pos' : ((st.profit || 0) < 0 ? 'neg' : '')) + '">' + signed(st.profit || 0) + '</b>');
    if (st.histProfit) bits.push('历史 <b class="' + (st.histProfit > 0 ? 'pos' : 'neg') + '">' + signed(st.histProfit) + '</b>');
    document.getElementById('pair-meta').innerHTML = bits.join('<span class="ch-dot">·</span>');

    var pv = document.getElementById('pair-preview');
    pv.hidden = false;
    pv.innerHTML = (d.betText
      ? ('<span class="bt-pv-lb">本期注单</span><code>' + esc(d.betText) + '</code>')
      : '<code class="muted">（未开启或未选组）</code>') +
      ((d.notes && d.notes.length) ? ('<p class="bt-note">' + d.notes.map(esc).join('<br>') + '</p>') : '');

    var lr = st.lastResult, last = document.getElementById('pair-last');
    last.hidden = false;
    if (lr) {
      last.innerHTML = '<span class="ch-tag ' + (lr.win ? 'win' : 'lose') + '">' +
        (lr.win ? ('命中 ' + (lr.hit || []).join('/')) : '未中') + '</span>' +
        '第 ' + esc(lr.issue || '—') + ' 期 开 <b>' + (lr.sum == null ? '—' : lr.sum) + '</b>' +
        ' 盈亏 <b class="' + (lr.profit > 0 ? 'pos' : lr.profit < 0 ? 'neg' : '') + '">' + signed(lr.profit) + '</b>' +
        (ch.enabled ? (' · 档位 ' + (lr.level || 0)) : '') +
        (st.hits ? ' · 历史命中 ' + st.hits + ' 次' : '');
    } else {
      last.innerHTML = '<span class="muted">本期尚未产生结算记录' +
        (st.pendingIssue ? '（第 ' + esc(st.pendingIssue) + ' 期已下单，待开奖）' : '') + '</span>';
    }

  }

  function pull (cb) {
    /* SWR：缓存直出 + 后台刷新 */
    SWR.fetch('/pair', {}, function (fresh) {
      if (fresh && fresh.ok && fresh.data) { PD.data = fresh.data; paint(); }
    }).then(function (res) {
      if (res && res.ok && res.data) { PD.data = res.data; paint(); }
      if (cb) cb(res);
    });
  }
  /* 跟随算法大厅：取当期杀组卡（group_combo 位置）；已选算法则只看该算法 */
  function pullAlgo (cb, onlyAlgo) {
    var ak = (onlyAlgo != null && onlyAlgo !== undefined)
      ? onlyAlgo
      : ((PD.data && PD.data.algo) || '');
    request('/rkill/hall' + (ak ? ('?algo=' + encodeURIComponent(ak)) : '')).then(function (res) {
      var d = (res && res.data) || {};
      var list = d.list || [];
      var hit = null;
      for (var i = 0; i < list.length; i++) {
        if (list[i] && list[i].position === 'group_combo') { hit = list[i]; break; }
      }
      PD.hall = hit;
      if (cb) cb(res);
    });
  }
  /* 【mk274】busy 时不丢弃请求，改为排队最后一次。
     原来 `if (PD.busy) return;` 会把「切自定义算法」的请求直接丢掉，
     配合 15 秒 pull() 的 paint() 重绘，界面就跳回「胜率最高」。 */
  var _pdPending = null;
  function push (body, quiet, cb) {
    if (PD.busy) {
      _pdPending = { body: body, quiet: quiet, cb: cb };
      return;
    }
    PD.busy = true;
    var sw = document.getElementById('pair-toggle');
    if (sw) sw.disabled = true;
    request('/pair', { method: 'POST', body: body, strict: true }).then(function (res) {
      PD.busy = false;
      if (sw) sw.disabled = false;
      if (res && res.ok) {
        if (res.data) { PD.data = res.data; paint(); }
        if (res.raw && res.raw.engineStarted) {
          toast('特殊杀组已开启，引擎已自动启动');
          try { loadStats(); } catch (e) {}
        } else if (!quiet) toast((res.raw && res.raw.msg) || '已保存');
      } else {
        toast((res && res.error) || '保存失败');
        pull();
      }
      if (cb) cb(res);
      /* 处理排队的请求 */
      if (_pdPending) {
        var _p = _pdPending;
        _pdPending = null;
        setTimeout(function () { push(_p.body, _p.quiet, _p.cb); }, 0);
      }
    })['catch'](function () {
      PD.busy = false;
      if (sw) sw.disabled = false;
      if (_pdPending) {
        var _p2 = _pdPending;
        _pdPending = null;
        setTimeout(function () { push(_p2.body, _p2.quiet, _p2.cb); }, 0);
      }
    });
  }

  /* ---------- 事件 ---------- */
  document.getElementById('pair-expand').onclick = function () {
    var open = !isOpen();
    try { localStorage.setItem(OPEN_KEY, open ? '1' : '0'); } catch (e) {}
    applyFold();
  };

  /* 杀组不可手选，但可以换算法：切换后按该算法重新取大厅杀值 */
  document.getElementById('pair-grid').onchange = function (e) {
    var sel = e.target;
    if (!sel) return;
    /* 【mk123】模式下拉 */
    if (sel.getAttribute('data-algomode') === 'pair') {
      var _d = PD.data || {};
      var _modes = _d.uiModes || [];
      var _m = sel.value;
      var _pv = '';
      if (_m === 'rate') {
        var _rps = (_modes.filter(function (x) { return x.key === 'rate'; })[0] || {}).params || [];
        _pv = ((_rps[0] || {}).key) || 'rate100';
      } else if (_m === 'custom') {
        var _cps = (_modes.filter(function (x) { return x.key === 'custom'; })[0] || {}).params || [];
        _pv = ((_cps[0] || {}).key) || '';
        /* 【mk270】没收藏任何算法时：给出明确提示，并回退到「胜率最高」，
           不再静默 return（原来会导致界面完全没反应，看起来像坏了）。 */
        if (!_pv) {
          toast('请先去「算法大厅」收藏一个算法，再选自定义算法');
          _m = 'rate';
          var _rps2 = (_modes.filter(function (x) { return x.key === 'rate'; })[0] || {}).params || [];
          _pv = ((_rps2[0] || {}).key) || 'rate100';
          _pairLocalMode(_m, _pv);
          _PG_KEY = '';
          return;
        }
      }
      _pairLocalMode(_m, _pv);
      _PG_KEY = '';
      push({ algoMode: _m, algoParam: _pv }, true, function () { pullAlgo(); });
      return;
    }
    /* 【mk123】参数下拉 */
    if (sel.getAttribute('data-algoparam') === 'pair') {
      var _md = (PD.data && PD.data.algoMode) || 'rate';
      _pairLocalMode(_md, sel.value);
      _PG_KEY = '';
      push({ algoMode: _md, algoParam: sel.value }, true, function () { pullAlgo(); });
      return;
    }
    /* 兼容旧协议 */
    if (sel.id === 'pair-algo') {
      var nv = sel.value;
      var oldAlgo = (PD.data && PD.data.algo) || '';
      if (PD.data) PD.data.algo = nv;
      _PG_KEY = '';
      pullAlgo(null, nv);
      push({ algo: nv }, true, function () {
        if (oldAlgo === nv) return;
        pullAlgo();
      });
    }
  };

  /* 【mk123】特殊杀组：本地即时切换第二个下拉 */
  function _pairLocalMode (mode, param) {
    var _d = (typeof PD !== 'undefined' && PD.data) ? PD.data : null;
    if (_d) { _d.algoMode = mode; _d.algoParam = param || ''; }
    var gridEl = document.getElementById('pair-grid');
    var selEl = document.getElementById('pair-algo');
    if (!gridEl || !selEl) return;
    var _g = {
      key: 'pair', uiModes: (_d && _d.uiModes) || [],
      algoMode: mode, algoParam: param || ''
    };
    var mp = _modePairHtml(_g, 'pair');
    selEl.innerHTML = mp[0];
    var oldP = document.getElementById('pair-algo-param');
    if (oldP) oldP.parentNode.removeChild(oldP);
    if (mp[1]) {
      var ps2 = document.createElement('select');
      ps2.id = 'pair-algo-param';
      ps2.className = 'pair-algo';
      ps2.setAttribute('data-algoparam', 'pair');
      ps2.innerHTML = mp[1];
      selEl.parentNode.insertBefore(ps2, selEl.nextSibling);
    }
  }

  /* 【mk75】倍投分段控件 + 单注上限独立（后端无条件生效） */
  function pairPaintChase (on) {
    var card = document.getElementById('pair-card');
    if (!card) return;
    var seg = document.getElementById('pair-chase-seg');
    if (seg) {
      Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
        b.classList.toggle('active', (b.getAttribute('data-v') === '1') === !!on);
      });
    }
    Array.prototype.forEach.call(card.querySelectorAll('[data-chase-field]'), function (el2) {
      if (on) el2.removeAttribute('hidden'); else el2.setAttribute('hidden', '');
    });
    var tip = document.getElementById('pair-chase-tip');
    if (tip) {
      tip.textContent = on
        ? ('挂一期后下期每注 ×' + (parseFloat(document.getElementById('pair-factor').value) || 2) + '，最多升 ' + (document.getElementById('pair-maxlv').value || 5) + ' 档')
        : '关闭：每期固定金额，不追加';
    }
  }
  (function bindPairChaseSeg () {
    var seg = document.getElementById('pair-chase-seg');
    if (!seg) return;
    Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
      b.onclick = function () {
        var on = b.getAttribute('data-v') === '1';
        pairPaintChase(on);
        push({ chase: { enabled: on } });
      };
    });
  })();
  function cnFix (el2, dec) {
    var v = String(el2.value || '').replace(/[，、；;]/g, '').replace(/[^0-9.]/g, '');
    if (!dec) v = v.replace(/\./g, '');
    else { var ps2 = v.split('.'); v = ps2.length > 1 ? ps2[0] + '.' + ps2.slice(1).join('') : v; }
    el2.value = v;
  }
  ['pair-amt', 'pair-camt', 'pair-factor', 'pair-maxstake', 'pair-maxlv', 'pair-r28-trig'].forEach(function (id) {
    var el2 = document.getElementById(id);
    if (!el2) return;
    var _lastSent = null;   /* mk262: 记录上次提交值，防重复提交/防被 paint 回滚 */
    el2.oninput = function () { cnFix(el2, id !== 'pair-maxlv'); };
    /* mk262 修复「设 20 落库成 9」：
       原实现只挂 onchange，手机端输入后若未失焦（直接点保存/切页），
       onchange 不触发 → 值没提交；随后 paint() 用后端旧值覆盖输入框，
       用户看到的就是「设了 20 变回 9」。
       现在 onchange + onblur 双保险，且提交前记住值，paint 时不再回滚未提交的输入。 */
    function _commit () {
      var v = parseFloat(el2.value);
      if (isNaN(v) || v < 0) { pull(); return; }
      var body = null;
      if (id === 'pair-amt') body = { betOE: v };
      else if (id === 'pair-camt') body = { betCombo: v };
      else if (id === 'pair-factor') {
        if (v < 1) { toast('倍数不能小于 1'); pull(); return; }
        body = { chase: { factor: v } };
      } else if (id === 'pair-maxlv') {
        var mv = Math.round(v);
        if (mv < 1) { toast('最大档位不能小于 1'); pull(); return; }
        if (mv > 20) { mv = 20; el2.value = 20; }
        body = { chase: { maxLevel: mv } };
      } else if (id === 'pair-r28-trig') {
        var tv = Math.round(v);
        if (tv < 1) { toast('连开次数至少 1'); pull(); return; }
        if (tv > 50) { tv = 50; el2.value = 50; }
        body = { r28: { trigger: tv } };
      } else body = { chase: { maxStake: v } };
      var sig = JSON.stringify(body);
      if (sig === _lastSent) return;      /* 同值不重复提交 */
      _lastSent = sig;
      push(body);
    }
    el2.onchange = _commit;
    el2.onblur = _commit;
    el2.onkeydown = function (e) {
      if (e && e.key === 'Enter') { e.preventDefault(); _commit(); el2.blur(); }
    };
  });
  document.getElementById('pair-tip').onclick = function (e) {
    var t = e.target;
    if (t && t.closest && t.closest('#pair-apply-suggest')) {
      push({ applySuggest: true });
    }
  };
  document.getElementById('pair-toggle').onclick = async function () {
    var want = !(PD.data && PD.data.enabled);
    if (!want) {
      if (!await uiConfirm({ title: '关闭特殊杀组', text: '本期已下的注仍会照常结算。', okText: '关闭' })) return;
    }
    document.getElementById('pair-sw-txt').textContent = '保存中…';
    push({ enabled: want });
  };

  /* 【mk315】2.8伺机开关 */
  var p28sw = document.getElementById('pair-r28-sw');
  if (p28sw) {
    p28sw.onclick = function () {
      var on = !(p28sw.classList.contains('on'));
      p28sw.classList.toggle('on', on);
      p28sw.setAttribute('aria-checked', on ? 'true' : 'false');
      var tr = document.getElementById('pair-r28-trig-row');
      if (tr) { if (on) tr.removeAttribute('hidden'); else tr.setAttribute('hidden', ''); }
      push({ r28: { enabled: on } });
    };
  }
  applyFold();
  /* 先读配置（含已选算法），再按该算法拉大厅杀值 */
  pull(function () { pullAlgo(); });
  /* 每期跟着算法大厅走：15 秒刷新配置 + 大厅杀值 */
  _PAIR_TIMER = setInterval(function () {
    if (!document.getElementById('pair-card')) { clearInterval(_PAIR_TIMER); _PAIR_TIMER = null; return; }
    if (!PD.busy) pull(function () { pullAlgo(); });
  }, 15000);
}

var _PAIR_TIMER = null;

/* ---------- 管理后台（委托给 admin.js 的 Admin 模块） ---------- */
function renderAdminPanel (root) {
  if (!(window.Admin && typeof window.Admin.render === 'function')) {
    root.innerHTML = '<div class="card card-bd"><div class="empty">' +
      '管理后台模块未加载（请检查 assets/admin.js 是否存在）</div></div>';
    return;
  }
  /* 二次校验：非管理员直接挡掉（后端也会 403，这里只是提前提示） */
  request('/admin/whoami').then(function (res) {
    if (!res || !res.ok) {
      root.innerHTML = '<div class="card card-bd"><div class="empty">' +
        '无权限：仅管理员可访问管理后台</div></div>';
      return;
    }
    window.Admin.render(root);
  });
}

function renderAdmin (root) {
  root.innerHTML = '';
  var box = el('<div class="acct-wrap"></div>');
  root.appendChild(box);
  box.innerHTML = '<div class="card card-bd"><div class="muted">加载中…</div></div>';

  request('/user/info').then(function (res) {
    var u = (res && res.data) || {};
    var name = u.username || Auth.userName() || '—';
    var logs = Array.isArray(u.login_logs) ? u.login_logs : [];
    /* 【mk143】账号页重做：rk 语言（身份卡 + 密码卡 + 日志卡） */
    box.innerHTML =
      '<div class="nx-acccard">' +
        '<div class="nx-acccard__hd">' +
          '<span class="rk-kind">账号</span>' +
          '<span class="nx-acccard__name">' + esc(name) + '</span>' +
          '<span class="nx-acccard__sp"></span>' +
          (function () {
            /* 【mk229】VIP 状态：未激活 / 已到期 用红色，正常用绿色 */
            var _exp = u.vip_expire && u.vip_expire !== '—' ? u.vip_expire : '';
            var _ok = (u.vip_ok !== false) && !!_exp;
            var _txt;
            if (!_exp) _txt = '未激活';
            else if (!_ok) _txt = '已到期 ' + _exp;
            else _txt = 'VIP 至 ' + _exp;
            return '<span class="tag' + (_ok ? ' ok' : ' bad') + '">' + esc(_txt) + '</span>';
          })() +
        '</div>' +
        '<div class="nx-accgrid">' +
          '<div class="nx-accstat"><span class="k">注册时间</span><b class="v">' + esc(fmtTs(u.created_at)) + '</b></div>' +
          '<div class="nx-accstat"><span class="k">上次登录</span><b class="v">' + esc(u.last_login ? fmtTs(u.last_login) : '—') + '</b></div>' +
          '<div class="nx-accstat"><span class="k">登录次数</span><b class="v">' + esc(u.login_count || logs.length || 0) + '</b></div>' +
        '</div>' +
        '<p class="hint" style="padding:0 13px 12px">用户名注册后永久保存，不可修改。</p>' +
      '</div>' +
      /* 【mk448】「当前版本 免费版 / VIP版」切换卡已移除。
         用户要求：取消免费版，站点永久只有 VIP 版。
         保留这块只会让用户以为还能切到免费版。 */
      /* 【mk229】卡密兑换卡片：未激活/已到期时高亮提示 */
      '<div class="nx-acccard mt" id="cc-card">' +
        '<div class="nx-acccard__hd">' +
          '<h3>卡密兑换</h3>' +
          '<span class="nx-acccard__sp"></span>' +
          (function () {
            var _exp = u.vip_expire && u.vip_expire !== '—' ? u.vip_expire : '';
            var _ok = (u.vip_ok !== false) && !!_exp;
            if (_ok) {
              var _dl = u.vip_days_left;
              var _suf = (_dl != null && _dl >= 0) ? ('（剩 ' + _dl + ' 天）') : '';
              return '<span class="tag ok">有效期至 ' + esc(_exp) + _suf + '</span>';
            }
            if (!_exp) return '<span class="tag bad">未激活</span>';
            return '<span class="tag bad">已到期 ' + esc(_exp) + '</span>';
          })() +
        '</div>' +
        '<div class="nx-acccard__bd">' +
          (function () {
            var _exp = u.vip_expire && u.vip_expire !== '—' ? u.vip_expire : '';
            var _ok = (u.vip_ok !== false) && !!_exp;
            if (_ok) return '';
            return '<div class="cc-warn">' +
              (!_exp ? '账号未激活，兑换卡密后即可使用全部功能'
                     : '卡密到期请续费（到期时间 ' + esc(_exp) + '）') +
              '</div>';
          })() +
          '<label class="fg"><span>卡密</span>' +
            '<input type="text" id="cc-code" placeholder="XXXX-XXXX-XXXX-XXXX" autocomplete="off" spellcheck="false" style="text-transform:uppercase">' +
          '</label>' +
          '<div class="form-ft mt">' +
            '<span class="muted" id="cc-msg"></span>' +
            '<button class="btn primary" id="cc-redeem">立即兑换</button>' +
          '</div>' +
        '</div>' +
      '</div>' +
      '<div class="nx-acccard mt">' +
        '<div class="nx-acccard__hd"><h3>修改密码</h3></div>' +
        '<div class="nx-acccard__bd">' +
          '<div class="form-grid">' +
            '<label class="fg"><span>原密码</span><input type="password" id="set-pw0" placeholder="当前密码" autocomplete="current-password"></label>' +
            '<label class="fg"><span>新密码</span><input type="password" id="set-pw" placeholder="至少 6 位" autocomplete="new-password"></label>' +
            '<label class="fg"><span>确认新密码</span><input type="password" id="set-pw2" placeholder="再次输入" autocomplete="new-password"></label>' +
          '</div>' +
          '<div class="form-ft mt"><button class="btn" id="set-logout">退出登录</button><button class="btn primary" id="set-save">修改密码</button></div>' +
        '</div>' +
      '</div>' +
      '<div class="nx-acccard mt">' +
        '<div class="card-hd"><h3>我的登录日志</h3><span class="tag">最近 ' + Math.min(logs.length, 20) + ' 次</span></div>' +
        (logs.length ?
          '<div class="table-wrap" style="max-height:300px;overflow-y:auto"><table class="table table-log"><thead><tr><th>\u65f6\u95f4</th><th>IP</th><th>\u8bbe\u5907</th></tr></thead><tbody>' +
          logs.slice(0, 20).map(function (r) {
            return '<tr><td class="num muted">' + esc(fmtTs(r.ts)) + '</td>' +
              '<td class="num">' + esc(r.ip || '\u2014') + '</td>' +
              '<td class="muted">' + esc(uaLabel(r.ua)) + '</td></tr>';
          }).join('') + '</tbody></table></div>'
          : '<div class="empty">暂无登录记录</div>') +
      '</div>';
    /* 【mk448】版本切换逻辑已移除（免费版概念取消，永久只有 VIP）。
       原来的 bindPlan() 绑定在已删除的 #plan-seg 上，留着只是死代码。 */
    var sv = document.getElementById('set-save');
    /* 【mk229】卡密兑换 */
    (function bindRedeem () {
      var btn = document.getElementById('cc-redeem');
      var inp = document.getElementById('cc-code');
      var msg = document.getElementById('cc-msg');
      if (!btn || !inp) return;
      function say(t, cls) {
        if (!msg) return;
        msg.textContent = t || '';
        msg.className = 'muted' + (cls ? ' ' + cls : '');
      }
      inp.oninput = function () {
        var v = String(inp.value || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
        var out = [];
        for (var i = 0; i < v.length && i < 16; i += 4) out.push(v.substr(i, 4));
        inp.value = out.join('-');
      };
      inp.onkeydown = function (e) {
        if (e.key === 'Enter') btn.click();
      };
      btn.onclick = function () {
        var code = String(inp.value || '').trim().toUpperCase();
        if (!code) { say('请输入卡密', 'bad'); return; }
        btn.disabled = true;
        say('兑换中…');
        request('/user/redeem', { method: 'POST', body: { code: code }, strict: true })
          .then(function (res) {
            btn.disabled = false;
            if (res && res.ok) {
              var d = (res.raw && res.raw.data) || {};
              say('兑换成功' + (d.days ? '，会员 +' + d.days + ' 天' : '') +
                  (d.amount ? '，余额 +' + d.amount : ''), 'ok');
              toast('兑换成功');
              /* 【mk238】renderView 不存在，改用 App.route() 真正重绘 */
              setTimeout(function () { loadVipState().then(function () { App.route(); }); }, 600);
            } else {
              say((res && res.error) || '兑换失败', 'bad');
            }
          })
          .catch(function () { btn.disabled = false; say('网络错误，请重试', 'bad'); });
      };
    })();
    if (sv) sv.onclick = function () {
      var o = document.getElementById('set-pw0').value;
      var p = document.getElementById('set-pw').value;
      var p2 = document.getElementById('set-pw2').value;
      if (!o) { toast('请输入原密码'); return; }
      if (p.length < 6) { toast('新密码至少 6 位'); return; }
      if (p !== p2) { toast('两次输入的密码不一致'); return; }
      sv.disabled = true;
      request('/user/change_password', { method: 'POST', strict: true, body: { old: o, new: p } }).then(function (r) {
        sv.disabled = false;
        toast(r.ok ? ((r.raw && r.raw.msg) || '密码已修改') : (r.error || '修改失败'));
        if (r.ok) {
          ['set-pw0', 'set-pw', 'set-pw2'].forEach(function (id) {
            var e2 = document.getElementById(id); if (e2) e2.value = '';
          });
        }
      });
    };
    var lo = document.getElementById('set-logout');
    if (lo) lo.onclick = function () {
      try { localStorage.removeItem('n28-token'); localStorage.removeItem('n28-user'); } catch (e) {}
      if (window.Perm) Perm.clear();
      location.href = 'login.html';
    };
  });
}
/* ============================================================
   页面：投注配置（对接 tgauto /api/play/config）
   ============================================================ */
function renderPlays (root) {
  root.innerHTML = '';
  /* 【mk75】原为「该功能正在更新优化中」空壳占位。
     现在把「投注时机」正式落在这里（从引擎页迁入），
     并保留各玩法卡片的入口提示，便于后续逐个补齐。
     四张卡统一外壳（pc-card）+ 统一操作区（pc-actions），
     卡片头状态从灰 brief 换成醒目的 pc-tag。
     【任务化】顶部「配置总览」4 格已删除：那只是滚动导航，与下方卡片完全重复。 */
  root.id = root.id || 'plays-wrap';
  if (!root.id) root.id = 'plays-wrap';
  root.className = (root.className ? root.className + ' ' : '') + 'pc-page';

  /* 【任务化】「当前配置」总览块已删除（用户要求）。
     它只是 4 个「点一下滚到对应卡片」的导航格（投注时机/消息自毁/止盈止损/下注格式），
     而下面的完整设置卡片本来就在同一页，等于纯重复，白占一屏。
     连带删掉 pc-hero / pc-refresh / pc-hero-grid，页面直接从第一张设置卡开始。 */
  renderTimingCard(root, { plain: true });
  /* 【mk77】消息自毁：发单 N 秒后自动撤回（降低新号群内留痕 / 风控） */
  renderAutoDelCard(root, { plain: true });
  /* 【mk78】止盈止损：累计净盈亏达到阈值 → 引擎自动停止 */
  renderStopWinLossCard(root, { plain: true });
  /* 【mk100】下注格式：内容与金额的拼接方式（斜杠 / 无分隔 / 押字） */
  renderBetFormatCard(root, { plain: true });
  /* 【mk312】防浪漫：杀组杀到大单/小双 → 可能开 13/14，补两注对冲 */
  renderRomanceCard(root, { plain: true });
  /* 【mk314】引擎定时关闭：运行满 N 分钟自动停 */
  renderAutoStopCard(root, { plain: true });
  /* 【mk338】启动引擎强制确认盘口（可关闭） */
  renderOddsGateCard(root, { plain: true });

  /* 【mk79】删除「玩法参数」整块（用户要求：太占地方）。
     各玩法开关本来就在引擎页，这里的重复入口没必要。 */
  /* 【mk302】四张卡渲染完后统一加「展开/收起」 */
  pcEnhanceFold(root);
  /* 【mk344】补扫：有些卡片会在 render 里异步补内容/重建 DOM
     （例如防浪漫/定时关闭读配置后重新 paint），
     这里延迟再扫两次，确保 ALL 卡片都拿到折叠按钮。 */
  setTimeout(function () { try { pcEnhanceFold(root); } catch (e) {} }, 300);
  setTimeout(function () { try { pcEnhanceFold(root); } catch (e) {} }, 1200);
}

/* ============================================================
   【mk100】下注格式卡片（投注配置页）
   引擎发单时「内容 + 金额」的拼接方式，三种：
     slash → 大单/100       （原有格式）
     plain → 大单100        （无分隔符）
     ya    → 大单押100      （押字连接）
   落库字段 betFormat（settings_model.DEFAULT / ENUMS 同步定义）。
   配置走 /api/settings/load 读、/api/settings/save 写。
   ============================================================ */
var BET_FORMATS = [
  { key: 'slash', name: '斜杠分隔', sample: '大单/100  小单/100',  desc: '内容与金额之间用 / 连接（原有格式）' },
  { key: 'plain', name: '无分隔',   sample: '大单100  小单100',     desc: '内容与金额直接相连，不加任何符号' },
  { key: 'ya',    name: '押字连接', sample: '大单押100  小单押100', desc: '内容与金额之间用「押」字连接' }
];
/* 【mk302】投注配置页 卡片展开/收起 */
/* --------------------------------------------------------------------------
   为什么用「后处理」而不是改每张卡的 HTML：
     tm-card / ad-card / swl-card / bf-card 的卡头结构完全一样
     （card-hd > h3 + spacer + ch-brief），改 4 处字符串容易漏改或改错括号；
     一次遍历统一加，新增卡片也自动获得折叠能力。
   为什么复用 data-fold 契约：
     .ch-hd / .ch-fold-btn / .ch-caret / [data-fold].ch-fold 这套已经在
     自动追号、杀组、伺机而动、长龙捕手四张卡上跑通了，行为完全一致。
   -------------------------------------------------------------------------- */
var PC_FOLD_KEY = 'n28-pc-fold';
function pcFoldState () {
  try {
    var raw = localStorage.getItem(PC_FOLD_KEY);
    var o = raw ? JSON.parse(raw) : null;
    return (o && typeof o === 'object') ? o : {};
  } catch (e) { return {}; }
}
function pcFoldSave (id, open) {
  var o = pcFoldState();
  o[id] = !!open;
  try { localStorage.setItem(PC_FOLD_KEY, JSON.stringify(o)); } catch (e) {}
}
/* 【mk343】投注配置页：独立折叠实现 */
/* 【mk345】pcEnhanceFold：只绑定模板里已有的折叠按钮 */
/* 【mk347】恢复：动态注入 ch-fold-btn（用户认可的原版） */
function pcEnhanceFold (root) {
  if (!root || !root.querySelectorAll) return;
  var st = pcFoldState();
  /* 【mk348】兜底：root 里找不到 .pc-card 时，退回整页扫描。
     renderPlays 传进来的 root 是 #page，
     但如果卡片被渲染到别处（或用 DocumentFragment），
     只扫 root 会全部漏掉 → 一个三角都没有。 */
  var cards = root.querySelectorAll('.pc-card');
  if (!cards.length && typeof document !== 'undefined') {
    cards = document.querySelectorAll('.pc-page .pc-card, #page .pc-card');
  }
  Array.prototype.forEach.call(cards, function (card) {
    var id = card.id || '';
    if (!id) return;
    if (card.getAttribute('data-fold') === '1') return;   /* 已折叠卡，跳过 */
    /* 卡头必须是直接子元素（避免误抓卡片内部的其它 card-hd） */
    var hd = null;
    for (var i = 0; i < card.children.length; i++) {
      var c = card.children[i];
      if (c.classList && c.classList.contains('card-hd')) { hd = c; break; }
    }
    if (!hd) return;
    var h3 = hd.querySelector('h3');
    if (!h3) return;

    /* —— 组装折叠按钮：三角 + 原标题 —— */
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'ch-fold-btn';
    var caret = document.createElement('span');
    caret.className = 'ch-caret';
    caret.setAttribute('aria-hidden', 'true');
    btn.appendChild(caret);
    h3.parentNode.insertBefore(btn, h3);
    btn.appendChild(h3);

    hd.classList.add('ch-hd');
    card.setAttribute('data-fold', '1');

    function apply () {
      var open = !!st[id];
      card.classList.toggle('ch-fold', !open);
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      btn.title = open ? '收起' : '展开';
    }
    btn.addEventListener('click', function (e) {
      e.preventDefault();
      e.stopPropagation();
      st[id] = !st[id];
      pcFoldSave(id, st[id]);
      apply();
    });
    apply();
  });

  /* 【mk350】诊断黑块已移除：根因已确认是 renderOddsGateCard 抛
     ReferenceError（oddsGateSkip 当时还在 renderEngine 内部），
     导致 renderPlays 中断、pcEnhanceFold 从来没执行。该函数已提升为顶层。 */
}





/* ============================================================
   【mk312】防浪漫（Romance Guard）卡片
   ------------------------------------------------------------
   需求：杀组算法杀掉「大单」或「小双」时，说明这一期组合盘对
         和值 13 / 14 有敞口（这两个和值开出时组合盘按返本处理，
         我们下的三组一分不赚）。此时额外补两注和值 13、14 对冲。
   可选门槛：13 或 14 的当前遗漏 >= N 期才补，避免每期都补。
   后端：/api/bet 的 romance 字段（GET 读、POST 写）
   ============================================================ */

/* ============================================================
   【mk314】引擎定时关闭卡片
   ------------------------------------------------------------
   需求：引擎待运行多少时间就自己关闭。
   口径：从「本次启动」时刻算起，运行满 N 分钟自动停止。
        N = 0 表示不自动关闭（默认）。
   后端：/api/settings/autostop（GET 读状态、POST 写设置）
   ============================================================ */
var AUTOSTOP_PRESETS = [0, 30, 60, 120, 240, 480];


/* ============================================================
   【mk338】启动引擎强制确认盘口 —— 开关卡片（投注配置页）
   ============================================================ */
function renderOddsGateCard (root, opts) {
  if (document.getElementById('odg-card')) return;
  var card = el(
    '<div class="card pc-card" id="odg-card">' +
      '<div class="card-hd"><h3>启动确认盘口</h3><span class="spacer"></span>' +
        '<span class="ch-brief" id="odg-brief">读取中…</span></div>' +
      '<div class="card-bd">' +
        '<div class="fg"><span>强制确认</span>' +
          '<div class="seg seg-sm" id="odg-seg">' +
            '<button type="button" class="seg-btn" data-v="0">关闭</button>' +
            '<button type="button" class="seg-btn" data-v="1">开启</button>' +
          '</div>' +
          '<span class="fg-sub" id="odg-tip"></span>' +
        '</div>' +
        '<div class="pc-actions">' +
          '<button class="btn primary" id="odg-save">保存</button>' +
        '</div>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);

  var G = { on: true };

  function paint () {
    var seg = document.getElementById('odg-seg');
    if (seg) {
      Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
        b.classList.toggle('active', (b.getAttribute('data-v') === '1') === !!G.on);
      });
    }
    var t = document.getElementById('odg-tip');
    if (t) t.textContent = G.on ? '每次启动都会先确认盘口' : '关闭：直接启动，不再询问';
    var br = document.getElementById('odg-brief');
    if (br) br.textContent = G.on ? '已开启' : '已关闭';
  }

  var seg = document.getElementById('odg-seg');
  if (seg) {
    Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
      b.onclick = function () {
        G.on = (b.getAttribute('data-v') === '1');
        paint();
      };
    });
  }

  document.getElementById('odg-save').onclick = function () {
    /* 存到 localStorage：skip = !on */
    setOddsGateSkip(!G.on);
    toast(G.on ? '已开启：启动前会确认盘口' : '已关闭：启动不再询问');
  };

  G.on = !oddsGateSkip();
  paint();
}

function renderAutoStopCard (root, opts) {
  opts = opts || {};
  if (document.getElementById('as-card')) return;
  var card = el(
    '<div class="card pc-card" id="as-card">' +
      '<div class="card-hd"><h3>引擎定时关闭</h3><span class="spacer"></span>' +
        '<span class="ch-brief" id="as-brief">读取中…</span></div>' +
      '<div class="card-bd">' +
        '<div class="fg"><span>运行时长</span>' +
          '<div class="seg seg-sm" id="as-seg">' +
            '<button type="button" class="seg-btn" data-v="0">关闭</button>' +
            '<button type="button" class="seg-btn" data-v="1">开启</button>' +
          '</div>' +
          '<span class="fg-sub" id="as-tip"></span>' +
        '</div>' +
        '<label class="fg"><span>分钟</span>' +
          '<input id="as-min" type="text" inputmode="numeric" placeholder="60"></label>' +
        '<div class="tm-quick" id="as-quick"></div>' +
        '<div class="pc-actions">' +
          '<button class="btn primary" id="as-save">保存</button>' +
        '</div>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);

  var A = { on: false, min: 60, running: false, elapsed: 0, remain: null, busy: false };

  function paintSeg () {
    var seg = document.getElementById('as-seg');
    if (!seg) return;
    Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
      b.classList.toggle('active', (b.getAttribute('data-v') === '1') === !!A.on);
    });
    var t = document.getElementById('as-tip');
    if (t) t.textContent = A.on ? ('满 ' + A.min + ' 分钟自动停') : '关闭：一直运行';
  }
  function paintQuick () {
    var box = document.getElementById('as-quick');
    if (!box) return;
    if (!A.on) { box.innerHTML = ''; return; }
    box.innerHTML = AUTOSTOP_PRESETS.filter(function (v) { return v > 0; })
      .map(function (v) {
        var label = v >= 60 ? (v / 60) + ' 小时' : v + ' 分钟';
        if (v === 480) label = '8 小时';
        var on = (Number(v) === Number(A.min));
        return '<button type="button" class="tm-chip' + (on ? ' on' : '') +
               '" data-v="' + v + '" aria-pressed="' + on + '">' + label + '</button>';
      }).join('');
    Array.prototype.forEach.call(box.querySelectorAll('.tm-chip'), function (b) {
      b.onclick = function () {
        A.min = Number(b.getAttribute('data-v'));
        var m = document.getElementById('as-min');
        if (m) m.value = A.min;
        paintQuick(); paintSeg(); paintBrief();
      };
    });
  }
  function paintBrief () {
    var br = document.getElementById('as-brief');
    if (!br) return;
    if (!A.on) { br.textContent = '已关闭'; return; }
    var bits = ['满 ' + A.min + ' 分钟停'];
    if (A.running) {
      bits.push('已运行 ' + A.elapsed + ' 分');
      if (A.remain != null) bits.push('剩余 ' + A.remain + ' 分');
    } else {
      bits.push('引擎未运行');
    }
    br.textContent = bits.join(' · ');
  }
  function paintAll () { paintSeg(); paintQuick(); paintBrief(); }

  /* 分段开关 */
  var seg = document.getElementById('as-seg');
  if (seg) {
    Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
      b.onclick = function () {
        A.on = (b.getAttribute('data-v') === '1');
        if (A.on && (!A.min || A.min <= 0)) A.min = 60;
        var m = document.getElementById('as-min');
        if (m && A.on) m.value = A.min;
        paintAll();
      };
    });
  }
  /* 手动输入分钟 */
  var minEl = document.getElementById('as-min');
  if (minEl) minEl.oninput = function () {
    var v = parseInt(this.value, 10);
    if (!isNaN(v)) { A.min = v; paintQuick(); paintSeg(); paintBrief(); }
  };

  /* 保存 */
  document.getElementById('as-save').onclick = function () {
    if (A.busy) return;
    A.busy = true;
    var btn = this, old = btn.textContent;
    btn.textContent = '保存中…';
    request('/settings/autostop', {
      method: 'POST',
      body: { autoStopMin: A.on ? (Number(A.min) || 0) : 0 }
    }).then(function (res) {
      btn.textContent = old;
      A.busy = false;
      if (res && res.ok) { toast('已保存'); load(); }
      else toast((res && res.msg) || '保存失败');
    }).catch(function () {
      btn.textContent = old;
      A.busy = false;
      toast('保存失败');
    });
  };

  /* 读取 */
  function load () {
    request('/settings/autostop').then(function (res) {
      if (!res || !res.ok || !res.data) return;
      var d = res.data;
      A.min = Number(d.autoStopMin) || 0;
      A.on = A.min > 0;
      A.running = !!d.running;
      A.elapsed = d.elapsedMin != null ? d.elapsedMin : 0;
      A.remain = d.remainMin != null ? d.remainMin : null;
      var m = document.getElementById('as-min');
      if (m && A.on) m.value = A.min;
      paintAll();
    }).catch(function () {});
  }
  load();
  /* 每 30 秒刷新一次剩余时间 */
  var t = setInterval(function () {
    if (!document.getElementById('as-card')) { clearInterval(t); return; }
    if (!A.on) return;
    load();
  }, 30000);
}

function renderRomanceCard (root, opts) {
  opts = opts || {};
  if (document.getElementById('rom-card')) return;
  var card = el(
    '<div class="card pc-card" id="rom-card">' +
      '<div class="card-hd"><h3>防浪漫</h3><span class="spacer"></span>' +
        '<span class="ch-brief" id="rom-brief">读取中…</span></div>' +
      '<div class="card-bd">' +
        '<div class="fg"><span>防浪漫</span>' +
          '<div class="seg seg-sm" id="rom-seg">' +
            '<button type="button" class="seg-btn" data-v="0">关闭</button>' +
            '<button type="button" class="seg-btn" data-v="1">开启</button>' +
          '</div>' +
          '<span class="fg-sub" id="rom-tip"></span>' +
        '</div>' +
        '<label class="fg"><span>每注金额</span>' +
          '<input id="rom-amt" type="text" inputmode="decimal" placeholder="100"></label>' +
        '<label class="fg"><span>遗漏门槛</span>' +
          '<input id="rom-miss" type="text" inputmode="numeric" placeholder="0"></label>' +
        '<div class="pc-actions">' +
          '<button class="btn primary" id="rom-save">保存</button>' +
        '</div>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);

  var R = { on: false, amount: 100, minMiss: 0, numbers: [13, 14], nums: [],
            fire: false, why: '', omission: {}, odds: {}, busy: false };

  function paintSeg () {
    var seg = document.getElementById('rom-seg');
    if (!seg) return;
    Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
      b.classList.toggle('active', (b.getAttribute('data-v') === '1') === !!R.on);
    });
    var t = document.getElementById('rom-tip');
    if (t) t.textContent = R.on ? '可能开 13/14 时补注' : '关闭：不补 13/14';
  }
  function paintFields () {
    var a = document.getElementById('rom-amt');
    var m = document.getElementById('rom-miss');
    if (a && document.activeElement !== a) a.value = R.amount;
    if (m && document.activeElement !== m) m.value = R.minMiss;
  }
  function paintHint () {
    var br = document.getElementById('rom-brief');
    var om = R.omission || {};
    var omTxt = '13 遗漏 ' + (om['13'] != null ? om['13'] : '—') +
                ' · 14 遗漏 ' + (om['14'] != null ? om['14'] : '—');
    if (br) {
      br.textContent = (R.on ? '已开启' : '已关闭') + ' · ' + omTxt;
    }
    /* 卡体里的长说明文字已按要求删除，只保留卡头一行摘要 */
  }
  function paintAll () { paintSeg(); paintFields(); paintHint(); }

  /* —— 分段开关 —— */
  var seg = document.getElementById('rom-seg');
  if (seg) {
    Array.prototype.forEach.call(seg.querySelectorAll('.seg-btn'), function (b) {
      b.onclick = function () {
        R.on = (b.getAttribute('data-v') === '1');
        paintAll();
      };
    });
  }
  /* —— 金额 / 门槛 输入 —— */
  var amtEl = document.getElementById('rom-amt');
  if (amtEl) amtEl.oninput = function () {
    var v = parseFloat(this.value);
    if (!isNaN(v)) { R.amount = v; paintHint(); }
  };
  var missEl = document.getElementById('rom-miss');
  if (missEl) missEl.oninput = function () {
    var v = parseInt(this.value, 10);
    if (!isNaN(v)) { R.minMiss = v; paintHint(); }
  };

  /* —— 保存 —— */
  document.getElementById('rom-save').onclick = function () {
    if (R.busy) return;
    R.busy = true;
    var btn = this;
    var old = btn.textContent;
    btn.textContent = '保存中…';
    request('/bet', {
      method: 'POST',
      body: {
        romance: {
          enabled: !!R.on,
          amount: Number(R.amount) || 0,
          minMiss: Number(R.minMiss) || 0,
          numbers: R.numbers || [13, 14]
        }
      }
    }).then(function (res) {
      btn.textContent = old;
      R.busy = false;
      if (res && res.ok) {
        toast('防浪漫已保存');
        load(true);
      } else {
        toast((res && res.msg) || '保存失败');
      }
    }).catch(function () {
      btn.textContent = old;
      R.busy = false;
      toast('保存失败');
    });
  };

  /* —— 读取 —— */
  function load (quiet) {
    request('/bet').then(function (res) {
      if (!res || !res.ok || !res.data) return;
      var rom = res.data.romance || {};
      R.on = !!rom.enabled;
      R.amount = Number(rom.amount) || 0;
      R.minMiss = Number(rom.minMiss) || 0;
      R.numbers = rom.numbers || [13, 14];
      R.nums = rom.nums || [];
      R.fire = !!rom.fire;
      R.why = rom.why || '';
      R.omission = rom.omission || {};
      R.odds = rom.odds || {};
      paintAll();
    }).catch(function () {});
  }
  load();
}

function renderBetFormatCard (root, opts) {
  opts = opts || {};
  if (document.getElementById('bf-card')) return;
  var plain = !!opts.plain;
  var card = el(
    '<div class="card pc-card' + (plain ? '' : ' mt') + '" id="bf-card">' +
      '<div class="card-hd">' +
        '<h3>下注格式</h3>' +
        '<span class="spacer"></span>' +
        '<span class="ch-brief" id="bf-brief">读取中…</span>' +
      '</div>' +
      '<div class="card-bd">' +
        '<div class="bf-list" id="bf-list"></div>' +
        '<p class="hint" id="bf-hint">选择后点保存，下一期发单即按该格式拼接内容与金额。</p>' +
        '<div class="pc-actions">' +
          '<button class="btn primary" id="bf-save">保存</button>' +
        '</div>' +
      '</div>' +
    '</div>'
  );
  root.appendChild(card);
  var BF = { cur: 'slash', busy: false, settings: null };

  function paint () {
    var box = document.getElementById('bf-list');
    if (!box) return;
    box.innerHTML = BET_FORMATS.map(function (f) {
      var on = (f.key === BF.cur);
      return '<button type="button" class="bf-pick' + (on ? ' is-on' : '') + '" data-k="' + f.key + '"' +
             ' aria-pressed="' + on + '">' +
        '<span class="bf-pick__radio" aria-hidden="true"></span>' +
        '<span class="bf-pick__body">' +
          '<span class="bf-pick__hd">' +
            '<b>' + esc(f.name) + '</b>' +
            '<code class="bf-pick__sample">' + esc(f.sample) + '</code>' +
          '</span>' +
          '<span class="bf-pick__desc">' + esc(f.desc) + '</span>' +
        '</span>' +
      '</button>';
    }).join('');
    Array.prototype.forEach.call(box.querySelectorAll('.bf-pick'), function (b) {
      b.onclick = function () {
        BF.cur = b.getAttribute('data-k');
        paint();
        paintBrief();
      };
    });
  }
  function paintBrief () {
    var f = BET_FORMATS.filter(function (x) { return x.key === BF.cur; })[0] || BET_FORMATS[0];
    var br = document.getElementById('bf-brief');
    if (br) br.textContent = '当前：' + f.name;
    var hint = document.getElementById('bf-hint');
    if (hint) {
      hint.innerHTML = '示例：<code>' + esc(f.sample) + '</code>' +
        ' · 多组之间用单个空格分隔循环。金额取自各玩法单元金额。';
    }
  }
  function load () {
    request('/settings/load').then(function (res) {
      if (!res || !res.ok || !res.data) {
        var hint = document.getElementById('bf-hint');
        if (hint) hint.textContent = '读取失败，请稍后重试';
        return;
      }
      /* 【mk286】兼容多种返回结构，避免拿到空对象导致保存时报「缺少 betMethod 锚点」 */
      var _bs = (res.data && res.data.bet_settings)
             || (res.raw && res.raw.data && res.raw.data.bet_settings)
             || (res.data && res.data.betMethod ? res.data : null)
             || null;
      BF.settings = _bs || {};
      var cur = BF.settings.betFormat;
      /* 兼容旧配置：没有 betFormat 时按 sepBall 推断 */
      if (!cur) {
        var sp = BF.settings.sepBall;
        cur = (sp === '') ? 'plain' : (sp === '押' ? 'ya' : 'slash');
      }
      BF.cur = cur;
      paint();
      paintBrief();
    });
  }
  document.getElementById('bf-save').onclick = function () {
    if (BF.busy) return;
    var btn = this;
    BF.busy = true;
    btn.disabled = true;
    btn.textContent = '保存中…';
    var merged = BF.settings || {};
    /* 【mk286】兜底：后端 parse() 要求必须有 betMethod 锚点，
       如果没读到配置就补默认值，避免保存直接 400。 */
    if (!merged.betMethod) merged.betMethod = 'merge';
    merged.betFormat = BF.cur;
    request('/settings/save', { method: 'POST', strict: true, body: { bet_settings: JSON.stringify(merged) } })
      .then(function (res) {
        BF.busy = false;
        btn.disabled = false;
        btn.textContent = '保存';
        if (!res || !res.ok) {
          var hint = document.getElementById('bf-hint');
          if (hint) hint.textContent = (res && (res.error || res.msg)) || '保存失败';
          return;
        }
        BF.settings = merged;
        paintBrief();
        if (typeof toast === 'function') toast('下注格式已保存，下期生效');
      });
  };
  load();
}

/* ============================================================
   页面：算法大厅（对接 tgauto /api/algorithms）
   ============================================================ */
/* ---- 算法大厅自动重绘：期号一变就重新拉预测 ---- */
var _algoBasedOn = null;
var _algWatchTimer = null;

function _algWatchTick () {
  /* 离开页面就停表，避免后台空转 */
  if (parseHash() !== 'algo' || document.hidden) return;
  if (!document.getElementById('algo-wrap')) return;
  request('/lottery/status').then(function (res) {
    if (!res || !res.ok || !res.data) return;
    var q = String(res.data.nbr || '');
    if (!q || q === '\u2014') return;
    if (_algoBasedOn === null) { _algoBasedOn = q; return; }
    if (q !== _algoBasedOn) { _algoBasedOn = q; drawRkill(); }
  });
}

function _algStartWatch () {
  if (_algWatchTimer) return;
  _algWatchTimer = setInterval(_algWatchTick, 15000);
}

/* ============================================================================
   【mk498】算法大厅 · 「＋创建算法」弹窗
   ----------------------------------------------------------------------------
   用户要求：在**算法大厅**页面加一个小按钮，点开可以自己上传算法。
   不新增页面、不新增侧栏项，就挂在算法大厅的工具栏上。

   弹窗内容严格对齐 ft-28《使用帮助》：
     变量 a1~a10 / b1~b10 / c1~c10 / d1~d10（数字=往前第几期）
     函数 取头() 取尾() √() 取余(A,B) 取整()
     多步骤 h1/h2 引用前面步骤结果
     5 分类 大小/单双/组合/杀组/双组（双组需方案A+方案B）
     4 档反向 不反向/只反大小/只反单双/全部反向

   接口：GET  /api/algo2/meta     元数据
         POST /api/algo2/preview  试算
         POST /api/algo2/create   创建
   ========================================================================== */
var AHD = {
  meta: null, cat: 'dx', reverse: 'none',
  steps: [''], stepsB: [''], focus: { box: 'a', idx: 0 },
  busy: false
};

/* 打开弹窗。onDone() 在创建成功后回调（用于刷新大厅列表） */
function openAlgoCreateDialog (onDone) {
  if (document.getElementById('ahd-dlg')) return;

  var dlg = document.createElement('dialog');
  dlg.className = 'panel ahd-dlg';
  dlg.id = 'ahd-dlg';
  dlg.innerHTML =
    '<div class="ahd-hd">' +
      '<h3>创建算法</h3>' +
      '<button class="btn sm" id="ahd-close" type="button">✕</button>' +
    '</div>' +
    '<div class="ahd-bd">' +

      '<div class="ahd-help">' +
        '<b>变量</b> a1~a10 第1球 · b1~b10 第2球 · c1~c10 第3球 · d1~d10 总和' +
        '（1 = 最近一期）<br>' +
        '<b>函数</b> 取头(x) 取尾(x) √(x) 取余(A,B) 取整(x)　' +
        '<b>多步骤</b> 用 h1、h2 引用前面步骤结果，最后一步为最终预测值' +
      '</div>' +

      '<div class="ahd-row">' +
        '<label class="ahd-lab">名称</label>' +
        '<input class="ahd-in" id="ahd-name" maxlength="8" placeholder="3~8 字">' +
        '<span class="ahd-tip" id="ahd-dc"></span>' +
      '</div>' +

      '<div class="ahd-row">' +
        '<label class="ahd-lab">分类</label>' +
        '<div class="ahd-seg" id="ahd-cat"></div>' +
      '</div>' +

      '<div class="ahd-row">' +
        '<label class="ahd-lab">反向</label>' +
        '<div class="ahd-seg" id="ahd-rev"></div>' +
      '</div>' +

      '<div class="ahd-seclab">计算步骤 <span class="ahd-tip">最后一个步骤的结果就是最终预测值</span></div>' +
      '<div id="ahd-steps"></div>' +
      '<div id="ahd-stepsB-wrap" hidden>' +
        '<div class="ahd-seclab">方案B <span class="ahd-tip">双组：A、B 各预测一个组合，中任一即中</span></div>' +
        '<div id="ahd-stepsB"></div>' +
      '</div>' +
      '<div style="margin:6px 0 0">' +
        '<button class="btn sm" id="ahd-addstep" type="button">＋ 增加步骤</button>' +
      '</div>' +

      '<div class="ahd-kb" id="ahd-kb"></div>' +

      '<div class="ahd-result" id="ahd-result"></div>' +
      '<div class="ahd-msg" id="ahd-msg"></div>' +
    '</div>' +
    '<div class="ahd-ft">' +
      '<label class="ahd-chk"><input type="checkbox" id="ahd-public"> 公开到大厅</label>' +
      '<span style="flex:1"></span>' +
      '<button class="btn sm" id="ahd-test" type="button">测试算法</button>' +
      '<button class="btn primary" id="ahd-save" type="button">保存</button>' +
    '</div>';
  document.body.appendChild(dlg);
  try { dlg.showModal(); } catch (e) { dlg.setAttribute('open', ''); }

  function q (id) { return document.getElementById(id); }
  function setMsg (t, k) {
    var m = q('ahd-msg');
    if (!m) return;
    m.textContent = t || '';
    m.style.color = k === 'err' ? '#d9534f' : (k === 'ok' ? '#2f7d55' : '#8a8f99');
  }

  /* ---------- 分类 / 反向 ---------- */
  function paintSegs () {
    var m = AHD.meta || {};
    var c = q('ahd-cat');
    if (c) {
      c.innerHTML = (m.cats || []).map(function (x) {
        return '<button type="button" class="ahd-sbtn' +
          (x.key === AHD.cat ? ' on' : '') + '" data-v="' + esc(x.key) + '">' +
          esc(x.name) + '</button>';
      }).join('');
      Array.prototype.forEach.call(c.querySelectorAll('.ahd-sbtn'), function (b) {
        b.onclick = function () {
          AHD.cat = b.getAttribute('data-v');
          paintSegs();
          var w = q('ahd-stepsB-wrap');
          if (w) w.hidden = (AHD.cat !== 'dz');
        };
      });
    }
    var r = q('ahd-rev');
    if (r) {
      r.innerHTML = (m.reverses || []).map(function (x) {
        return '<button type="button" class="ahd-sbtn' +
          (x.key === AHD.reverse ? ' on' : '') + '" data-v="' + esc(x.key) + '">' +
          esc(x.name) + '</button>';
      }).join('');
      Array.prototype.forEach.call(r.querySelectorAll('.ahd-sbtn'), function (b) {
        b.onclick = function () {
          AHD.reverse = b.getAttribute('data-v');
          paintSegs();
        };
      });
    }
    var dc = q('ahd-dc');
    if (dc) dc.textContent = '开奖数据 ' + ((m.dataCount || 0)) + ' 条';
  }

  /* ---------- 步骤 ---------- */
  function stepRow (i, val, side) {
    return '<div class="ahd-step">' +
      '<span class="ahd-stepno">步骤' + (i + 1) + '</span>' +
      '<input class="ahd-in ahd-stepin" data-side="' + side + '" data-idx="' + i + '"' +
        ' value="' + esc(val) + '" placeholder="例：d1 + d2">' +
      (i > 0 ? '<button class="btn sm ahd-del" data-side="' + side +
        '" data-idx="' + i + '" type="button">✕</button>' : '') +
    '</div>';
  }

  function paintSteps () {
    var a = q('ahd-steps');
    if (a) a.innerHTML = AHD.steps.map(function (v, i) { return stepRow(i, v, 'a'); }).join('');
    var b = q('ahd-stepsB');
    if (b) b.innerHTML = AHD.stepsB.map(function (v, i) { return stepRow(i, v, 'b'); }).join('');
    Array.prototype.forEach.call(dlg.querySelectorAll('.ahd-stepin'), function (inp) {
      inp.onfocus = function () {
        AHD.focus = {
          box: inp.getAttribute('data-side'),
          idx: parseInt(inp.getAttribute('data-idx'), 10) || 0
        };
      };
      inp.oninput = function () {
        var side = inp.getAttribute('data-side');
        var idx = parseInt(inp.getAttribute('data-idx'), 10) || 0;
        (side === 'b' ? AHD.stepsB : AHD.steps)[idx] = inp.value;
      };
    });
    Array.prototype.forEach.call(dlg.querySelectorAll('.ahd-del'), function (btn) {
      btn.onclick = function () {
        var side = btn.getAttribute('data-side');
        var idx = parseInt(btn.getAttribute('data-idx'), 10) || 0;
        var arr = (side === 'b' ? AHD.stepsB : AHD.steps);
        if (arr.length <= 1) return;
        arr.splice(idx, 1);
        paintSteps();
      };
    });
  }

  /* ---------- 键盘 ---------- */
  function paintKb () {
    var m = AHD.meta || {};
    var kb = q('ahd-kb');
    if (!kb) return;
    var h = '';
    (m.varGroups || []).forEach(function (g) {
      h += '<div class="ahd-kbrow"><span class="ahd-kblab">' + esc(g.label) + '</span>';
      g.vars.forEach(function (v) {
        h += '<button type="button" class="ahd-key" data-ins="' + esc(v) + '">' + esc(v) + '</button>';
      });
      h += '</div>';
    });
    h += '<div class="ahd-kbrow"><span class="ahd-kblab">运算</span>' +
      ['+', '-', '*', '/', '(', ')', ','].map(function (o) {
        return '<button type="button" class="ahd-key" data-ins="' + esc(o) + '">' + esc(o) + '</button>';
      }).join('') + '</div>';
    var mx = Math.max(AHD.steps.length, AHD.stepsB.length);
    if (mx > 1) {
      h += '<div class="ahd-kbrow"><span class="ahd-kblab">引用</span>';
      for (var i = 1; i < mx; i++) {
        h += '<button type="button" class="ahd-key" data-ins="h' + i + '">h' + i + '</button>';
      }
      h += '</div>';
    }
    h += '<div class="ahd-kbrow"><span class="ahd-kblab">函数</span>' +
      (m.funcs || []).map(function (f) {
        return '<button type="button" class="ahd-key" data-fn="' + esc(f.key) +
          '" title="' + esc(f.desc + '  ' + f.example) + '">' + esc(f.label) + '</button>';
      }).join('') + '</div>';
    kb.innerHTML = h;

    function ins (txt) {
      var f = AHD.focus;
      var arr = (f.box === 'b' ? AHD.stepsB : AHD.steps);
      arr[f.idx] = (arr[f.idx] || '') + txt;
      paintSteps();
      var el2 = dlg.querySelector('.ahd-stepin[data-side="' + f.box + '"][data-idx="' + f.idx + '"]');
      if (el2) { el2.focus(); try { el2.setSelectionRange(el2.value.length, el2.value.length); } catch (e) {} }
    }
    Array.prototype.forEach.call(kb.querySelectorAll('[data-ins]'), function (b) {
      b.onclick = function () { ins(b.getAttribute('data-ins')); };
    });
    Array.prototype.forEach.call(kb.querySelectorAll('[data-fn]'), function (b) {
      b.onclick = function () {
        var k = b.getAttribute('data-fn');
        if (k === '取余') ins('取余(, 10)');
        else if (k === '根号') ins('√()');
        else ins(k + '()');
      };
    });
  }

  /* ---------- 收集 / 渲染结果 ---------- */
  function collect () {
    return {
      name: (q('ahd-name') || {}).value || '',
      cat: AHD.cat,
      reverse: AHD.reverse,
      steps: AHD.steps.slice(),
      stepsB: AHD.cat === 'dz' ? AHD.stepsB.slice() : [],
      is_public: !!(q('ahd-public') || {}).checked
    };
  }

  function paintResult (d) {
    var box = q('ahd-result');
    if (!box) return;
    if (!d) { box.innerHTML = ''; return; }
    var p = d.predict || {};
    var st = d.stats || {};
    var h = '<div class="ahd-res-hd">本期预测 <b>' + esc(p.text || '—') + '</b>';
    if (p.text_b) h += ' <span class="ahd-tip">方案B：' + esc(p.text_b) + '</span>';
    h += '</div><div class="ahd-res-st">' +
      '<span>近20期 <b>' + (st.rate20 || 0) + '%</b></span>' +
      '<span>近100期 <b>' + (st.rate100 || 0) + '%</b></span>' +
      '<span>样本 <b>' + (st.samples || 0) + '</b></span>' +
      '<span>连中 <b>' + (st.cur_hit || 0) + '</b></span>' +
      '<span>连挂 <b>' + (st.cur_miss || 0) + '</b></span>' +
      '</div>';
    var rec = d.recent || [];
    if (rec.length) {
      h += '<div class="ahd-recent">';
      rec.slice(0, 20).forEach(function (x) {
        h += '<span class="ahd-dot ' + (x.hit ? 'hit' : 'miss') + '" title="' +
          esc('预测' + x.predict + ' 实开' + x.actual) + '">' +
          (x.hit ? '中' : '挂') + '</span>';
      });
      h += '</div>';
    }
    box.innerHTML = h;
  }

  /* ---------- 按钮 ---------- */
  q('ahd-addstep').onclick = function () {
    var arr = (AHD.cat === 'dz' && AHD.focus.box === 'b') ? AHD.stepsB : AHD.steps;
    arr.push('');
    paintSteps();
    paintKb();
  };

  q('ahd-test').onclick = function () {
    var c = collect();
    if (!c.steps[0]) { setMsg('请先填写步骤1', 'err'); return; }
    setMsg('计算中…');
    request('/api/algo2/preview', { method: 'POST', strict: true, body: c }).then(function (res) {
      if (!res || !res.ok) { setMsg((res && res.error) || '试算失败', 'err'); return; }
      var r = res.data || {};
      if (r.code !== 0) { setMsg(r.msg || '试算失败', 'err'); paintResult(null); return; }
      setMsg('试算完成', 'ok');
      paintResult(r.data);
    }).catch(function () { setMsg('试算失败，请重试', 'err'); });
  };

  q('ahd-save').onclick = function () {
    if (AHD.busy) return;
    var c = collect();
    if (!String(c.name || '').trim()) { setMsg('请填写算法名称', 'err'); return; }
    if (!c.steps[0]) { setMsg('请先填写步骤1', 'err'); return; }
    AHD.busy = true;
    setMsg('保存中…');
    request('/api/algo2/create', { method: 'POST', strict: true, body: c }).then(function (res) {
      AHD.busy = false;
      if (!res || !res.ok) { setMsg((res && res.error) || '保存失败', 'err'); return; }
      var r = res.data || {};
      if (r.code !== 0) { setMsg(r.msg || '保存失败', 'err'); return; }
      setMsg('已保存：' + ((r.data && r.data.name) || ''), 'ok');
      if (typeof toast === 'function') toast('算法已创建');
      close();
      if (typeof onDone === 'function') { try { onDone(); } catch (e) {} }
    }).catch(function () {
      AHD.busy = false;
      setMsg('保存失败，请重试', 'err');
    });
  };

  function close () {
    try { dlg.close(); } catch (e) { dlg.removeAttribute('open'); }
    setTimeout(function () { try { dlg.remove(); } catch (e) {} }, 80);
  }
  q('ahd-close').onclick = close;
  dlg.addEventListener('cancel', function () { setTimeout(function () { try { dlg.remove(); } catch (e) {} }, 80); });

  /* ---------- 初始化 ---------- */
  AHD.cat = 'dx';
  AHD.reverse = 'none';
  AHD.steps = [''];
  AHD.stepsB = [''];
  setMsg('加载中…');
  request('/api/algo2/meta').then(function (res) {
    if (!res || !res.ok) { setMsg('算法引擎不可用', 'err'); return; }
    var d = (res.data && res.data.data) ? res.data.data : (res.data || {});
    if (d.code !== undefined && d.code !== 0) { setMsg(d.msg || '加载失败', 'err'); return; }
    AHD.meta = d;
    paintSegs();
    paintSteps();
    paintKb();
    setMsg('');
  }).catch(function () { setMsg('算法引擎不可用，请检查服务', 'err'); });
}

/* ============================================================================
   【mk498】我的算法 —— 用户查看/管理自己上传的算法
   ----------------------------------------------------------------------------
   路由：#/myalgo
   接口：GET  /api/algo2/mine        我上传的（含私有）
         POST /api/algo2/update/<id>  改名称/公式/公开状态
         DELETE /api/algo2/delete/<id> 删除
         GET  /api/algo2/meta        元数据

   用户诉求：能看见自己上传过的所有算法（不管公开不公开），
   能改、能切换公开状态、能删、能看命中率。
   ========================================================================== */
/* 【mk498】大厅卡片的唯一渲染入口。
   大厅列表和「我的算法」都调这个函数 —— 保证 UI 一模一样，不再另写一套。
   opts.ops 传入附加按钮 HTML（我的算法用），不传就是原样。
   opts.noFav 为 true 时不显示收藏星标。 */
function rkCardHtml (x, opts) {
  opts = opts || {};
  var rate = Number(x.awardRate || 0);
  var rate20 = Number(x.awardRate20 || 0);
  var lz = Number(x.curLz || 0);
  var lg = Number(x.curLg || 0);
  var hLg = Number(x.histMaxLg || 0);
  var hLz = Number(x.histMaxLz || 0);
  var rc = rate >= 80 ? 'hi' : (rate >= 65 ? 'mid' : 'lo');
  var rc20 = rate20 >= 80 ? 'hi' : (rate20 >= 65 ? 'mid' : 'lo');
  var isG = !!x.group;
  var pred = String(x.prediction == null ? '' : x.prediction);
  var algoNm = x.algoName || x.planName || '算法';
  var meta = isG
    ? esc(algoNm)
    : (esc(x.label || x.seriesLabel || '') + ' · ' + esc(algoNm));
  var noteVal;
  if (x.note) {
    noteVal = x.note;
  } else if (isG) {
    noteVal = '杀「' + pred + '」';
  } else if (pred) {
    noteVal = pred.split('').join(' ') + ' · 杀 ' + pred.length + ' 码';
  } else {
    noteVal = '—';
  }
  var tr = x.trend || {};
  var trRow = '';
  if (tr.hot || tr.cold || tr.overdue) {
    trRow = '<div class="rk-trend">' +
      (tr.hot && tr.hot.length ? '<span class="rk-t hot">热 ' + esc(tr.hot.join('')) + '</span>' : '') +
      (tr.cold && tr.cold.length ? '<span class="rk-t cold">冷 ' + esc(tr.cold.join('')) + '</span>' : '') +
      (tr.overdue && tr.overdue.length ? '<span class="rk-t od">漏 ' + esc(tr.overdue.join('')) + '</span>' : '') +
    '</div>';
  }
  var favKey = x.algoKey || (x.position + '|' + (x.algo || ''));
  var hasFav = typeof RK_FAV !== 'undefined' && RK_FAV.has(favKey);
  var favBtn = opts.noFav ? '' : (
    '<button class="rk-fav' + (hasFav ? ' on' : '') + '"' +
      ' data-fav="' + esc(favKey) + '"' +
      ' data-favlabel="' + esc(x.label || x.seriesLabel || x.position || '') + '"' +
      ' data-favdim="' + esc(x.series || '') + '"' +
      ' data-favcat="' + '' + '"' +
      ' data-favsrc="' + esc(x.source || 'local') + '"' +
      ' title="' + (hasFav ? '取消收藏' : '收藏此算法') + '">' +
      (hasFav ? '★' : '☆') + '</button>');
  return '<article class="rk-card' + (isG ? ' is-group' : '') + '">' +
    '<div class="rk-card__top">' +
      '<span class="rk-kind">' + (x.kindLabel || (isG ? '杀组' : '杀号')) + '</span>' +
      '<span class="rk-meta">' + meta + '</span>' +
      '<span class="rk-rate ' + rc + '" title="近 100 期胜率">' +
        rate.toFixed(1) + '<i>%</i><em>100</em></span>' +
      favBtn +
    '</div>' +
    '<div class="rk-card__val">' + esc(noteVal) + '</div>' +
    trRow +
    '<div class="rk-stats">' +
      '<div><span>近20期</span><b class="' + rc20 + '">' + rate20.toFixed(1) + '%</b></div>' +
      '<div><span>连中</span><b class="' + (lg > 0 ? 'up' : '') + '">' + lg + '</b></div>' +
      '<div><span>连挂</span><b class="' + (lz >= 5 ? 'down' : '') + '">' + lz + '</b></div>' +
      '<div><span>最高连中</span><b class="' + (hLg > 0 ? 'up' : '') + '">' + hLg + '</b></div>' +
      '<div><span>最高连挂</span><b>' + hLz + '</b></div>' +
    '</div>' +
    (opts.ops || '') +
  '</article>';
}

/* 【mk498】「我的算法」：直接复用 rkCardHtml，卡片跟大厅一模一样，
   只在底部多一排按钮（不要另写一套 UI）。 */
function paintMyAlgo (wrap) {
  if (!wrap) return;
  wrap.className = 'rk-grid mt';
  wrap.innerHTML = skeleton(4);
  request('/api/algo2/mine').then(function (res) {
    if (!res || !res.ok) {
      wrap.innerHTML = '<div class="card card-bd"><div class="empty">加载失败</div></div>';
      return;
    }
    var d = (res.data && res.data.data) ? res.data.data : (res.data || {});
    if (d.code !== undefined && d.code !== 0) {
      wrap.innerHTML = '<div class="card card-bd"><div class="empty">' +
        esc(d.msg || '加载失败') + '</div></div>';
      return;
    }
    var list = d.list || [];
    if (!list.length) {
      wrap.innerHTML = '<div class="card card-bd"><div class="empty">' +
        '你还没有上传过算法，点上方「＋ 创建算法」试试</div></div>';
      return;
    }
    wrap.innerHTML = list.map(function (x) {
      var st = x.stats || {};
      var pub = !!x.is_public;
      /* 转成大厅卡片的数据形状，交给同一个渲染函数 */
      var card = {
        label: x.name || '',
        seriesLabel: x.name || '',
        algoName: x.cat_name || x.cat || '',
        prediction: '',
        note: (x.name || '') + '　' + (x.formula_show || x.formula || ''),
        kindLabel: pub ? '公开' : '私有',
        awardRate: Number(st.rate100 || 0),
        awardRate20: Number(st.rate20 || 0),
        curLg: Number(st.cur_hit || 0),
        curLz: Number(st.cur_miss || 0),
        histMaxLg: Number(st.max_hit || 0),
        histMaxLz: Number(st.max_miss || 0),
        group: false
      };
      var ops = '<div class="mya-ops" data-ops-id="' + x.id + '">' +
        '<button class="btn sm" data-op="pub" data-id="' + x.id + '">' +
          (pub ? '设为私有' : '公开到大厅') + '</button>' +
        '<button class="btn sm" data-op="del" data-id="' + x.id + '">删除</button>' +
      '</div>';
      return rkCardHtml(card, { noFav: true, ops: ops });
    }).join('');

    Array.prototype.forEach.call(wrap.querySelectorAll('[data-op]'), function (b) {
      b.onclick = function (ev) {
        if (ev && ev.stopPropagation) ev.stopPropagation();
        var id = parseInt(b.getAttribute('data-id'), 10);
        var op = b.getAttribute('data-op');
        var it = null;
        list.forEach(function (z) { if (z.id === id) it = z; });
        if (!it) return;
        if (op === 'pub') {
          var to = !it.is_public;
          b.disabled = true;
          request('/api/algo2/update/' + id, {
            method: 'POST', strict: true, body: { is_public: to }
          }).then(function (r2) {
            b.disabled = false;
            var rr = (r2 && r2.data) || {};
            if (!r2 || !r2.ok || (rr.code !== undefined && rr.code !== 0)) {
              if (typeof toast === 'function') toast((rr && rr.msg) || '操作失败');
              return;
            }
            if (typeof toast === 'function') toast(to ? '已公开到大厅' : '已设为私有');
            paintMyAlgo(wrap);
          }).catch(function () {
            b.disabled = false;
            if (typeof toast === 'function') toast('操作失败');
          });
        } else if (op === 'del') {
          var doIt = function () {
            request('/api/algo2/delete/' + id, {
              method: 'POST', strict: true, body: {}
            }).then(function (r3) {
              var rr3 = (r3 && r3.data) || {};
              if (!r3 || !r3.ok || (rr3.code !== undefined && rr3.code !== 0)) {
                if (typeof toast === 'function') toast((rr3 && rr3.msg) || '删除失败');
                return;
              }
              if (typeof toast === 'function') toast('已删除');
              paintMyAlgo(wrap);
            }).catch(function () {
              if (typeof toast === 'function') toast('删除失败');
            });
          };
          if (typeof uiConfirm === 'function') {
            uiConfirm({ title: '删除算法',
                        text: '确定删除「' + it.name + '」？删除后不可恢复。',
                        okText: '删除' }).then(function (ok) { if (ok) doIt(); });
          } else if (window.confirm('确定删除「' + it.name + '」？')) {
            doIt();
          }
        }
      };
    });
  }).catch(function () {
    wrap.innerHTML = '<div class="card card-bd"><div class="empty">加载失败</div></div>';
  });
}

function renderAlgo (root) {
  root.innerHTML = '';
  window.__RK_MINE = false;   /* 【mk498】进页面默认看大厅列表 */

  root.appendChild(el(
    '<div class="rk-bar">' +
      '<div class="rk-bar__row">' +
        '<div class="rk-search">' +
          '<span class="rk-search__ico">' + IC.search + '</span>' +
          '<input id="algo-kw" placeholder="搜索位置 / 算法 / 杀号">' +
        '</div>' +
        /* 【mk279】与28分类下拉已隐藏
        '<select id="algo-ycat"><option value="">与28全部分类</option>...</select>' + */
        '<select id="algo-sort">' +
          '<option value="rate">按命中率(100期)</option>' +
          /* 【mk121】新增双口径排序 */
          '<option value="rate20">按命中率(20期)</option>' +
          '<option value="lg">按连中</option>' +
          '<option value="lz">按连挂</option>' +
          '<option value="mlg">按最高连中</option>' +
          '<option value="pos">按位置</option>' +
        '</select>' +
        '<span class="rk-bar__sp"></span>' +
        '<button class="btn sm" id="algo-refresh" title="重新拉取最新开奖并重算">' + IC.refresh + ' 刷新数据</button>' +
      '</div>' +
    '</div>'
  ));

  var wrap = el('<div class="rk-grid mt" id="algo-wrap"></div>');
  root.appendChild(wrap);
  root.appendChild(el('<div class="muted mt" id="algo-foot" style="font-size:11.5px"></div>'));

  /* 数据源：只出本地算法（与28算法已下线） */
  var _rkSource = 'local';
  window.__rkSource = _rkSource;
  /* 【mk257】进页面先拉一次收藏列表（失败不影响主流程） */
  rkLoadFav();
  var _srcBar = el(
    '<div class="rk-srcbar mt">' +
      /* 【mk257】只看收藏 */
      '<button class="btn sm" id="algo-onlyfav">☆ 只看收藏</button>' +
      /* 【mk498】用户自己上传算法 */
      '<button class="btn sm" id="algo-create-btn">＋ 创建算法</button>' +
      /* 【mk498】用户查看自己上传的算法（手机端没有侧栏，必须给入口） */
      '<button class="btn sm" id="algo-mine-btn">📁 我的算法</button>' +
    '</div>'
  );
  root.insertBefore(_srcBar, wrap);
  /* 【mk498】「＋ 创建算法」：上传算法弹窗 */
  (function () {
    var _cb = document.getElementById('algo-create-btn');
    if (!_cb) return;
    _cb.onclick = function () {
      openAlgoCreateDialog(function () {
        try { _rkReqCache = {}; } catch (e) {}
        try { drawRkill(); } catch (e) {}
      });
    };
  })();
  /* 【mk498】「📁 我的算法」：跳到我的算法页 */
  (function () {
    var _mb = document.getElementById('algo-mine-btn');
    if (_mb) _mb.onclick = function () {
      /* 【mk498】页内切换：不跳页，在同一个列表区域显示「我的算法」 */
      window.__RK_MINE = !window.__RK_MINE;
      var w = document.getElementById('algo-wrap');
      if (window.__RK_MINE) {
        _mb.textContent = '↩ 返回大厅';
        _mb.className = 'btn sm primary';
        paintMyAlgo(w);
      } else {
        _mb.textContent = '📁 我的算法';
        _mb.className = 'btn sm';
        if (w) w.className = 'rk-grid mt';
        drawRkill(true);
      }
    };
  })();

  function paintAlgoPos () {
    var sel = document.getElementById('algo-pos');
    if (!sel || sel.dataset.loaded) return;
    request('/rkill/catalog').then(function (res) {
      var series = (res && res.data && res.data.series) || [];
      var opts = ['<option value="">全部位置</option>'];
      series.forEach(function (s) {
        var isG = String(s.key || '').indexOf('group_') === 0;
        (s.positions || []).forEach(function (p) {
          opts.push('<option value="' + esc(p.position) + '">' +
            (isG ? '【杀组】' + esc(p.label) : esc(s.label) + ' / ' + esc(p.label)) + '</option>');
        });
      });
      sel.innerHTML = opts.join('');
      sel.dataset.loaded = '1';
    });
  }

  function paintAlgoAlg () {
    var sel = document.getElementById('algo-alg');
    if (!sel || sel.dataset.loaded) return;
    request('/rkill/algos').then(function (res) {
      var algos = (res && res.data) || [];
      var opts = ['<option value="">全部算法</option>'];
      algos.forEach(function (a) {
        opts.push('<option value="' + esc(a.key) + '">' + esc(a.label) + '</option>');
      });
      sel.innerHTML = opts.join('');
      sel.dataset.loaded = '1';
    });
  }

  var _rkLimit = 40;   /* 【mk98】每页显示的杀号卡数量，可按需增加 */
  /* 【mk102】算法大厅稳定性优化：
     - 问题：drawRkill 每次进入页面/改筛选/点刷新都重新拉全量数据（后端若冷启动
       要 2.3s，切走再切回又拉一次），且并发点击会叠加多个请求，看不出「在加载」，
       失败时只显示「没取到杀号数据」。
     - 做法：① 同参数请求复用进行中的 Promise（去重，不叠加）；
             ② 结果按 algo 维度缓存，切回来秒开（数据带 basedOn，同期内复用）；
             ③ 失败自动重试 1 次，并区分「加载中 / 失败(可重试) / 真的没数据」。 */
  var _rkReqCache = {};
  try {
    var saved = JSON.parse(sessionStorage.getItem('n28-hall187') || '{}');
    Object.keys(saved).forEach(function(k){
      if (saved[k] && Date.now()-saved[k].ts < 30000) _rkReqCache[k]=saved[k];
    });
  } catch(e) {}      /* {key: {ts, data}} */
  var _rkInflight = {};      /* {key: Promise} */
  var _rkTTL = 30 * 1000;    /* 同期数据 30s 内直接复用 */

  function _rkFetch (alg, force) {
    var category = (document.getElementById('algo-ycat') || {}).value || '';
    var key = (alg || '__all__') + '|local|' + category;
    var now = Date.now();
    var c = _rkReqCache[key];
    if (!force && c && (now - c.ts) < _rkTTL && c.data) {
      return Promise.resolve({ ok: true, data: c.data, cached: true });
    }
    if (_rkInflight[key]) return _rkInflight[key];   /* 并发去重 */
    if (!force && c && c.data && now-c.ts < 30000) return Promise.resolve({ok:true,data:c.data,cached:true});
    /* 本地算法（source=local） */
    var qs = ['source=local'];
    if (alg) qs.push('algo=' + encodeURIComponent(alg));
    if (category) qs.push('category=' + encodeURIComponent(category));
    var url = '/rkill/hall' + (qs.length ? ('?' + qs.join('&')) : '');
    function once () {
      return request(url).then(function (res) {
        var d = (res && res.data) || null;
        if (d && (d.list || []).length) {
          _rkReqCache[key] = { ts: Date.now(), data: d };
          try { sessionStorage.setItem('n28-hall187', JSON.stringify(_rkReqCache)); } catch(e) {}
          return { ok: true, data: d };
        }
        return { ok: false, data: d };
      });
    }
    var p = once().then(function (r) {
      if (r.ok) return r;
      /* 失败重试 1 次（后端冷启动/网络抖动时很常见） */
      return new Promise(function (resolve) {
        setTimeout(function () { resolve(once()); }, 600);
      });
    }).then(function (r) {
      delete _rkInflight[key];
      return r;
    })['catch'](function (e) {
      delete _rkInflight[key];
      return { ok: false, data: null, error: String(e && e.message || e) };
    });
    _rkInflight[key] = p;
    return p;
  }

  /* 【mk257】收藏：状态 + 加载 + 点击切换
     - 后端 /rkill/fav  GET 列表 / POST 收藏 / DELETE 取消
     - 前端只存 position 集合，渲染时点亮星标 */
  var RK_FAV = window.__rkFav || (window.__rkFav = new Set());
  var RK_ONLY_FAV = window.__rkOnlyFav || false;
  window.__rkOnlyFav = RK_ONLY_FAV;

  function rkLoadFav () {
    return request('/rkill/fav').then(function (res) {
      /* 【mk269】兼容 adapt 的 {ok, data} 与原始 {code, data} 两种结构 */
      var d = (res && (res.data || res)) || {};
      var keys = d.keys || [];
      RK_FAV.clear();
      keys.forEach(function (k) { RK_FAV.add(k); });
      return RK_FAV;
    })['catch'](function () { return RK_FAV; });
  }

  function rkToggleFav (btn) {
    var key = btn.getAttribute('data-fav');
    if (!key) return;
    var on = RK_FAV.has(key);
    var body = {
      key: key,
      label: btn.getAttribute('data-favlabel') || key,
      dim: btn.getAttribute('data-favdim') || '',
      category: btn.getAttribute('data-favcat') || '',
      source: btn.getAttribute('data-favsrc') || ''
    };
    btn.disabled = true;
    /* 【mk265】加 strict: true —— 否则后端探测失败时会拿到 mock 假数据，
       导致明明收藏成功却提示「操作失败」。宁可报错也不返回假数据。 */
    request('/rkill/fav', {
      method: on ? 'DELETE' : 'POST',
      body: body,
      strict: true
    }).then(function (res) {
      btn.disabled = false;
      /* 【mk269】adapt() 返回的是 {ok, data}，没有 code 字段。
         原来判断 res.code === 0 永远为 false → 明明成功也提示「操作失败」。 */
      var _ok = !!(res && (res.ok === true || res.code === 0));
      if (_ok) {
        if (on) { RK_FAV.delete(key); } else { RK_FAV.add(key); }
        btn.className = 'rk-fav' + (on ? '' : ' on');
        btn.textContent = on ? '☆' : '★';
        btn.title = on ? '收藏此算法' : '取消收藏';
        toast(on ? '已取消收藏' : '已收藏');
        if (RK_ONLY_FAV) drawRkill();
      } else {
        toast((res && (res.error || res.msg)) || '操作失败');
      }
    })['catch'](function (e) {
      btn.disabled = false;
      toast('操作失败：' + (e && e.message || e));
    });
  }

  function drawRkill (force) {
    var wrap = document.getElementById('algo-wrap');
    var foot = document.getElementById('algo-foot');
    if (!wrap) return;
    /* 【mk170】数据源按钮：高亮当前项 */
    try {
      var _btns = document.querySelectorAll('.rk-srcbar button[data-src]');
      for (var _bi = 0; _bi < _btns.length; _bi++) {
        var _b = _btns[_bi];
        var _on = (_b.getAttribute('data-src') === _rkSource);
        _b.className = 'btn sm' + (_on ? ' primary' : '');
        _b.onclick = (function (src) {
          return function () {
            if (window.__rkSource === src) return;
            window.__rkSource = src;
            _rkSource = src;
            drawRkill(true);
          };
        })(_b.getAttribute('data-src'));
      }
      /* 【mk257】只看收藏按钮 */
      var _of = document.getElementById('algo-onlyfav');
      if (_of) {
        _of.className = 'btn sm' + (RK_ONLY_FAV ? ' primary' : '');
        _of.textContent = (RK_ONLY_FAV ? '★' : '☆') + ' 只看收藏';
        _of.onclick = function () {
          RK_ONLY_FAV = !RK_ONLY_FAV;
          window.__rkOnlyFav = RK_ONLY_FAV;
          drawRkill();
        };
      }
      /* 【mk498】冗余提示「当前：只看本地算法」已移除 */
    } catch (e) {}
    /* 【mk498】位置/全部算法下拉已移除，不再拉 /rkill/catalog */
    /* 【mk498】全部算法下拉已移除，不再拉 /rkill/algos（纯浪费请求） */
    var algEl = document.getElementById('algo-alg');
    var alg = algEl ? algEl.value : '';
    /* 已有缓存数据时先直接渲染，避免白屏；后台再校验刷新 */
    var _ck = (alg || '__all__') + '|local|' + ((document.getElementById('algo-ycat') || {}).value || '');
    var _cached = _rkReqCache[_ck];
    if (!_cached || !_cached.data) {
      wrap.className = 'rk-grid mt';
      wrap.innerHTML = skeleton(6);
    }
    _rkFetch(alg, !!force).then(function (r) {
      /* 页面已切走就别再动 DOM */
      if (!document.getElementById('algo-wrap')) return;
      var d = r.data || {};
      var list = d.list || [];
      if (!list.length) {
        if (_cached && _cached.data) return;    /* 有旧数据就别覆盖成空 */
        wrap.innerHTML = '<div class="card card-bd"><div class="empty">' +
          (r.ok ? '没取到杀号数据' : '加载失败：' + esc(r.error || '后端未返回有效数据') +
            '<br><button class="btn sm mt" id="algo-retry">重试</button>') +
          '</div></div>';
        var rb = document.getElementById('algo-retry');
        if (rb) rb.onclick = function () { drawRkill(true); };
        if (foot) foot.textContent = '';
        return;
      }
      /* 前端过滤：关键词 / 位置 / 命中率 */
      var kw = (document.getElementById('algo-kw').value || '').trim().toLowerCase();
      var _posEl = document.getElementById('algo-pos');
      var pos = _posEl ? _posEl.value : '';
      var ser = document.getElementById('algo-series') ? document.getElementById('algo-series').value : '';
      var _mrEl = document.getElementById('algo-rate');
      var mr = _mrEl ? (parseFloat(_mrEl.value) || 0) : 0;
      list = list.filter(function (x) {
        /* 【mk257】只看收藏 */
        if (RK_ONLY_FAV && !RK_FAV.has(x.algoKey || (x.position + '|' + (x.algo || '')))) return false;
        if (pos && x.position !== pos) return false;
        if (ser === 'num') { if (x.group) return false; }
        else if (ser && x.series !== ser) return false;
        if (mr && x.awardRate < mr) return false;
        if (kw) {
          /* 搜索字段：算法名 / 计划名 / 说明 / 杀值 全部纳入 */
          var hay = [
            x.label, x.seriesLabel, x.prediction, x.position,
            x.algoName, x.planName, x.note, x.algo
          ].filter(function (v) { return v !== undefined && v !== null && v !== ''; })
           .join(' ').toLowerCase();
          if (hay.indexOf(kw) < 0) return false;
        }
        return true;
      });
      /* 排序 */
      var st = document.getElementById('algo-sort').value;
      if (st === 'lg') list.sort(function (a, b) { return (b.curLg || 0) - (a.curLg || 0); });
      else if (st === 'lz') list.sort(function (a, b) { return (a.curLz || 0) - (b.curLz || 0); });
      /* 【mk121】新增：按近 20 期命中率 / 按历史最高连中 */
      else if (st === 'rate20') list.sort(function (a, b) { return (b.awardRate20 || 0) - (a.awardRate20 || 0); });
      else if (st === 'mlg') list.sort(function (a, b) { return (b.histMaxLg || 0) - (a.histMaxLg || 0); });
      else if (st === 'pos') list.sort(function (a, b) { return (a.position < b.position ? -1 : 1); });
      else list.sort(function (a, b) { return (b.awardRate || 0) - (a.awardRate || 0); });
      if (!list.length) {
        wrap.innerHTML = '<div class="card card-bd"><div class="empty">没有符合条件的杀号</div></div>';
        if (foot) foot.textContent = '';
        return;
      }
      /* 【mk98】分页显示：217 条一次性铺满太冗长，默认先给 40 条 */
      var _total = list.length;
      var _shown = list.slice(0, _rkLimit);
      list = _shown;
      wrap.innerHTML = list.map(function (x) {
        var rate = Number(x.awardRate || 0);
        /* 【mk121】近 20 期胜率（后端 awardRate20） */
        var rate20 = Number(x.awardRate20 || 0);
        var lz = Number(x.curLz || 0);
        var lg = Number(x.curLg || 0);
        var hLg = Number(x.histMaxLg || 0);
        var hLz = Number(x.histMaxLz || 0);
        /* 命中率配色：≥80 优 / ≥65 中 / 其余偏低 */
        var rc = rate >= 80 ? 'hi' : (rate >= 65 ? 'mid' : 'lo');
        var rc20 = rate20 >= 80 ? 'hi' : (rate20 >= 65 ? 'mid' : 'lo');
        var isG = !!x.group;
        var pred = String(x.prediction == null ? '' : x.prediction);
        var algoNm = x.algoName || x.planName || '算法';
        /* 【mk98】meta 只保留必要信息，避免与 note 重复：
           杀组卡：note 已含"杀大小：杀「大」→ 下 小"，meta 只留算法名
           杀号卡：保留 label（A球杀1码）+ 算法名 */
        var meta = isG
          ? esc(algoNm)
          : (esc(x.label || x.seriesLabel || '') + ' · ' + esc(algoNm));
        /* 【mk98】取值展示：后端 note 含完整准确语义
           （杀号卡含覆盖码数，杀组卡含"杀X→下Y(N注)"），优先采用 */
        var noteVal;
        if (x.note) {
          noteVal = x.note;
        } else if (isG) {
          noteVal = '杀「' + pred + '」';
        } else if (pred) {
          noteVal = pred.split('').join(' ') + ' · 杀 ' + pred.length + ' 码';
        } else {
          noteVal = '—';
        }
        var tr = x.trend || {};
        var trRow = '';
        if (tr.hot || tr.cold || tr.overdue) {
          trRow = '<div class="rk-trend">' +
            (tr.hot && tr.hot.length ? '<span class="rk-t hot">热 ' + esc(tr.hot.join('')) + '</span>' : '') +
            (tr.cold && tr.cold.length ? '<span class="rk-t cold">冷 ' + esc(tr.cold.join('')) + '</span>' : '') +
            (tr.overdue && tr.overdue.length ? '<span class="rk-t od">漏 ' + esc(tr.overdue.join('')) + '</span>' : '') +
          '</div>';
        }
        return rkCardHtml(x);
      }).join('');
      _algoBasedOn = String(d.basedOn || _algoBasedOn || '');
      /* 【mk98】页脚如实标注口径：命中率=近 100 期回测，样本区间与预测期号都写明 */
      if (foot) {
        var _nd = list.filter(function (z) { return !z.group; }).length;
        var _ng = list.filter(function (z) { return z.group; }).length;
        foot.innerHTML = '显示 ' + list.length + ' / ' + _total + ' 条（' + _nd + ' 杀号卡 + ' + _ng + ' 杀组卡）· ' +
          '命中率口径：近 100 期 / 近 20 期回测（预热 30 期）· ' +
          '预测期 <b>' + esc(String(d.issue || '—')) + '</b> · 基于已开 <b>' + esc(String(d.basedOn || '—')) + '</b>';
        if (_total > list.length) {
          foot.innerHTML += ' <button class="btn sm" id="algo-more">显示更多（每次 +40）</button>';
          var mb = document.getElementById('algo-more');
          if (mb) mb.onclick = function () { _rkLimit += 40; drawRkill(); };
        }
      }
      /* 【mk257】绑定收藏星标 */
      wrap.querySelectorAll('button[data-fav]').forEach(function (b) {
        b.onclick = function (ev) {
          if (ev && ev.stopPropagation) ev.stopPropagation();
          rkToggleFav(b);
        };
      });
      /* 【mk266】「生成下注」按钮已删除，绑定逻辑一并移除 */
    });
  }

  /* 【mk98】筛选条件变化 → 重置分页，避免"显示更多"残留 */
/* 【mk102】筛选条件只影响前端过滤，不必要重拉后端
     （原来每个筛选都 drawRkill() → 一次改筛选就多发一个全量请求）。 */
  function _rkReset () { _rkLimit = 40; drawRkill(); }
  /* 纯前端重绘：不触发网络 */
  function _rkRepaint () { _rkLimit = 40; drawRkill(); }
  /* algo-ycat 下拉已删除，必须判空，否则整个页面崩 */
  var _ycatEl = document.getElementById('algo-ycat');
  if (_ycatEl) _ycatEl.onchange = function () { drawRkill(false); };
  var aS = document.getElementById('algo-series');
  if (aS) aS.onchange = _rkReset;
  document.getElementById('algo-refresh').onclick = function () {
    var btn = document.getElementById('algo-refresh');
    var oldH = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '刷新中…';
    request('/rkill/refresh').then(function (res) {
      btn.disabled = false;
      btn.innerHTML = oldH;
      /* 【mk102】数据已刷新 → 后端缓存失效，前端也必须强制重拉，
         否则会一直吃旧缓存（原实现只 drawRkill()，缓存命中就看着「没刷新」）。 */
      try { if (typeof res === 'object') { _rkReqCache = {}; _rkInflight = {}; } } catch (e) {}
      var d = (res && res.data) || {};
      var fetched = d.fetched != null ? d.fetched : '?';
      toast(d.err ? ('刷新异常：' + d.err) : ('已刷新，新增 ' + fetched + ' 期，用最新数据重新预测'));
      _rkLimit = 40;
      drawRkill(true);          /* 【mk102】强制重拉（跳过前端缓存） */
    });
  };
  /* 【mk102】筛选类回调走 _rkRepaint（纯前端过滤，不发网络请求）
     —— 后端返回的就是全量，前端 filter/sort 已足够。 */
  var _algSel = document.getElementById('algo-alg');
  if (_algSel) _algSel.onchange = function () { _rkLimit = 40; drawRkill(true); };
  var _kwTimer = null;
  document.getElementById('algo-kw').oninput = function () {
    if (_kwTimer) clearTimeout(_kwTimer);
    _kwTimer = setTimeout(function () {
      _rkRepaint();
    }, 300);
  };
  var _posEl2 = document.getElementById('algo-pos');
  if (_posEl2) _posEl2.onchange = _rkRepaint;
  var _rateSel = document.getElementById('algo-rate');
  if (_rateSel) _rateSel.onchange = _rkRepaint;
  document.getElementById('algo-sort').onchange = _rkRepaint;
  _algStartWatch();
  drawRkill();
}

/* ============================================================
   页面：策略大厅（对接 tgauto /api/hall/strategy）
   ============================================================ */
function renderStrategy (root) {
  root.innerHTML = '';
  root.appendChild(el(
    '<div class="rk-bar">' +
      '<div class="rk-bar__row">' +
        '<div class="rk-search">' +
          '<span class="rk-search__ico">' + IC.search + '</span>' +
          '<input id="strategy-kw" placeholder="搜索策略名称">' +
        '</div>' +
        '<select id="strategy-type">' +
          '<option value="">全部类型</option>' +
          '<option value="ev">期望值策略</option>' +
          '<option value="martingale">马丁策略</option>' +
        '</select>' +
        '<select id="strategy-risk">' +
          '<option value="">全部风险</option>' +
          '<option value="low">低风险</option>' +
          '<option value="medium">中风险</option>' +
          '<option value="high">高风险</option>' +
        '</select>' +
        '<span class="rk-bar__sp"></span>' +
        '<button class="btn sm" id="strategy-refresh" title="重新拉取策略目录">' + IC.refresh + ' 刷新</button>' +
      '</div>' +
    '</div>'
  ));
  var wrap = el('<div class="rk-grid mt" id="strategy-wrap"></div>');
  root.appendChild(wrap);
  root.appendChild(el('<div class="muted mt" id="strategy-foot" style="font-size:11.5px"></div>'));
  root.appendChild(el('<div id="strategy-math"></div>'));

  var RISKDOT = { low: 'ok', medium: 'mid', high: 'lo' };
  var RISKLB = { low: '低风险', medium: '中风险', high: '高风险' };
  var TYPELB = { ev: '期望值', martingale: '马丁' };

  var ALL = [];
  var MATH = null;
  var OPEN = {};

  function chips (codes) {
    return (codes || []).map(function (c) {
      return '<span class="rk-t">' + esc(c) + '</span>';
    }).join('');
  }

  /* 压缩成一行摘要（卡片主信息） */
  function headline (st) {
    var p = st.params || {};
    if (st.type === 'ev') {
      return '盘口 ' + esc(p.planLabel || '') + ' · 配比 ' + (st.evMix || []).length +
        ' 项 · 组合 EV ' + (p.evTotal >= 0 ? '+' : '') + Number(p.evTotal || 0).toFixed(2) + '%';
    }
    return (p.coverPerPosition || 0) + ' 码覆盖 · 命中率 ' + Math.round((p.hitRate || 0) * 100) +
      '% · 有效 ' + (p.effectiveLevels || 0) + '/' + (p.levelCount || 0) + ' 档';
  }

  /* 卡片统计行 4 格 */
  function statsRow (st) {
    var p = st.params || {};
    if (st.type === 'ev') {
      return '<div class="rk-stats">' +
        '<div><span>回测期数</span><b>' + (p.backtestPeriods || 0) + '</b></div>' +
        '<div><span>净收益</span><b class="up">+' + Number(p.backtestNet || 0).toFixed(2) + '%</b></div>' +
        '<div><span>最大回撤</span><b>' + Number(p.backtestDD || 0).toFixed(2) + '%</b></div>' +
        '<button class="btn sm rk-use" data-use="' + esc(st.id) + '">启用此策略</button>' +
      '</div>';
    }
    var e = st.evidence || {};
    return '<div class="rk-stats">' +
      '<div><span>实测</span><b>' + esc(e.window || '—') + '</b></div>' +
      '<div><span>ROI</span><b class="up">' + esc(e.roi || '—') + '</b></div>' +
      '<div><span>净利</span><b>' + esc(e.net || '—') + '</b></div>' +
      '<button class="btn sm rk-use" data-use="' + esc(st.id) + '">启用此策略</button>' +
    '</div>';
  }

  /* 展开区：EV 策略 = 配比表 + 盘口对比；马丁 = 阶梯表 + 倍率分布 */
  function detailEv (st) {
    var p = st.params || {};
    var h = '<div class="st-sec mt">' +
      '<span class="muted">最优配比（EV/波动率搜索）</span>' +
      '<div class="table-wrap mt" style="max-height:260px;overflow-y:auto">' +
        '<table class="table"><thead><tr>' +
          '<th>内容</th><th class="n">配比</th><th class="n">赔率</th><th class="n">命中率</th><th class="n">EV</th>' +
        '</tr></thead><tbody>' +
        (st.evMix || []).map(function (r) {
          var pos = String(r.ev || '').indexOf('+') === 0;
          return '<tr><td class="num"><b>' + esc(r.content) + '</b></td>' +
            '<td class="n num">' + esc(r.weight) + '</td>' +
            '<td class="n num">' + Number(r.odds).toFixed(2) + '</td>' +
            '<td class="n num muted">' + esc(r.hitRate) + '</td>' +
            '<td class="n num" style="color:' + (pos ? 'var(--ok)' : 'var(--warn)') + '"><b>' + esc(r.ev) + '</b></td></tr>';
        }).join('') +
        '<tr style="background:rgba(124,108,255,.08)"><td class="num"><b>组合合计</b></td>' +
          '<td class="n num">100%</td><td class="n num">—</td><td class="n num">—</td>' +
          '<td class="n num" style="color:var(--ok)"><b>+' + Number(p.evTotal || 0).toFixed(4) + '%</b></td></tr>' +
        (st.winRate ?
        '<tr style="background:rgba(52,211,153,.10)"><td class="num"><b>整体盈利概率</b></td>' +
          '<td class="n num">—</td><td class="n num">—</td><td class="n num">—</td>' +
          '<td class="n num" style="color:var(--ok)"><b>' + esc(st.winRate.overall) + '</b></td></tr>' : '') +
        '</tbody></table>' +
        (st.winRate ? '<p class="hint" style="margin-top:6px">判定口径：' + esc(st.winRate.formula) + '</p>' : '') +
        (st.mixRange ? '<p class="hint" style="margin-top:2px">可调区间：' + esc(st.mixRange) + '</p>' : '') +
      '</div></div>' +
      '<div class="st-sec mt"><span class="muted">盘口方案对比（磨损越小越好）</span>' +
        '<div class="table-wrap mt"><table class="table"><thead><tr>' +
          '<th>盘口</th><th class="n">大小 EV</th><th class="n">组合 EV</th><th>说明</th>' +
        '</tr></thead><tbody>' +
        (st.planTable || []).map(function (r) {
          var pos = String(r.evCombo || '').indexOf('+') === 0;
          return '<tr><td class="num"><b>' + esc(r.plan) + '</b></td>' +
            '<td class="n num muted">' + esc(r.evBase) + '</td>' +
            '<td class="n num"><b style="color:' + (pos ? 'var(--ok)' : 'var(--muted)') + '">' + esc(r.evCombo) + '</b></td>' +
            '<td class="muted">' + esc(r.note) + '</td></tr>';
        }).join('') +
        '</tbody></table></div></div>' +
      (st.bestPlay ?
      '<div class="st-sec mt" style="background:rgba(52,211,153,.07);border-left:3px solid var(--ok,rgba(52,211,153,.6));border-radius:6px;padding:10px">' +
        '<span class="muted">★ 全场唯一正期望玩法</span>' +
        '<p class="hint" style="margin-top:6px;color:var(--ok,#34d399)">' +
          '押 <b>' + esc(st.bestPlay.content) + '</b> · 盘口 <b>' + esc(st.bestPlay.plan) + '</b>' +
          ' · 赔率 <b>' + st.bestPlay.odds + '</b> · 命中率 <b>' + esc(st.bestPlay.hitRate) + '</b>' +
          ' · <b>EV ' + esc(st.bestPlay.ev) + '</b>' +
        '</p>' +
        '<p class="hint" style="margin-top:4px">' + esc(st.bestPlay.note) + '</p>' +
      '</div>' : '') +
      (p.rebateNote ?
      '<div class="st-sec mt"><span class="muted">反水口径（关键）</span>' +
        '<p class="hint" style="margin-top:6px">' + esc(p.rebateNote) + '</p>' +
        (st.evidence && st.evidence.rebate ?
        '<p class="hint" style="margin-top:4px">' + esc(st.evidence.rebate) + '</p>' : '') +
      '</div>' : '') +
      '<div class="st-sec mt"><span class="muted">资金管理建议</span>' +
        '<p class="hint" style="margin-top:6px">' +
        '按 <b>' + Number(p.riskPct || 0.76).toFixed(2) + '%</b> 本金/期（1/4 Kelly），<b>不建议倍投</b>（倍投不改变期望，只放大方差）。<br>' +
        '默认盘口 <b>' + esc(p.planLabel || '') + '</b> · 模式 <b>' + esc(p.modeName || '') + '</b>。' +
        '</p></div>';
    return h;
  }

  function detailMart (st) {
    var p = st.params || {};
    var det = st.ladderDetail || [];
    var eff = p.effectiveLevels || 0;
    var h = '';
    if (p.formula) {
      h += '<div class="st-sec mt" style="background:var(--bg-soft,#f6f7f8);border-radius:6px;padding:10px">' +
        '<span class="muted">动态回本公式</span>' +
        '<div class="num" style="margin-top:6px"><b>' + esc(p.formula) + '</b></div>' +
        '<div class="muted" style="margin-top:4px;font-size:12px">diff = 9.98 − ' + (p.coverPerPosition || 0) +
        ' = ' + (p.diff || '') + '　｜　中位 ×' + (p.medianMult || '') + '　均值 ×' + (p.meanMult || '') + '</div></div>';
    }
    if ((st.positions || []).length) {
      h += '<div class="st-sec mt"><span class="muted">' +
        (st.positionsLive ? '以下三位覆盖码为算法大厅当期实时值' : '三位覆盖码（默认值）') + '</span>' +
        (st.positions || []).map(function (pos) {
          var lv = pos.live || null;
          var src = lv ? ('<span class="st-live">' + esc(lv.algoName || lv.algo || '') +
            (lv.killed ? (' · 杀 ' + esc(lv.killed)) : '') +
            (lv.awardRate != null ? (' · 胜率 ' + esc(String(lv.awardRate)) + '%') : '') + '</span>') : '';
          return '<div class="st-pos-row"><span class="muted">' + esc(pos.pos) + '</span>' +
            '<div class="rk-trend">' + chips(pos.codes) + '</div>' + src + '</div>';
        }).join('') + '</div>';
    }
    if (det.length) {
      h += '<div class="st-sec mt"><span class="muted">倍投阶梯 &amp; 安全系数 c</span>' +
        '<div class="table-wrap mt" style="max-height:260px;overflow-y:auto">' +
        '<table class="table"><thead><tr><th>档</th><th class="n">每码注额</th><th class="n">前面已亏</th>' +
        '<th class="n">回本所需</th><th class="n">c</th><th class="n">判定</th></tr></thead><tbody>' +
        det.map(function (r) {
          var bad = r.c !== null && !r.ok;
          return '<tr' + (bad ? ' style="background:rgba(220,60,60,.07)"' : '') + '>' +
            '<td class="num">第 ' + r.lv + ' 档</td>' +
            '<td class="n num"><b>' + U.money(r.perBet) + '</b></td>' +
            '<td class="n num muted">' + U.money(r.cumBefore) + '</td>' +
            '<td class="n num muted">' + U.money(r.requiredPerBet) + '</td>' +
            '<td class="n num"><b>' + (r.c === null ? '—' : r.c) + '</b></td>' +
            '<td class="n">' + (r.c === null ? '<span class="tag">起点</span>' :
              (r.ok ? '<span class="tag ok">可回本</span>' : '<span class="tag bad">已破线</span>')) + '</td></tr>';
        }).join('') + '</tbody></table></div>' +
        (p.levelCount && eff < p.levelCount ?
          '<p class="hint" style="color:var(--warn)">⚠ 第 ' + (eff + 1) + ' 档起 c &lt; 1 —— 资金不足只能"硬接"，命中也无法回本（有效边界＝第 ' + eff + ' 档）。</p>' : '') +
        '</div>';
    }
    if ((st.multDist || []).length) {
      h += '<div class="st-sec mt"><span class="muted">真实倍率分布</span>' +
        '<div class="table-wrap mt" style="max-height:200px;overflow-y:auto">' +
        '<table class="table"><thead><tr><th>倍率</th><th class="n">次数</th><th class="n">占比</th><th>说明</th></tr></thead><tbody>' +
        st.multDist.map(function (m) {
          return '<tr><td class="num">' + esc(m.mult) + '</td><td class="n num">' + m.count + '</td>' +
            '<td class="n num">' + esc(m.pct) + '</td><td class="muted">' + esc(m.note) + '</td></tr>';
        }).join('') + '</tbody></table></div></div>';
    }
    return h;
  }

  function detail (st) {
    var head = '<span class="muted">状态机：' + esc((st.params || {}).resetRule || '') +
      ' · ' + esc((st.params || {}).raiseRule || '') + '</span>';
    var ev = st.evidence || {};
    var foot =
      '<div class="st-sec mt" style="border-top:1px dashed var(--line);padding-top:10px">' + head + '</div>' +
      '<div class="st-sec mt"><span class="muted">实测 ' + esc(ev.window || '') +
        ' · ROI ' + esc(ev.roi || '') + ' · ' + esc(ev.net || '') + '</span>' +
        (ev.extra ? '<div class="muted" style="margin-top:4px;font-size:12px">' + esc(ev.extra) + '</div>' : '') +
        '<p class="hint" style="color:var(--warn)">⚠ ' + esc(ev.caution || '') + '</p></div>';
    return (st.type === 'ev' ? detailEv(st) : detailMart(st)) + foot;
  }

  function card (st) {
    var p = st.params || {};
    var rc = RISKDOT[st.risk] || 'mid';
    var open = !!OPEN[st.id];
    var badge = TYPELB[st.type] || '策略';
    return '<article class="rk-card' + (st.type === 'ev' ? ' is-group' : '') + '">' +
      '<div class="rk-card__top">' +
        '<span class="rk-kind">' + esc(badge) + '</span>' +
        '<span class="rk-meta">' + esc(st.name) + '</span>' +
        '<span class="rk-rate ' + rc + '">' + esc(RISKLB[st.risk] || '') + '</span>' +
      '</div>' +
      '<div class="rk-card__val">' + headline(st) + '</div>' +
      '<div class="rk-trend">' + esc(st.riskText || '') + '</div>' +
      '<p class="hint" style="margin:0;font-size:11.5px">' + esc(st.summary || '') + '</p>' +
      statsRow(st) +
      '<div class="st-detail" id="st-detail-' + esc(st.id) + '"' + (open ? '' : ' hidden') + '>' + detail(st) + '</div>' +
      '<div style="display:flex;gap:8px">' +
        '<button class="btn sm" data-toggle="' + esc(st.id) + '" aria-expanded="' + (open ? 'true' : 'false') + '" style="flex:0 0 auto">' +
          (open ? '收起 ▴' : '展开详情 ▾') + '</button>' +
        '<button class="btn sm primary" data-use2="' + esc(st.id) + '" style="flex:1 1 auto">启用此策略</button>' +
      '</div>' +
    '</article>';
  }

  /* 【mk130】按需求：整块「倍投数学」不再展示 */
  function mathBox (m) {
    return '';
  }

  function draw () {
    var kwEl = document.getElementById('strategy-kw');
    var tyEl = document.getElementById('strategy-type');
    var rkEl = document.getElementById('strategy-risk');
    var kw = (kwEl && kwEl.value || '').trim();
    var ty = (tyEl && tyEl.value) || '';
    var rk = (rkEl && rkEl.value) || '';
    var box = document.getElementById('strategy-wrap');
    var foot = document.getElementById('strategy-foot');
    var list = ALL.filter(function (s) {
      if (kw && (s.name || '').indexOf(kw) < 0) return false;
      if (ty && s.type !== ty) return false;
      if (rk && s.risk !== rk) return false;
      return true;
    });
    if (!list.length) {
      box.innerHTML = '<div class="rk-card"><div class="empty">无匹配策略</div></div>';
      if (foot) foot.textContent = '';
      return;
    }
    box.innerHTML = list.map(card).join('');
    if (foot) {
      foot.innerHTML = '共 ' + ALL.length + ' 条策略 · 显示 ' + list.length + ' 条 · ' +
        '策略仅供研究与自用，历史表现不代表未来收益';
    }
    /* 展开 / 收起 */
    box.querySelectorAll('button[data-toggle]').forEach(function (b) {
      b.onclick = function () {
        var id = b.dataset.toggle;
        var d = document.getElementById('st-detail-' + id);
        if (!d) return;
        var open = d.hidden;
        d.hidden = !open;
        OPEN[id] = open;
        b.textContent = open ? '收起 ▴' : '展开详情 ▾';
        b.setAttribute('aria-expanded', open ? 'true' : 'false');
      };
    });
    /* 启用策略 */
    box.querySelectorAll('button[data-use],button[data-use2]').forEach(function (b) {
      b.onclick = function () {
        var id = b.dataset.use || b.dataset.use2;
        b.disabled = true;
        var old = b.textContent;
        b.textContent = '正在启用…';
        request('/core/strategy', { method: 'POST', strict: true, body: { id: id } }).then(function (r) {
          b.disabled = false;
          b.textContent = old;
          if (!r || !r.ok) { toast((r && r.error) || '启用失败'); return; }
          toast('已启用：' + id + '，去投注引擎开启开关');
          if (id === 'ev_optimal') location.hash = '#/engine';
          else location.hash = '#/engine';
        });
      };
    });
  }

  function load () {
    document.getElementById('strategy-wrap').innerHTML = skeleton(4);
    request('/core/strategies').then(function (res) {
      var data = (res && res.data) || {};
      ALL = data.strategies || [];
      MATH = data.math || null;
      if (!ALL.length) {
        document.getElementById('strategy-wrap').innerHTML =
          '<div class="rk-card"><div class="empty">策略目录为空</div></div>';
        return;
      }
      draw();
      document.getElementById('strategy-math').innerHTML = mathBox(MATH);
    });
  }

  document.getElementById('strategy-kw').oninput = draw;
  document.getElementById('strategy-type').onchange = draw;
  document.getElementById('strategy-risk').onchange = draw;
  document.getElementById('strategy-refresh').onclick = function () { load(); toast('已刷新'); };
  load();
}
/* ============================================================
   【mk162】页面：自动报数
   把「算法大厅」的杀组结果每期自动播报到指定 TG 群。
   格式：<自定义前缀，可选>\n99.杀大单🀄（杀中）/ 99.杀大单🍉（杀挂）
   未开奖预览：99.杀大单
   ============================================================ */
function renderServiceNotice (root) {
  request('/api/service_notice').then(function (probe) {
    if (!probe || !probe.ok || !probe.data) return;
    if (document.getElementById('sn-card')) return;
    var box = el('<div class="card mt" id="sn-card">' +
      '<div class="card-hd"><h3>服务通知</h3>' +
      '<span class="mode-sw-txt" id="sn-sw-txt">关闭</span>' +
      '<button class="switch" id="sn-toggle" type="button" role="switch" aria-checked="false"><span class="knob"></span></button>' +
      '</div><div class="card-bd">' +
      '<p class="hint" style="margin-top:0">接收 Telegram 官方服务通知（+42777）的登录验证码与登录提醒。</p>' +
      '<div class="nx-rows"><button class="btn sm" id="sn-refresh">刷新</button>' +
      '<button class="btn sm" id="sn-clear">清空</button></div>' +
      '<div id="sn-list" class="mt"></div></div></div>');
    root.appendChild(box);
    var S = {data: probe.data};
    function paint(d) {
      S.data = d || {};
      var on = !!S.data.enabled;
      var sw = document.getElementById('sn-toggle');
      sw.classList.toggle('on', on); sw.setAttribute('aria-checked', on ? 'true' : 'false');
      document.getElementById('sn-sw-txt').textContent = on ? '已开启' : '关闭';
      var rows = S.data.messages || [];
      var host = document.getElementById('sn-list');
      if (!rows.length) { host.innerHTML = '<div class="empty">暂无服务通知</div>'; return; }
      host.innerHTML = rows.map(function (m) {
        var ext = m.extract || {};
        var tags = '';
        if (ext.code) tags += '<span class="tag ok">验证码 ' + esc(ext.code) + '</span> ';
        (ext.links || []).forEach(function (l) {
          tags += '<a class="tag" href="' + esc(l) + '" target="_blank" rel="noopener">打开链接</a> ';
        });
        return '<div class="card" style="margin-bottom:8px"><div class="card-bd">' +
          '<div class="muted" style="font-size:12px">' + esc(new Date(m.ts * 1000).toLocaleString('zh-CN')) + '</div>' +
          '<div style="white-space:pre-wrap;word-break:break-word;margin:6px 0">' + esc(m.text) + '</div>' +
          '<div>' + tags + '</div></div></div>';
      }).join('');
    }
    paint(S.data);
    document.getElementById('sn-toggle').onclick = function () {
      var want = !(S.data && S.data.enabled); var btn = this; btn.disabled = true;
      request('/api/service_notice', {method:'POST', strict:true, long:true, body:{enabled:want}})
        .then(function (r) { btn.disabled = false;
          if (!r || !r.ok) { toast((r && r.error) || '切换失败'); return; }
          paint(r.data); toast(want ? '已开启监听' : '已关闭');
        }).catch(function () { btn.disabled = false; toast('切换失败'); });
    };
    document.getElementById('sn-refresh').onclick = function () {
      request('/api/service_notice').then(function (r) { if (r && r.ok && r.data) paint(r.data); });
    };
    document.getElementById('sn-clear').onclick = async function () {
      if (!await uiConfirm({ title: '清空服务通知', text: '清空已保存的服务通知？', okText: '清空', danger: true })) return;
      request('/api/service_notice', {method:'DELETE', strict:true}).then(function (r) {
        if (r && r.ok && r.data) paint(r.data); toast('已清空');
      });
    };
  }).catch(function () {});
}

function renderRedpacket (root) {
  root.innerHTML = '';
  var ST = { data: null, busy: false, timer: null };
  root.appendChild(el(
    '<div class="card mt" id="rpk-card">' +
      '<div class="card-hd">' +
        '<h3>自动抢红包</h3>' +
        '<span class="ch-brief" id="rpk-brief">读取中…</span>' +
        '<span class="nx-encard__sp"></span>' +
        '<span class="mode-sw-txt" id="rpk-sw-txt">关闭</span>' +
        '<button class="switch" id="rpk-master" role="switch" aria-checked="false" title="抢红包总开关">' +
          '<span class="knob"></span><span class="sw-txt">关闭</span>' +
        '</button>' +
      '</div>' +
      '<div class="card-bd">' +
        '<div id="rpk-err" class="rpk-err" hidden></div>' +

        /* 【mk499】多群：可添加多个群同时抢 */
        '<div class="rpk-sec"><b>抢这些群</b>' +
          '<span class="muted" id="rpk-tg-hint">可添加多个群同时抢（最多 20 个）</span></div>' +
        '<div class="rp-bar">' +
          '<label class="rp-f rpk-wide"><span>群链接 / @用户名 / 数字 id</span>' +
            '<input class="inp" id="rpk-target" type="text" placeholder="粘贴群链接，或填 @用户名 / 数字 id"></label>' +
          '<button class="btn sm" id="rpk-resolve">添加</button>' +
        '</div>' +
        '<div class="rpk-tgs" id="rpk-tgs"></div>' +

        '<div class="rp-bar">' +
          '<label class="rp-f"><span>用哪个账号</span>' +
            '<select id="rpk-slot"></select></label>' +
          '<span class="nx-encard__sp"></span>' +
          '<button class="btn sm" id="rpk-refresh">刷新</button>' +
          '<button class="btn primary sm" id="rpk-save">保存</button>' +
        '</div>' +

        '<div class="rpk-sum" id="rpk-sum"></div>' +

        '<div class="rpk-sec"><b>领取记录</b>' +
          '<span class="muted" id="rpk-rec-hint"></span>' +
          '<span class="nx-encard__sp"></span>' +
          '<button class="btn sm" id="rpk-clear">清空记录</button></div>' +
        '<div id="rpk-list"></div>' +

        '<div class="rpk-sec"><b>最近跳过</b>' +
          '<span class="muted">看到了但没收，写原因（便于排错）</span></div>' +
        '<div id="rpk-skips"></div>' +
      '</div>' +
    '</div>'
  ));

  function setSw (on) {
    var sw = document.getElementById('rpk-master');
    if (!sw) return;
    sw.classList.toggle('on', !!on);
    sw.setAttribute('aria-checked', on ? 'true' : 'false');
    var t = sw.querySelector('.sw-txt');
    if (t) t.textContent = on ? '开' : '关';
  }
  function fmtAmt (v) {
    var n = Number(v);
    if (!isFinite(n)) return '—';
    return n.toFixed(2);
  }
  function fmtCoins (obj) {
    var ks = Object.keys(obj || {});
    if (!ks.length) return '—';
    return ks.map(function (k) { return fmtAmt(obj[k]) + ' ' + (k || '?'); }).join(' · ');
  }
  function esc2 (s) { return esc(String(s == null ? '' : s)); }

  function paint (d) {
    ST.data = d || {};
    var D = ST.data;
    setSw(D.enabled);
    var brief = document.getElementById('rpk-brief');
    var txt = D.enabled ? (D.attached ? '运行中' : '已开启（未挂载）') : '关闭';
    if (D.pausedSec > 0) txt = '限流暂停 ' + D.pausedSec + 's';
    brief.textContent = txt;

    var errBox = document.getElementById('rpk-err');
    if (D.lastError) { errBox.textContent = '⚠ ' + D.lastError; errBox.hidden = false; }
    else { errBox.hidden = true; errBox.textContent = ''; }

    // 群信息
    var rv = document.getElementById('rpk-resolved');
    if (D.targetId) {
      rv.innerHTML = '<span class="tag ok">已确认</span> ' + esc2(D.targetTitle || '(未命名)') +
        ' <span class="muted">id ' + esc2(D.targetId) + '</span>';
    } else {
      rv.innerHTML = '<span class="tag">未确认群</span> <span class="muted">填好后点「解析」，否则不能开启</span>';
    }

    // 账号下拉（最多 3 个槽位）
    var sel = document.getElementById('rpk-slot');
    if (sel && !sel.dataset.built) {
      var opts = '';
      for (var i = 0; i < 3; i++) {
        opts += '<option value="' + i + '">账号 ' + (i + 1) + '</option>';
      }
      sel.innerHTML = opts;
      sel.dataset.built = '1';
    }
    if (sel) sel.value = String(D.slot == null ? 0 : D.slot);
    var tg = document.getElementById('rpk-target');
    if (tg && document.activeElement !== tg) tg.value = D.target || '';

    // 统计
    var T = D.totals || {};
    document.getElementById('rpk-sum').innerHTML =
      '<div class="rpk-sum-i"><span>累计抢到</span><b>' + (T.count || 0) + ' 个</b></div>' +
      '<div class="rpk-sum-i"><span>今日</span><b>' + (T.todayCount || 0) + ' 个</b></div>' +
      '<div class="rpk-sum-i rpk-sum-wide"><span>累计金额（分币种）</span><b>' + fmtCoins(T.coins) + '</b></div>' +
      '<div class="rpk-sum-i rpk-sum-wide"><span>今日金额</span><b>' + fmtCoins(T.todayCoins) + '</b></div>';

    // 记录
    var items = D.items || [];
    var hint = document.getElementById('rpk-rec-hint');
    if (hint) hint.textContent = '（最多 ' + (D.maxRecords || 500) + ' 条，保留 ' + (D.keepDays || 3) + ' 天）';
    var host = document.getElementById('rpk-list');
    if (!items.length) {
      host.innerHTML = '<div class="empty">还没有抢到红包</div>';
    } else {
      host.innerHTML = items.map(function (r) {
        var when = new Date((r.ts || 0) * 1000).toLocaleString('zh-CN');
        return '<div class="rpk-row">' +
          '<span class="rpk-amt">+' + fmtAmt(r.amount) + ' ' + esc2(r.coin || '') + '</span>' +
          '<span class="rpk-meta">' + esc2(r.title || '') + '</span>' +
          '<span class="rpk-meta muted">' + esc2(when) + '</span>' +
          '</div>';
      }).join('');
    }

    // 跳过原因
    var skips = D.skips || [];
    var host2 = document.getElementById('rpk-skips');
    if (!skips.length) {
      host2.innerHTML = '<div class="empty">暂无</div>';
    } else {
      host2.innerHTML = skips.map(function (s) {
        var when = new Date((s.ts || 0) * 1000).toLocaleTimeString('zh-CN');
        return '<div class="rpk-skip-row">' +
          '<span class="tag">' + esc2(s.reason || '') + '</span>' +
          '<span class="rpk-meta">' + esc2(s.detail || '') + '</span>' +
          '<span class="rpk-meta muted">' + esc2(when) + '</span>' +
          '</div>';
      }).join('');
    }
  }

  /* 【mk499】渲染已添加的群列表（可单独开关 / 移除） */
  function paintTargets (list) {
    var box = document.getElementById('rpk-tgs');
    if (!box) return;
    function render (arr) {
      if (!arr || !arr.length) {
        box.innerHTML = '<p class="muted" style="font-size:12.5px;margin:6px 0">' +
          '还没有添加群。上面粘贴群链接后点「添加」，可添加多个。</p>';
        return;
      }
      box.innerHTML = arr.map(function (t) {
        var on = t.enabled !== false;
        return '<div class="rpk-tg">' +
          '<span class="rpk-tg-nm">' + esc(t.title || t.chatId) + '</span>' +
          '<span class="rpk-tg-id muted">' + esc(String(t.chatId || '')) + '</span>' +
          '<span class="nx-encard__sp"></span>' +
          '<button class="btn sm" data-tg-toggle="' + t.chatId + '" data-on="' + (on ? '1' : '0') + '">' +
            (on ? '抢中' : '已暂停') + '</button>' +
          '<button class="btn sm" data-tg-del="' + t.chatId + '">移除</button>' +
        '</div>';
      }).join('');

      Array.prototype.forEach.call(box.querySelectorAll('[data-tg-toggle]'), function (b) {
        b.onclick = function () {
          var cid = parseInt(b.getAttribute('data-tg-toggle'), 10);
          var to = b.getAttribute('data-on') !== '1';
          b.disabled = true;
          request('/api/redpacket/targets', {
            method: 'POST', strict: true,
            body: { chatId: cid, enabled: to }
          }).then(function (r) {
            b.disabled = false;
            var d = (r && r.data) || {};
            if (!r || !r.ok || (d.code !== undefined && d.code !== 0)) {
              toast(d.msg || '操作失败'); return;
            }
            toast(to ? '已启用' : '已暂停');
            paintTargets((d.data && d.data.list) || []);
          }).catch(function () { b.disabled = false; toast('操作失败'); });
        };
      });
      Array.prototype.forEach.call(box.querySelectorAll('[data-tg-del]'), function (b) {
        b.onclick = function () {
          var cid = parseInt(b.getAttribute('data-tg-del'), 10);
          b.disabled = true;
          request('/api/redpacket/targets', {
            method: 'DELETE', strict: true, body: { chatId: cid }
          }).then(function (r) {
            b.disabled = false;
            var d = (r && r.data) || {};
            if (!r || !r.ok || (d.code !== undefined && d.code !== 0)) {
              toast(d.msg || '移除失败'); return;
            }
            toast('已移除');
            paintTargets((d.data && d.data.list) || []);
          }).catch(function () { b.disabled = false; toast('移除失败'); });
        };
      });
    }
    if (list) { render(list); return; }
    request('/api/redpacket/targets').then(function (r) {
      var d = (r && r.data) || {};
      render((d.data && d.data.list) || []);
    }).catch(function () { render([]); });
  }

  function load () {
    return request('/api/redpacket').then(function (r) {
      if (r && r.ok && r.data) { paint(r.data); paintTargets(); }
      else if (r && r.error) {
        var b = document.getElementById('rpk-err');
        if (b) { b.textContent = '⚠ ' + r.error; b.hidden = false; }
      }
    }).catch(function () {});
  }

  function autoRefresh () {
    if (ST.timer) clearInterval(ST.timer);
    ST.timer = setInterval(function () {
      if (!document.getElementById('rpk-card')) { clearInterval(ST.timer); ST.timer = null; return; }
      if (ST.busy) return;
      request('/api/redpacket').then(function (r) {
        if (r && r.ok && r.data) paint(r.data);
      }).catch(function () {});
    }, 5000);
  }

  document.getElementById('rpk-resolve').onclick = function () {
    var btn = this;
    var target = (document.getElementById('rpk-target').value || '').trim();
    if (!target) { toast('请填写群链接 / @用户名 / 数字 id'); return; }
    btn.disabled = true; btn.textContent = '解析中…';
    request('/api/redpacket/targets', {
      method: 'POST', strict: true, long: true,
      body: { target: target, slot: parseInt(document.getElementById('rpk-slot').value || '0', 10) || 0 }
    }).then(function (r) {
      btn.disabled = false; btn.textContent = '添加';
      var d = (r && r.data) || {};
      if (!r || !r.ok || (d.code !== undefined && d.code !== 0)) {
        toast(d.msg || (r && r.error) || '添加失败');
        return;
      }
      var added = (d.data && d.data.added) || {};
      toast('已添加：' + (added.title || added.id || '群'));
      var inp = document.getElementById('rpk-target');
      if (inp) inp.value = '';
      paintTargets();
      load();
    }).catch(function () {
      btn.disabled = false; btn.textContent = '添加';
      toast('添加失败');
    });
  };

  document.getElementById('rpk-save').onclick = function () {
    var btn = this;
    var D = ST.data || {};
    if (D.enabled) {
      // 当前是开启状态 → 这次点保存理解为「保存配置」
      btn.disabled = true;
      request('/api/redpacket', {
        method: 'POST', strict: true,
        body: {
          enabled: true,
          target: (document.getElementById('rpk-target').value || '').trim(),
          slot: parseInt(document.getElementById('rpk-slot').value || '0', 10) || 0
        }
      }).then(function (r) {
        btn.disabled = false;
        if (!r || !r.ok) { toast((r && r.error) || '保存失败'); if (r && r.data) paint(r.data); return; }
        toast('已保存'); paint(r.data);
      }).catch(function () { btn.disabled = false; toast('保存失败'); });
      return;
    }
    if (!D.targetId) { toast('请先点「解析」确认群'); return; }
    btn.disabled = true;
    request('/api/redpacket', {
      method: 'POST', strict: true,
      body: {
        enabled: true,
        target: (document.getElementById('rpk-target').value || '').trim(),
        slot: parseInt(document.getElementById('rpk-slot').value || '0', 10) || 0
      }
    }).then(function (r) {
      btn.disabled = false;
      if (!r || !r.ok) { toast((r && r.error) || '开启失败'); if (r && r.data) paint(r.data); return; }
      toast('已保存'); paint(r.data);
    }).catch(function () { btn.disabled = false; toast('开启失败'); });
  };

  document.getElementById('rpk-master').onclick = function () {
    var D = ST.data || {};
    var want = !D.enabled;
    var btn = this;
    if (want && !D.targetId) { toast('请先填写群并点「解析」'); return; }
    btn.disabled = true;
    request('/api/redpacket', {
      method: 'POST', strict: true, long: true,
      body: {
        enabled: want,
        target: (document.getElementById('rpk-target').value || '').trim(),
        slot: parseInt(document.getElementById('rpk-slot').value || '0', 10) || 0
      }
    }).then(function (r) {
      btn.disabled = false;
      if (!r || !r.ok) {
        toast((r && r.error) || (want ? '开启失败' : '关闭失败'));
        if (r && r.data) paint(r.data);
        return;
      }
      toast(want ? '已开启抢红包' : '已关闭');
      paint(r.data);
    }).catch(function () { btn.disabled = false; toast('操作失败'); });
  };

  document.getElementById('rpk-refresh').onclick = function () { load(); };

  document.getElementById('rpk-clear').onclick = async function () {
    if (!await uiConfirm({ title: '清空领取记录', text: '清空所有抢红包记录？统计会一起归零。', okText: '清空', danger: true })) return;
    request('/api/redpacket', { method: 'DELETE', strict: true }).then(function (r) {
      if (r && r.ok) { toast('已清空'); if (r.data) paint(r.data); }
      else toast((r && r.error) || '清空失败');
    });
  };

  load();
  autoRefresh();
}

function renderReport (root) {
  root.innerHTML = '';
  var ST = { data: null, busy: false, dirty: false, timer: null, byId: {}, pending: 0 };
  /* 【mk415】FMT 必须在这里声明：
     paint() / load() 都在这个位置之前定义，而它们在首次渲染时就要读写 FMT。
     原来声明在下面（var 会提升但赋值不会），先执行时 FMT 是 undefined，
     一访问 FMT.cur 就抛异常 → 格式同步整段失效（刷新还原的根因之一）。 */
  var FMT = { cur: null, tokens: [], helps: [], presets: [] };

  root.appendChild(el(
    '<div class="card mt" id="rp-card">' +
      '<div class="card-hd">' +
        '<h3>自动报数</h3>' +
        '<span class="ch-brief" id="rp-brief">读取中…</span>' +
        '<span class="nx-encard__sp"></span>' +
        '<span class="mode-sw-txt" id="rp-sw-txt">关闭</span>' +
        '<button class="switch" id="rp-master" role="switch" aria-checked="false" title="报数总开关">' +
          '<span class="knob"></span><span class="sw-txt">关闭</span>' +
        '</button>' +
      '</div>' +
      '<div class="card-bd">' +
        '<p class="hint" style="margin-top:0">' +
        '</p>' +
/* 【mk413】「期号显示」已挪进「格式自定义」弹窗；
           「杀组消息样式」下拉已删除（格式自定义全面接管，那个不再起作用）。
           这里只留按钮行。 */
        '<div class="rp-bar rp-bar-col">' +
           '<div class="rp-acts">' +
             '<button class="btn sm" id="rp-fmtbtn">格式自定义</button>' +
             '<button class="btn sm" id="rp-add">＋ 加一条</button>' +
             '<button class="btn sm" id="rp-clear">清空历史</button>' +
             '<button class="btn primary sm" id="rp-save">保存</button>' +
           '</div>' +
         '</div>' +
         '<div id="rp-rules"></div>' +
         '<div id="rp-up" class="rp-up" hidden></div>' +
         '<div id="rp-hist-box"></div>' +
       '</div>' +
     '</div>'
   ));

  var D = { dims: [], algos: [], styles: [], maxRounds: [] };
  /* 【mk169 特批】本用户是否被管理员特批了新功能。
     来源：GET /api/report 返回的 perms（后端按当前用户算）。
     默认 false —— 未特批的用户，页面上完全看不到双组与重开间隔的入口。 */
  var P_DUAL = false;
  var P_DELAY = false;

  /* 【mk164】统一开关状态。
     ⚠️ 全站 .switch 的「开」视觉 100% 依赖 .on class（style.css 里只有
     .switch.on / .switch.on .knob，没有任何 [aria-checked] 样式）。
     本页原来三个开关只切了 aria-checked、从没加过 .on，所以点了完全没反应。
     aria-checked 保留给无障碍与兼容读取。 */
  function setSw (b, on) {
    if (!b) return;
    on = !!on;
    if (b.classList) b.classList[on ? 'add' : 'remove']('on');
    b.setAttribute('aria-checked', on ? 'true' : 'false');
    var t = b.querySelector('.sw-txt');
    if (t) t.textContent = on ? '开' : '关';
  }
  function swOn (b) {
    if (!b) return false;
    if (b.classList && b.classList.contains('on')) return true;
    return b.getAttribute('aria-checked') === 'true';
  }

  function optList (arr, cur) {
    return (arr || []).map(function (o) {
      return '<option value="' + esc(o.key) + '"' + (String(o.key) === String(cur) ? ' selected' : '') + '>' +
        esc(o.label) + '</option>';
    }).join('');
  }
  function algoList (cur, dim) {
    var groups = {auto: [], custom: []};
    (D.algos || []).forEach(function (a) {
      if (a.positions && a.positions.indexOf(dim) < 0) return;
      (groups[a.group] || groups.custom).push(a);
    });
    if (dim === 'group_dual') groups.auto.push({key:'manual_dual',label:'手动形态／随机形态（不使用算法）'});
    var labels = {auto:'自动／手动模式', custom:'本地算法'};
    return Object.keys(groups).map(function(k){
      return groups[k].length ? '<optgroup label="' + labels[k] + '（' + groups[k].length + '）">' + optList(groups[k], cur) + '</optgroup>' : '';
    }).join('');
  }

  /* ---------- 单条规则 ---------- */
  function ruleHtml (r, i) {
    return '' +
      '<div class="rp-rule" data-id="' + esc(r.id) + '">' +
        '<div class="rp-rule-hd">' +
          '<b>规则 ' + (i + 1) + '</b>' +
          '<span class="rp-prev" data-prev="' + esc(r.id) + '">' + esc(r.willReport || '—') + '</span>' +
          '<span class="nx-encard__sp"></span>' +
          '<button class="switch rp-on' + (r.enabled ? ' on' : '') + '" role="switch" aria-checked="' + (r.enabled ? 'true' : 'false') + '" data-on="' + esc(r.id) + '" title="启用该条">' +
            '<span class="knob"></span><span class="sw-txt">' + (r.enabled ? '开' : '关') + '</span>' +
          '</button>' +
          '<button class="icon-btn rp-del" data-del="' + esc(r.id) + '" title="删除">✕</button>' +
        '</div>' +
        '<div class="rp-grid">' +
          /* 【mk383】「杀组维度」下拉已删除：该维度永久固定为「杀组合」，
             后端也会强制把 dim 改回 group_combo，前端无需再让用户选。 */
          '<label class="rp-f"><span>对接算法</span>' +
            '<select data-k="algo" data-id="' + esc(r.id) + '">' + algoList(r.algo, r.dim) + '</select></label>' +
          '<label class="rp-f"><span>目标群</span>' +
            '<input data-k="target" data-id="' + esc(r.id) + '" value="' + esc(r.target) + '" ' +
              'placeholder="群链接 / @username / 数字 id"></label>' +
           '<label class="rp-f"><span>自定义前缀（可选）</span>' +
             '<textarea data-k="prefix" data-id="' + esc(r.id) + '" rows="2" ' +
               'placeholder="留空则只发战绩行">' + esc(r.prefix) + '</textarea>' +
             '<small class="rp-tiny">这段话会发在战绩行前面</small></label>' +
           '<div class="rp-auto">' +
           /* 【mk404】标签一律保持简短（<=6 字），括号里的长说明改到下方小字，
              否则窄屏会把「报满」这类词从中间拆断，很难看。 */
           '<label class="rp-f"><span>发送延迟</span>' +
             '<input type="number" min="0" max="120" step="0.001" inputmode="decimal" data-k="sendDelaySec" data-id="' + esc(r.id) + '" value="' + esc(String((r.sendDelayMs || 0) / 1000)) + '" placeholder="0=立即">' +
             '<small class="rp-tiny">开奖后延迟多少秒发送（0～120，后台轮询）</small></label>' +
           /* 【mk407】最大报数：用户自己填期数，0=不限，上限 40 期 */
           '<label class="rp-f"><span>最大报数</span>' +
             '<input type="number" min="0" max="40" step="1" inputmode="numeric" ' +
               'data-k="maxRounds" data-id="' + esc(r.id) + '" ' +
               'value="' + esc(String(r.maxRounds || 0)) + '" placeholder="0">' +
             '<small class="rp-tiny">报满自动重启；0 = 不限，最多 40 期</small></label>' +
           /* 【mk408】输几局就重开：用户自己填 0~20，0=关闭 */
           '<label class="rp-f"><span>输几局重开</span>' +
             '<input type="number" min="0" max="20" step="1" inputmode="numeric" ' +
               'data-k="loseRestart" data-id="' + esc(r.id) + '" ' +
               'value="' + esc(String(r.loseRestart || 0)) + '" placeholder="0">' +
             '<small class="rp-tiny">本轮累计输这么多局就重启本轮（中间赢了也照算，不重头计数）；0 = 关闭</small></label>' +
             /* 【mk491】邮件通知：邮箱 + 两个独立开关 */
             '<label class="rp-f"><span>通知邮箱</span>' +
               '<input type="email" data-k="notifyEmail" data-id="' + esc(r.id) + '" ' +
                 'value="' + esc(D.notifyEmail || '') + '" placeholder="your@mail.com">' +
               '<small class="rp-tiny">提醒发到这个邮箱（填你自己的，必填才能收提醒）</small></label>' +
             '<label class="rp-f"><span>报数提醒</span>' +
               '<select data-k="alertReport" data-id="' + esc(r.id) + '">' +
                 '<option value="0"' + (D.alertReport ? '' : ' selected') + '>关闭</option>' +
                 '<option value="1"' + (D.alertReport ? ' selected' : '') + '>开启</option>' +
               '</select>' +
               '<small class="rp-tiny">报数连胜达标时发邮件（阈值见下方「连胜提醒」）</small></label>' +
             '<label class="rp-f"><span>连胜提醒</span>' +
               '<input type="number" min="0" max="20" step="1" inputmode="numeric" ' +
                 'data-k="winAlertAt" data-id="' + esc(r.id) + '" ' +
                 'value="' + esc(String(r.winAlertAt || 0)) + '" placeholder="0">' +
               '<small class="rp-tiny">连中这么多期发邮件；0 = 不发（需先开启「报数提醒」）</small></label>' +
             '<label class="rp-f"><span>@ 提醒</span>' +
               '<select data-k="mentionAlert" data-id="' + esc(r.id) + '">' +
                 '<option value="0"' + (D.mentionAlert ? '' : ' selected') + '>关闭</option>' +
                 '<option value="1"' + (D.mentionAlert ? ' selected' : '') + '>开启</option>' +
               '</select>' +
               '<small class="rp-tiny">有人在 TG 群里 @ 你时发邮件（与报数提醒互不影响）</small></label>' +
           /* 【mk169 特批】重开间隔：仅当本用户被特批 report_restart_delay 时才渲染 */
           (P_DELAY
             ? '<label class="rp-f"><span>重开间隔</span>' +
               '<select data-k="restartDelayMin" data-id="' + esc(r.id) + '">' +
               optList(D.restartDelayOptions || [], r.restartDelayMin || 0) + '</select>' +
               '<small class="rp-tiny">报满 / 两连挂后隔多久再开</small></label>'
             : '') +
           '<div class="rp-f rp-roundbox"><span>本轮进度</span>' +
             '<div class="rp-round" data-round="' + esc(r.id) + '"></div></div>' +
         '</div>' +
        /* 【mk169 特批】重开等待提示：正在等待期内就明说出来 */
        ((P_DELAY && r.nextOpenIn > 0)
          ? '<div class="rp-up" style="margin-top:8px">⏳ 正在重开等待中，约 ' +
            Math.ceil((r.nextOpenIn || 0) / 60) + ' 分钟后自动恢复报数</div>'
          : '') +
        /* 【mk169 特批】双组形态设置：仅当本用户被特批 report_dual 时渲染 */
        (P_DUAL && r.dim === 'group_dual'
          ? '<div class="rp-auto" style="margin-top:11px">' +
            '<label class="rp-f"><span>手动形态一（自动时随机）</span>' +
              '<select data-k="dualShape1" data-id="' + esc(r.id) + '">' +
              optList([{key:'', label:'随机形态'}].concat((D.dualShapes || []).map(function (s) { return { key: s, label: s }; })),
                      r.dualShape1 || '') + '</select></label>' +
            '<label class="rp-f"><span>手动形态二（自动时随机）</span>' +
              '<select data-k="dualShape2" data-id="' + esc(r.id) + '">' +
              optList([{key:'', label:'随机形态'}].concat((D.dualShapes || []).map(function (s) { return { key: s, label: s }; })),
                      r.dualShape2 || '') + '</select></label>' +
            '<label class="rp-f"><span>命中标记</span>' +
              '<select data-k="dualMark" data-id="' + esc(r.id) + '">' +
              optList(D.dualMarks || [], r.dualMark || 'clock') + '</select></label>' +
            '</div>' +
            '<div class="rp-fmtbox" style="margin-top:9px"><span class="rp-fmt-k">双组预览（图标后为实际开奖和值）</span>' +
              '<code>' + esc(r.dualPreview || '（选中「双组」维度后，这里显示两形态与预测和值）') + '</code></div>'
          : '') +
        '</div>' +
        '<div class="rp-foot">' +
          '<button class="btn sm rp-resolve" data-resolve="' + esc(r.id) + '">识别群</button>' +
          '<button class="btn sm rp-test" data-test="' + esc(r.id) + '">发送测试</button>' +
          '<span class="rp-gname" data-gname="' + esc(r.id) + '">' + (r.name ? esc(r.name) : '') + '</span>' +
        '</div>' +
        /* 【mk168】本轮累积战绩：这就是实际会发到群里的整段内容 */
        '<div class="rp-lines">' +
          '<div class="rp-lines-hd">本轮战绩（实际发送内容）' +
            '<button type="button" class="btn sm rp-clear" data-clear="' + esc(r.id) + '">清除本轮</button>' +

            '<span class="rp-lines-n" data-ln="' + esc(r.id) + '">' +
              ((r.lines || []).length ? (r.lines.length + ' 期') : '未开始') + '</span>' +
          '</div>' +
          '<pre class="rp-lines-bd" data-lb="' + esc(r.id) + '">' +
            (r.linesText ? esc(r.linesText) : '（还没有战绩，开奖后自动生成）') +
          '</pre>' +
        '</div>' +
      '</div>';
  }

  function collect () {
    var rules = [];
    document.querySelectorAll('#rp-rules .rp-rule').forEach(function (n) {
      var id = n.dataset.id;
      var g = function (k) {
        var e = n.querySelector('[data-k="' + k + '"][data-id="' + id + '"]');
        return e ? e.value : '';
      };
      var onEl = n.querySelector('[data-on="' + id + '"]');
      /* 【mk408】原来的「两连挂」布尔开关已改成「输几局重开」数字输入，
         不再有 data-2lose 元素，这里删掉对应的读取即可。 */
      rules.push({
        id: id,
        enabled: onEl ? swOn(onEl) : true,
        /* 【mk383】杀组维度已固定为「杀组合」，页面上不再有该下拉，
           这里直接写死，后端也会再做一次强制纠正（双保险）。 */
        dim: 'group_combo',
        algo: g('algo'),
        target: g('target'),
        prefix: g('prefix'),
        name: (n.querySelector('[data-gname="' + id + '"]') || {}).textContent || '',
        /* 【mk407】最大报数：0=不限，超过 40 一律按 40 算（后端也会再收敛一次） */
        maxRounds: (function () {
          var v = parseInt(g('maxRounds') || '0', 10);
          if (isNaN(v) || v < 0) v = 0;
          return Math.min(40, v);
        })(),
        /* 【mk408】输几局就重开：0=关闭，超过 20 按 20 算（后端也会再收敛一次） */
        loseRestart: (function () {
          var v = parseInt(g('loseRestart') || '0', 10);
          if (isNaN(v) || v < 0) v = 0;
          return Math.min(20, v);
        })(),
        sendDelayMs: Math.round(Math.max(0, Math.min(120, parseFloat(g('sendDelaySec') || '0') || 0)) * 1000),
        /* 【mk490】连胜提醒阈值 0~20，超过按 20 算 */
        winAlertAt: (function () {
          var v = parseInt(g('winAlertAt') || '0', 10);
          if (isNaN(v) || v < 0) v = 0;
          return Math.min(20, v);
        })(),
      });
      /* 【mk169 特批】只有被特批时才回传这些字段；
         未特批时连字段都不发（后端也会再降级一次，双保险）。 */
      var _last = rules[rules.length - 1];
      if (P_DELAY) {
        _last.restartDelayMin = parseInt(g('restartDelayMin') || '0', 10) || 0;
      }
      if (P_DUAL) {
        _last.dualMode = g('dualMode') || '';
        _last.dualShape1 = g('dualShape1') || '';
        _last.dualShape2 = g('dualShape2') || '';
        _last.dualMark = g('dualMark') || 'clock';
        _last.dualVal = 'sum';
      }
    });
    var sw = document.getElementById('rp-master');
    /* 【mk413】期号显示方式已并入格式自定义（FMT.cur.issue.mode），
       这里从格式里取，不再读已删除的 #rp-style 下拉。 */
    var _fmtNow = fmtMerge(FMT.cur || FMT.fromServer);
    return {
      enabled: sw ? sw.getAttribute('aria-checked') === 'true' : false,
      issueStyle: (function () {
        var m = (_fmtNow.issue || {}).mode || 'tail2';
        /* 后端只认 full/tail3/tail2，none（不显示）就按 tail2 存，
           真正的「不显示」由格式模板里决定。 */
        return (m === 'full' || m === 'tail3') ? m : 'tail2';
      })(),
      fmtStyle: 'dot_sum',
      // 【mk380】全部格式自定义
      format: _fmtNow,
      rules: rules,
    };
  }

  function paintPrev () {
    Object.keys(ST.picked || {}).forEach(function (id) {
      var e = document.querySelector('[data-prev="' + id + '"]');
      if (e && ST.picked[id]) e.textContent = '本期预备：' + ST.picked[id];
    });
  }

  function paint (d, keepScroll) {
    d = d || {};
    ST.data = d;
    /* 【mk169 特批】先读权限，再渲染规则（ruleHtml 依赖这两个开关） */
    try {
      var _pm = d.perms || {};
      P_DUAL = !!_pm.report_dual;
      P_DELAY = !!_pm.report_restart_delay;
    } catch (e) { P_DUAL = false; P_DELAY = false; }
    D.dims = d.dims || D.dims;
    D.algos = d.algos || D.algos;
    D.styles = d.issueStyles || D.styles;
    D.maxRounds = d.maxRoundOptions || D.maxRounds;
    /* 【mk383】杀组维度已在页面上删除（永久固定 group_combo），
       不再需要 dimLocked / dimLock 这两个字段。 */
    /* 【mk380】格式自定义：把服务端的当前格式、预设、占位符说明接进来 */
    FMT.fromServer = d.customFormat || null;
    FMT.presets = d.formatPresets || [];
    FMT.helps = d.formatTokenHelp || [];
    /* 【mk415】这里不再覆盖 FMT.cur。
       paint() 会被 5 秒自动刷新反复调用，如果在这里同步，
       用户刚在弹窗里改好、还没点确定的值就会被服务端旧值冲掉。
       现在改成由 load() 在「用户没有未保存改动」时同步（见 load 函数）。 */
    if (FMT.cur === null) FMT.cur = fmtMerge(FMT.fromServer);
    // Permission-gated option dictionaries must be copied before ruleHtml().
    D.restartDelayOptions = P_DELAY ? (d.restartDelayOptions || []) : [];
    D.dualShapes = P_DUAL ? (d.dualShapes || []) : [];
    D.dualMarks = P_DUAL ? (d.dualMarks || []) : [];
    D.dualVals = P_DUAL ? (d.dualVals || []) : [];

    var stt = d.state || {};
    var rows = d.rules || [];
    ST.picked = {};
    rows.forEach(function (r) {
      /* 【mk166】格式改为「99.杀大单」后，直接从 killed 取杀值，
         不再用正则从 willReport 里剥期号（旧正则 /^\S+期/ 已不匹配）。 */
      ST.picked[r.id] = r.killed ? String(r.killed) : '';
    });

    ST.byId = {};
    rows.forEach(function (r) { ST.byId[String(r.id)] = r; });
    var sw = document.getElementById('rp-master');
    if (sw) setSw(sw, d.enabled);
    var swt = document.getElementById('rp-sw-txt');
    if (swt) swt.textContent = d.enabled ? '运行中' : '关闭';
    var br = document.getElementById('rp-brief');
if (br) {
      var hit = 0, all = 0;
      (stt.history || []).forEach(function (h) { all++; if (h.hit) hit++; });
      br.textContent = (rows.length ? rows.length + ' 条规则' : '未配置') +
        ' · 已播报 ' + (stt.count || 0) + ' 次' +
        (all ? '（近期杀中 ' + hit + '/' + all + '）' : '');
    }
    /* 【mk167】上游状态提示：开奖源挂了要让用户看得见，而不是干等 */
    paintUp(d.upstream);

    /* 【mk413】「期号显示」「杀组消息样式」两个下拉已删除，
       期号方式现在在「格式自定义」弹窗里选，这里不再需要填充。 */
    /* 【mk414】「格式示例（非实时战绩）」那一块已按要求删除：
       它显示的是后端 demo 数据拼出来的假行，容易和真实战绩混淆。 */

    var box = document.getElementById('rp-rules');
    if (box) {
      box.innerHTML = rows.length
        ? rows.map(ruleHtml).join('')
        : '<div class="empty">还没有规则，点右上角「＋ 加一条」</div>';
    }
    bindRules();
    paintPrev();
    paintRound(rows);
    paintLines(rows);
    paintHist(stt.history || []);
    paintRestartLog(stt.restartLog || []);
  }

  /* 【mk168】刷新每条规则的本轮战绩（整段文本） */
  function paintLines (rows) {
    (rows || []).forEach(function (r) {
      var b = document.querySelector('[data-lb="' + r.id + '"]');
      if (b) b.textContent = r.linesText || '（还没有战绩，开奖后自动生成）';
      if (b && r.deliveryError) b.textContent += '\n\n未发送原因：' + r.deliveryError;
      var n = document.querySelector('[data-ln="' + r.id + '"]');
      if (n) n.textContent = (r.lines || []).length ? (r.lines.length + ' 期') : '未开始';
    });
  }

  /* 【mk167】上游（开奖源）状态条 */
  function paintUp (fs) {
    var up = document.getElementById('rp-up');
    if (!up) return;
    fs = fs || null;
    if (fs && fs.cooling) {
      up.hidden = false;
      up.className = 'rp-up warn';
      up.textContent = '⚠ 开奖源暂时不可用，正在自动重试（剩 ' +
        Math.ceil(fs.left || 0) + ' 秒）' + (fs.reason ? '：' + fs.reason.slice(0, 90) : '');
    } else {
      up.hidden = true;
      up.textContent = '';
    }
  }

  /* 【mk167】本轮进度：已报 N / 上限 M 期，连挂数，已重启次数 */
  function paintRound (rows) {
    (rows || []).forEach(function (r) {
      var e = document.querySelector('[data-round="' + r.id + '"]');
      if (!e) return;
      var mr = parseInt(r.maxRounds || 0, 10) || 0;
      var rd = parseInt(r.round || 0, 10) || 0;
      var ls = parseInt(r.loseStreak || 0, 10) || 0;
      var rs = parseInt(r.restarts || 0, 10) || 0;
      var txt = '本轮 <b>' + rd + '</b>' + (mr > 0 ? '/' + mr : '') + ' 期';
      if (ls > 0) txt += ' · 已输 <b class="rp-warn">' + ls + '</b> 局';
      if (rs > 0) txt += ' · 已重启 ' + rs + ' 次';
      /* 【mk164】重启后 round 归零，这里补一句「下一期第几期」，
         否则用户会以为「两连挂自动重启」没生效。 */
      var nr = parseInt(r.nextRound || 0, 10) || 0;
      if (mr > 0) txt += '（满 ' + mr + ' 期重启' + (nr > 0 ? ' · 下一期第 ' + nr + ' 期' : '') + '）';
      e.innerHTML = txt;
    });
  }

  function paintRestartLog (log) {
    var box = document.getElementById('rp-hist-box');
    if (!box || !log.length) return;
    var h = log.slice(0, 8).map(function (x) {
      return '<div class="rp-hrow">' +
        '<span class="rp-ho">' + esc(String(x.issue || '').slice(-3)) + '期</span>' +
        '<span class="rp-hl">自动重启 · ' + esc(x.why || '') +
          '（本轮 ' + (x.round || 0) + ' 期）</span>' +
        '<span class="tag warn">重启</span>' +
      '</div>';
    }).join('');
    box.insertAdjacentHTML('beforeend',
      '<div class="rp-hist"><div class="rp-hist-t">自动重启记录</div>' + h + '</div>');
  }

  function paintHist (hist) {
    var box = document.getElementById('rp-hist-box');
    if (!box) return;
    if (!hist.length) { box.innerHTML = ''; return; }
    var h = hist.slice(0, 20).map(function (x) {
      var okTag = x.ok ? '<span class="tag ok">已发</span>' : '<span class="tag warn">失败</span>';
      return '<div class="rp-hrow">' +
        '<span class="rp-ho">' + esc(String(x.issue || '').slice(-3)) + '期</span>' +
        '<span class="rp-hl">' + esc(x.line || '') + '</span>' +
        okTag +
      '</div>';
    }).join('');
    box.innerHTML = '<div class="rp-hist"><div class="rp-hist-t">播报记录</div>' + h + '</div>';
  }

  function bindRules () {
    /* 【mk407/mk408】数字输入框统一约束：只允许 0~上限 的整数，超了立刻纠正。
       0 表示「不限 / 关闭」。用 input + blur 双保险，防止用户看到
       「50」这种无效值还以为生效了。 */
    function clampInt (inp, limit, overTip) {
      function fix (commit) {
        var raw = String(inp.value || '').trim();
        /* 负数要整体判掉，不能只剥掉「-」——
           否则 "-8" 会变成 "8"，等于用户想要 0 却多填了 8。 */
        if (/^-/.test(raw)) {
          if (commit) inp.value = '0';
          return;
        }
        var digits = raw.replace(/[^\d]/g, '');
        var v = parseInt(digits || '0', 10);
        if (isNaN(v) || v < 0) v = 0;
        if (v > limit) {
          v = limit;
          if (commit) toast(overTip);
        }
        if (commit) inp.value = String(v);
      }
      inp.addEventListener('input', function () { fix(false); });
      inp.addEventListener('blur', function () { fix(true); });
    }
    document.querySelectorAll('input[data-k="maxRounds"]').forEach(function (inp) {
      clampInt(inp, 40, '最大报数最多 40 期');
    });
    document.querySelectorAll('input[data-k="loseRestart"]').forEach(function (inp) {
      clampInt(inp, 20, '最多填 20 局');
    });
    document.querySelectorAll('.rp-clear').forEach(function (button) {
      button.onclick = async function () {
        if (ST.busy) return;
        if (!await uiConfirm({ title: '清除本轮战绩', text: '清除这条规则的本轮战绩、待结算和重开等待？\n规则配置保留。', okText: '清除', danger: true })) return;
        ST.busy = true;
        button.disabled = true;
        request('/report', {method:'POST', strict:true, body:{clearRule:button.dataset.clear}})
          .then(function(res){
            if (!res.ok) { toast(res.error || '清除失败'); return; }
            ST.dirty = false;
            if (res.data) paint(res.data);
            toast(res.msg || '已清除本轮');
          }).catch(function(){toast('网络异常，清除未确认');})
          .then(function(){ST.busy=false;button.disabled=false;});
      };
    });

    document.querySelectorAll('.rp-del').forEach(function (b) {
      b.onclick = function () {
        var n = b.closest('.rp-rule');
        if (n) n.remove();
        ST.dirty = true;
      };
    });
    document.querySelectorAll('.rp-on').forEach(function (b) {
      b.type = 'button';
      b.onclick = function (event) {
        event.preventDefault();
        setSw(b, !swOn(b));
        ST.dirty = true;
      };
    });
    document.querySelectorAll('.rp-resolve').forEach(function (b) {
      b.onclick = function () {
        var id = b.dataset.resolve;
        var inp = document.querySelector('[data-k="target"][data-id="' + id + '"]');
        var tgt = inp ? inp.value.trim() : '';
        if (!tgt) { toast('请先填写群链接 / 用户名'); return; }
        var g = document.querySelector('[data-gname="' + id + '"]');
        if (g) g.textContent = '识别中…';
        request('/report/resolve', { method: 'POST', strict: true, body: { target: tgt } })
          .then(function (res) {
            if (!res.ok) { if (g) g.textContent = res.error || '未识别到'; return; }
            var d = res.data || {};
            if (g) g.textContent = d.name || d.username || '已识别';
            toast('已识别：' + (d.name || d.username || tgt));
          });
      };
    });
    document.querySelectorAll('.rp-test').forEach(function (b) {
      b.onclick = function () {
        var id = b.dataset.test;
        var cur = collect();
        var r = (cur.rules || []).filter(function (x) { return String(x.id) === String(id); })[0];
        if (!r || !r.target) { toast('请先填写目标群'); return; }
        b.disabled = true;
        request('/report/test', { method: 'POST', strict: true, body: r, long: true })
          .then(function (res) {
            b.disabled = false;
            toast(res.ok ? '测试消息已发送' : (res.error || '发送失败'));
          });
      };
    });
    document.querySelectorAll('#rp-rules select, #rp-rules input, #rp-rules textarea').forEach(function (e) {
      e.onchange = function () {
        ST.dirty = true;
        var id = String(e.dataset.id), k = e.dataset.k;
        /* 【mk164】最大报数改了要立刻把「本轮进度」的分母刷新，否则显示还是旧上限 */
        if (k === 'maxRounds') {
          var old = ST.byId[id];
          if (old) { old.maxRounds = parseInt(e.value || '0', 10) || 0; paintRound([old]); }
        }
        if (k === 'dim') {
          var ruleNode = e.closest('.rp-rule');
          var algoSelect = ruleNode && ruleNode.querySelector('[data-k="algo"]');
          if (algoSelect) {
            var oldValue = algoSelect.value;
            algoSelect.innerHTML = algoList(oldValue, e.value);
            if (Array.prototype.some.call(algoSelect.options,function(o){return o.value===oldValue;})) algoSelect.value=oldValue;
            if (window.Sel) Sel.sync(algoSelect);
          }
        }
        if (k === 'dim' || k === 'algo') {
          var rid = id;
          request('/report?preview=0').then(function (res) {
            if (!res.ok || !res.data) return;
            var rr = (res.data.rules || []).filter(function (x) { return String(x.id) === rid; })[0];
            var pv = document.querySelector('[data-prev="' + rid + '"]');
            if (rr && pv) pv.textContent = rr.willReport || '—';
          });
        }
      };
    });
  }

  var nextId = 1;
  function addRule () {
    var box = document.getElementById('rp-rules');
    if (!box) return;
    var cur = collect();
    if ((cur.rules || []).length >= 6) { toast('最多 6 条规则'); return; }
    var used = {};
    (cur.rules || []).forEach(function (r) { used[r.id] = 1; });
    while (used[nextId]) nextId++;
    var r = { id: nextId, enabled: true, dim: 'group_combo', algo: 'rate100',
              target: '', prefix: '', name: '', willReport: '' };
    var empty = box.querySelector('.empty');
    if (empty) box.innerHTML = '';
    box.insertAdjacentHTML('beforeend', ruleHtml(r, (cur.rules || []).length));
    bindRules();
    ST.dirty = true;
    toast('已添加，填好目标群后点「保存」');
  }

  function load (silent) {
    request('/report' + (silent ? '?preview=0' : '')).then(function (res) {
      if (!res.ok || !res.data) { toast(res.error || '读取失败'); return; }
      /* 【mk415】每次「完整加载」都以服务端格式为准：
         进页面、保存成功后都会走这里，所以刷新后能正确回填。
         5 秒自动刷新走的是另一条路径（不走 load），不会覆盖。 */
      if (!silent) {
        FMT.fromServer = res.data.customFormat || null;
        FMT.cur = fmtMerge(FMT.fromServer);
      }
      paint(res.data);
    });
  }

  var swM = document.getElementById('rp-master');
  if (swM) swM.onclick = function () {
    setSw(swM, !swOn(swM));
    ST.dirty = true;
    save(true);
  };
  document.getElementById('rp-add').onclick = addRule;
  document.getElementById('rp-save').onclick = function () { save(false); };
  document.getElementById('rp-clear').onclick = async function () {
    if (!await uiConfirm({ title: '清空播报记录', text: '清空播报历史与待播队列？\n规则配置保留。', okText: '清空', danger: true })) return;
    request('/report', { method: 'POST', strict: true, body: { reset: true } })
      .then(function (res) {
        if (res && res.ok && res.data) { paint(res.data); toast('已清空播报历史'); }
        else toast((res && (res.error || res.msg)) || '操作失败');
      })
      .catch(function () { toast('操作失败，请重试'); });
  };
  /* 【mk413】#rp-style 已删除（期号方式挪进格式自定义弹窗） */

  /* ============================================================
     【mk380】格式自定义面板：期号 / 中奖 / 挂 / 杀组 全部可改
     【mk415】FMT 的声明已上移到 renderReport 顶部（见那里说明）
     ============================================================ */

  function fmtDefault () {
    return {
      issue: { mode: 'tail2', pre: '', suf: '.', pad: true },
      hit: '$issue$kill$mark$sum',
      miss: '$issue$kill$mark$sum',
      exact: '$seq.$s1$s2$p1.$p2$mark$sum',
      pending: '$issue$kill',
      pendingDual: '$seq.$s1$s2$p1.$p2',
      pendingKillPred: '$seq.$kill $s1$s2$p1.$p2',
      killPred: '$seq.$kill $s1$s2$p1.$p2$mark$sum',
      markHit: '🀄',
      markMiss: '🍉',
      markExact: '🈵',
      killWord: '杀'
    };
  }

  function fmtMerge (incoming) {
    var d = fmtDefault();
    if (!incoming || typeof incoming !== 'object') return d;
    if (incoming.issue && typeof incoming.issue === 'object') {
      ['mode', 'pre', 'suf', 'pad'].forEach(function (k) {
        if (incoming.issue[k] !== undefined) d.issue[k] = incoming.issue[k];
      });
    }
    ['hit', 'miss', 'exact', 'pending', 'pendingDual', 'pendingKillPred',
     'killPred', 'markHit', 'markMiss', 'markExact', 'killWord'].forEach(function (k) {
      if (incoming[k] !== undefined && incoming[k] !== null) d[k] = incoming[k];
    });
    return d;
  }

  /* 本地渲染样例（跟后端 report_fmt.render 同口径，用来即时预览） */
  function fmtPreviewLine (f, kind) {
    var ist = fmtIssueLocal('3503165', f.issue);
    var ctx = {
      issue: ist, raw: '3503165', seq: '15',
      kill: (f.killWord || '') + '大单',
      kills: (f.killWord || '') + '大单',
      kill_n: 1, keep: '大双小单小双',
      /* 【mk412】同步去掉预测和值样例 */
      s1: '小双', s2: '小单', p1: '', p2: '',
      pred: '小双小单',
      mark: '', sum: '13', draw: '小单'
    };
    if (kind === 'hit') ctx.mark = f.markHit;
    if (kind === 'miss') ctx.mark = f.markMiss;
    if (kind === 'exact') ctx.mark = f.markExact;
    /* 【mk380】杀组+预测 结算行也带标记（示例按「命中」演示） */
    if (kind === 'killPred') ctx.mark = f.markHit;
    var tpl = f[kind] || f.pending || '';
    return fmtFillTpl(tpl, ctx);
  }

  /* 【mk411】按「指定模板 + 指定标记」渲染一行，用于第 3 档的三种状态预览 */
  function fmtRenderTpl (f, tpl, mark) {
    var ist = fmtIssueLocal('3503165', f.issue);
    var ctx = {
      issue: ist, raw: '3503165', seq: '15',
      kill: (f.killWord || '') + '大单',
      kills: (f.killWord || '') + '大单',
      kill_n: 1, keep: '大双小单小双',
      /* 【mk412】不给 p1/p2 样例值：用户没要预测和值，
         留空就不会有「15.13」这种东西冒出来。 */
      s1: '小双', s2: '小单', p1: '', p2: '',
      pred: '小双小单',
      mark: mark === undefined ? '' : mark,
      sum: '13', draw: '小单'
    };
    return fmtFillTpl(tpl, ctx);
  }

  /* 占位符替换（$mark 之外的都是静态样例） */
  function fmtFillTpl (tpl, ctx) {
    var s = String(tpl == null ? '' : tpl);
    ['$issue', '$raw', '$seq', '$kill_n', '$kills', '$kill', '$keep',
     '$s1', '$s2', '$p1', '$p2', '$pred', '$mark', '$sum', '$draw'].forEach(function (t) {
      var v = ctx[t.slice(1)];
      s = s.split(t).join(v === undefined || v === null ? '' : String(v));
    });
    return s;
  }

  function fmtIssueLocal (raw, cfg) {
    cfg = cfg || {};
    var mode = cfg.mode || 'tail2';
    var body = '';
    if (mode === 'full') body = raw;
    else if (mode === 'tail3') body = raw.slice(-3);
    else if (mode === 'tail2') body = raw.slice(-2);
    if (body && cfg.pad && (mode === 'tail3' || mode === 'tail2')) {
      var want = mode === 'tail3' ? 3 : 2;
      if (raw.length < want) while (body.length < want) body = '0' + body;
    }
    return (cfg.pre || '') + body + (cfg.suf || '');
  }

  /* ============================================================
   【mk411】格式自定义弹窗 —— 按用户明确的 3 个格式重做

   用户原文（以杀大单为例）：
     ① 「杀大单」
        期号 + 杀组 + 标记 + 和值
     ② 「大双小单小双」
        把「杀组之外的三个组合」全发出来（$keep）
     ③ 「杀大单 小双小单」
        杀组后面跟两个预测组合，**一个格式、两种状态**：
          · 中的是杀组         → 🀄
          · 中的是后面那两个组合 → 🈵
       这一档必须能区分「杀组命中」和「预测组合命中」，
       不能拆成两个独立选项（上一版就是这么错的）。
   另外三块不可改：期号数字（顶部选）、期号后缀（可改）、开奖结果（自动）。
   ============================================================ */

/* 3 种「杀组写法」。tpl 是模板，弹窗里只让选不让改。 */
var KILL_STYLES = [
  {
    key: 'plain',
    label: '只发杀组',
    note: '期号 + 杀组 + 标记 + 和值',
    tpl: '$issue$kill$mark$sum',
    ex: '12.杀大单🀄15'
  },
  {
    key: 'keep',
    label: '发剩下三组',
    note: '把没被杀掉的三个组合全发出来',
    tpl: '$issue$keep$mark$sum',
    ex: '12.大双小单小双🀄15'
  },
  {
    key: 'pred',
    label: '杀组 + 预测两组',
    note: '后面跟两个预测组合；中杀组 🀄、中预测 🈵',
    /* 【mk412】不再带预测和值（$p1.$p2）。
       用户原话只有「杀大单 小双小单」两个组合，没有数字；
       之前那两个 15.13 是我自作主张加的，已去掉。 */
    tpl: '$issue$kill $s1$s2$mark$sum',
    ex: '12.杀大单 小双小单🀄11'
  }
];

function fmtKillStyleOf (f) {
  /* 从当前格式反推它是哪一档，用于弹窗回填。
     ⚠ 不能用 killPred 判断：DEFAULT_FORMAT 里 killPred 默认就含 $s1，
       拿它判断的话 plain 档会被误判成 pred（刷新后档位跳回错的地方）。
     改用 hit 模板判断，三档的 hit 互不相同：
       plain → $issue$kill$mark$sum     （有 $kill，无 $s1/$keep）
       keep  → $issue$keep$mark$sum     （有 $keep）
       pred  → $issue$kill $s1$s2$mark$sum（有 $s1） */
  var hit = String((f && f.hit) || '');
  if (hit.indexOf('$s1') >= 0 || hit.indexOf('$s2') >= 0) return 'pred';
  if (hit.indexOf('$keep') >= 0) return 'keep';
  return 'plain';
}

function openFmtDialog (onSaved) {
  if (document.getElementById('fmt-dlg')) return;
  var f = FMT.cur || fmtMerge(FMT.fromServer);
  var ist = f.issue || {};
  var curStyle = fmtKillStyleOf(f);
  /* 【mk415】把「保存」能力传进来，点确定即可落库 */
  var saveFn = (typeof onSaved === 'function') ? onSaved : null;

  var dlg = document.createElement('dialog');
  dlg.className = 'panel fmt-dlg';
  dlg.id = 'fmt-dlg';

  function optRows () {
    /* 【mk410】不用 <label> 包 radio：全局有 label{display:block;margin:12px 0 6px}，
       会把整块撑高、把文字挤成竖排。这里用 div + 显式点选。 */
    return KILL_STYLES.map(function (s) {
      return '<div class="fmt-opt' + (s.key === curStyle ? ' on' : '') + '" data-ks="' + s.key + '">' +
        '<input type="radio" name="fmtks" value="' + s.key + '"' +
          (s.key === curStyle ? ' checked' : '') + '>' +
        '<div class="fmt-opt-b">' +
          '<b>' + esc(s.label) + '</b>' +
          '<i>' + esc(s.ex) + '</i>' +
        '</div>' +
      '</div>';
    }).join('');
  }

  dlg.innerHTML =
    '<div class="dlg-hd"><span>格式自定义</span>' +
      '<button class="icon-btn" data-x title="关闭">✕</button></div>' +
    '<div class="dlg-bd fmt-dlg-bd">' +

      /* ① 期号显示方式（【mk413】从页面顶部挪进这里，可改） */
      '<div class="fmt-grp">' +
        '<div class="fmt-grp-t">期号显示</div>' +
        '<div class="fmt-inline">' +
          '<select class="fmt-inp inp" id="fmt-issuemode">' +
            [['tail2', '尾 2 位'], ['tail3', '尾 3 位'],
             ['full', '完整期号'], ['none', '不显示']].map(function (o) {
              return '<option value="' + o[0] + '"' +
                ((ist.mode || 'tail2') === o[0] ? ' selected' : '') + '>' + o[1] + '</option>';
            }).join('') +
          '</select>' +
        '</div>' +
        '<div class="fmt-ro" id="fmt-ro-issue" style="margin-top:5px">—</div>' +
        '<div class="fmt-hint">上面那块是根据这里的选择算出来的样例</div>' +
      '</div>' +

      /* ② 期号后缀 */
      '<div class="fmt-grp">' +
        '<div class="fmt-grp-t">期号后缀</div>' +
        '<div class="fmt-inline">' +
          '<input class="fmt-inp inp" id="fmt-suf" maxlength="6" ' +
            'value="' + esc(ist.suf || '.') + '" placeholder=". 或 期">' +
          '<button class="btn sm" data-suf=".">用「.」</button>' +
          '<button class="btn sm" data-suf="期">用「期」</button>' +
        '</div>' +
      '</div>' +

      /* ③ 杀组内容：只能选预设 */
      '<div class="fmt-grp">' +
        '<div class="fmt-grp-t">杀组内容<span class="fmt-hint-inline">（只能选这 4 种）</span></div>' +
        '<div class="fmt-opts" id="fmt-opts">' + optRows() + '</div>' +
      '</div>' +

      /* ④ 标记 */
      '<div class="fmt-grp">' +
        '<div class="fmt-grp-t">标记</div>' +
        '<div class="fmt-inline">' +
          '<span class="fmt-k">中奖</span>' +
          '<input class="fmt-inp inp fmt-short" id="fmt-markHit" maxlength="6" ' +
            'value="' + esc(f.markHit || '🀄') + '" placeholder="🀄">' +
          '<span class="fmt-k">挂</span>' +
          '<input class="fmt-inp inp fmt-short" id="fmt-markMiss" maxlength="6" ' +
            'value="' + esc(f.markMiss || '🍉') + '" placeholder="🍉">' +
          '<span class="fmt-k">🈵档</span>' +
          '<input class="fmt-inp inp fmt-short" id="fmt-markExact" maxlength="6" ' +
            'value="' + esc(f.markExact || '🈵') + '" placeholder="🈵">' +
        '</div>' +
        '<div class="fmt-hint">随便填表情或文字，留空就什么都不显示</div>' +
      '</div>' +

      /* ⑤ 开奖结果（只读） */
      '<div class="fmt-grp">' +
        '<div class="fmt-grp-t">开奖结果数字</div>' +
        '<div class="fmt-ro" id="fmt-ro-sum">—</div>' +
        '<div class="fmt-hint">由开奖源自动带出，不能改</div>' +
      '</div>' +

      /* 实时预览 */
      '<div class="fmt-grp">' +
        '<div class="fmt-grp-t">预览</div>' +
        '<div class="fmt-prev" id="fmt-prev2"></div>' +
      '</div>' +

    '</div>' +
    '<div class="dlg-ft fmt-dlg-ft">' +
      '<button class="btn sm" data-reset>恢复默认</button>' +
      '<span class="nx-encard__sp"></span>' +
      '<button class="btn sm" data-cancel>取消</button>' +
      '<button class="btn primary sm" data-ok>确定</button>' +
    '</div>';

  document.body.appendChild(dlg);

  /* ---- 局部状态：改完点「确定」才写回 FMT.cur ---- */
  var draft = fmtMerge(JSON.parse(JSON.stringify(f)));
  var draftStyle = curStyle;
  /* 【mk411】自愈：上一版把「中奖标记」和「预测组标记」搞混过，
     老配置里可能留着 markHit=🈵 这种脏值。这里纠正回 🀄，
     免得「中杀组」永远显示成 🈵。 */
  if (String(draft.markHit || '').trim() === String(draft.markExact || '🈵').trim()) {
    draft.markHit = '🀄';
  }

  function readInputs () {
    var q = function (id) { var e = document.getElementById(id); return e ? e.value : ''; };
    /* 【mk413】期号显示方式已挪进弹窗，这里要把 select 的值收进来 */
    var mode = q('fmt-issuemode');
    if (mode) draft.issue.mode = mode;
    draft.issue.suf = q('fmt-suf');
    draft.markMiss = q('fmt-markMiss');
    draft.markExact = q('fmt-markExact');
    /* 【mk411】中奖标记：只要用户填了非空值就采用他填的。
       ⚠ 上一版这里只读一次又靠 applyStyle 覆盖，导致「中杀组」被
         上一次残留的 🈵 污染，预览里两种状态都成了 🈵。
       现在 applyStyle 不再碰 markHit，谁也别覆盖谁。 */
    var typedHit = String(q('fmt-markHit') || '').trim();
    if (typedHit) draft.markHit = typedHit;
    else draft.markHit = '🀄';
    applyStyle();
  }

  function applyStyle () {
    var s = KILL_STYLES.filter(function (x) { return x.key === draftStyle; })[0] || KILL_STYLES[0];
    /* 杀组这个词恢复成默认「杀」；不再有「不写杀字」那一档 */
    draft.killWord = '杀';
    /* 三档都要重置成干净状态，避免上一档的残留字段混进来 */
    draft.pendingKillPred = '';
    draft.killPred = '';

    if (draftStyle === 'pred') {
      /* ③ 杀组 + 预测两组：一个格式，标记由后端按「中杀组 / 中预测」自动给 🀄 或 🈵
         【mk412】全部模板都不再带 $p1.$p2（用户没要预测和值）。 */
      draft.hit = s.tpl;
      draft.miss = s.tpl;
      draft.killPred = s.tpl;
      draft.pendingKillPred = '$seq.$kill $s1$s2';
      draft.pending = '$seq.$kill $s1$s2';
      draft.exact = '$issue$kill $s1$s2$mark$sum';
    } else if (draftStyle === 'keep') {
      /* ② 发剩下三组：$keep 就是「没被杀掉的三个组合」 */
      draft.hit = s.tpl;
      draft.miss = s.tpl;
      draft.pending = '$issue$keep';
    } else {
      /* ① 只发杀组 */
      draft.hit = s.tpl;
      draft.miss = s.tpl;
      draft.pending = '$issue$kill';
    }
    draft.killStyle = draftStyle;
  }

  function repaint () {
    readInputs();
    /* 只读区：把当前期号/和值样例填进去，让用户看到「这两块是自动的」 */
    var ri = document.getElementById('fmt-ro-issue');
    var rs = document.getElementById('fmt-ro-sum');
    if (ri) ri.textContent = fmtIssueSample(draft);
    if (rs) rs.textContent = '（自动）如 15';
    /* 预览 */
    var box = document.getElementById('fmt-prev2');
    if (box) {
      var rows;
      if (draftStyle === 'pred') {
        /* 【mk411】第 3 档是一个格式、两种状态，两种都要给用户看到 */
        var tplKP = draft.killPred || '';
        var mHit = draft.markHit || '🀄';
        var mExact = draft.markExact || '🈵';
        rows = [
          ['在线（未开奖）', fmtRenderTpl(draft, draft.pendingKillPred)],
          ['中杀组 → ' + mHit, fmtRenderTpl(draft, tplKP, mHit)],
          ['中预测组 → ' + mExact, fmtRenderTpl(draft, tplKP, mExact)],
          ['都没中 → ' + (draft.markMiss || '🍉'),
            fmtRenderTpl(draft, tplKP, draft.markMiss || '🍉')]
        ];
      } else {
        rows = [
          ['在线（未开奖）', fmtPreviewLine(draft, 'pending')],
          ['中奖', fmtPreviewLine(draft, 'hit')],
          ['挂', fmtPreviewLine(draft, 'miss')]
        ];
      }
      box.innerHTML = rows.map(function (r) {
        return '<div class="fmt-prev-row"><span class="fmt-prev-k">' + esc(r[0]) +
          '</span><code>' + esc(r[1]) + '</code></div>';
      }).join('');
    }
    /* 单选高亮 —— ⚠ 必须同时改原生 radio 的 checked，
       只切 .on 类的话，视觉上的小圆球不会跟着走（用户反馈的就是这个）。 */
    Array.prototype.forEach.call(dlg.querySelectorAll('[data-ks]'), function (n) {
      var on = (n.getAttribute('data-ks') === draftStyle);
      n.classList.toggle('on', on);
      var r = n.querySelector('input[type=radio]');
      if (r) r.checked = on;
    });
  }

  /* 事件：点整行都能选中（radio 已改成 div 包裹，不再靠 label 的默认行为） */
  Array.prototype.forEach.call(dlg.querySelectorAll('#fmt-opts .fmt-opt'), function (n) {
    n.onclick = function () {
      draftStyle = n.getAttribute('data-ks');
      repaint();
    };
  });
  ['fmt-suf', 'fmt-markHit', 'fmt-markMiss', 'fmt-markExact'].forEach(function (id) {
    var e = document.getElementById(id);
    if (e) e.oninput = repaint;
  });
  /* 【mk413】期号显示方式下拉：用 onchange（select 不触发 oninput 在部分浏览器） */
  var imSel = document.getElementById('fmt-issuemode');
  if (imSel) imSel.onchange = repaint;
  Array.prototype.forEach.call(dlg.querySelectorAll('[data-suf]'), function (b) {
    b.onclick = function () {
      var e = document.getElementById('fmt-suf');
      if (e) { e.value = b.getAttribute('data-suf'); repaint(); }
    };
  });

  function close () {
    try { if (dlg.open) dlg.close(); } catch (e) {}
    try { dlg.remove(); } catch (e) {}
  }
  dlg.querySelector('[data-x]').onclick = close;
  dlg.querySelector('[data-cancel]').onclick = close;
  dlg.addEventListener('cancel', function (e) { e.preventDefault(); close(); });
  dlg.addEventListener('click', function (e) { if (e.target === dlg) close(); });

  dlg.querySelector('[data-reset]').onclick = function () {
    draft = fmtMerge(fmtDefault());
    draftStyle = fmtKillStyleOf(draft);
    var ist2 = draft.issue || {};
    document.getElementById('fmt-suf').value = ist2.suf || '.';
    document.getElementById('fmt-markHit').value = draft.markHit || '🄄';
    document.getElementById('fmt-markHit').value = draft.markHit || '🀄';
    document.getElementById('fmt-markMiss').value = draft.markMiss || '🍉';
    document.getElementById('fmt-markExact').value = draft.markExact || '🈵';
    repaint();
    toast('已恢复默认');
  };

  dlg.querySelector('[data-ok]').onclick = function () {
    readInputs();
    FMT.cur = draft;
    ST.dirty = true;
    close();
    /* 【mk415】原来只提示「点保存才生效」，用户以为点确定就存了。
       而且 5 秒自动刷新会把 FMT.cur 覆盖回服务端旧值 → 表现成「刷新就还原」。
       现在：点确定直接落库，一步到位。 */
    if (saveFn) saveFn();
    else toast('格式已改，点右上「保存」生效');
  };

  if (dlg.showModal) { try { dlg.showModal(); } catch (e) { dlg.setAttribute('open', ''); } }
  else dlg.setAttribute('open', '');
  /* 【mk411】打开时把自愈后的值真正写回输入框，
     否则输入框里还是 HTML 里那份旧值（可能是脏的 🈵）。 */
  (function syncInputs () {
    var set = function (id, v) {
      var e = document.getElementById(id);
      if (e) e.value = v == null ? '' : String(v);
    };
    set('fmt-suf', (draft.issue || {}).suf || '.');
    set('fmt-markHit', draft.markHit || '🀄');
    set('fmt-markMiss', draft.markMiss || '🍉');
    set('fmt-markExact', draft.markExact || '🈵');
  })();
  repaint();
}

/* 期号只读样例：按「期号显示」的模式算一个示例 */
function fmtIssueSample (f) {
  var ist = (f && f.issue) || {};
  var raw = '3503165';
  var n = raw;
  if (ist.mode === 'tail2') n = raw.slice(-2);
  else if (ist.mode === 'tail3') n = raw.slice(-3);
  else if (ist.mode === 'none') return '（不显示）';
  return (ist.pre || '') + n + (ist.suf || '');
}

  /* 【mk409】「格式自定义」改成弹窗；【mk415】点确定 = 直接保存 */
  var fmtBtn = document.getElementById('rp-fmtbtn');
  if (fmtBtn) fmtBtn.onclick = function () {
    openFmtDialog(function () {
      /* 点确定后立刻落库，不再让用户多点一次「保存」 */
      save(false);
    });
  };
  /* 【mk413】原来的 #rp-fmt 下拉已删除，对应的 onchange 一并移除。 */

  function save (silent) {
    if (ST.busy) return;
    var body;
    try {
      body = collect();
    } catch (e) {
      /* 【mk381】collect 里任何一处抛错，原来会静默中断（点了保存毫无反应）。
         这里明确报出来，便于定位是哪个字段读不到。 */
      toast('保存失败：读取配置出错 ' + ((e && e.message) || ''));
      return;
    }
    /* 【mk490】@ 提醒：全局开关，单独从页面读一次，随 rules 一起提交 */
    /* 【mk491】邮件通知三个顶层字段：邮箱 + 报数提醒 + @提醒 */
    try {
      var _mnEl = document.querySelector('#rp-rules [data-k="mentionAlert"]');
      if (_mnEl) body.mentionAlert = (_mnEl.value === '1');
      var _arEl = document.querySelector('#rp-rules [data-k="alertReport"]');
      if (_arEl) body.alertReport = (_arEl.value === '1');
      var _emEl = document.querySelector('#rp-rules [data-k="notifyEmail"]');
      if (_emEl) body.notifyEmail = String(_emEl.value || '').trim();
    } catch (e) {}
    if (!body.rules.length) { toast('至少需要一条规则'); return; }
    var bad = body.rules.filter(function (r) { return !String(r.target || '').trim(); });
    if (bad.length) { toast('有规则未填写目标群'); return; }
    ST.dirty = true;              /* 【mk164】提交期间禁止后台刷新覆盖页面，防止用户改到一半被重置 */
    ST.busy = true;
    /* 【mk164】原来这里没有 .catch：request 一旦 reject，ST.busy 永远锁在 true，
       之后每次点「保存」都被 `if (ST.busy) return` 静默吞掉 —— 表现为「点了没反应、保存不了」。 */
    request('/report', { method: 'POST', strict: true, body: body }).then(function (res) {
      if (!res || !res.ok) {
        toast((res && (res.error || res.msg)) || '保存失败，请重试');
        return;
      }
      ST.dirty = false;
      if (res.data) paint(res.data);
      toast(silent ? '已保存' : (res.msg || '已保存'));
    }).catch(function (e) {
      toast('保存失败：' + ((e && e.message) || '网络异常') + '（已恢复，可重试）');
    }).then(function () {
      ST.busy = false;          /* 成功/失败/异常都解锁 */
    });
  }

  load(false);
  if (ST.timer) clearInterval(ST.timer);
  ST.timer = setInterval(function () {
    if (!document.getElementById('rp-card')) {
      if (ST.timer) { clearInterval(ST.timer); ST.timer = null; }
      return;
    }
    if (document.hidden || ST.busy || ST.dirty) return;
    request('/report?preview=0').then(function (res) {
      if (!res.ok || !res.data || ST.dirty) return;
      var stt = res.data.state || {};
      paintUp(res.data.upstream);
      paintHist(stt.history || []);
      paintRestartLog(stt.restartLog || []);
      paintRound(res.data.rules || []);
      paintLines(res.data.rules || []);
      var br = document.getElementById('rp-brief');
      if (br) {
        var rows = res.data.rules || [];
        var hit = 0, all = 0;
        (stt.history || []).forEach(function (h) { all++; if (h.hit) hit++; });
        br.textContent = (rows.length ? rows.length + ' 条规则' : '未配置') +
          ' · 已播报 ' + (stt.count || 0) + ' 次' +
          (stt.restarts ? ' · 重启 ' + stt.restarts + ' 次' : '') +
          (all ? '（近期杀中 ' + hit + '/' + all + '）' : '');
      }
    });
  }, 30000);
}

function renderFollow (root) {
  root.innerHTML = '';
  /* 复用引擎页那张跟投卡片；离开引擎页时把卡片销毁，避免 id 冲突 */
  var holder = el('<div id="fw-holder"></div>');
  root.appendChild(holder);
  var old = document.getElementById('fw-card');
  if (old) old.parentNode.removeChild(old);
  renderFollowCard(holder);
  /* 【mk106】跟投模式页内，跟投卡片下方追加「长龙捕手」 */
  var drgOld = document.getElementById('drg-card');
  if (drgOld) drgOld.parentNode.removeChild(drgOld);
  renderDragonCard(holder);
}

/* ============================================================
   App：顶栏 / 侧边栏 / 路由调度
   ============================================================ */
var App = {
  nextAt: null,

  buildShell: function () {
    var bar = el(
      '<header class="topbar">' +
        '<button class="icon-btn" id="menu-btn" title="菜单 / 导航" aria-label="菜单">' + IC.menu + '</button>' +
        '<a class="brand" href="#/overview" title="419FT 控制台">' +
          '<img class="brand-logo dk" src="assets/img/logo-mono-light.png" alt="419FT">' +
          '<img class="brand-logo lt" src="assets/img/logo-mono-dark.png" alt="419FT">' +
          '<span class="tag">CONSOLE</span></a>' +
        '<span class="spacer"></span>' +
        '<div class="user-wrap">' +
          '<button class="user-chip" id="user-chip"><span class="avatar" id="user-chip-av">' + esc((Auth.userName() || Store.user.name).slice(0, 2)) + '</span><span>' + esc(Auth.userName() || Store.user.name) + '</span><i class="caret"></i></button>' +
          '<div class="menu" id="user-menu" hidden>' +
            '<button data-a="logout" class="danger">退出登录</button>' +
          '</div>' +
        '</div>' +
      '</header>'
    );

    /* 服务通知：仅特批用户可见；挂载后按接口结果移除入口 */
    function guardNoticeNav() {
      var a = document.querySelector('.sider .nav-item[data-r="notice"]');
      if (!a) return;
      request('/api/service_notice').then(function (r) {
        if (r && r.ok && r.data) return;
        a.remove();
        if ((location.hash || '').indexOf('#/notice') === 0) location.hash = '#/overview';
      }).catch(function () { a.remove(); });
    }
    var nav = [];
    var navGroup = {
      '数据' : [['overview','总览'], ['history','开奖历史']],
      '下注' : [['plays','投注配置'], ['engine','投注引擎'], ['report','自动报数'], ['redpacket','自动抢红包'], ['notice','服务通知']],
      '策略算法' : [['algo','算法大厅'], ['strategy','策略大厅']],
      '账号' : [['tg','TG 账号']],
      '系统' : [['admin','账号']],
    };
    Object.keys(navGroup).forEach(function (gk) {
      nav.push('<div class="nav-group-label">' + gk + '</div>');
      navGroup[gk].forEach(function (it) {
        nav.push('<a class="nav-item" href="#/' + it[0] + '" data-r="' + it[0] + '">' + ROUTES[it[0]].icon + '<span>' + it[1] + '</span></a>');
      });
    });
    /* 服务通知：仅特批用户可见；未授权时移除入口 */
    (function () {
      request('/api/service_notice').then(function (r) {
        if (r && r.ok && r.data) return;   /* 有权限，保留 */
        var a = document.querySelector('.nav-item[data-r="notice"]');
        if (a) a.remove();
        if ((location.hash || '').indexOf('#/notice') === 0) location.hash = '#/overview';
      }).catch(function () {
        var a = document.querySelector('.nav-item[data-r="notice"]');
        if (a) a.remove();
      });
    })();
    /* 快捷动作 */
    nav.push('<div class="nav-group-label">快捷操作</div>');
    nav.push('<button class="nav-item nav-act" id="nav-refresh">' + IC.refresh + '<span>刷新当前页</span></button>');
    /* 【mk118】顶部改为 419 LOGO 品牌区（不再显示头像/绑定状态） */
    var siderExtra = (
      '<div class="sider-extra">' +
        '<a class="sider-tg" href="' + OFFICIAL_CHANNEL_URL + '" target="_blank" rel="noopener noreferrer" title="前往 ' + OFFICIAL_CHANNEL_NAME + '">' +
          '<span class="sider-tg__ico" aria-hidden="true"><img src="assets/img/tg-icon.png" alt=""></span>' +
          '<span class="sider-tg__body">' +
            '<b>' + OFFICIAL_CHANNEL_NAME + '</b>' +
            '<small>' + OFFICIAL_CHANNEL_SHORT + '</small>' +
          '</span>' +
          '<span class="sider-tg__go" aria-hidden="true">↗</span>' +
        '</a>' +
        '<a class="sider-tg sider-tg--alt" href="' + OFFICIAL_CHANNEL_URL_2 + '" target="_blank" rel="noopener noreferrer" title="前往 ' + OFFICIAL_CHANNEL_NAME_2 + '">' +
          '<span class="sider-tg__ico" aria-hidden="true"><img src="assets/img/tg-icon.png" alt=""></span>' +
          '<span class="sider-tg__body">' +
            '<b>' + OFFICIAL_CHANNEL_NAME_2 + '</b>' +
            '<small>' + OFFICIAL_CHANNEL_SHORT_2 + '</small>' +
          '</span>' +
          '<span class="sider-tg__go" aria-hidden="true">↗</span>' +
        '</a>' +
      '</div>'
    );
    var sider = el('<aside class="sider">' +
      '<a class="sider-brand" href="#/overview" title="419FT 控制台">' +
        '<img class="sider-brand__logo dk" src="assets/img/logo-mono-light.png" alt="419FT">' +
        '<img class="sider-brand__logo lt" src="assets/img/logo-mono-dark.png" alt="419FT">' +
        '<span class="sider-brand__tag">CONSOLE</span>' +
      '</a>' +
      nav.join('') +
      siderExtra +
      '<div class="sider-foot">' +
        '<a class="nav-item danger-item" id="side-logout">' + IC.user + '<span>退出账号</span></a>' +
      '</div></aside>');

    var main = el('<main class="main"><div class="container" id="page"></div></main>');

    var strip = el(
      '<div class="draw-strip" id="draw-strip">' +
        '<strong><span class="dot"></span>当期开奖：<span id="draw-cur">加载中</span></strong>' +
        '<span class="muted">倒计时 <span class="num" id="draw-cd">--:--</span></span>' +
      '</div>'
    );

    var tab = el(
      '<nav class="tabbar">' +
        '<a href="#/overview" data-r="overview">' + IC.grip + '<span>总览</span></a>' +
        '<a href="#/engine" data-r="engine">' + IC.power + '<span>引擎</span></a>' +
        '<a href="#/strategy" data-r="strategy">' + IC.target + '<span>策略</span></a>' +
        '<a href="#/history" data-r="history">' + IC.clock + '<span>历史</span></a>' +
      '</nav>'
    );

    var old = document.body;
    old.innerHTML = '';
    setTimeout(guardNoticeNav, 0);
    /* 侧边导航遮罩（点击收起抽屉） */
    var navMask = el('<div class="nav-mask" id="nav-mask" hidden></div>');
    old.appendChild(navMask);
    old.appendChild(bar);
    old.appendChild(strip);
    var shell = el('<div class="shell"></div>');
    shell.appendChild(sider);
    shell.appendChild(main);
    old.appendChild(shell);
    old.appendChild(tab);
    old.appendChild(el('<div class="toast" id="toast"></div>'));

    /* 事件：菜单按钮切换侧边导航抽屉（最左滑出） */
    var siderEl = document.body.querySelector('.sider');
    var maskEl = navMask;
    function toggleNav (force) {
      var open = force !== undefined ? force : !siderEl.classList.contains('nav-open');
      siderEl.classList.toggle('nav-open', open);
      maskEl.hidden = !open;
      document.body.classList.toggle('nav-locked', open);
    }
    document.getElementById('menu-btn').onclick = function () { toggleNav(); };
    maskEl.onclick = function () { toggleNav(false); };
    /* 点击导航项后自动收起抽屉（移动端友好） */
    siderEl.addEventListener('click', function (e) {
      if (e.target.closest('.nav-item')) {
        if (window.innerWidth <= 760) toggleNav(false);
      }
    });

    /* 快捷操作（原功能中心动作项迁入侧边栏） */
    document.getElementById('nav-refresh').onclick = function () { App.route(); toast('已刷新'); };
    var chip = document.getElementById('user-chip');
    var menu = document.getElementById('user-menu');
    chip.onclick = function () { menu.hidden = !menu.hidden; };
    document.addEventListener('click', function (e) {
      if (!menu.hidden && !menu.contains(e.target) && e.target !== chip) menu.hidden = true;
    });
    menu.querySelectorAll('button').forEach(function (b) {
      b.onclick = function () {
        menu.hidden = true;
        if (b.dataset.a === 'logout') {
          try { localStorage.removeItem('n28-token'); localStorage.removeItem('n28-user'); } catch (e) {}
          if (window.Perm) Perm.clear();
          location.href = 'login.html';
        }
      };
    });
    document.getElementById('side-logout').onclick = function () {
      try { localStorage.removeItem('n28-token'); localStorage.removeItem('n28-user'); } catch (e) {}
      if (window.Perm) Perm.clear();
      location.href = 'login.html';
    };

    window.addEventListener('hashchange', App.route);
    /* 【mk232】先拉 VIP 状态再渲染，避免到期用户看到真实页面一闪 */
    loadVipState().then(function () { App.route(); });
  },

  /* 开奖条轮询 —— 接口预留：轮询 /market/latest */
  refreshLatestDraw: function () {
    if (document.hidden) return;
    request('/market/latest').then(function (res) {
      if (!res || !res.ok) {
        /* 登录已过期 → 回登录页（不再免密续期） */
        if (res && res.needAuth) gotoLogin();
        return;
      }
      if (!res.data) return;
      var d = res.data;
      document.getElementById('draw-cur').textContent =
        '第 ' + d.nbr + ' 期 ' + d.numbers.join(' ') + ' = ' + d.sum;
      /* 优先用后端给的下一期时间；若未提供（mock），则基于当前时刻重新推算，避免倒计时卡在 00:00 */
      var nxt = res.data.nextAt;
      if (!nxt || nxt === Store.draw.nextAt()) {
        nxt = Date.now() + 60000 * (2 + Math.random() * 3);
      }
      App.nextAt = nxt;
      App.tickCountdown();
    });
  },

  tickCountdown: function () {
    var elx = document.getElementById('draw-cd');
    if (!elx) return;
    var strip = document.getElementById('draw-strip');
    /* 【mk84】倒计时配色：0s=开奖中标红，≤60s=红，≤90s=橙（提示快开奖），其余默认 */
    var clearState = function () {
      if (!elx) return;
      elx.classList.remove('cd-red', 'cd-warn', 'cd-live');
      if (strip) strip.classList.remove('cd-red', 'cd-warn', 'cd-live');
    };
    if (!App.nextAt) {
      elx.textContent = '--:--';
      clearState();
      return;
    }
    var left = App.nextAt - Date.now();
    if (left <= 0) {
      /* 到期：先标「开奖中」，随即重拉下一期（重拉会更新 nextAt，避免卡在开奖中） */
      elx.textContent = '开奖中';
      elx.classList.remove('cd-red', 'cd-warn');
      elx.classList.add('cd-live');
      if (strip) { strip.classList.remove('cd-red', 'cd-warn'); strip.classList.add('cd-live'); }
      App.refreshLatestDraw();
      return;
    }
    var sec = Math.ceil(left / 1000);
    elx.textContent = U.hmFromMs(left);
    clearState();
    if (sec <= 60) {
      elx.classList.add('cd-red');
      if (strip) strip.classList.add('cd-red');
    } else if (sec <= 90) {
      elx.classList.add('cd-warn');
      if (strip) strip.classList.add('cd-warn');
    }
  },

  route: function () {
    var key = parseHash();
    var page = document.getElementById('page');
    if (!page) return;

    /* 管理后台已独立成站：主站不再内嵌，直接跳转到 /admin/。
       非管理员访问也只会看到独立后台的登录页（有独立账号校验）。 */
    if (key === 'adminpanel') {
      window.location.href = '/admin/';
      return;
    }

    /* 高亮导航 */
    document.querySelectorAll('.nav-item[data-r], .tabbar a[data-r]').forEach(function (a) {
      a.classList.toggle('active', a.dataset.r === key);
    });
    document.title = ROUTES[key].title + ' · ' + CONFIG.siteName;
    /* 【滚动动画】页面切换前先重置「已播」记录，让新页面重新入场。
       必须在 render 之前，否则新页面的卡片会沿用上一页的签名判定。 */
    try { if (window.Reveal) Reveal.reset(); } catch (e) {}
    /* 【秒开】进入页面前先并发预热该页需要的接口。
       warm() 是并发的（不是串行），所以总耗时 ≈ 最慢那个接口。
       这样首屏卡片即使没有缓存，等待时间也远小于逐个请求累加。 */
    try {
      if (window.SWR && PAGE_WARM[key]) SWR.warm(PAGE_WARM[key]);
    } catch (e) {}
    /* 【页面切换动画】分两层：
       ① 容器 #page 淡入（只动 opacity，不动 transform）
       ② 卡片由 Reveal 错峰浮起（动 translateY）
       容器如果也做位移，会和卡片位移叠加成双倍幅度，看起来是「跳」。
       重播技巧：先移除类 → 强制回流 → 再加类，否则连续切页不会重播。 */
    try {
      page.classList.remove('pg-fade');
      void page.offsetWidth;          /* 强制重排，让动画可以重新开始 */
    } catch (e) {}
    /* 【mk232】VIP 到期：受保护页面渲染锁屏，不显示真实内容 */
    if (vipIsLocked(key)) {
      renderVipLock(page, key);
    } else {
      ROUTES[key].render(page);
    }
    /* 渲染完成后再挂类，保证动画覆盖新内容 */
    try { page.classList.add('pg-fade'); } catch (e) {}
    /* 【滚动动画】卡片滚入视口时浮起（见 Reveal 模块） */
    try {
      if (window.Reveal) {
        Reveal.observe(page, '.card', 'sm', 45);
        Reveal.bindAuto();
      }
    } catch (e) {}
    window.scrollTo(0, 0);
  },
  /* 权限就绪后的导航处理：管理后台已独立成站，主站不再显示任何后台入口 */
  rebuildNav: function () {
    var sider = document.body.querySelector('.sider');
    if (!sider) return;
    /* 兜底：无论权限如何，主站都不保留内嵌的「管理后台」入口 */
    var stale = sider.querySelector('.nav-item[data-r="adminpanel"]');
    if (stale && stale.parentNode) stale.parentNode.removeChild(stale);
  },
};

/* 【秒开】每个页面首次进入时需要预热的接口清单。
   在 route() 里并发发出（SWR.warm），这样即使没有任何缓存，
   首屏等待时间也只是「最慢那个接口」，而不是逐个累加。
   只列只读 GET，不含写操作。 */
var PAGE_WARM = {
  engine:  ['/stats', '/chase', '/bet', '/pair', '/follow/config', '/api/dragon', '/api/wait'],
  overview:['/stats', '/market/latest', '/market/history'],
  report:  ['/stats', '/records'],
};
window.PAGE_WARM = PAGE_WARM;
document.addEventListener('DOMContentLoaded', function () {
  Theme.apply();
  /* 【mk170】自研下拉：把全部原生 <select> 增强成带搜索的 UI
     （包括弹窗里的「与28·杀组xxxx」算法选择） */
  try { if (window.Sel) Sel.start(); } catch (e) {}
  /* 未登录：不构建界面、不拉任何数据，直接进登录页 */
  if (!Auth.get() && !isAuthPage()) { gotoLogin(); return; }
  App.buildShell();
  try { if (window.Sel) Sel.start(); } catch (e) {}
  /* 【mk118】侧边栏顶部已改为 LOGO 品牌区，不再需要拉 TG 头像 */
  /* 管理员身份加载完 → 重建导航（决定是否显示「管理后台」入口） */
  Perm.load().then(function () { App.rebuildNav(); });
  ensureAuth().then(function (ok) { if (ok) App.refreshLatestDraw(); });
  setInterval(function () { if (!document.hidden) App.tickCountdown(); }, 1000);
  setInterval(function () { if (!document.hidden) App.refreshLatestDraw(); }, 20000);
  /* 【mk247】启动即拉站点配置：品牌名 / 公告 / 顶部提示条 / 页脚 */
  try { SiteCfg.load(); } catch (e) {}
});


/* ==========================================================================
   滚动入场动画引擎（Scroll Reveal）
   --------------------------------------------------------------------------
   用法：Reveal.observe(container, '.card', 'sm', 45)
         Reveal.autoScan()     自动给页面里的卡片挂上动画
         Reveal.bindAuto()     绑滚动/变动补扫（幂等）
         Reveal.reset()        页面切换时重置观察者

   ★ 行为定义（这是本版最重要的一条）
     每次元素「进入视口」都会播放一次入场动画。
     上下滑动来回，每次都能看到「从中心放大弹出」的效果。

   实现要点：
      1. 【持续观察】IntersectionObserver **不 unobserve**。
         进入视口 → 播放；完全离开视口（ratio=0）→ 收回初始态。
         回到视口时因为状态已还原，动画会重新播放。
         这是「每次滑动都有动画」的关键；上一版 unobserve 后每个元素
         一辈子只播一次，刷新和再滑动都没效果。
      2. 【重播靠强制回流】同一个类名不会重启动画，必须
         「移除类 → 读 offsetWidth → 重新加类」才能从头播。
      3. 【不打断进行中的动画】元素处于 running 状态时忽略新的触发，
         避免快速滑动时把动画反复重置成第一帧（那样看起来是「抖动」）。
      4. 【隐藏容器保护】折叠中的 card-bd 内的元素永远不可见，
         IO 不会触发，opacity:0 会永久锁死。observe 时直接显示它。
      5. 【延迟封顶】错峰总时长封顶 200ms，避免长列表末尾等好几秒。
      6. 【减弱动效】系统开启减动效时完全跳过，不留透明态。
      7. 【补扫节流】MutationObserver 用 rAF 合并，避免轮询连打。
      8. 【读写分离】先批量读几何、再批量写样式，避免布局抖动。
    ========================================================================== */
var Reveal = (function () {
  var io = null;
  var supported = (typeof window.IntersectionObserver === 'function');

  function _reduceMotion () {
    try {
      return window.matchMedia &&
             window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch (e) { return false; }
  }

  /* 判断元素在容器重建时是否应该「直接显示」而不播动画。
     【为什么需要】追号卡 / 下注卡的轮询用 paint() 全量重建 innerHTML，
     新节点没有 data-rv 标记，会被当成「首次挂载」而播一遍入场动画。
     用户看到的是：什么都没做，卡片却每隔 15 秒自己弹一下。
     【判定】如果这个位置「上一次已经显示过」，重建后就直接显示。
     用容器 + 选择器 + 序号作为位置指纹，记录在 pageShown 里；
     页面切换时清空（Reveal.reset），所以换页仍会正常入场。 */
  var pageShown = Object.create(null);

  function _posKey (root, sel, idx) {
    var rid = (root && (root.id || root.getAttribute && root.getAttribute('data-rv-scope'))) || 'page';
    return rid + '|' + sel + '|' + idx;
  }

  /* 判断元素是否处于「当前不可见」的容器里（折叠/隐藏）。
     【性能】原实现用 p.matches('[data-fold].ch-fold')，每个父级都要走一次
     选择器引擎；20 张卡片 × 4~5 层父级 = 上百次选择器匹配，在 observe 里
     同步执行，会推迟动画首帧。改成纯 classList/hidden 判断，只做集合查找，
     快一个量级。 */
  function _hiddenIn (el, root) {
    var p = el.parentElement;
    var n = 0;
    while (p && p !== document.body && n < 12) {   /* 限制深度，防极端 DOM */
      if (p.hidden) return true;
      var cl = p.classList;
      if (cl) {
        /* .folded：任务条目自身折叠 */
        if (cl.contains('folded')) return true;
        /* .ch-fold + 带 data-fold：整张卡片收起，其 .card-bd 不可见 */
        if (cl.contains('ch-fold') && cl.contains('card')) return true;
      }
      if (p === root) break;
      p = p.parentElement;
      n++;
    }
    return false;
  }

  /* 播放一次入场动画。
     【核心改动】不再有「已播过就跳过」的判断 —— 需求是「每次滑入视口都播」，
     所以这个函数可以被反复调用。重播靠「移除类 → 强制回流 → 重新加类」实现，
     这是重新触发 CSS 动画的标准做法（不这么做，同一个类名不会重启动画）。 */
  function _play (el) {
    if (!el) return;
    /* 已在播放中就不打断：快速滑动时会不断收到 isIntersecting，
       若每次都重启动画，元素会永远停在第一帧（看起来像卡住/抖动）。 */
    if (el.getAttribute('data-rv') === 'running') return;

    /* 状态机只有三态：
         armed   —— 已就位（初始态，透明+缩小），等待/即将播放
         running —— 正在播
         done    —— 已播完（可见终态）
       进入视口时如果已经是 done，说明它没有离屏还原过（比如刚播完
       还留在视口内），就不重播；否则正常播放。
       ——离屏时 _reset 会把它变回 armed，所以「滑出去再滑回来」一定能重播。 */
    if (el.getAttribute('data-rv') === 'done') return;

    el.classList.remove('rv-done');
    el.classList.remove('rv-in');
    /* 强制回流以重启动画。这里只对「当前要播的这一个元素」做，
       不是批量循环里做，所以每次滚动最多一两次，代价可接受。
       （批量循环里做几十次才会真有性能问题） */
    void el.offsetWidth;
    el.classList.add('rv-in');
    el.setAttribute('data-rv', 'running');

    /* animationend 是主路径：一结束就撤 will-change（释放合成层）。
       定时器只是兜底，防止动画被打断（切页/隐藏）后卡在 running 状态。 */
    var timer = setTimeout(function () { _afterPlay(el); }, 440);
    el.addEventListener('animationend', function (ev) {
      if (ev.target !== el) return;   /* 忽略子元素冒泡上来的动画结束 */
      clearTimeout(timer);
      _afterPlay(el);
    }, { once: true });
  }

  /* 动画结束后的收尾：回到可见终态，但**不销毁**可重播能力 */
  function _afterPlay (el) {
    el.classList.remove('rv-in');
    el.classList.add('rv-done');
    el.setAttribute('data-rv', 'done');
    el.style.animationDelay = '';
  }

  /* 立刻显示（不播动画）。用于：减弱动效、隐藏容器内的元素、兜底 */
  function _show (el) {
    el.classList.add('rv', 'rv-done');
    el.classList.remove('rv-in');
    el.setAttribute('data-rv', 'done');
    el.style.animationDelay = '';
  }

  /* 收回初始态（透明+缩小），为下一次进入视口做准备。
     【为什么需要】如果保持 rv-done 终态，元素离开视口再回来时
     不会重新播 —— 因为没有任何状态变化。必须先还原初始态。
     只在元素完全离开视口时调用，用户看不到这个瞬间，不会闪烁。 */
  function _reset (el) {
    if (el.getAttribute('data-rv') === 'running') return;  /* 正在播别动 */
    el.classList.remove('rv-done');
    el.classList.remove('rv-in');
    el.setAttribute('data-rv', 'armed');   /* 已就位，等待再次进入 */
  }

  /* 全局 IntersectionObserver：进入 → 播放，离开 → 收回初始态。
     【与上一版的关键区别】这里**不再 unobserve**，观察是持久的，
     所以每次滚动回来都会重新触发，这才是「每次滑动都有动画」。 */
  function _ensureIO () {
    if (io || !supported) return io;
    io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        var el = en.target;
        if (en.isIntersecting) {
          /* 进入视口 → 播放 */
          _play(el);
        } else {
          /* 完全离开视口 → 收回初始态，等下次进来再播。
             ratio === 0 表示彻底不可见；否则可能只是被部分遮挡，
             此时保持不动，避免边缘抖动导致反复重置。 */
          if (en.intersectionRatio === 0) _reset(el);
        }
      });
    }, {
      root: null,
      rootMargin: '0px 0px -8% 0px',   /* 露出八成再触发，避免边缘就播 */
      threshold: [0, 0.01]
    });
    return io;
  }

  /**
   * 给容器内匹配的元素挂载「每次进入视口都播放」的入场动画
   * @param {Element} root    容器
   * @param {string}  sel     选择器
   * @param {string}  variant 'sm' | 'lg' | 'xs' | ''
   * @param {number}  step    相邻元素错峰（ms），0 = 同时
   */
  function observe (root, sel, variant, step) {
    if (!root || !sel) return;
    var list;
    try { list = root.querySelectorAll(sel); } catch (e) { return; }
    if (!list.length) return;

    var ob = _ensureIO();

    /* 系统减弱动效 / 不支持 IO：直接显示，绝不留在透明态 */
    if (!supported || _reduceMotion()) {
      for (var k = 0; k < list.length; k++) _show(list[k]);
      return;
    }

    /* 错峰封顶：最多累计 200ms */
    var maxStep = step ? Math.max(1, Math.floor(200 / step)) : 0;
    var vh = window.innerHeight || 800;
    var seq = 0;

    /* 【读写分离】避免布局抖动（layout thrashing）：
       第一阶段只读几何，第二阶段只写样式。上一版混在一起，
       每张卡片都要「改样式 + 全页重排」一次，动画首帧必掉。 */

    /* 第一阶段：只读 */
    var todo = [];
    for (var i = 0; i < list.length; i++) {
      var el = list[i];
      /* 已挂过观察的元素不再重复处理（否则每次 autoScan 都会重挂一遍） */
      if (el.getAttribute('data-rv')) continue;
      /* 折叠/隐藏容器内 → 直接显示，不参与动画（否则 opacity:0 会永久锁死） */
      if (_hiddenIn(el, root)) { _show(el); continue; }

      var rect = el.getBoundingClientRect();
      todo.push({
        el: el, idx: i,
        first: rect.top < vh && rect.bottom > 0
      });
    }

    /* 第二阶段：只写 */
    for (var j = 0; j < todo.length; j++) {
      var t = todo[j];
      var e2 = t.el;
      var key = _posKey(root, sel, t.idx);

      if (variant) e2.classList.add('rv--' + variant);
      e2.classList.add('rv');                     /* 先进入初始态（透明+缩小） */
      e2.setAttribute('data-rv', 'armed');

      /* 【轮询防抖】这个位置之前已经显示过 → 说明是 paint() 重建出来的
         新节点，不是用户新进入的页面。直接显示，不播动画。
         否则每隔 15 秒轮询一次，卡片就会自己弹一下。 */
      var rebuild = !!pageShown[key];
      pageShown[key] = 1;

      /* 先挂观察，再决定是否立即播放。
         顺序很重要：若先播放（→ running）再挂观察，IO 首回调会因
         「已在 running」被忽略；但若此刻元素已不在视口，IO 又会把它
         收回 armed，反而撤掉刚播的动画。所以：挂观察 → 再按需播放。 */
      ob.observe(e2);

      if (rebuild) {
        /* 重建出来的节点：直接显示终态，但保留观察能力，
           这样它离屏再回来时依然能正常入场。 */
        _show(e2);
      } else if (t.first) {
        /* 首屏元素立即播，不等 IO 的异步回调（否则延迟参差不齐） */
        if (step && seq > 0 && seq < maxStep) {
          e2.style.animationDelay = (seq * step) + 'ms';
        }
        seq++;
        _play(e2);
      }
    }
  }

  /* 让仍在等待的元素立刻显示（页面切走 / 容器重建时兜底） */
  function flush (root) {
    root = root || document;
    var list = root.querySelectorAll('[data-rv="armed"]');
    for (var i = 0; i < list.length; i++) _show(list[i]);
  }

  /* 需要动画的「可见内容块」名单。只列真正的卡片级容器，
     不列 .btn / .tag 这类小控件（数量巨大，动起来很吵）。 */
  var SCAN_SEL = '.card, .wt-item, .stat, .rk-card, .ch-pick, ' +
                 '.bt-group, .pair-card, .stat-grid > .stat';

  function autoScan (root) {
    root = root || document.getElementById('page') || document.body;
    if (!root) return;
    /* autoScan 复用 observe 的全套保护逻辑（签名去重 + 隐藏跳过） */
    observe(root, SCAN_SEL, 'sm', 0);
  }

  /* 补扫节流：合并同一帧内的多次请求 */
  var _scanRaf = null;
  function scheduleScan () {
    if (_scanRaf) return;
    _scanRaf = (window.requestAnimationFrame || function (f) {
      return setTimeout(f, 16);
    })(function () {
      _scanRaf = null;
      autoScan();
    });
  }

  function bindAuto () {
    if (window.__rvBound) return;
    window.__rvBound = true;
    window.addEventListener('scroll', scheduleScan, { passive: true });
    document.addEventListener('touchmove', scheduleScan, { passive: true });
    /* DOM 变动（卡片后加载）也补扫 —— 用 rAF 合并，避免轮询连打 */
    try {
      var page = document.getElementById('page');
      if (page) {
        new MutationObserver(scheduleScan)
          .observe(page, { childList: true, subtree: true });
      }
    } catch (e) {}
  }

  /* 页面切换时调用（在 render 之前）。
     【作用】
       ① 清空 pageShown —— 否则新页面的卡片会因「同位置曾显示过」
          被判定为轮询重建，从而不播入场动画。
       ② 丢弃上一页的观察者，避免无限累积。 */
  function reset () {
    pageShown = Object.create(null);
    if (io) { try { io.disconnect(); } catch (e) {} }
    io = null;
  }

  return { observe: observe, flush: flush, play: _play,
           show: _show, autoScan: autoScan, bindAuto: bindAuto,
           reset: reset };
})();

/* ============================================================
   【mk247】站点配置：品牌 / 公告 / 顶部提示条
   ------------------------------------------------------------
   原来主站前端从不调用 /api/site-config，CONFIG.siteName 是 mock.js
   里硬编码的 '419FT 控制台'，后台改网站名称/公告/提示条一律不生效。
   现在启动时拉一次，改完刷新即生效。
   ============================================================ */
var SiteCfg = (function () {
  var loaded = false;
  var data = {};

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '"');
  }

  function apply(d) {
    if (!d || !d.site_name) return;
    /* 品牌名 */
    try { CONFIG.siteName = d.site_name; } catch (e) {}
    try {
      var t = document.title || '';
      var parts = t.split(' · ');
      document.title = parts.length > 1 ? (parts[0] + ' · ' + d.site_name) : d.site_name;
    } catch (e) {}
    /* 侧边栏 / 顶栏品牌文字 */
    try {
      var els = document.querySelectorAll('.brand-txt, .sider-brand__name, .brand__name');
      for (var i = 0; i < els.length; i++) els[i].textContent = d.site_name;
    } catch (e) {}
    try { renderNoticeTop(d); } catch (e) {}
    try { renderAnnounce(d); } catch (e) {}
    try { renderFooter(d); } catch (e) {}
  }

  /* 顶部提示条 */
  function renderNoticeTop(d) {
    var old = document.getElementById('site-notice-top');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    if (!d.notice_top_enabled || !d.notice_top) return;
    var bar = document.createElement('div');
    bar.id = 'site-notice-top';
    bar.style.cssText = 'position:sticky;top:0;z-index:900;background:#1d4ed8;color:#fff;' +
      'padding:10px 14px;font-size:13px;line-height:1.5;' +
      'display:flex;align-items:center;justify-content:center;gap:10px';
    var sp = document.createElement('span');
    sp.textContent = d.notice_top;
    sp.style.cssText = 'flex:1;min-width:0;word-break:break-word;text-align:center';
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.setAttribute('aria-label', '关闭提示');
    btn.textContent = '\u00d7';
    btn.style.cssText = 'background:transparent;border:0;color:#fff;font-size:20px;' +
      'line-height:1;padding:0 6px;cursor:pointer;opacity:.9';
    btn.onclick = function () { if (bar.parentNode) bar.parentNode.removeChild(bar); };
    bar.appendChild(sp);
    bar.appendChild(btn);
    var host = document.getElementById('app') || document.body;
    host.insertBefore(bar, host.firstChild);
  }

  /* 公告弹窗 */
  function renderAnnounce(d) {
    if (!d.announce_enabled || !d.announce_body) return;
    var key = 'n28-announce-seen';
    var sig = (d.announce_title || '') + '|' + d.announce_body;
    try { if (localStorage.getItem(key) === sig) return; } catch (e) {}
    var lv = d.announce_level || 'info';
    var color = lv === 'danger' ? '#ef4444' : (lv === 'warn' ? '#f59e0b' : '#3b82f6');
    var mask = document.createElement('div');
    mask.id = 'site-announce-mask';
    mask.style.cssText = 'position:fixed;left:0;top:0;right:0;bottom:0;z-index:2000;' +
      'background:rgba(0,0,0,.6);display:flex;align-items:center;justify-content:center;padding:20px';
    var box = document.createElement('div');
    box.style.cssText = 'background:#151a23;border:1px solid #2a3240;border-radius:14px;' +
      'max-width:420px;width:100%;max-height:70vh;overflow:auto;padding:20px;color:#e6e8ee';
    var h = document.createElement('div');
    h.style.cssText = 'font-size:16px;font-weight:600;margin-bottom:12px;color:' + color;
    h.textContent = d.announce_title || '公告';
    var b = document.createElement('div');
    b.style.cssText = 'font-size:14px;line-height:1.75;white-space:pre-wrap;word-break:break-word';
    b.textContent = d.announce_body;
    var ok = document.createElement('button');
    ok.type = 'button';
    ok.textContent = '我知道了';
    ok.style.cssText = 'margin-top:18px;width:100%;padding:12px;border:0;border-radius:10px;' +
      'background:' + color + ';color:#fff;font-size:14px;font-weight:600;cursor:pointer';
    ok.onclick = function () {
      try { localStorage.setItem(key, sig); } catch (e) {}
      if (mask.parentNode) mask.parentNode.removeChild(mask);
    };
    box.appendChild(h);
    box.appendChild(b);
    box.appendChild(ok);
    mask.appendChild(box);
    document.body.appendChild(mask);
  }

  /* 页脚 */
  function renderFooter(d) {
    var txt = [];
    if (d.footer_text) txt.push(d.footer_text);
    if (d.contact) txt.push('联系：' + d.contact);
    if (d.icp) txt.push(d.icp);
    if (!txt.length) return;
    var old = document.getElementById('site-footer');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    var f = document.createElement('div');
    f.id = 'site-footer';
    f.style.cssText = 'padding:14px 16px 22px;text-align:center;font-size:12px;' +
      'color:#6b7280;line-height:1.7;word-break:break-word';
    f.textContent = txt.join(' · ');
    var host = document.getElementById('app') || document.body;
    host.appendChild(f);
  }

  function load() {
    if (loaded) return Promise.resolve(data);
    loaded = true;
    try {
      return request('/api/site-config', { method: 'GET' }).then(function (j) {
        var d = (j && j.code === 0 && j.data) ? j.data : {};
        data = d;
        apply(d);
        return d;
      }).catch(function () { return {}; });
    } catch (e) {
      return Promise.resolve({});
    }
  }

  return { load: load, get: function () { return data; } };
})();
