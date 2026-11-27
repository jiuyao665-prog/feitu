/* mk95 端到端：注册必须有效未激活卡密（jsdom + 真实后端） */
const { JSDOM } = require('/tmp/mk93t/node_modules/jsdom');
const BASE = 'http://127.0.0.1:8899';
const results = [];
const errs = [];
const log = (n, ok, extra) => results.push([n, !!ok, extra || '']);
const wait = (ms) => new Promise(r => setTimeout(r, ms));
const U = 'm95js' + Date.now().toString().slice(-6);
const CARD = 'ZS-SVIP-365D'; // 未激活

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
  log('01 注册表单含卡密字段(#afCard)', !!q('#afCard'));
  log('02 注册表单无邮箱字段', !q('#afEmail'));
  log('03 注册标签提示填卡密', /卡密/.test(q('.auth-body') ? q('.auth-body').textContent : ''));

  /* 场景1：不填卡密 */
  setV('afUser', U); setV('afPwd', 'abc123456');
  click(q('.auth-submit'));
  await wait(1000);
  log('04 缺卡密被前端拦截(无 token)', !tok());

  /* 场景2：无效卡密(前端不拦,由后端拦) */
  setV('afCard', 'JK-XXX-999');
  click(q('.auth-submit'));
  await wait(1500);
  log('05 无效卡密后端返回失败(无 token)', !tok());

  /* 场景3：有效卡密注册成功 */
  setV('afCard', CARD);
  click(q('.auth-submit'));
  await wait(2000);
  log('06 有效卡密注册成功(有 token)', !!tok());
  let u = {};
  try { u = JSON.parse(w.localStorage.getItem('tgauto-auth') || '{}').user || {}; } catch (e) {}
  log('07 注册账号正确', u.username === U, u.username || '(空)');
  log('08 注册后进入首页(离开登录页)', !q('.auth-wrap'));

  console.log('\n=== mk95 结果 ===');
  let pass = 0;
  results.forEach(r => { if (r[1]) pass++; console.log((r[1] ? 'PASS ' : 'FAIL ') + r[0] + (r[2] ? '  [' + r[2] + ']' : '')); });
  console.log('---- ' + pass + '/' + results.length + ' 通过 ---- 账号: ' + U + ' 卡密: ' + CARD);
  if (errs.length) { console.log('页面 JS 错误(' + errs.length + '):'); errs.slice(0, 6).forEach(e => console.log('  ' + e)); }
  else console.log('页面 JS 错误: 0');
  process.exit(0);
})().catch(e => { console.log('FATAL ' + e.stack); process.exit(1); });