/* =========================================================================
 * admin.js —— 419FT 管理后台（仅管理员可见）
 *
 * 依赖：app.js 提供的 request() / el() / toast() / esc() / Auth / U
 * 挂载：index.html 在 app.js 之后加载本文件，并在导航里加 #/admin 入口。
 *
 * 功能：
 *   总览    —— 用户数 / 卡密数 / 引擎状态 / 服务器信息
 *   用户    —— 列表、搜索、封禁/解封、改密、会员、余额、删除、踢下线
 *   详情    —— 单用户账号信息 + 数据目录文件 + 文件内容查看
 *   卡密    —— 批量生成、列表筛选、停用、删除、导出、统计
 * ========================================================================= */
(function () {
  'use strict';

  var A = {
    view: 'overview',      // overview | users | user | cards
    curUser: null,         // 当前查看详情的用户名
    curFile: null,         // 当前查看的文件路径
    users: [], usersTotal: 0, usersPage: 1, usersKw: '',
    cards: [], cardsTotal: 0, cardsPage: 1,
    cardFilter: { kw: '', status: '', kind: '' },
    root: null,            // 当前渲染根节点（renderUser/loadUsers 等无参数函数要用）
    ov: null,
    busy: false,
  };

  function H() {
    var t = (window.Auth && Auth.get && Auth.get());
    return t ? { Authorization: 'Bearer ' + t } : {};
  }

  function toast_(m) {
    if (typeof window.toast === 'function') { window.toast(m); return; }
    alert(m);
  }

  /* 后端消息取用：mock.js 的 adapt() 返回 {ok, data, error, raw}，
     原始 code/msg 在 raw 里，不能直接读 res.msg。 */
  function msgOf(r, dflt) {
    if (!r) return dflt || '操作失败';
    if (r.raw && r.raw.msg) return r.raw.msg;
    if (r.error) return r.error;
    if (r.message) return r.message;
    return dflt || '操作失败';
  }
  function isOk(r) { return !!(r && r.ok); }

  // 后端 /api/admin/* 需要管理员 token；request() 会自动带
  function api(path, opt) {
    opt = opt || {};
    return window.request(path, opt);
  }

  function fmtSize(n) {
    n = Number(n) || 0;
    var u = ['B', 'KB', 'MB', 'GB'], i = 0;
    while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return (i === 0 ? n + ' B' : n.toFixed(1) + ' ' + u[i]);
  }

  function fmtTime(sec) {
    sec = Number(sec) || 0;
    if (!sec) return '—';
    var d = new Date(sec * 1000);
    function p(x) { return String(x).padStart(2, '0'); }
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) +
      ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }

  function el_(html) {
    if (typeof window.el === 'function') return window.el(html);
    var d = document.createElement('div');
    d.innerHTML = html;
    return d.firstElementChild;
  }

  /* ------------------------------------------------------------ 总览 */
  function renderOverview(root) {
    root.innerHTML = '<div class="card card-bd"><div class="muted">加载中…</div></div>';
    api('/admin/overview').then(function (res) {
      var d = (res && res.data) || {};
      A.ov = d;
      root.innerHTML =
        '<div class="card card-bd">' +
          '<div class="card-hd"><h3>系统总览</h3>' +
            '<span class="tag">' + esc_(d.server_time || '—') + '</span></div>' +
          '<div class="stat-grid">' +
            stat_('用户总数', d.users_total, '') +
            stat_('会员有效', d.users_vip_alive, 'ok') +
            stat_('已过期', d.users_expired, 'warn') +
            stat_('今日新增', d.users_new_today, '') +
            stat_('卡密总数', d.cards_total, '') +
            stat_('未用卡密', d.cards_unused, 'ok') +
            stat_('在线会话', d.sessions, '') +
            stat_('投注记录', d.records, '') +
          '</div>' +
        '</div>' +
        '<div class="card card-bd mt">' +
          '<div class="card-hd"><h3>运行状态</h3></div>' +
          '<div class="acct-rows">' +
            row_('引擎状态', d.engine_running
              ? '<span class="pill ok">运行中</span>'
              : '<span class="pill">已停止</span>') +
            row_('启动时间', d.engine_started_at ? fmtTime(d.engine_started_at) : '—') +
            row_('当前期号', d.current_issue ? esc_(d.current_issue.qishu || '—') : '—') +
            row_('运行时长', d.uptime ? Math.floor(d.uptime / 3600) + ' 小时 ' +
                 Math.floor((d.uptime % 3600) / 60) + ' 分' : '—') +
          '</div>' +
          '<div class="form-ft mt">' +
            '<button class="btn danger" id="ad-stop-engine">强制停止引擎</button>' +
            '<button class="btn" id="ad-clear-logs">清空系统日志</button>' +
          '</div>' +
        '</div>';

      var se = document.getElementById('ad-stop-engine');
      if (se) se.onclick = function () {
        if (!confirm('确定强制停止所有用户的引擎？')) return;
        api('/admin/engine/stop', { method: 'POST', body: {} }).then(function (r) {
          toast_(msgOf(r, '已停止'));
          renderOverview(root);
        });
      };
      var cl = document.getElementById('ad-clear-logs');
      if (cl) cl.onclick = function () {
        if (!confirm('确定清空系统日志？')) return;
        api('/admin/logs/clear', { method: 'POST', body: {} }).then(function (r) {
          toast_(msgOf(r, '已清空'));
        });
      };
    });
  }

  function stat_(label, val, cls) {
    return '<div class="stat-cell' + (cls ? ' ' + cls : '') + '">' +
      '<div class="stat-v">' + esc_(val == null ? '—' : val) + '</div>' +
      '<div class="stat-l">' + esc_(label) + '</div></div>';
  }

  function row_(label, valHtml) {
    return '<div class="ar"><span>' + esc_(label) + '</span><b>' + valHtml + '</b></div>';
  }

  function esc_(s) { return U.esc(s); }

  /* ------------------------------------------------------------ 用户列表 */
  function renderUsers(root) {
    root.innerHTML =
      '<div class="card card-bd">' +
        '<div class="card-hd"><h3>用户管理</h3>' +
          '<span class="tag" id="ad-u-total">—</span></div>' +
        '<div class="form-grid">' +
          '<label class="fg"><span>搜索</span>' +
            '<input type="text" id="ad-u-kw" placeholder="用户名关键字" value="' +
            esc_(A.usersKw) + '"></label>' +
        '</div>' +
        '<div class="form-ft mt">' +
          '<button class="btn primary" id="ad-u-go">搜索</button>' +
          '<button class="btn" id="ad-u-new">新建用户</button>' +
        '</div>' +
      '</div>' +
      '<div class="card list-card mt" id="ad-u-box">' +
        '<div class="empty">加载中…</div></div>';

    document.getElementById('ad-u-go').onclick = function () {
      A.usersKw = document.getElementById('ad-u-kw').value.trim();
      A.usersPage = 1;
      loadUsers();
    };
    document.getElementById('ad-u-kw').onkeydown = function (e) {
      if (e.key === 'Enter') document.getElementById('ad-u-go').click();
    };
    document.getElementById('ad-u-new').onclick = function () { openUserForm(null); };
    loadUsers();
  }

  function loadUsers() {
    var box = document.getElementById('ad-u-box');
    if (!box) return;
    box.innerHTML = '<div class="empty">加载中…</div>';
    var q = '?page=' + A.usersPage + '&size=50' +
      (A.usersKw ? '&kw=' + encodeURIComponent(A.usersKw) : '');
    api('/admin/users' + q).then(function (res) {
      var d = (res && res.data) || {};
      A.users = d.list || [];
      A.usersTotal = d.total || 0;
      var tl = document.getElementById('ad-u-total');
      if (tl) tl.textContent = '共 ' + A.usersTotal + ' 个';

      if (!A.users.length) {
        box.innerHTML = '<div class="empty">没有匹配的用户</div>';
        return;
      }
      var rows = A.users.map(function (u) {
        var badges = '';
        if (u.is_admin) badges += '<span class="pill">管理员</span> ';
        if (u.banned) badges += '<span class="pill bad">已封禁</span> ';
        if (u.online) badges += '<span class="pill ok">在线</span> ';
        if (!u.vip_alive) badges += '<span class="pill warn">已过期</span>';
        return '<tr>' +
          '<td><b>' + esc_(u.username) + '</b><div class="muted sm">' +
            esc_(u.created_text || '') + '</div></td>' +
          '<td>' + badges + '</td>' +
          '<td class="num">' + esc_(u.vip_expire || '—') + '</td>' +
          '<td class="num">' + U.money(u.balance) + '</td>' +
          '<td class="num muted">' + esc_(u.invite_by || '—') + '</td>' +
          '<td class="act">' +
            '<button class="btn xs" data-a="detail" data-u="' + esc_(u.username) + '">详情</button>' +
            '<button class="btn xs" data-a="edit" data-u="' + esc_(u.username) + '">编辑</button>' +
            (u.username === 'admin' ? '' :
              '<button class="btn xs' + (u.banned ? '' : ' danger') + '" data-a="ban" data-u="' +
              esc_(u.username) + '" data-b="' + (u.banned ? '0' : '1') + '">' +
              (u.banned ? '解封' : '封禁') + '</button>') +
            (u.username === 'admin' ? '' :
              '<button class="btn xs danger" data-a="del" data-u="' + esc_(u.username) + '">删除</button>') +
          '</td></tr>';
      }).join('');

      box.innerHTML =
        '<div class="card-hd"><h3>用户列表</h3>' +
          '<span class="tag">第 ' + A.usersPage + ' 页</span></div>' +
        '<div class="table-wrap"><table class="table"><thead><tr>' +
          '<th>用户名</th><th>状态</th><th>会员到期</th><th>余额</th>' +
          '<th>邀请人</th><th>操作</th></tr></thead><tbody>' +
          rows + '</tbody></table></div>' +
        pager_('ad-u', A.usersPage, A.usersTotal, 50);

      box.onclick = function (e) {
        var b = e.target.closest ? e.target.closest('button[data-a]') : null;
        if (!b) return;
        var a = b.getAttribute('data-a'), u = b.getAttribute('data-u');
        if (a === 'detail') { A.view = 'user'; A.curUser = u; A.curFile = null; render(A.root); return; }
        if (a === 'edit') { openUserForm(u); return; }
        if (a === 'ban') { doBan(u, b.getAttribute('data-b') === '1'); return; }
        if (a === 'del') { doDel(u); return; }
      };
      var pg = document.getElementById('ad-u-page');
      if (pg) pg.onclick = function (e) {
        var b = e.target.closest ? e.target.closest('button[data-p]') : null;
        if (!b) return;
        A.usersPage = parseInt(b.getAttribute('data-p'), 10) || 1;
        loadUsers();
      };
    });
  }

  function pager_(id, page, total, size) {
    var pages = Math.max(1, Math.ceil(total / size));
    if (pages <= 1) return '';
    return '<div class="pager" id="' + id + '-page">' +
      '<button class="btn xs" data-p="' + Math.max(1, page - 1) + '">上一页</button>' +
      '<span class="muted">' + page + ' / ' + pages + '</span>' +
      '<button class="btn xs" data-p="' + Math.min(pages, page + 1) + '">下一页</button>' +
      '</div>';
  }

  function doBan(u, ban) {
    var reason = '';
    if (ban) {
      reason = prompt('封禁 ' + u + ' 的原因（可留空）：', '') || '';
    } else if (!confirm('确定解封 ' + u + '？')) { return; }
    api('/admin/user/ban', { method: 'POST', body: { username: u, ban: ban, reason: reason } })
      .then(function (r) {
        toast_(msgOf(r, '完成'));
        loadUsers();
      });
  }

  function doDel(u) {
    if (!confirm('确定删除用户 ' + u + '？此操作不可恢复（账号与登录状态一并清除）。')) return;
    api('/admin/user/del', { method: 'POST', body: { username: u } }).then(function (r) {
      toast_(msgOf(r, '已删除'));
      loadUsers();
    });
  }

  function openUserForm(name) {
    var isNew = !name;
    var u = null;
    if (!isNew) {
      for (var i = 0; i < A.users.length; i++) {
        if (A.users[i].username === name) { u = A.users[i]; break; }
      }
    }
    var mask = el_('<div class="modal-mask"><div class="modal">' +
      '<div class="modal-hd"><h3>' + (isNew ? '新建用户' : '编辑 ' + esc_(name)) + '</h3>' +
        '<button class="modal-x">×</button></div>' +
      '<div class="modal-bd">' +
        '<div class="form-grid">' +
          '<label class="fg"><span>用户名</span><input type="text" id="au-name" value="' +
            esc_(isNew ? '' : name) + '" ' + (isNew ? '' : 'disabled') + '></label>' +
          '<label class="fg"><span>' + (isNew ? '密码（至少 6 位）' : '新密码（留空不改）') + '</span>' +
            '<input type="password" id="au-pwd" placeholder="••••••"></label>' +
          '<label class="fg"><span>会员到期（YYYY-MM-DD）</span><input type="text" id="au-vip" value="' +
            esc_((u && u.vip_expire) || '') + '" placeholder="2027-12-31"></label>' +
        '</div>' +
        '<label class="chk"><input type="checkbox" id="au-adm"' +
          ((u && u.is_admin) ? ' checked' : '') + '><span>设为管理员</span></label>' +
      '</div>' +
      '<div class="modal-ft">' +
        '<button class="btn modal-cancel">取消</button>' +
        '<button class="btn primary" id="au-save">保存</button>' +
      '</div></div></div>');
    document.body.appendChild(mask);

    function close() { if (mask.parentNode) mask.parentNode.removeChild(mask); }
    mask.querySelector('.modal-x').onclick = close;
    mask.querySelector('.modal-cancel').onclick = close;
    mask.querySelector('#au-save').onclick = function () {
      var body = {
        username: document.getElementById('au-name').value.trim(),
        password: document.getElementById('au-pwd').value,
        vip_expire: document.getElementById('au-vip').value.trim(),
        is_admin: document.getElementById('au-adm').checked,
      };
      if (!body.username) { toast_('请输入用户名'); return; }
      api('/admin/user/save', { method: 'POST', body: body }).then(function (r) {
        if (isOk(r)) { close(); toast_(msgOf(r, '已保存')); loadUsers(); }
        else toast_(msgOf(r, '保存失败'));
      });
    };
  }

  /* ------------------------------------------------------------ 用户详情 */
  function renderUser(root) {
    var u = A.curUser;
    root.innerHTML = '<div class="card card-bd"><div class="muted">加载中…</div></div>';
    api('/admin/user/detail?user=' + encodeURIComponent(u)).then(function (res) {
      var d = (res && res.data) || {};
      if (!res || !res.ok) {
        root.innerHTML = '<div class="card card-bd"><div class="empty">' +
          esc_(res.msg || '加载失败') + '</div></div>';
        return;
      }
      var b = d.brief || {};
      var files = (d.files || []).map(function (f) {
        return '<tr><td><a href="javascript:;" class="ad-file-link" data-f="' +
            esc_(f.name) + '">' + esc_(f.name) + '</a></td>' +
          '<td class="num">' + esc_(f.size_text) + '</td>' +
          '<td class="num muted">' + esc_(f.mtime_text) + '</td></tr>';
      }).join('');

      root.innerHTML =
        '<div class="card card-bd">' +
          '<div class="card-hd"><button class="btn xs" id="ad-back">← 返回列表</button>' +
            '<h3>' + esc_(d.username) + '</h3>' +
            (d.banned ? '<span class="pill bad">已封禁</span>'
                      : (d.is_admin ? '<span class="pill">管理员</span>' : '')) +
          '</div>' +
          '<div class="acct-rows">' +
            row_('会员到期', esc_(d.vip_expire || '—')) +
            row_('余额', U.money(d.balance)) +
            row_('注册时间', fmtTime(d.created_at)) +
            row_('最后登录', d.last_login ? fmtTime(d.last_login) : '—') +
            row_('登录次数', d.login_count || 0) +
            row_('邀请码', esc_(d.invite_code || '—')) +
            row_('邀请人', esc_(d.invite_by || '—')) +
            row_('封禁原因', esc_(d.ban_reason || '—')) +
            row_('TG 已绑定', b.tg_bound ? '<span class="pill ok">是</span>' : '<span class="pill">否</span>') +
            row_('引擎状态', b.engine_running
              ? '<span class="pill ok">运行中</span>' : '<span class="pill">已停止</span>') +
            row_('投注记录', (b.records == null ? '—' : b.records + ' 条')) +
            row_('余额快照', (b.balance == null ? '—' : U.money(b.balance))) +
          '</div>' +
          '<div class="form-ft mt">' +
            '<button class="btn" id="ad-ud-vip">调整会员</button>' +
            '<button class="btn" id="ad-ud-bal">调整余额</button>' +
            '<button class="btn" id="ad-ud-kick">踢下线</button>' +
            '<button class="btn' + (d.banned ? '' : ' danger') + '" id="ad-ud-ban">' +
              (d.banned ? '解封' : '封禁') + '</button>' +
          '</div>' +
        '</div>' +
        '<div class="card list-card mt">' +
          '<div class="card-hd"><h3>数据目录</h3>' +
            '<span class="tag">' + esc_(d.files_total) + ' 个文件 · ' +
            esc_(d.files_size_text) + '</span></div>' +
          '<div class="hint mono">' + esc_(d.data_dir) + '</div>' +
          (d.data_exists
            ? '<div class="table-wrap" style="max-height:320px;overflow-y:auto"><table class="table">' +
              '<thead><tr><th>文件名</th><th>大小</th><th>修改时间</th></tr></thead><tbody>' +
              files + '</tbody></table></div>'
            : '<div class="empty">该用户还没有数据目录</div>') +
        '</div>' +
        '<div class="card card-bd mt">' +
          '<div class="card-hd"><h3>登录日志</h3><span class="tag">最近 20 条</span></div>' +
          ((d.login_logs || []).length
            ? '<div class="table-wrap" style="max-height:260px;overflow-y:auto"><table class="table">' +
              '<thead><tr><th>时间</th><th>IP</th><th>设备</th></tr></thead><tbody>' +
              (d.login_logs || []).map(function (r) {
                return '<tr><td class="num muted">' + fmtTime(r.ts) + '</td>' +
                  '<td class="num">' + esc_(r.ip || '—') + '</td>' +
                  '<td class="muted sm">' + esc_(r.ua || '—') + '</td></tr>';
              }).join('') + '</tbody></table></div>'
            : '<div class="empty">暂无登录记录</div>') +
        '</div>' +
        '<div class="card card-bd mt" id="ad-file-box" style="display:none"></div>';

      document.getElementById('ad-back').onclick = function () {
        A.view = 'users'; A.curUser = null; render(root);
      };
      document.getElementById('ad-ud-ban').onclick = function () {
        doBan(d.username, !d.banned);
        setTimeout(function () { renderUser(root); }, 600);
      };
      document.getElementById('ad-ud-kick').onclick = function () {
        api('/admin/user/kick', { method: 'POST', body: { username: d.username } })
          .then(function (r) { toast_(msgOf(r, '已踢下线')); });
      };
      document.getElementById('ad-ud-vip').onclick = function () {
        var days = prompt('会员增加天数（负数=减少，如 30 / -7）：', '30');
        if (days === null) return;
        api('/admin/user/vip', { method: 'POST',
          body: { username: d.username, days: parseInt(days, 10) || 0 } })
          .then(function (r) { toast_(msgOf(r, '已更新')); renderUser(root); });
      };
      document.getElementById('ad-ud-bal').onclick = function () {
        var v = prompt('设置余额为：', String(d.balance || 0));
        if (v === null) return;
        api('/admin/user/balance', { method: 'POST',
          body: { username: d.username, set: parseFloat(v) || 0 } })
          .then(function (r) { toast_(msgOf(r, '已更新')); renderUser(root); });
      };

      root.onclick = function (e) {
        var a = e.target.closest ? e.target.closest('.ad-file-link') : null;
        if (!a) return;
        openFile(root, a.getAttribute('data-f'));
      };
    });
  }

  function openFile(root, name) {
    var box = document.getElementById('ad-file-box');
    if (!box) return;
    A.curFile = name;
    box.style.display = '';
    box.innerHTML = '<div class="card-hd"><h3>' + esc_(name) + '</h3>' +
      '<button class="btn xs" id="ad-f-close">关闭</button></div>' +
      '<div class="empty">加载中…</div>';
    document.getElementById('ad-f-close').onclick = function () {
      box.style.display = 'none';
      box.innerHTML = '';
    };
    api('/admin/file?user=' + encodeURIComponent(A.curUser) +
        '&path=' + encodeURIComponent(name)).then(function (res) {
      var d = (res && res.data) || {};
      var txt = d.text == null ? '（空）' : d.text;
      var pretty = txt;
      if (/\.json$/i.test(name)) {
        try { pretty = JSON.stringify(JSON.parse(txt), null, 2); } catch (e) { pretty = txt; }
      }
      box.innerHTML = '<div class="card-hd"><h3>' + esc_(name) + '</h3>' +
        '<span class="tag">' + esc_(d.size_text || '') +
        (d.truncated ? ' · 已截断' : '') + '</span>' +
        '<button class="btn xs" id="ad-f-close">关闭</button></div>' +
        '<div class="hint mono">' + esc_(d.mtime_text || '') + '</div>' +
        '<pre class="ad-code">' + esc_(pretty) + '</pre>';
      document.getElementById('ad-f-close').onclick = function () {
        box.style.display = 'none';
        box.innerHTML = '';
      };
    });
  }

  /* ------------------------------------------------------------ 卡密 */
  function renderCards(root) {
    root.innerHTML =
      '<div class="card card-bd">' +
        '<div class="card-hd"><h3>生成卡密</h3></div>' +
        '<div class="form-grid">' +
          '<label class="fg"><span>类型</span><select id="ad-c-kind">' +
            '<option value="vip">会员卡（按天）</option>' +
            '<option value="balance">余额卡（按金额）</option>' +
            '<option value="trial">试用卡（一次性）</option>' +
          '</select></label>' +
          '<label class="fg"><span>天数（会员/试用）</span>' +
            '<input type="text" id="ad-c-days" inputmode="numeric" value="30"></label>' +
          '<label class="fg"><span>金额（余额卡）</span>' +
            '<input type="text" id="ad-c-amt" inputmode="decimal" value="100"></label>' +
          '<label class="fg"><span>数量（最多 500）</span>' +
            '<input type="text" id="ad-c-count" inputmode="numeric" value="10"></label>' +
          '<label class="fg"><span>备注（可选）</span>' +
            '<input type="text" id="ad-c-memo" placeholder="如：首月推广"></label>' +
        '</div>' +
        '<div class="form-ft mt">' +
          '<button class="btn primary" id="ad-c-gen">批量生成</button>' +
          '<button class="btn" id="ad-c-exp">导出未使用</button>' +
        '</div>' +
        '<div id="ad-c-result" class="mt"></div>' +
      '</div>' +
      '<div class="card card-bd mt">' +
        '<div class="card-hd"><h3>卡密统计</h3></div>' +
        '<div class="stat-grid" id="ad-c-stats"><div class="muted">加载中…</div></div>' +
      '</div>' +
      '<div class="card list-card mt">' +
        '<div class="card-hd"><h3>卡密列表</h3><span class="tag" id="ad-c-total">—</span></div>' +
        '<div class="form-grid three">' +
          '<label class="fg"><span>搜索</span><input type="text" id="ad-c-kw" placeholder="卡密/使用者/批次"></label>' +
          '<label class="fg"><span>状态</span><select id="ad-c-st">' +
            '<option value="">全部</option><option value="unused">未使用</option>' +
            '<option value="used">已使用</option><option value="disabled">已停用</option>' +
          '</select></label>' +
          '<label class="fg"><span>类型</span><select id="ad-c-kt">' +
            '<option value="">全部</option><option value="vip">会员卡</option>' +
            '<option value="balance">余额卡</option><option value="trial">试用卡</option>' +
          '</select></label>' +
        '</div>' +
        '<div class="form-ft mt"><button class="btn" id="ad-c-find">筛选</button></div>' +
      '</div>' +
      '<div class="card list-card mt" id="ad-c-box"><div class="empty">加载中…</div></div>';

    document.getElementById('ad-c-gen').onclick = function () {
      var kind = document.getElementById('ad-c-kind').value;
      var body = {
        kind: kind,
        count: parseInt(document.getElementById('ad-c-count').value, 10) || 1,
        memo: document.getElementById('ad-c-memo').value.trim(),
      };
      if (kind === 'balance') body.amount = parseFloat(document.getElementById('ad-c-amt').value) || 0;
      else body.days = parseInt(document.getElementById('ad-c-days').value, 10) || 0;
      api('/admin/card/create', { method: 'POST', body: body }).then(function (r) {
        if (!isOk(r)) { toast_(msgOf(r, '生成失败')); return; }
        var codes = (r.data && r.data.codes) || [];
        document.getElementById('ad-c-result').innerHTML =
          '<div class="hint">已生成 ' + codes.length + ' 张（批次 ' +
            esc_(r.data.batch) + '）。<b>明文只显示这一次，请立刻复制保存。</b></div>' +
          '<button class="btn xs" id="ad-c-copy">复制全部</button>' +
          '<pre class="ad-code" id="ad-c-codes">' + esc_(codes.join('\n')) + '</pre>';
        var cp = document.getElementById('ad-c-copy');
        if (cp) cp.onclick = function () {
          var t = document.getElementById('ad-c-codes').textContent;
          if (navigator.clipboard) {
            navigator.clipboard.writeText(t).then(function () { toast_('已复制'); },
              function () { toast_('复制失败，请手动选择'); });
          } else { toast_('请手动选择复制'); }
        };
        toast_('已生成 ' + codes.length + ' 张');
        loadCardStats();
        loadCards();
      });
    };

    document.getElementById('ad-c-exp').onclick = function () {
      api('/admin/card/export?status=unused').then(function (r) {
        if (!isOk(r)) { toast_(msgOf(r, '导出失败')); return; }
        var d = r.data || {};
        document.getElementById('ad-c-result').innerHTML =
          '<div class="hint">未使用卡密 ' + d.count + ' 张</div>' +
          '<pre class="ad-code">' + esc_(d.text || '（无）') + '</pre>';
      });
    };

    document.getElementById('ad-c-find').onclick = function () {
      A.cardFilter.kw = document.getElementById('ad-c-kw').value.trim();
      A.cardFilter.status = document.getElementById('ad-c-st').value;
      A.cardFilter.kind = document.getElementById('ad-c-kt').value;
      A.cardsPage = 1;
      loadCards();
    };

    loadCardStats();
    loadCards();
  }

  function loadCardStats() {
    var box = document.getElementById('ad-c-stats');
    if (!box) return;
    api('/admin/card/stats').then(function (res) {
      var d = (res && res.data) || {};
      var bk = d.by_kind || {};
      box.innerHTML =
        stat_('总数', d.total) + stat_('未使用', d.unused, 'ok') +
        stat_('已使用', d.used, '') + stat_('已停用', d.disabled, 'warn') +
        stat_('会员卡', bk.vip || 0) + stat_('余额卡', bk.balance || 0) +
        stat_('试用卡', bk.trial || 0);
    });
  }

  function loadCards() {
    var box = document.getElementById('ad-c-box');
    if (!box) return;
    box.innerHTML = '<div class="empty">加载中…</div>';
    var f = A.cardFilter;
    var q = '?page=' + A.cardsPage + '&size=50' +
      (f.kw ? '&kw=' + encodeURIComponent(f.kw) : '') +
      (f.status ? '&status=' + f.status : '') +
      (f.kind ? '&kind=' + f.kind : '');
    api('/admin/card/list' + q).then(function (res) {
      var d = (res && res.data) || {};
      A.cards = d.list || [];
      A.cardsTotal = d.total || 0;
      var tl = document.getElementById('ad-c-total');
      if (tl) tl.textContent = '共 ' + A.cardsTotal + ' 张';
      if (!A.cards.length) {
        box.innerHTML = '<div class="empty">没有匹配的卡密</div>';
        return;
      }
      var rows = A.cards.map(function (x) {
        var stCls = x.status === 'unused' ? 'ok' : (x.status === 'disabled' ? 'warn' : '');
        var val = x.kind === 'balance' ? (U.money(x.amount) + ' 元') : (x.days + ' 天');
        return '<tr>' +
          '<td class="mono sm">' + esc_(x.code) + '</td>' +
          '<td>' + esc_(x.kind_label) + '</td>' +
          '<td class="num">' + esc_(val) + '</td>' +
          '<td><span class="pill ' + stCls + '">' + esc_(x.status_label) + '</span></td>' +
          '<td class="num">' + esc_(x.used_by || '—') + '<div class="muted sm">' +
            (x.used_at ? fmtTime(x.used_at) : '') + '</div></td>' +
          '<td class="num muted sm">' + esc_(x.batch || '—') + '</td>' +
          '<td class="act">' +
            '<button class="btn xs" data-ca="' + (x.status === 'disabled' ? 'enable' : 'disable') +
              '" data-c="' + esc_(x.code) + '">' +
              (x.status === 'disabled' ? '启用' : '停用') + '</button>' +
            '<button class="btn xs danger" data-ca="del" data-c="' + esc_(x.code) + '">删除</button>' +
          '</td></tr>';
      }).join('');

      box.innerHTML =
        '<div class="card-hd"><h3>卡密明细</h3><span class="tag">第 ' + A.cardsPage + ' 页</span></div>' +
        '<div class="table-wrap"><table class="table"><thead><tr>' +
          '<th>卡密</th><th>类型</th><th>面值</th><th>状态</th><th>使用者</th>' +
          '<th>批次</th><th>操作</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
        pager_('ad-c', A.cardsPage, A.cardsTotal, 50);

      box.onclick = function (e) {
        var b = e.target.closest ? e.target.closest('button[data-ca]') : null;
        if (!b) return;
        var a = b.getAttribute('data-ca'), code = b.getAttribute('data-c');
        if (a === 'del') {
          if (!confirm('删除卡密 ' + code + '？')) return;
          api('/admin/card/del', { method: 'POST', body: { code: code } }).then(function (r) {
            toast_(msgOf(r, '已删除')); loadCards(); loadCardStats();
          });
        } else {
          var disable = (a === 'disable');
          api('/admin/card/disable', { method: 'POST',
            body: { code: code, disabled: disable } }).then(function (r) {
            toast_(msgOf(r, '已更新')); loadCards(); loadCardStats();
          });
        }
      };
      var pg = document.getElementById('ad-c-page');
      if (pg) pg.onclick = function (e) {
        var b = e.target.closest ? e.target.closest('button[data-p]') : null;
        if (!b) return;
        A.cardsPage = parseInt(b.getAttribute('data-p'), 10) || 1;
        loadCards();
      };
    });
  }

  /* ------------------------------------------------------------ 入口 */
  function render(root) {
    A.root = root;                      // 供无参函数（loadUsers 等）回调时重渲染
    root.innerHTML =
      '<div class="card card-bd">' +
        '<div class="card-hd"><h3>管理后台</h3>' +
          '<span class="tag">仅管理员可见</span></div>' +
        '<div class="seg" id="ad-tabs">' +
          tabBtn_('overview', '总览') +
          tabBtn_('users', '用户') +
          tabBtn_('cards', '卡密') +
        '</div>' +
      '</div>' +
      '<div id="ad-body" class="mt"></div>';
    document.getElementById('ad-tabs').onclick = function (e) {
      var b = e.target.closest ? e.target.closest('button[data-v]') : null;
      if (!b) return;
      A.view = b.getAttribute('data-v');
      if (A.view !== 'user') { A.curUser = null; A.curFile = null; }
      render(root);
    };
    refreshTabs_();
    var body = document.getElementById('ad-body');
    if (A.view === 'overview') renderOverview(body);
    else if (A.view === 'users') renderUsers(body);
    else if (A.view === 'user') renderUser(body);
    else renderCards(body);
    function refreshTabs_() {
      var cur = (A.view === 'user') ? 'users' : A.view;
      document.querySelectorAll('#ad-tabs button[data-v]').forEach(function (b) {
        b.classList.toggle('on', b.getAttribute('data-v') === cur);
      });
    }
  }

  function tabBtn_(v, label) {
    return '<button data-v="' + v + (v === A.view ? '" class="on">' : '">') + esc_(label) + '</button>';
  }

  /* 暴露给 app.js：ROUTES 里注册 admin -> Admin.render */
  window.Admin = { render: render };
})();