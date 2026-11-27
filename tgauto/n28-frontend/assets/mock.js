/* ============================================================
   mock.js —— 数据层 / API 适配层
   ------------------------------------------------------------
   双模式：
   1) 对接 tgauto 真实后端（Flask，默认同源 '' 或 http://<ip>:8899）
   2) 兜底 mock（后端未启动时），保证页面不白屏、可演示

   接后端：在 CONFIG.tgautoBase 填后端地址即可。页面代码一行不动，
   所有数据都走 request(path, options)，由本层自动转发 + 字段映射。
   ============================================================ */

var CONFIG = {
  /* tgauto 后端地址：
     同源部署（后端托管静态页）传 ''；
     跨端口/跨机访问填 'http://127.0.0.1:8899' 或局域网 IP。 */
  tgautoBase: (function () {
    try {
      if (window.TGAUTO_API_BASE !== undefined) return window.TGAUTO_API_BASE;
      /* 直接双击打开 html（file://）时，相对路径会指向 file:///api/... 必然失败，
         这里自动指向本机后端，保证开奖与自动登录走真实数据 */
      if (location.protocol === 'file:') return 'http://127.0.0.1:8899';
      return '';
    } catch (e) { return ''; }
  })(),
  /* 默认纯前端模式：浏览器直接打开即可用（mock 数据）。
     对接 tgauto 真实后端时，在浏览器 console 执行
       window.TGAUTO_API_BASE='http://<ip>:8899'; location.reload()
     或直接改成 useBackend: true。 */
  useBackend: (function () {
    try { return window.TGAUTO_USE_BACKEND !== undefined ? !!window.TGAUTO_USE_BACKEND : true; }
    catch (e) { return true; }
  })(),                      // true=对接 tgauto 真实后端（默认，全功能）；false=纯 mock（静态浏览）
  backendTimeout: 12000,    // 后端连接超时（ms）；开奖源较慢，过短会误回退随机 mock
  drawTimeout: 20000,       // 开奖类接口专用超时（ms）
  longTimeout: 45000,       // 【mk83】外部慢接口（TG 历史消息读取等）专用超时（ms）
  siteName: '419FT 控制台',
  drawIntervalMin: 5,
};

/* ---------- token 管理（对接 tgauto 认证） ---------- */
var Auth = {
  get: function () { try { return localStorage.getItem('n28-token') || ''; } catch (e) { return ''; } },
  set: function (t) { try { localStorage.setItem('n28-token', t || ''); } catch (e) {} },
  clear: function () {
    try { localStorage.removeItem('n28-token'); } catch (e) {}
    /* 退出登录：顺手清掉 SWR 缓存，避免下一个账号看到上一个人的数据 */
    try { if (typeof SWR !== 'undefined' && SWR.clear) SWR.clear(); } catch (e) {}
  },
  userName: function () { try { return localStorage.getItem('n28-user') || ''; } catch (e) { return ''; } },
  setUser: function (n) {
    var prev = '';
    try { prev = localStorage.getItem('n28-user') || ''; } catch (e) {}
    try { localStorage.setItem('n28-user', n || ''); } catch (e) {}
    /* 换了账号 → 旧缓存全部失效，立即清空（防止串数据） */
    if (String(prev) !== String(n || '')) {
      try { if (typeof SWR !== 'undefined' && SWR.clear) SWR.clear(); } catch (e) {}
    }
  },
};

/* ---------- 登录过期：清 token 并跳登录页（Node 测试环境安全跳过） ---------- */
function onAuthExpired () {
  Auth.clear();
  try { localStorage.removeItem('n28-user'); } catch (e) {}
  if (typeof location === 'undefined') return false;
  if (/login\.html|register\.html|password\.html/.test(location.pathname || '')) return false;
  location.replace('login.html');
  return true;
}

/* ---------- 后端可用性探测（一次成功后短时缓存到会话） ---------- */
var _backendUp = null;
var _backendCheckedAt = 0;
var _backendProbing = null;
var BACKEND_RETRY_MS = 3000;    /* 失败后 3s 允许重试（服务重启期间不至于长时间吃 mock） */
var PING_TIMEOUT_MS = 2500;     /* 探测必须有超时：否则连接挂起会让整个页面卡在假离线 */
function _ping () {
  if (_backendProbing) return _backendProbing;
  _backendProbing = new Promise(function (resolve) {
    var done = false;
    var t = setTimeout(function () { if (!done) { done = true; resolve(false); } }, PING_TIMEOUT_MS);
    fetch(CONFIG.tgautoBase + '/api/ping', { method: 'GET', cache: 'no-store' })
      .then(function (r) {
        if (done) return;
        done = true; clearTimeout(t);
        _backendUp = !!(r && r.ok); _backendCheckedAt = Date.now();
        resolve(_backendUp);
      })
      .catch(function () {
        if (done) return;
        done = true; clearTimeout(t);
        _backendUp = false; _backendCheckedAt = Date.now();
        resolve(false);
      });
  }).then(function (v) { _backendProbing = null; return v; });
  return _backendProbing;
}
function backendAlive (force) {
  var now = Date.now();
  if (_backendUp === true) return Promise.resolve(true);
  if (!force && _backendUp === false && (now - _backendCheckedAt) < BACKEND_RETRY_MS) {
    return Promise.resolve(false);
  }
  return _ping();
}

/* 419 虚拟路径 → tgauto 真实接口 映射（后端在线时用）。
   未在表中且带 /api/ 前缀的路径：直接原样转发（透传）。 */
