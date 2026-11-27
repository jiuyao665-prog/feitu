/* mk94 端到端：注册必须邮箱 + 邮箱登录（jsdom 真实页面 + 真实后端） */
const { JSDOM } = require('/tmp/mk93t/node_modules/jsdom');
const BASE = 'http://127.0.0.1:8899';
const results = [];
const errs = [];
const log = (n, ok, extra) => results.push([n, !!ok, extra || '']);
const wait = (ms) => new Promise(r => setTimeout(r, ms));
const U = 'm94js' + Date.now().toString().slice(-6);
const MAIL = U + '@Example.COM';

(async () => {
  const dom = await JSDOM.fromURL(BASE + '/', {
    runScripts: 'dangerously', resources: 'usable', pretendToBeVisual: true,
    beforeParse(w) {
      w.fetch = (u, o) => global.fetch(new URL(u, BASE).toString(), o);
      w.addEventListener('error', e => errs.push('ERR: ' + (e.message || e.error)));
    }
  });
  const w = dom.window;
  await new Promise(r => w.addEventListener('load', r));
  await wait(800);
  const q = (s) => w.document.querySelector(s);
  const tok = () => { try { return (JSON.parse(w.localStorage.getItem('tgauto-auth') || '{}') || {}).token || ''; } catch (e) { return ''; } };
  const click = (el) => el.dispatchEvent(new w.MouseEvent('click', { bubbles: true, cancelable: true }));
  const setV = (id, v) => { const e = q('#' + id); if (e) e.value = v; };

  /* 切到注册 tab */
  click(q('[data-auth-tab="reg"]'));
  await wait(500);
  log('01 注册表单含邮箱字段(#afEmail)', !!q('#afEmail'));
  log('02 注册表单含确认密码(#afPwd2)', !!q('#afPwd2'));
  log('03 注册表单必填星标(.auth-req) 存在', w.document.querySelectorAll('.auth-req').length >= 3,
    'count=' + w.document.querySelectorAll('.auth-req').length);

  /* 场景1：不填邮箱 */
  setV('afUser', U); setV('afPwd', 'abc123456'); setV('afPwd2', 'abc123456');
  click(q('.auth-submit'));
  await wait(1000);
  log('04 缺邮箱被前端拦截(无 token)', !tok());
  log('05 缺邮箱仍停在注册页', !!q('.auth-wrap') && !!q('#afEmail'));

  /* 场景2：邮箱格式错 */
  setV('afEmail', 'bad@');
  click(q('.auth-submit'));
  await wait(1000);
  log('06 邮箱格式错被前端拦截(无 token)', !tok());

  /* 场景3：两次密码不一致 */
  setV('afEmail', MAIL); setV('afPwd2', 'different999');
  click(q('.auth-submit'));
  await wait(1000);
  log('07 两次密码不一致被拦截(无 token)', !tok());

  /* 场景4：正确注册 */
  setV('afEmail', MAIL); setV('afPwd', 'abc123456'); setV('afPwd2', 'abc123456');
  click(q('.auth-submit'));
  await wait(2000);
  log('08 正确填写注册成功(有 token)', !!tok());
  let uinfo = {};
  try { uinfo = JSON.parse(w.localStorage.getItem('tgauto-auth') || '{}').user || {}; } catch (e) {}
  log('09 注册返回用户带邮箱', (uinfo.email || '').toLowerCase() === MAIL.toLowerCase(),
    uinfo.email || '(空)');
  log('10 注册后进入首页(离开登录页)', !q('.auth-wrap'));

  /* 场景5：用邮箱登录（先确保登录 tab 激活） */
  w.authClear();
  /* 重置本地登录态 */
  w.__mk93Render('login');
  /* 登录页默认 tab 可能是上次残留的 reg，显式切回「登录」 */
  var lt = w.document.querySelector('[data-auth-tab="login"]');
  if (lt) { click(lt); await wait(400); }
  log('11 登录页标签为「账号 / 邮箱」',
    /账号 \/ 邮箱/.test(q('.auth-body') ? q('.auth-body').textContent : ''));
  setV('afUser', MAIL);
  setV('afPwd', 'abc123456');
  click(q('.auth-submit'));
  await wait(2000);
  log('12 用邮箱登录成功(有 token)', !!tok());
  let u2 = {};
  try { u2 = JSON.parse(w.localStorage.getItem('tgauto-auth') || '{}').user || {}; } catch (e) {}
  log('13 邮箱登录解析回真实账号', u2.username === U, u2.username || '(空)');

  console.log('\n=== mk94 结果 ===');
  let pass = 0;
  results.forEach(r => { if (r[1]) pass++; console.log((r[1] ? 'PASS ' : 'FAIL ') + r[0] + (r[2] ? '  [' + r[2] + ']' : '')); });
  console.log('---- ' + pass + '/' + results.length + ' 通过 ---- 测试账号: ' + U + ' / ' + MAIL);
  if (errs.length) { console.log('页面 JS 错误(' + errs.length + '):'); errs.slice(0, 6).forEach(e => console.log('  ' + e)); }
  else console.log('页面 JS 错误: 0');
  process.exit(0);
})().catch(e => { console.log('FATAL ' + e.stack); process.exit(1); });