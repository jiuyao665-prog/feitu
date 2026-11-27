/* mk93 端到端验证：jsdom 加载真实页面 + 真实后端 8899（在 Ubuntu 环境跑） */
const { JSDOM } = require('/tmp/mk93t/node_modules/jsdom');
const BASE = 'http://127.0.0.1:8899';
const results = [];
const errs = [];
const log = (n, ok, extra) => { results.push([n, !!ok, extra || '']); };

function click(w, el) {
  el.dispatchEvent(new w.MouseEvent('click', { bubbles: true, cancelable: true }));
}
const wait = (ms) => new Promise(r => setTimeout(r, ms));

(async () => {
  const dom = await JSDOM.fromURL(BASE + '/', {
    runScripts: 'dangerously',
    resources: 'usable',
    pretendToBeVisual: true,
    beforeParse(w) {
      w.fetch = (u, o) => global.fetch(new URL(u, BASE).toString(), o);
      w.addEventListener('error', e => errs.push('ERR: ' + (e.message || e.error)));
    }
  });
  const w = dom.window;
  await new Promise(r => w.addEventListener('load', r));
  await wait(800);

  const q = (s) => w.document.querySelector(s);
  const has = (s) => !!w.document.querySelector(s);

  /* ---------- 1. 未登录 → 登录门 ---------- */
  log('01 未登录渲染登录页(.auth-wrap)', has('.auth-wrap'));
  log('02 登录页隐藏 navbar/tabbar/ticker',
    q('#navbar') && q('#navbar').style.display === 'none' &&
    q('#tabbar') && q('#tabbar').style.display === 'none');
  log('03 未登录无本地 token', !w.localStorage.getItem('tgauto-auth'));
  log('04 登录表单元素存在(#afUser/#afPwd/.auth-submit)',
    has('#afUser') && has('#afPwd') && has('.auth-submit'));
  log('05 登录/注册 tab 存在(2 个)', w.document.querySelectorAll('.auth-tab').length === 2);

  /* ---------- 2. 错误密码不得放行 ---------- */
  q('#afUser').value = 'admin';
  q('#afPwd').value = 'definitely-wrong';
  click(w, q('.auth-submit'));
  await wait(1200);
  log('06 错误密码未登录(无 token)', !w.localStorage.getItem('tgauto-auth'));
  log('07 错误密码仍停在登录页', has('.auth-wrap'));

  /* ---------- 3. 正确密码 → 放行 ---------- */
  q('#afUser').value = 'admin';
  q('#afPwd').value = 'admin123';
  click(w, q('.auth-submit'));
  await wait(1600);
  const raw = w.localStorage.getItem('tgauto-auth') || '';
  let tok = '';
  try { tok = (JSON.parse(raw) || {}).token || ''; } catch (e) {}
  log('08 正确密码登录成功并落 token', !!tok, tok ? tok.slice(0, 10) + '...' : '');
  log('09 登录后离开登录页', !has('.auth-wrap'));
  log('10 登录后恢复 navbar/tabbar 显示',
    q('#navbar') && q('#navbar').style.display === '' &&
    q('#tabbar') && q('#tabbar').style.display === '');
  log('11 管理员可见「管理后台」入口(#btnAdmin)',
    q('#btnAdmin') && q('#btnAdmin').style.display === '',
    q('#btnAdmin') ? 'display="' + q('#btnAdmin').style.display + '"' : 'missing');

  /* ---------- 4. 非管理员被挡 ---------- */
  const saved = w.localStorage.getItem('tgauto-auth');
  try {
    const o = JSON.parse(saved); o.user = { username: 'tester01', is_admin: false };
    w.localStorage.setItem('tgauto-auth', JSON.stringify(o));
  } catch (e) {}
  w.authLoad();
  w.__mk93Render('admin');
  await wait(500);
  log('12 非管理员访问 admin 被重定向', !has('#admBody'));
  if (saved) w.localStorage.setItem('tgauto-auth', saved);
  w.authLoad();

  /* ---------- 5. 管理员后台各 tab ---------- */
  w.__mk93Render('admin');
  await wait(2000);
  log('13 概览 tab 渲染统计卡(.adm-stat)', w.document.querySelectorAll('.adm-stat').length > 0,
    'count=' + w.document.querySelectorAll('.adm-stat').length);

  const tabUsers = w.document.querySelector('[data-adm-tab="users"]');
  if (tabUsers) { click(w, tabUsers); await wait(1800); }
  log('14 用户 tab 渲染用户列表(.adm-item)', w.document.querySelectorAll('.adm-item').length > 0,
    'count=' + w.document.querySelectorAll('.adm-item').length);

  const tabCards = w.document.querySelector('[data-adm-tab="cards"]');
  if (tabCards) { click(w, tabCards); await wait(1800); }
  const bodyTxt1 = q('#admBody') ? q('#admBody').textContent : '';
  log('15 卡密 tab 有内容且未被 401 踢出', !!bodyTxt1 && !/登录已过期/.test(bodyTxt1));

  const tabLogs = w.document.querySelector('[data-adm-tab="logs"]');
  if (tabLogs) { click(w, tabLogs); await wait(1800); }
  const bodyTxt2 = q('#admBody') ? q('#admBody').textContent : '正在加载';
  log('16 日志 tab 有内容', !/^正在加载/.test(bodyTxt2.trim()));

  /* ---------- 6. 退出登录 → 回到登录门 ---------- */
  w.MK93.logout();
  await wait(700);
  log('17 退出登录后清 token', !w.localStorage.getItem('tgauto-auth'));
  log('18 退出后回到登录页', has('.auth-wrap'));
  log('19 退出后再次隐藏导航', q('#navbar') && q('#navbar').style.display === 'none');

  /* ---------- 7. 未登录直接跳业务页被拦 ---------- */
  w.__mk93Render('engine');
  await wait(400);
  log('20 未登录直访引擎页被拦回登录', has('.auth-wrap'));

  console.log('\n=== mk93 端到端结果 ===');
  let pass = 0;
  results.forEach(r => { if (r[1]) pass++; console.log((r[1] ? 'PASS ' : 'FAIL ') + r[0] + (r[2] ? '  [' + r[2] + ']' : '')); });
  console.log('---- ' + pass + '/' + results.length + ' 通过 ----');
  if (errs.length) { console.log('页面 JS 错误(' + errs.length + '):'); errs.slice(0, 8).forEach(e => console.log('  ' + e)); }
  else { console.log('页面 JS 错误: 0'); }
  process.exit(0);
})().catch(e => { console.log('FATAL ' + e.stack); process.exit(1); });