var PATH_MAP = {
  '/stats':            '/stats',
  '/market/latest':    '/lottery/status',
  '/market/history':   '/lottery/history',
  '/auth/login':       '/auth/login',
  '/auth/auto':        '/auth/auto',
  '/auth/logout':      '/auth/logout',
  '/auth/register':    '/auth/register',
  '/user/info':        '/user/info',
  '/user/change_password': '/user/change_password',
  '/tasks':            '/strategies',
  '/strategies':       '/strategies',
  '/strategies/toggle':'/strategies',
  '/betting/start':    '/betting/start',
  '/betting/stop':     '/betting/stop',
  '/engine/heartbeat': '/engine/heartbeat',
  '/engine/log':       '/engine/log',
  '/records':          '/records',
  '/recent_bets':      '/recent_bets',
  '/records/clear':    '/records/clear',
  '/betting/stats':    '/betting/stats',
  '/site-config':      '/site-config',
  '/core/strategies':  '/core/strategies',
  '/core/strategy':    '/core/strategy',
  '/odds':             '/odds',
  '/chase':            '/chase',
  '/core/custom':      '/core/custom',
  '/plan/positions':   '/plan/positions',
  '/plan/hall':        '/plan/hall',
  '/plan/top':         '/plan/top',
  '/plan/spec':        '/plan/spec',
  '/plan/best':        '/plan/best',
  '/plan/catalog':     '/plan/catalog',
  '/plan/pick':        '/plan/pick',
  /* 内置算法 */
  '/n28/algos':        '/n28/algos',
  '/n28/predict':      '/n28/predict',
  '/n28/backtest':     '/n28/backtest',
  '/n28/verdict':      '/n28/verdict',
  '/n28/refresh':      '/n28/refresh',
  /* 随机杀号 */
  '/rkill/hall':       '/rkill/hall',
  '/rkill/catalog':    '/rkill/catalog',
  '/rkill/algos':      '/rkill/algos',
  '/core/kinds':       '/core/kinds',
  /* TG 绑定 / 投注窗口 */
  '/tg/status':        '/tg/status',
  '/tg/connect':       '/tg/connect',
  '/tg/disconnect':    '/tg/disconnect',
  '/tg/account':       '/tg/account',
  '/tg/bind':          '/tg/bind',
  '/tg/query_balance': '/tg/query_balance',
  '/tg/bet_window/list':'/tg/bet_window/list',
  '/tg/bet_window/add':'/tg/bet_window/add',
  '/tg/bet_window/del':'/tg/bet_window/del',
  '/tg/bet_window/toggle':'/tg/bet_window/toggle',
  '/tg/dialogs':       '/tg/dialogs',
  '/tg/search':        '/tg/search',
  '/tg/qr_login':      '/tg/qr_login',
  '/tg/qr_status':     '/tg/qr_status',
  '/tg/qr_recreate':   '/tg/qr_recreate',
  '/tg/qr_2fa':        '/tg/qr_2fa',
  '/tg/send_code':     '/tg/send_code',
  '/tg/verify_code':   '/tg/verify_code',
  '/tg/verify_2fa':    '/tg/verify_2fa',
  /* 跟投 */
  '/follow/config':    '/follow/config',
  '/follow/save':      '/follow/save',
  '/follow/toggle':    '/follow/toggle',
  '/follow/stats':     '/follow/stats',
  '/follow/extract':   '/follow/extract',
  /* 算法 / 策略 / 计划 */
  '/algorithms':       '/algorithms',
  '/algo/hall_top':    '/algo/hall_top',
  '/algo/hall_top_all':'/algo/hall_top_all',
  '/algorithms/smart-prediction': '/algorithms/smart-prediction',
  '/hall/strategy':    '/hall/strategy',
  '/hall/plan':        '/hall/plan',
  '/hall/meta':        '/hall/meta',
  '/plans':            '/plans',
  /* 设置 */
  '/settings/load':    '/settings/load',
  '/settings/save':    '/settings/save',
  '/settings/main_coin':'/settings/main_coin',
  '/play/config':      '/play/config',
  /* 管理后台（需要管理员 token，后端会 403 拦截普通用户） */
  '/admin/overview':   '/admin/overview',
  '/admin/users':      '/admin/users',
  '/admin/user/save':  '/admin/user/save',
  '/admin/user/vip':   '/admin/user/vip',
  '/admin/user/balance':'/admin/user/balance',
  '/admin/user/del':   '/admin/user/del',
  '/admin/user/kick':  '/admin/user/kick',
  '/admin/user/ban':   '/admin/user/ban',
  '/admin/user/detail':'/admin/user/detail',
  '/admin/whoami':     '/admin/whoami',
  '/admin/logs':       '/admin/logs',
  '/admin/logs/clear': '/admin/logs/clear',
  '/admin/engine/stop':'/admin/engine/stop',
  '/admin/files':      '/admin/files',
  '/admin/file':       '/admin/file',
  '/admin/card/list':  '/admin/card/list',
  '/admin/card/stats': '/admin/card/stats',
  '/admin/card/create':'/admin/card/create',
  '/admin/card/disable':'/admin/card/disable',
  '/admin/card/del':   '/admin/card/del',
  '/admin/card/export':'/admin/card/export',
  '/user/redeem':      '/user/redeem',
};
/* 需要透传的原始路径集合（不在 PATH_MAP、但应请求后端的 tgauto 接口） */
function tgPath (p) {
  return p.charAt(0) === '/' ? p : '/' + p;
}

/* ---------- 底层请求封装 ---------- */
function request (path, options) {
  options = options || {};
  if (!CONFIG.useBackend) {
    return mockDelay(120 + Math.random() * 200, mockRoute(path, options));
  }
  var publicHall = /^\/(api\/)?rkill\/hall(?:\?|$)/.test(path);
  var strict = publicHall || !!(options && options.strict);   /* 写操作：宁可报错，也不返回假数据 */
  return (publicHall ? Promise.resolve(true) : backendAlive(strict)).then(function (alive) {
    if (!alive) {
      if (strict) return { ok: false, error: '服务未连接，保存失败，请重试' };
      return mockRoute(path, options);
    }
    /* 归一化路径 + 应用映射 */
    var p = path.charAt(0) === '/' ? path : '/' + path;
    /* 页面可传两种：/market/..（映射）或 /api/xxx（透传） */
    var isRaw = p.indexOf('/api/') === 0;
    var backendPath = isRaw ? p : (PATH_MAP[p] || p);
    var url = CONFIG.tgautoBase + (p.indexOf('/api') === 0 ? p : '/api' + backendPath);
    /* GET 转发额外 query（如 /records?limit=） */
    var q = options.query ? ('?' + options.query) : '';
    /* 【mk131】TG 多账号：所有 /tg/ 请求自动附带当前账号槽位 */
    var _tgSlot = 0;
    try { _tgSlot = parseInt(window.__TG_SLOT || 0, 10) || 0; } catch (e) { _tgSlot = 0; }
    /* 【mk134】slot=0 也要显式传，否则后端无法区分「主账号」与「未指定」 */
    if (p.indexOf('/tg/') === 0 || backendPath.indexOf('/tg/') === 0) {
      q = (q ? q + '&' : '?') + 'slot=' + _tgSlot;
    }
    var headers = { 'Content-Type': 'application/json' };
    var tk = Auth.get();
    if (tk) headers['Authorization'] = 'Bearer ' + tk;
    var req = fetch(url + q, {
      method: options.method || 'GET',
      headers: headers,
      body: options.body ? JSON.stringify(options.body) : undefined,
      cache: 'no-store',
    }).then(function (r) { return r.json().catch(function () { return {}; }); });
    var timer = null;
    var isDraw = /lottery|market/.test(backendPath);
    /* 【mk83】long: 需要真查外部（TG 历史消息等）的接口，用更长超时 */
    var timeoutMs = /\/tg\/(verify_code|verify_2fa)$/.test(backendPath) ? 80000 : options.long ? CONFIG.longTimeout
                  : (isDraw ? CONFIG.drawTimeout : CONFIG.backendTimeout);
    return Promise.race([
      req,
      new Promise(function (resolve) {
        timer = setTimeout(function () { resolve(null); }, timeoutMs);
      }),
    ]).then(function (res) {
      if (timer) clearTimeout(timer);
      if (res === null || res === undefined) {
        if (strict) return { ok: false, error: '请求超时，保存失败，请重试' };
        return mockRoute(path, options);
      }
      /* 后端报“未找到/未实现”的接口时回退 mock，避免假错误 */
      if (res && res.code !== undefined && (res.code + '') === 'API_NOT_FOUND') return mockRoute(path, options);
      /* 后端返回空/无效响应（如 404 HTML 解析成 {}）时回退 mock；
         只要带 code 字段（后端规范返回）就视为有效，交给 adapt 处理 */
      var _hasData = res && typeof res === 'object' &&
        (res.code !== undefined || 'data' in res || 'latest' in res || 'strategies' in res ||
         'running' in res || 'token' in res || 'records' in res || Array.isArray(res));
      if (!_hasData) {
        if (strict) return { ok: false, error: '后端返回异常，保存失败' };
        return mockRoute(path, options);
      }
      /* 401：token 缺失/过期 -> 清 token 并跳登录页（不再免密自动登录） */
      if (res && (res.code === 401 || res.code === '401')) {
        if (typeof onAuthExpired === 'function') onAuthExpired();
        return adapt(p, res, options);
      }
      return adapt(p, res, options);
    });
  }).catch(function () {
    if (strict) return { ok: false, error: '请求异常，保存失败，请重试' };
    return mockRoute(path, options);
  });
}

/* ============================================================
   【SWR】Stale-While-Revalidate 缓存层
   ------------------------------------------------------------
   目标：「秒开」。进入页面时不再等网络，直接用上次的结果渲染，
   后台静默刷新，数据到了再更新（用户几乎无感）。

   做法：包在 request() 外面，而不是改 request 内部 ——
   这样所有卡片、所有接口都自动受益，无需逐处改造。

   规则：
     · 只缓存「只读 GET」：写操作（POST/带 body）、strict 请求一律直连，
       保证开关/保存等操作永远拿到真实结果，绝不显示旧数据。
     · 内存缓存（随时可丢）+ localStorage 持久化（跨刷新、跨会话）。
       两者都只在「同用户」下有效，避免换账号后串数据。
     · 命中缓存时先 *同步* 返回旧数据（秒开），同时发起后台刷新；
       刷新成功后回调 onUpdate，由调用方原地更新文本。
     · 缓存条目带 TTL：超时的仍然先给旧数据（保秒开），但一定触发刷新。
   ============================================================ */
var SWR = (function () {
  var MEM = Object.create(null);          /* path+query -> {t, data} */
  var LS_PREFIX = 'n28-swr:';
  var TTL = 60 * 1000;                    /* 超过这个时间认为「需要刷新」 */
  var LS_MAX = 60;                        /* localStorage 最多存多少条，防爆 */
  var _lsCount = null;

  function _user () {
    try { return Auth.userName() || 'anon'; } catch (e) { return 'anon'; }
  }

  function _key (path, options) {
    /* 只读请求才可缓存：写操作绝不走缓存 */
    if (!options) options = {};
    if (options.method && String(options.method).toUpperCase() !== 'GET') return null;
    if (options.body) return null;
    if (options.noCache) return null;
    /* path 里可能自带 query（如 /api/chase?omission=1），照原样作为 key */
    return _user() + '|' + path;
  }

  /* 同步读内存；内存没有则读 localStorage 并回填内存 */
  function get (key) {
    var hit = MEM[key];
    if (hit) return hit;
    try {
      var raw = localStorage.getItem(LS_PREFIX + key);
      if (!raw) return null;
      var obj = JSON.parse(raw);
      if (!obj || !obj.data) return null;
      MEM[key] = obj;
      return obj;
    } catch (e) { return null; }
  }

  function put (key, data) {
    var obj = { t: Date.now(), data: data };
    MEM[key] = obj;
    try {
      localStorage.setItem(LS_PREFIX + key, JSON.stringify(obj));
      /* 粗粒度清理：条目太多时删掉最旧的一批，避免占满配额 */
      if (_lsCount === null) {
        var n = 0;
        for (var i = 0; i < localStorage.length; i++) {
          if ((localStorage.key(i) || '').indexOf(LS_PREFIX) === 0) n++;
        }
        _lsCount = n;
      }
      if (_lsCount > LS_MAX) {
        var items = [];
        for (var j = 0; j < localStorage.length; j++) {
          var k = localStorage.key(j);
          if (k && k.indexOf(LS_PREFIX) === 0) {
            try { items.push([k, (JSON.parse(localStorage.getItem(k)) || {}).t || 0]); }
            catch (e) { items.push([k, 0]); }
          }
        }
        items.sort(function (a, b) { return a[1] - b[1]; });
        var drop = items.slice(0, Math.max(1, items.length - LS_MAX));
        for (var m = 0; m < drop.length; m++) localStorage.removeItem(drop[m][0]);
        _lsCount = null;
      }
    } catch (e) { /* 配额满/隐私模式：忽略，内存缓存仍有效 */ }
  }

  function clear () {
    MEM = Object.create(null);
    _lsCount = null;
    try {
      var kill = [];
      for (var i = 0; i < localStorage.length; i++) {
        var k = localStorage.key(i);
        if (k && k.indexOf(LS_PREFIX) === 0) kill.push(k);
      }
      for (var j = 0; j < kill.length; j++) localStorage.removeItem(kill[j]);
    } catch (e) {}
  }

  /**
   * 带缓存地请求。
   * @param {string} path
   * @param {object} options  request 的选项（method/body/strict/query/...）
   * @param {function} onUpdate 后台刷新拿到新数据时回调（可选）
   * @returns {Promise<object>} resolve 的是 {ok,data,...} 结构（可能是缓存）
   */
  function fetch (path, options, onUpdate) {
    options = options || {};
    var key = _key(path, options);

    /* 不可缓存 → 直连，保证正确性 */
    if (!key) return request(path, options);

    var hit = get(key);

    /* 后台刷新（无论有没有缓存都会执行；有缓存时用户已经看到界面了） */
    var fresh = request(path, options);
    if (hit) {
      /* 后台刷新成功后写缓存并通知调用方 */
      fresh.then(function (res) {
        if (res && res.ok) {
          put(key, res);
          try { if (typeof onUpdate === 'function') onUpdate(res); } catch (e) {}
        }
      }).catch(function () {});
      /* 立刻返回缓存 —— 这就是「秒开」 */
      return Promise.resolve(hit.data);
    }

    /* 首次访问（无缓存）：正常等网络，并写入缓存 */
    return fresh.then(function (res) {
      if (res && res.ok) put(key, res);
      return res;
    });
  }

  /* 预热：页面切进来时把一批接口同时发出，让缓存尽快填满。
     并发执行（不是串行），所以总耗时 ≈ 最慢的那一个。
     注意这里**不能**用 strict —— strict 表示「宁可报错也别给假数据」，
     而预热的目的正是填缓存，用普通 GET 即可。 */
  function warm (paths) {
    (paths || []).forEach(function (p) {
      /* 直接走 request 拉一次并写缓存，避免 fetch 里 _key 对 strict 的判断干扰 */
      try {
        request(p, {}).then(function (res) {
          if (res && res.ok) {
            var k = _key(p, {});
            if (k) put(k, res);
          }
        }).catch(function () {});
      } catch (e) {}
    });
  }

  return { fetch: fetch, warm: warm, clear: clear,
           _get: get, _put: put, _key: _key, TTL: TTL };
})();
var _reloginPromise = null;
function _relogin () {
  if (_reloginPromise) return _reloginPromise;
  _reloginPromise = fetch(CONFIG.tgautoBase + '/api/auth/auto', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: '{}', cache: 'no-store',
  }).then(function (r) { return r.json().catch(function () { return {}; }); })
    .then(function (j) {
      if (j && j.token) { Auth.set(j.token); Auth.setUser((j.data && j.data.username) || 'admin'); return true; }
      return false;
    })
    .catch(function () { return false; })
    .then(function (ok) { _reloginPromise = null; return ok; });
  return _reloginPromise;
}

/* ============================================================
   字段映射适配层：tgauto 后端格式 → 419 前端期望格式
   tgauto 返回 {code, msg, data}；419 前端希望 {ok, error, data}
   ============================================================ */
function adapt (path, backendRes, options) {
  var code = backendRes && backendRes.code;
  /* tgauto 部分接口成功返回 code=200（如 /api/play/config） */
  var isErr = !(code === 0 || code === 200);
  if (isErr) {
    if (code === 401) {
      /* 登录过期：清 token 并跳登录页 */
      if (typeof onAuthExpired === 'function') onAuthExpired();
      else Auth.clear();
      return { ok: false, error: '登录已过期', needAuth: true, raw: backendRes };
    }
    return { ok: false, error: (backendRes && (backendRes.msg || '请求失败')) || '请求失败', raw: backendRes };
  }
  var data = backendRes && backendRes.data;

  if (path === '/market/latest' || path === '/lottery/status' || path === '/lottery/latest') {
    var latest = backendRes.latest || data || backendRes.data || {};
    var nums = latest.nums || [latest.num1, latest.num2, latest.num3].map(function (n) { return Number(n) || 0; });
    var sumv = Number(latest.sum);
    if (!sumv && Array.isArray(nums)) sumv = nums.reduce(function (a, b) { return a + b; }, 0);
    var nxtTs = (backendRes.next && backendRes.next.ts) || 0;
    return { ok: true, data: {
      nbr: latest.qishu || latest.issue || '—',
      numbers: nums,
      sum: sumv,
      tail: sumv % 10,
      time: latest.time || new Date().toISOString(),
      nextAt: nxtTs ? Number(nxtTs) * 1000 : 0,
      running: !!backendRes.running,
      bigSmall: latest.big_small, oddEven: latest.odd_even,
    }, raw: backendRes };
  }

  if (path === '/market/history' || path === '/lottery/history') {
    var rows = (Array.isArray(data) ? data : (backendRes.data || [])) || [];
    return {
      ok: true,
      data: rows.map(function (it) {
        var nn = [Number(it.num1) || 0, Number(it.num2) || 0, Number(it.num3) || 0];
        var s = Number(it.sum);
        if (isNaN(s) || (s === 0 && (nn[0] || nn[1] || nn[2]))) s = nn.reduce(function (a, b) { return a + b; }, 0);
        return {
          nbr: it.qishu || it.issue || '—',
          numbers: nn,
          sum: s,
          tail: s % 10,
          time: it.time || new Date().toISOString(),
        };
      }),
      raw: backendRes,
    };
  }

  if (path === '/stats' || path === '/betting/stats') {
    /* 【修复】/api/stats 已由后端返回标准驼峰字段，这里直接透传，
       不再做蛇形重映射（旧逻辑会把 winRate 除以 100、写死 totalTasks=4，
       导致总览卡片显示错误）。 */
    if (backendRes && backendRes.data && typeof backendRes.data === 'object'
        && ('todayRuns' in backendRes.data || 'todayProfit' in backendRes.data)) {
      return { ok: true, data: backendRes.data, raw: backendRes };
    }
    /* 兼容：老接口 /engine/log 的蛇形字段 */
    var run = backendRes.running;
    var todayProfit = Number(backendRes.today_profit) || 0;
    var todayRuns = Number(backendRes.today_bets) || Number(backendRes.total) || 0;
    var total = Number(backendRes.total) || 0;
    var winRate = Number(backendRes.win_rate) || 0;
    return {
      ok: true,
      data: {
        balance: Number((backendRes.balance != null ? backendRes.balance : backendRes.main_coin) || 0),
        todayProfit: todayProfit,
        todayRuns: todayRuns,
        winRate: winRate / 100,
        activeTasks: run ? 1 : 0,
        totalTasks: 4,
        running: run,
        avgRate: todayRuns ? Math.round(todayProfit / todayRuns * 100) / 100 : 0,
      },
      raw: backendRes,
    };
  }

  if (path === '/tasks') {
    var s = data || backendRes.strategies || {};
    var list = [];
    if (typeof s === 'object' && s !== null && !Array.isArray(s)) {
      var labels = { regular: '常规投注', chase: '跟投模式', algorithm: '算法投注', dragon: '龙虎投注', miss: '遗漏追号' };
      Object.keys(s).forEach(function (k) {
        if (k in labels) {
          list.push({
            id: 'STR-' + k, name: labels[k], mode: k, enabled: !!s[k],
            budget: 200, unit: 20, period: '—', runs: 0, win: 0, profit: 0, note: '对接 tgauto 策略开关',
          });
        }
      });
    }
    if (!list.length) return mockRoute('/tasks');
    return { ok: true, data: list, raw: backendRes };
  }


  if (path === '/auth/login') {
    var u = (options && options.body) || {};
    var tk = backendRes.token;
    if (tk) { Auth.set(tk); Auth.setUser((backendRes.data && backendRes.data.username) || u.username || ''); }
    return { ok: true, token: tk, user: { name: (backendRes.data && backendRes.data.username) || u.username || '', role: 'user' }, raw: backendRes };
  }

  if (path === '/engine/heartbeat') { return { ok: true, running: true, ttl: 120, left: 120 }; }
    if (path === '/auth/auto') {
    var tk2 = backendRes.token;
    if (tk2) { Auth.set(tk2); Auth.setUser((backendRes.data && backendRes.data.username) || 'admin'); }
    return { ok: true, token: tk2, user: { name: (backendRes.data && backendRes.data.username) || 'admin', role: 'user' }, raw: backendRes };
  }

  if (path === '/auth/register') {
    var tk3 = backendRes.token;
    if (tk3) { Auth.set(tk3); Auth.setUser((backendRes.data && backendRes.data.username) || (options && options.body && options.body.username) || ''); }
    return { ok: true, token: tk3, message: backendRes.msg, raw: backendRes };
  }
  if (path === '/auth/logout') { Auth.clear(); return { ok: true, raw: backendRes }; }
  if (path === '/core/strategies') { return { ok: true, data: data || {}, raw: backendRes }; }

  if (path === '/plan/positions' || path === '/plan/hall' ||
      path === '/plan/top' || path === '/plan/spec' || path === '/plan/best' ||
      path === '/plan/catalog' || path === '/plan/pick') {
    if (backendRes && (backendRes.code === 0 || backendRes.code === '0')) {
      return { ok: true, data: backendRes.data || {}, raw: backendRes };
    }
    if (path === '/plan/positions') { return { ok: true, data: { positions: [], series: [] } }; }
    if (path === '/plan/hall') { return { ok: true, data: { total: 0, list: [], series: [] } }; }
    if (path === '/plan/top') { return { ok: true, data: { list: [] } }; }
    if (path === '/plan/best') { return { ok: true, data: { total: 0, list: [], series: [] } }; }
    if (path === '/plan/catalog') { return { ok: true, data: { series: [], sorts: [] } }; }
    if (path === '/plan/pick') { return { ok: false, error: '后端未连接' }; }
    return { ok: true, data: { kind: 'custom', items: [], note: '后端未连接' } };
  }

  if (path === '/n28/algos' || path === '/n28/predict' ||
      path === '/n28/backtest' || path === '/n28/verdict' ||
      path === '/n28/refresh') {
    if (backendRes && (backendRes.code === 0 || backendRes.code === '0')) {
      return { ok: true, data: backendRes.data || {}, raw: backendRes };
    }
    if (path === '/n28/algos') {
      return { ok: true, data: { algos: [], coverOptions: [1, 2, 3, 4, 5, 6, 7, 8, 9],
        dataset: { count: 0, from: null, to: null } } };
    }
    return { ok: false, error: '后端未连接' };
  }

  if (path === '/core/custom' || path === '/core/kinds') {
    if (backendRes && (backendRes.code === 0 || backendRes.code === '0') && backendRes.data) {
      return { ok: true, data: backendRes.data, raw: backendRes };
    }
    if (path === '/core/kinds') {
      return { ok: true, data: { kinds: [
        { key: 'base', label: '大小单双', odds: 1.998, words: ['大', '小', '单', '双'] }
      ] } };
    }
    return { ok: true, data: { mode: 'builtin', selected: null, plays: [],
      kinds: [{ key: 'base', label: '大小单双', odds: 1.998, words: ['大', '小', '单', '双'] }] } };
  }

  if (path === '/core/strategy') {
    /* 后端在线则透传；否则给一个可用的默认实例（mock） */
    if (backendRes && (backendRes.code === 0 || backendRes.code === '0') && backendRes.data) {
      return { ok: true, data: backendRes.data, raw: backendRes };
    }
    var _def = {
      id: 'martingale_7code', enabled: false, cover: 7, baseBet: 2000,
      levels: [2000, 7000, 25800, 95000, 360000], positions: ['A', 'B', 'C'], state: {}
    };
    if (options && (options.method || '').toUpperCase() === 'POST') {
      var body = (options.body || {});
      var cur = Store.coreStrategy || JSON.parse(JSON.stringify(_def));
      if (body.id) { cur.id = body.id; cur.state = {}; }
      if (body.cover) cur.cover = body.cover;
      if (body.baseBet) cur.baseBet = body.baseBet;
      if ('enabled' in body) { cur.enabled = !!body.enabled; if (!cur.enabled) cur.state = {}; }
      Store.coreStrategy = cur;
    }
    return { ok: true, data: Store.coreStrategy || _def };
  }

  if (path === '/strategies' || path === '/strategies/toggle') {
    return { ok: true, data: data || backendRes.strategies || {}, raw: backendRes };
  }

  if (path === '/engine/heartbeat') { return { ok: true, data: data || {}, raw: backendRes }; }

  if (path === '/betting/start' || path === '/betting/stop') {
    return { ok: code === 0, error: retErr(backendRes), message: backendRes.msg || (code === 0 ? '成功' : '失败'), raw: backendRes };
  }

  if (path === '/records') return { ok: true, data: data || [], raw: backendRes };

  return { ok: true, data: data, raw: backendRes };
}
function retErr (b) { return (b && b.msg) || '操作失败'; }

function mockDelay (ms, valueFactory) {
  return new Promise(function (resolve) {
    setTimeout(function () {
      resolve(typeof valueFactory === 'function' ? valueFactory() : valueFactory);
    }, ms);
  });
}

/* 离线演示用的追号状态：写进 localStorage，避免假数据把开关打回关闭 */
function mockChase () {
  var d = null;
  try { d = JSON.parse(localStorage.getItem('n28-mock-chase') || 'null'); } catch (e) {}
  if (!d || typeof d !== 'object') {
    d = { enabled: false, number: 13, amount: 1000, stopMode: 'stop_on_win',
      maxRounds: 0, odds: 13.1, range: [0, 27], betText: '和值13/1000',
      state: { status: 'idle', rounds: 0, lose: 0, totalBet: 0, profit: 0, histProfit: 0,
        hits: 0, remaining: null, lastResult: null, pendingIssue: null, startedAt: null, hitAt: null },
      expect: null };
  }
  return d;
}
function mockChaseSave (d) { try { localStorage.setItem('n28-mock-chase', JSON.stringify(d)); } catch (e) {} }
/* ---------- mock 路由（兜底，模拟后端接口） ---------- */
function mockRoute (path, options) {
  var i;
  if (path === '/chase') {
    var cd = mockChase();
    if (options && options.body) {
      var b = options.body;
      if (typeof b.number === 'number') cd.number = Math.max(0, Math.min(27, b.number));
      if (typeof b.amount === 'number') cd.amount = b.amount;
      if (b.stopMode) cd.stopMode = b.stopMode;
      if (typeof b.maxRounds === 'number') cd.maxRounds = b.maxRounds;
      if (typeof b.enabled === 'boolean') {
        cd.enabled = b.enabled;
        cd.state.status = b.enabled ? 'running' : 'manual_stopped';
      }
      cd.betText = '和值' + cd.number + '/' + cd.amount;
      mockChaseSave(cd);
    }
    return { ok: true, data: cd };
  }
  if (path === '/market/latest') {
    var d = Store.draw.current();
    return { ok: true, data: d };
  }
  if (path === '/market/history') {
    return { ok: true, data: Store.draw.list() };
  }
  if (path === '/auth/login') {
    var u = options.body || {};
    if (u.username === Store.user.name && u.password === Store.user.password) {
      Auth.set('mock-token');
      Auth.setUser(Store.user.name);
      return { ok: true, token: 'mock-token', user: { name: Store.user.name, role: Store.user.role } };
    }
    return { ok: false, error: '账号或密码错误' };
  }
  if (path === '/auth/register') {
    return { ok: false, error: '服务未连接，无法注册' };
  }
  if (path === '/auth/auto') {
    Auth.set('mock-token');
    Auth.setUser(Store.user.name || 'admin');
    return { ok: true, token: 'mock-token', user: { name: Store.user.name || 'admin', role: Store.user.role } };
  }
  if (path === '/auth/logout') { Auth.clear(); return { ok: true }; }
  if (path === '/core/strategies') {
    return mockDelay(120, function () {
      function detail(ladder, cover) {
        var diff = 9.98 - cover, rows = [], cum = 0;
        for (var k = 0; k < ladder.length; k++) {
          var per = ladder[k], total = per * cover;
          var req = cum > 0 ? cum / diff : 0;
          var c = req > 0 ? Math.round(per / req * 1000) / 1000 : null;
          rows.push({ lv: k + 1, perBet: per, total: total, cumBefore: Math.round(cum),
            requiredPerBet: Math.round(req), c: c, ok: c === null || c > 1 });
          cum += total;
        }
        return rows;
      }
      function eff(rows) { var m = 0; rows.forEach(function (r) { if (r.ok) m = r.lv; }); return m; }
      var L7 = [2000, 7000, 25800, 95000, 360000, 1000000, 1200000];
      var d7 = detail(L7, 7);
      return { ok: true, data: {
        strategies: [
          { id: 'martingale_7code', name: '七码覆盖马丁（动态回本）', author: '@sullmu', risk: 'medium',
            riskText: '7 码覆盖 · 动态回本公式 · 有效仅到第 5 档',
            summary: '三个位置各独立跑状态机，各押 7 码（命中率 70%）。打偏后按「动态回本公式」重算注额，非固定倍数。',
            positions: [
              { pos: 'A 位', codes: [2,3,4,5,6,7,8] },
              { pos: 'B 位', codes: [1,2,3,4,5,6,7] },
              { pos: 'C 位', codes: [1,2,3,4,5,7,8] }],
            params: { coverPerPosition: 7, hitRate: 0.7, baseBet: 2000, diff: 2.98,
              formula: '本档注额 = (累计亏损 ÷ 2.98) × 安全系数c → 取整',
              resetRule: '命中回基础档', raiseRule: '打偏按动态公式重算',
              levelCount: 7, effectiveLevels: eff(d7), medianMult: 3.5, meanMult: 4.474 },
            ladder: L7, ladderDetail: d7,
            multDist: [
              { mult: '×3.500', count: 255, pct: '68.2%', note: '主倍率' },
              { mult: '×3.686', count: 63, pct: '16.8%', note: '7千→25800 段' },
              { mult: '×3.682', count: 16, pct: '4.3%', note: '主倍率' },
              { mult: '×12.900', count: 12, pct: '3.2%', note: '跳档（连输两次合并）' },
              { mult: '×1.500', count: 5, pct: '1.3%', note: '试探性加码' },
              { mult: '×3.789', count: 4, pct: '1.1%', note: '—' },
              { mult: '其它', count: 19, pct: '5.1%', note: '1.163 ~ 62.016' }],
            evidence: { window: '8 天', roi: '+14.67%', net: '+2352 万 KK ≈ 1680 元',
              caution: '蒙特卡洛落在第 91.19 百分位，统计不显著；该账户真实收入来自承兑返点。',
              extra: '三位置独立：284/471 期（60%）注额不同，如 {A:2000, B:7000, C:95000}。' } }
        ],
        math: { breakevenFormula: 'm > n / (9.98 - n)' }
      } };
    });
  }
  if (path === '/tasks') {
    return { ok: true, data: Store.tasks.list() };
  }
  if (path === '/tasks/create') {
    var t = options.body;
    t.id = 'T' + String(Store.tasks._seq + 1).padStart(4, '0');
    Store.tasks._seq++;
    Store.tasks._list.unshift(t);
    return { ok: true, data: t };
  }
  if (path === '/tasks/toggle') {
    for (i = 0; i < Store.tasks._list.length; i++) {
      if (Store.tasks._list[i].id === options.body.id) {
        Store.tasks._list[i].enabled = !Store.tasks._list[i].enabled;
        return { ok: true, data: Store.tasks._list[i] };
      }
    }
    return { ok: false, error: '任务不存在' };
  }
  if (path === '/tasks/update') {
    return { ok: true, data: options.body };
  }
  if (path === '/stats') {
    return { ok: true, data: Store.stats.snapshot() };
  }
  if (path === '/strategies') {
    return { ok: true, data: { regular: false, chase: false, algorithm: false, dragon: false, miss: false } };
  }
  if (path === '/strategies/toggle') {
    return { ok: true, data: options.body };
  }
  if (path === '/betting/start') { return { ok: true, message: '引擎已启动（mock）' }; }
  if (path === '/betting/stop') { return { ok: true, message: '引擎已停止（mock）' }; }
  if (path === '/engine/log' || path === '/betting/stats') {
    return { ok: true, data: { running: false, today_profit: 331.5, today_bets: 46, total: 46, win_rate: 61.7, balance: 4820.5 } };
  }
  if (path === '/records') { return { ok: true, data: [] }; }
  return { ok: false, error: 'API_NOT_FOUND: ' + path };
}

/* ============================================================
   Store —— 前端状态与 mock 数据仓库
   ============================================================ */
window.Store = (function () {
  var user = {
    name: 'gansha666',
    password: 'jiuyaonb666',
    role: 'admin',
    balance: 4820.5,
  };

  var draw = (function () {
    if (window.__N28_MOCK_DRAW) return window.__N28_MOCK_DRAW;
    var seq = 3491230;
    var list = [];
    var day = Date.now();
    function genDraw (offset) {
      /* 加拿大28：3 个 0-9 的数字，和值范围 0-27 */
      var n = 3, sum = 0, i, nums = [];
      for (i = 0; i < n; i++) {
        var v = Math.floor(Math.random() * 10);
        nums.push(v); sum += v;
      }
      return {
        nbr: String(seq - offset),
        period: String(seq - offset),
        numbers: nums,
        sum: sum,
        tail: sum % 10,
        time: new Date(day - offset * CONFIG.drawIntervalMin * 60000).toISOString(),
      };
    }
    for (var o = 1; o <= 60; o++) list.push(genDraw(o));
    var nextAt = Date.now() + 60000 * (2 + Math.random() * 3);
    var api = {
      list: function () { return list; },
      current: function () { return list[0]; },
      nextAt: function () { return nextAt; },
    };
    try { window.__N28_MOCK_DRAW = api; } catch (e) {}
    return api;
  })();

  var tasks = (function () {
    var _seq = 2;
    var _list = [
      { id: 'T0001', name: '尾数追号 · 奇数策略', mode: '尾数', enabled: true,  budget: 200, unit: 20, period: '连续 5 期', runs: 34,  win: 21, profit: 640,   note: '追 3 / 7 尾，命中即停' },
      { id: 'T0002', name: '和值突破 · 连开检测', mode: '和值', enabled: false, budget: 500, unit: 50, period: '连续 3 期', runs: 12,  win: 5,  profit: -180,  note: '和值 ≥ 25 时启动' },
    ];
    return {
      get _list () { return _list; },
      get _seq () { return _seq; },
      set _seq (v) { _seq = v; },
      list: function () { return _list; },
    };
  })();


  var stats = (function () {
    function snapshot () {
      var all = tasks.list();
      return {
        balance: user.balance,
        todayProfit: 331.5,
        todayRuns: 46,
        winRate: 0.617,
        activeTasks: all.filter(function (t) { return t.enabled; }).length,
        totalTasks: all.length,
      };
    }
    return { snapshot: snapshot };
  })();

  return { user: user, draw: draw, tasks: tasks, stats: stats };
})();

/* ============================================================
   工具函数
   ============================================================ */
var U = {
  esc: function (s) {
    /* 【修复 NaN】String(NaN) === 'NaN'，会直接渲染成字面量 "NaN"
       显示在界面上（用户截图里就出现过）。数值类字段一旦因计算失败
       变成 NaN，用户看到的就是那个刺眼的 "NaN"。
       这里把 NaN 视同空值处理，避免脏数据泄漏到 UI。 */
    if (typeof s === 'number' && s !== s) return '';
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  },
  pad: function (n) { return String(n).padStart(2, '0'); },
  fixed: function (n) { return (n >= 0 ? '' : '-') + Math.abs(Number(n) || 0).toFixed(2); },
  pct: function (x) { return (Number(x) * 100).toFixed(1) + '%'; },
  /* 已经是 0-100 的百分数，直接加 %（后端 /api/stats 的 winRate 用这个） */
  pct100: function (x) {
    var v = Number(x);
    if (isNaN(v)) v = 0;
    return v.toFixed(1) + '%';
  },
  money: function (n) {
    var v = Number(n) || 0;
    return v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  },
  timeHM: function (iso) {
    var d = new Date(iso);
    return U.pad(d.getHours()) + ':' + U.pad(d.getMinutes());
  },
  hmFromMs: function (ms) {
    var s = Math.max(0, Math.ceil(ms / 1000));
    return U.pad(Math.floor(s / 60)) + ':' + U.pad(s % 60);
  },
  /* 秒级时间戳 → "MM-DD HH:mm"（用于期号缺失时的兜底显示） */
  timeShort: function (sec) {
    var n = Number(sec) || 0;
    if (!n) return '—';
    var d = new Date(n * 1000);
    if (isNaN(d.getTime())) return '—';
    return U.pad(d.getMonth() + 1) + '-' + U.pad(d.getDate()) + ' ' +
           U.pad(d.getHours()) + ':' + U.pad(d.getMinutes());
  },
};

/* 轻提示 toast（页面上有 #toast 元素即可） */
function toast (msg) {
  var el = document.getElementById('toast');
  if (el) {
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { el.classList.remove('show'); }, 2200);
  }
}