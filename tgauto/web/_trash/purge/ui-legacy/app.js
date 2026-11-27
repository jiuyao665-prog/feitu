/* =====================================================================
 * tgauto v2 · iOS + 二次元 UI 交互层
 * 纯静态，无后端依赖。视图由 VIEWS 配置驱动渲染。
 * ===================================================================== */
(function () {
  'use strict';

  var $  = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  /* ---------------- Toast ---------------- */
  var toastWrap = $('#toastWrap');
  function toast(msg, type, ms) {
    var el = document.createElement('div');
    el.className = 'toast' + (type ? ' toast--' + type : '');
    el.textContent = msg;
    toastWrap.appendChild(el);
    setTimeout(function () {
      el.style.opacity = '0';
      el.style.transform = 'translateY(-12px)';
      setTimeout(function () { el.remove(); }, 260);
    }, ms || 1900);
  }

  /* ---------------- 通用片段 ---------------- */
  function badge(text, kind, attr) {
    return '<span class="badge badge--' + (kind || 'off') + '"' + (attr ? ' ' + attr : '') + '>' + text + '</span>';
  }
  function stat(label, value, foot, dir) {
    return '<div class="stat">' +
      '<div class="stat__label">' + label + '</div>' +
      '<div class="stat__value">' + value + '</div>' +
      (foot ? '<div class="stat__foot' + (dir ? ' ' + dir : '') + '">' + foot + '</div>' : '') +
    '</div>';
  }
  function infoRow(label, value) {
    return '<div class="info-row"><span class="info-row__k">' + label + '</span>' +
      '<span class="info-row__v">' + value + '</span></div>';
  }
  function faqItem(q, a) {
    return '<div class="faq-item"><div class="faq-q">' + q + '</div>' +
      '<div class="faq-a">' + a + '</div></div>';
  }
// ============ 全球区号数据（255 条，来源 Google libphonenumber） ============
// 每项：[区号, ISO码, 中文/英文名]
var CC_LIST = [
['+888','TG','Telegram 匿名号码'],
['+1','AG','安提瓜和巴布达'],['+1','AI','安圭拉'],['+1','AS','美属萨摩亚'],['+1','BB','巴巴多斯'],
['+1','BM','百慕大'],['+1','BS','巴哈马'],['+1','CA','加拿大'],['+1','DM','多米尼克'],['+1','DO','多米尼加'],
['+1','GD','格林纳达'],['+1','GU','关岛'],['+1','JM','牙买加'],['+1','KN','圣基茨和尼维斯'],
['+1','KY','开曼群岛'],['+1','LC','圣卢西亚'],['+1','MF','法属圣马丁'],['+1','MP','北马里亚纳群岛'],
['+1','MS','蒙特塞拉特'],['+1','PR','波多黎各'],['+1','SX','荷属圣马丁'],['+1','TC','特克斯和凯科斯群岛'],
['+1','TT','特立尼达和多巴哥'],['+1','US','美国'],['+1','VC','圣文森特和格林纳丁斯'],['+1','VG','英属维尔京群岛'],
['+1','VI','美属维尔京群岛'],['+7','RU','俄罗斯'],['+7','KZ','哈萨克斯坦'],
['+20','EG','埃及'],['+27','ZA','南非'],['+30','GR','希腊'],['+31','NL','荷兰'],['+32','BE','比利时'],
['+33','FR','法国'],['+34','ES','西班牙'],['+36','HU','匈牙利'],['+39','IT','意大利'],['+40','RO','罗马尼亚'],
['+41','CH','瑞士'],['+43','AT','奥地利'],['+44','GB','英国'],['+44','GG','根西岛'],['+44','IM','马恩岛'],
['+44','JE','泽西岛'],['+45','DK','丹麦'],['+46','SE','瑞典'],['+47','NO','挪威'],['+47','SJ','斯瓦尔巴和扬马延'],
['+48','PL','波兰'],['+49','DE','德国'],['+51','PE','秘鲁'],['+52','MX','墨西哥'],['+53','CU','古巴'],
['+54','AR','阿根廷'],['+55','BR','巴西'],['+56','CL','智利'],['+57','CO','哥伦比亚'],['+58','VE','委内瑞拉'],
['+60','MY','马来西亚'],['+61','AU','澳大利亚'],['+61','CC','科科斯群岛'],['+61','CX','圣诞岛'],
['+62','ID','印度尼西亚'],['+63','PH','菲律宾'],['+64','NZ','新西兰'],['+65','SG','新加坡'],['+66','TH','泰国'],
['+81','JP','日本'],['+82','KR','韩国'],['+84','VN','越南'],['+86','CN','中国大陆'],['+90','TR','土耳其'],
['+91','IN','印度'],['+92','PK','巴基斯坦'],['+93','AF','阿富汗'],['+94','LK','斯里兰卡'],['+95','MM','缅甸'],
['+98','IR','伊朗'],['+211','SS','南苏丹'],['+212','MA','摩洛哥'],['+213','DZ','阿尔及利亚'],['+216','TN','突尼斯'],
['+218','LY','利比亚'],['+220','GM','冈比亚'],['+221','SN','塞内加尔'],['+222','MR','毛里塔尼亚'],['+223','ML','马里'],
['+224','GN','几内亚'],['+225','CI','科特迪瓦'],['+226','BF','布基纳法索'],['+227','NE','尼日尔'],['+228','TG','多哥'],
['+229','BJ','贝宁'],['+230','MU','毛里求斯'],['+231','LR','利比里亚'],['+232','SL','塞拉利昂'],['+233','GH','加纳'],
['+234','NG','尼日利亚'],['+235','TD','乍得'],['+236','CF','中非'],['+237','CM','喀麦隆'],['+238','CV','佛得角'],
['+239','ST','圣多美和普林西比'],['+240','GQ','赤道几内亚'],['+241','GA','加蓬'],['+242','CG','刚果(布)'],
['+243','CD','刚果(金)'],['+244','AO','安哥拉'],['+245','GW','几内亚比绍'],['+246','IO','英属印度洋领地'],['+247','AC','阿森松岛'],
['+248','SC','塞舌尔'],['+249','SD','苏丹'],['+250','RW','卢旺达'],['+251','ET','埃塞俄比亚'],['+252','SO','索马里'],
['+253','DJ','吉布提'],['+254','KE','肯尼亚'],['+255','TZ','坦桑尼亚'],['+256','UG','乌干达'],['+257','BI','布隆迪'],
['+258','MZ','莫桑比克'],['+260','ZM','赞比亚'],['+261','MG','马达加斯加'],['+262','RE','留尼汪'],['+262','YT','马约特'],
['+263','ZW','津巴布韦'],['+264','NA','纳米比亚'],['+265','MW','马拉维'],['+266','LS','莱索托'],['+267','BW','博茨瓦纳'],
['+268','SZ','斯威士兰'],['+269','KM','科摩罗'],['+290','SH','圣赫勒拿'],['+291','ER','厄立特里亚'],['+297','AW','阿鲁巴'],
['+298','FO','法罗群岛'],['+299','GL','格陵兰'],['+350','GI','直布罗陀'],['+351','PT','葡萄牙'],['+352','LU','卢森堡'],
['+353','IE','爱尔兰'],['+354','IS','冰岛'],['+355','AL','阿尔巴尼亚'],['+356','MT','马耳他'],['+357','CY','塞浦路斯'],
['+358','FI','芬兰'],['+359','BG','保加利亚'],['+370','LT','立陶宛'],['+371','LV','拉脱维亚'],['+372','EE','爱沙尼亚'],
['+373','MD','摩尔多瓦'],['+374','AM','亚美尼亚'],['+375','BY','白俄罗斯'],['+376','AD','安道尔'],['+377','MC','摩纳哥'],
['+378','SM','圣马力诺'],['+380','UA','乌克兰'],['+381','RS','塞尔维亚'],['+382','ME','黑山'],['+383','XK','科索沃'],
['+385','HR','克罗地亚'],['+386','SI','斯洛文尼亚'],['+387','BA','波黑'],['+389','MK','北马其顿'],
['+420','CZ','捷克'],['+421','SK','斯洛伐克'],['+423','LI','列支敦士登'],['+500','FK','福克兰群岛'],
['+501','BZ','伯利兹'],['+502','GT','危地马拉'],['+503','SV','萨尔瓦多'],['+504','HN','洪都拉斯'],['+505','NI','尼加拉瓜'],
['+506','CR','哥斯达黎加'],['+507','PA','巴拿马'],['+508','PM','圣皮埃尔和密克隆'],['+509','HT','海地'],
['+590','GP','瓜德罗普'],['+591','BO','玻利维亚'],['+592','GY','圭亚那'],['+593','EC','厄瓜多尔'],
['+594','GF','法属圭亚那'],['+595','PY','巴拉圭'],['+596','MQ','马提尼克'],['+597','SR','苏里南'],
['+598','UY','乌拉圭'],['+599','CW','库拉索'],['+599','BQ','荷兰加勒比区'],['+670','TL','东帝汶'],
['+672','NF','诺福克岛'],['+673','BN','文莱'],['+674','NR','瑙鲁'],['+675','PG','巴布亚新几内亚'],
['+676','TO','汤加'],['+677','SB','所罗门群岛'],['+678','VU','瓦努阿图'],['+679','FJ','斐济'],
['+680','PW','帕劳'],['+681','WF','瓦利斯和富图纳'],['+682','CK','库克群岛'],['+683','NU','纽埃'],
['+685','WS','萨摩亚'],['+686','KI','基里巴斯'],['+687','NC','新喀里多尼亚'],['+688','TV','图瓦卢'],
['+689','PF','法属波利尼西亚'],['+690','TK','托克劳'],['+691','FM','密克罗尼西亚'],['+692','MH','马绍尔群岛'],
['+800','001','国际免费电话 Freephone'],['+808','001','国际共享码 Shared Cost'],
['+850','KP','朝鲜'],['+852','HK','中国香港'],['+853','MO','中国澳门'],['+855','KH','柬埔寨'],
['+856','LA','老挝'],['+870','001','Inmarsat 海事卫星'],['+878','001','环球个人通信 UPT'],
['+880','BD','孟加拉国'],['+881','001','国际移动卫星 Global Mobile'],
['+882','001','国际网络 International Networks'],['+883','001','国际网络/语音'],
['+886','TW','中国台湾'],['+960','MV','马尔代夫'],['+961','LB','黎巴嫩'],['+962','JO','约旦'],
['+963','SY','叙利亚'],['+964','IQ','伊拉克'],['+965','KW','科威特'],['+966','SA','沙特阿拉伯'],
['+967','YE','也门'],['+968','OM','阿曼'],['+970','PS','巴勒斯坦'],['+971','AE','阿联酋'],
['+972','IL','以色列'],['+973','BH','巴林'],['+974','QA','卡塔尔'],['+975','BT','不丹'],
['+976','MN','蒙古'],['+977','NP','尼泊尔'],['+979','001','国际付费 International Premium'],
['+991','001','国际电信试用 Trial'],['+992','TJ','塔吉克斯坦'],['+993','TM','土库曼斯坦'],
['+994','AZ','阿塞拜疆'],['+995','GE','格鲁吉亚'],['+996','KG','吉尔吉斯斯坦'],['+998','UZ','乌兹别克斯坦']
];
  // 区号搜索：支持 +86 / 86 / 中国大陆 / 中国 / CN 多种输入
  function ccMatch(c, q) {
    if (!q) return true;
    var code = c[0], iso = c[1], name = c[2];
    var qq = q.replace(/^\++/, '').toLowerCase();
    if (('' + code).replace(/^\++/, '').indexOf(qq) === 0) return true;
    if (iso.toLowerCase() === qq) return true;
    if (name.toLowerCase().indexOf(q.toLowerCase()) >= 0) return true;
    return false;
  }
  function ccFiltered() {
    var q = (STATE.ccQuery || '').trim();
    if (!q) return CC_LIST;
    var out = [];
    for (var i = 0; i < CC_LIST.length; i++) {
      if (ccMatch(CC_LIST[i], q)) out.push(CC_LIST[i]);
    }
    return out;
  }
  function buildCCList() {
    var list = ccFiltered();
    var q = (STATE.ccQuery || '').trim();
    var h = '<div class="cc-search">' +
      '<input class="input input--sm cc-search__input" id="ccSearch" data-action="cc-search" ' +
      'placeholder="搜索区号 / 国家，如 86、印度尼西亚、ID" value="' + q.replace(/"/g, '"') + '" autocomplete="off">' +
      '</div>';
    h += '<div class="cc-meta">共 ' + CC_LIST.length + ' 个区号' +
      (q ? '，匹配 ' + list.length + ' 个' : '') + '</div>';
    if (!list.length) {
      return h + '<div class="cc-empty">没有匹配的区号</div>';
    }
    h += '<div class="cc-scroll" id="ccScroll">';
    for (var i = 0; i < list.length; i++) {
      var c = list[i];
      h += '<button class="select__opt' + (STATE.cc === c[0] ? ' is-active' : '') + '" data-action="cc-pick" data-cc="' + c[0] + '" data-iso="' + c[1] + '" data-name="' + c[2] + '">' +
        '<span class="select__opt-code">' + c[0] + '</span>' +
        '<span class="select__opt-name">' + c[1] + ' · ' + c[2] + '</span></button>';
    }
    h += '</div>';
    return h;
  }

  function listItem(icon, title, desc, right, opt) {
    opt = opt || {};
    return '<div class="list-item' + (opt.run ? ' list-item--run' : '') + '"' +
      (opt.action ? ' data-action="' + opt.action + '"' : '') +
      (opt.view ? ' data-view="' + opt.view + '"' : '') +
      (opt.goto ? ' data-goto="' + opt.goto + '"' : '') +
      (opt.attrs ? opt.attrs : '') + '>' +
      '<div class="list-item__icon">' + icon + '</div>' +
      '<div class="list-item__body">' +
        '<div class="list-item__title">' + title + '</div>' +
        (desc ? '<div class="list-item__desc">' + desc + '</div>' : '') +
      '</div>' +
      (right ? '<div class="list-item__right">' + right + '</div>' : '') +
      (opt.chev ? '<span class="list-item__chev">›</span>' : '') +
    '</div>';
  }
  function field(label, value, ph, type) {
    return '<label class="field">' +
      '<span class="field__label">' + label + '</span>' +
      '<input class="input" type="' + (type || 'text') + '" placeholder="' + (ph || '') + '" value="' + (value || '') + '">' +
    '</label>';
  }
  function switchRow(icon, title, desc, on, key) {
    return listItem(icon, title, desc,
      '<button class="switch' + (on ? ' is-on' : '') + '" data-switch="' + key + '"><i></i></button>');
  }

  /* =====================================================================
   * 视图定义
   * ===================================================================== */
  var VIEWS = {

    /* ---------- 首页 ---------- */
    home: function () {
      return '' +
      '<h1 class="view__title">首页</h1>' +
      '<p class="view__sub">tgauto 智能投注引擎 · 移动端控制台</p>' +

      /* ------ ① 账号条 ------ */
      '<section class="card home-acct">' +
        '<div class="home-acct__avatar" data-home-avatar>👤</div>' +
        '<div class="home-acct__body">' +
          '<div class="home-acct__name" data-home-name>未登录</div>' +
          '<div class="home-acct__sub" data-home-sub>请先绑定 Telegram 账号</div>' +
        '</div>' +
        '<div class="home-acct__right">' +
          '<span class="badge badge--off" data-home-tgbadge>未绑定</span>' +
          '<div class="home-acct__vip" data-home-vip>VIP —</div>' +
        '</div>' +
      '</section>' +

      /* ------ ② 资产总览 ------ */
      '<section class="card card--hero">' +
        '<div class="balance" data-balance-card>' +
          '<div class="balance__label">账户余额' +
            '<span class="coin-pick" data-action="coin-pick">' +
              '<img class="coin-pick__ico" data-coin-ico src="" alt="" hidden>' +
              '<b data-coin-pick-name>选择币种</b><span class="coin-pick__chev">▾</span>' +
            '</span>' +
'<div class="balance__num" data-home-balance>0.00<span class="balance__unit" data-balance-unit>—</span></div>' +
          '<div class="balance__foot" data-home-balance-foot>点击右侧币种刷新余额</div>' +
          '<div class="balance__raw" data-home-balance-raw hidden>' +
            '<div class="balance__raw-head" data-action="raw-toggle">' +
              '<span class="balance__raw-title">🤖 机器人回复原文</span>' +
              '<span class="balance__raw-chev" data-raw-chev>展开 ▾</span>' +
            '</div>' +
            '<pre class="balance__raw-body" data-home-balance-raw-body></pre>' +
          '</div>' +
        '</div>' +
        '</div>' +
        '<div class="card__divider"></div>' +
        '<div class="stat-grid stat-grid--3">' +
          stat('累计盈亏', '<span data-home-profit>+0.00</span>', '全部期数', 'up') +
          stat('胜率', '<span data-home-rate>0%</span>', '命中 / 总投注', '') +
          stat('总投注', '<span data-home-total>0 注</span>', '已完成', '') +
        '</div>' +
      '</section>' +

      /* ------ ③ 引擎状态与控制 ------ */
      '<section class="card">' +
        '<div class="card__head">' +
          '<div>' +
            '<div class="card__title">投注引擎</div>' +
            '<div class="card__sub" data-home-engine-sub>等待启动</div>' +
          '</div>' +
          badge('未启动', 'off', 'data-engine-badge') +
        '</div>' +
        '<div class="engine-card">' +
          '<div class="engine-card__top">' +
            '<div class="engine-card__left">' +
              '<div class="engine-card__icon">⚡</div>' +
              '<div>' +
                '<div class="engine-card__title" data-home-engine-title>投注引擎</div>' +
                '<div class="engine-card__desc" data-home-engine-desc>等待启动 · 常规玩法已就绪</div>' +
              '</div>' +
            '</div>' +
          '</div>' +
          '<div class="engine-card__meta">' +
            '<span>状态：<b data-home-engine-state>空闲</b></span>' +
            '<span>已运行：<b data-home-engine-runtime>0 分钟</b></span>' +
            '<span>今日投注：<b data-home-engine-today>0 注</b></span>' +
          '</div>' +
          '<div class="engine-card__actions">' +
            '<button class="btn btn--primary" data-action="engine-start">启动引擎</button>' +
            '<button class="btn btn--ghost" data-action="engine-stop">停止引擎</button>' +
          '</div>' +
        '</div>' +
        '<div class="btn-row" style="margin-top:10px">' +
          '<button class="btn btn--ghost btn--sm" data-action="share-code">分享配置码</button>' +
          '<button class="btn btn--ghost btn--sm" data-action="renew">续费卡密</button>' +
        '</div>' +
      '</section>' +

      /* ------ ④ 当期开奖（横排：倒计时 + 上期 期号: a+b+c=和值 + 形态标签） ------ */
      '<div class="section-label">当期开奖</div>' +
      '<section class="card card--issue">' +
        '<div class="issue-bar">' +
          '<div class="issue-bar__cd" data-home-countdown>--:--</div>' +
          '<div class="issue-bar__main">' +
            '<span class="issue-bar__lb">上期</span>' +
            '<span class="issue-bar__qishu" data-home-qishu>------</span>' +
            '<span class="issue-bar__eq">:</span>' +
            '<span data-home-balls class="issue-bar__balls">' +
              '<span class="iball iball--empty">-</span>' +
              '<span class="issue-bar__op">+</span>' +
              '<span class="iball iball--empty">-</span>' +
              '<span class="issue-bar__op">+</span>' +
              '<span class="iball iball--empty">-</span>' +
            '</span>' +
            '<span class="issue-bar__op">=</span>' +
            '<span class="issue-bar__sum" data-home-sum>--</span>' +
            '<span class="tag tag--size" data-home-size>--</span>' +
            '<span class="tag tag--parity" data-home-parity>--</span>' +
          '</div>' +
        '</div>' +
      '</section>' +

      /* ------ ⑤ 最近投注 ------ */
      '<div class="section-label">最近投注</div>' +
      '<section class="card">' +
        '<div class="list" data-home-records>' +
          '<div class="empty">暂无投注记录</div>' +
        '</div>' +
      '</section>' +

      /* ------ ⑥ 玩法开关 ------ */
      '<div class="section-label">玩法开关</div>' +
      '<section class="card">' +
        '<div class="list">' +
          switchRow('🎲', '常规玩法', '跟随上期形态', false, 'normal') +
          switchRow('📋', '计划玩法', '按计划倍投', false, 'plan') +
          switchRow('🔁', '追号玩法', '连续追号补单', false, 'chase') +
        '</div>' +
      '</section>' +

      /* ------ ⑦ 快捷入口 ------ */
      '<div class="section-label">快捷入口</div>' +
      '<section class="card">' +
        '<div class="list">' +
          listItem('🎯', '投注窗口', '管理接收投注消息的目标', '<span class="list-item__chev">›</span>', { view: 'bind', chev: true }) +
          listItem('📊', '走势图表', '近 N 期和值与形态走势', '<span class="list-item__chev">›</span>', { view: 'chart', chev: true }) +
          listItem('🧠', '算法配置', '选择并配置下注算法', '<span class="list-item__chev">›</span>', { view: 'algo', chev: true }) +
          listItem('📄', '运行日志', '最近的引擎运行记录', '<span class="list-item__chev">›</span>', { view: 'engine', chev: true }) +
        '</div>' +
      '</section>';
    },

    /* ---------- ①绑定账号 ---------- */
    bind: function () {
      var tab = STATE.bindTab || 'phone';
      return '' +
      '<h1 class="view__title">绑定账号</h1>' +
      '<p class="view__sub">登录 Telegram 账号用于接收投注信号</p>' +

      /* 账号信息卡（已登录时显示） */
      (STATE.tgBound ?
      '<section class="card card--hero">' +
        '<div class="tg-profile">' +
          '<div class="tg-profile__avatar">' +
            (STATE.tgAvatar
              ? '<img src="' + API_BASE + escHtml(STATE.tgAvatar) + '" alt="">'
              : escHtml((STATE.tgName || '?').slice(0, 1))) +
          '</div>' +
          '<div class="tg-profile__body">' +
            '<div class="tg-profile__name">' + escHtml(STATE.tgName || '已登录账号') +
              ' <span class="badge ' + (STATE.tgAuthorized ? 'badge--primary' : 'badge--off') + '">' +
              (STATE.tgAuthorized ? '在线' : '已掉线') + '</span></div>' +
            '<div class="tg-profile__handle">' + escHtml(STATE.tgUser ? ('@' + STATE.tgUser) : '') + '</div>' +
          '</div>' +
        '</div>' +
        '<div class="info-list">' +
          infoRow('Telegram ID', STATE.tgId || '—') +
          infoRow('手机号', STATE.tgPhone || '—') +
          infoRow('绑定时间', STATE.tgBindAt || '—') +
          infoRow('最后登录', STATE.tgLastAt || '—') +
        '</div>' +
        '<div class="btn-row">' +
          '<button class="btn btn--danger btn--block" data-action="tg-logout">退出账号</button>' +
        '</div>' +
      '</section>' +
      '<div class="section-label">投注窗口</div>' +
      '<section class="card">' +
        '<p class="view__sub" style="margin:0 0 10px">设置投注消息的接收目标（支持群组 / 频道 / 机器人）</p>' +
        '<div class="input-row">' +
          '<input class="input" id="winSearch" placeholder="搜索群组 / 频道 / 机器人">' +
          '<button class="btn btn--ghost btn--sm" data-action="win-search">搜索</button>' +
        '</div>' +
        (STATE.winSearching ? '<p class="view__sub" style="margin:10px 0 0">搜索中…</p>' : '') +
        (STATE.winResults && STATE.winResults.length ?
          '<div class="section-label" style="margin-top:12px">搜索结果</div>' +
          '<div class="list">' + STATE.winResults.map(function (r, i) {
            var sub = (r.kind === 'channel' ? '频道' : r.kind === 'group' ? '群组' : r.kind === 'bot' ? '机器人' : '会话')
                    + (r.username ? ' · @' + r.username : '')
                    + (r.members ? ' · ' + r.members + '人' : '');
            return listItem('🔎', r.name || ('ID ' + r.id), sub, '<span class="list-item__chev">›</span>',
              { action: 'win-add', chev: true, attrs: ' data-wid="' + r.id + '" data-wname="' + encodeURIComponent(r.name || '') + '" data-wuser="' + encodeURIComponent(r.username || '') + '" data-wkind="' + (r.kind || '') + '"' });
          }).join('') + '</div>'
          : (STATE.winSearched ? '<p class="empty">未搜索到结果，请换链接 / @用户名 / 群ID 再试</p>' : '')) +
        '<div class="card__head" style="margin-top:12px">' +
          '<div class="card__title">已添加（' + ((STATE.winList || []).length) + '/5）</div>' +
          '<button class="btn btn--ghost btn--sm" data-action="win-refresh">刷新</button>' +
        '</div>' +
        (STATE.winList && STATE.winList.length ?
          '<div class="list">' + STATE.winList.map(function (w) {
            var wname = w.title || w.name || '';
            var sub = (w.kind === 'channel' ? '频道' : w.kind === 'group' ? '群组' : w.kind === 'bot' ? '机器人' : '已绑定')
                    + (w.username ? ' · @' + w.username : '') + ' · ID ' + w.id;
            return listItem('💬', wname || ('窗口 ' + w.id), sub,
              '<button class="btn btn--danger btn--sm" data-action="win-del" data-wid="' + w.id + '">删除</button>', {});
          }).join('') + '</div>'
          : '<p class="empty">暂无绑定窗口，请先搜索并添加</p>') +
      '</section>'

      :

      /* 未登录：登录方式切换（扫码 / 手机号同屏） */
      '<div class="seg" data-seg="bind">' +
        '<button class="seg__item' + (tab === 'phone' ? ' is-active' : '') + '" data-action="bind-tab" data-tab="phone">手机号登录</button>' +
        '<button class="seg__item' + (tab === 'qr' ? ' is-active' : '') + '" data-action="bind-tab" data-tab="qr">扫码登录</button>' +
      '</div>' +

      (tab === 'phone' ?
        '<section class="card">' +
          '<div class="field field--tight">' +
            '<span class="field__label">手机号</span>' +
            '<div class="input-row">' +
              '<div class="select" id="ccSelect">' +
                '<button class="select__btn select__btn--sm" data-action="cc-toggle">' +
                  '<span id="ccLabel">' + (STATE.cc || '+86') + '</span><span class="select__caret">▾</span>' +
                '</button>' +
                '<div class="select__pop" id="ccPop">' + buildCCList() + '</div>' +
              '</div>' +
              '<input class="input input--sm" id="phoneInput" inputmode="numeric" placeholder="手机号（不含区号）" value="' + (STATE.phoneVal || '') + '">' +
            '</div>' +
          '</div>' +
          '<div class="field field--tight">' +
            '<span class="field__label">验证码</span>' +
            '<div class="input-row">' +
              '<input class="input input--sm" id="codeInput" inputmode="numeric" placeholder="Telegram 收到的验证码" value="' + (STATE.codeVal || '') + '">' +
              '<button class="btn btn--primary btn--send" data-action="send-code">获取验证码</button>' +
            '</div>' +
          '</div>' +
          '<div class="btn-row">' +
            (STATE.twoFA ?
              '<div class="field"><span class="field__label"> 两步验证密码</span>' +
              '<input class="input" id="pwdInput" type="password" placeholder="请输入两步验证密码"></div>' +
              '<button class="btn btn--primary btn--block" data-action="bind-2fa">确认登录</button>'
              :
              '<button class="btn btn--primary btn--block" data-action="bind-login">登录</button>') +
          '</div>' +
        '</section>'
        :
        '<section class="card">' +
          '<p class="view__sub" style="margin:0 0 10px">打开 Telegram › 设置 › 设备 › 扫描下方二维码</p>' +
          '<div class="qr-box" id="qrBox" data-qr-state="idle">' +
            (STATE.qrImage ?
              '<img class="qr-img" id="qrImg" src="' + STATE.qrImage + '" alt="Telegram 登录二维码">' :
              '<div class="qr-loading"></div>') +
          '</div>' +
          '<p class="qr-tip" id="qrTip">' +
            (STATE.qrState === 'pending' ? '二维码有效期 60 秒，请尽快扫描' :
             STATE.qrState === 'expired' ? '二维码已过期，请点击刷新' :
             STATE.qrState === 'scaned'  ? '扫描成功，请在手机上确认登录' :
             STATE.qrState === 'error'   ? (STATE.qrError || '二维码获取失败') :
             '正在获取二维码…') +
          '</p>' +
          '<div class="btn-row"><button class="btn btn--ghost btn--block" data-action="qr-refresh">刷新二维码</button></div>' +
        '</section>'
      ));

    },
    help: function () {
      return '' +
      '<h1 class="view__title">帮助中心</h1>' +
      '<p class="view__sub">常见问题</p>' +
      '<section class="card">' +
        '<div class="list">' +
          faqItem('如何绑定 Telegram 账号？', '进入「绑定」→ 选择手机号或扫码登录 → 输入验证码即可。') +
          faqItem('两步验证是什么？', 'Telegram 账号开启二级密码后，登录时需额外输入该密码。') +
          faqItem('投注窗口是什么？', '投注消息的接收目标，支持群组、频道与机器人。') +
        '</div>' +
      '</section>' +
      '<div class="btn-row"><button class="btn btn--ghost btn--block" data-goto="setting">返回设置</button></div>';
    },
    __BIND_END__: function () { return ''; },

    /* ---------- ②投注配置 ---------- */
    config: function () {
      return '' +
      '<h1 class="view__title">② 投注配置</h1>' +
      '<p class="view__sub">窗口、金额与玩法参数</p>' +

      '<section class="card">' +
        '<div class="card__head"><div class="card__title">投注窗口</div>' + badge('已关闭', 'off') + '</div>' +
        '<div class="input-row">' +
          field('开始时间', '00:00') + field('结束时间', '23:59') +
        '</div>' +
        '<div class="btn-row">' +
          '<button class="btn btn--ghost btn--sm" data-action="win-save">保存窗口</button>' +
          '<button class="btn btn--ghost btn--sm" data-action="win-clear">清空</button>' +
        '</div>' +
      '</section>' +

      '<div class="section-label">金额与倍投</div>' +
      '<section class="card">' +
        '<div class="input-row">' + field('基础金额', '', '10') + field('最大倍数', '', '5') + '</div>' +
        '<div class="input-row">' + field('止盈', '', '100') + field('止损', '', '50') + '</div>' +
        '<div class="btn-row"><button class="btn btn--primary btn--block" data-action="amount-save">保存金额配置</button></div>' +
      '</section>' +

      '<div class="section-label">玩法启用</div>' +
      '<section class="card">' +
        '<div class="list">' +
          switchRow('🎲', '常规玩法', '已启用: 0', false, 'cfg-normal') +
          switchRow('📋', '计划玩法', '已启用: 0', false, 'cfg-plan') +
          switchRow('🔁', '追号玩法', '已启用: 0', false, 'cfg-chase') +
        '</div>' +
      '</section>' +

      '<div class="btn-row" style="margin-top:14px">' +
        '<button class="btn btn--primary btn--block" data-action="config-save">保存全部配置</button>' +
      '</div>' +
      '<div class="btn-row">' +
        '<button class="btn btn--ghost" data-action="share-code">分享配置码</button>' +
        '<button class="btn btn--ghost" data-action="import-code">导入配置码</button>' +
      '</div>';
    },

    /* ---------- ③投注引擎 ---------- */
    engine: function () {
      return '' +
      '<h1 class="view__title">③ 投注引擎</h1>' +
      '<p class="view__sub">启动、停止与运行状态</p>' +

      '<section class="card card--hero">' +
        '<div class="engine-card">' +
          '<div class="engine-card__top">' +
            '<div class="engine-card__left">' +
              '<div class="engine-card__icon">⚡</div>' +
              '<div>' +
                '<div class="engine-card__title">引擎控制</div>' +
                '<div class="engine-card__desc" data-engine-desc>状态：未启动</div>' +
              '</div>' +
            '</div>' +
            badge('未启动', 'off', 'data-engine-badge') +
          '</div>' +
          '<div class="engine-card__meta">' +
            '<span>投注窗口：<b>未设置</b></span>' +
            '<span>策略：<b>默认</b></span>' +
            '<span>开奖：<b>等待中</b></span>' +
          '</div>' +
          '<div class="engine-card__actions">' +
            '<button class="btn btn--primary" data-action="engine-start">启动引擎</button>' +
            '<button class="btn btn--ghost" data-action="engine-stop">停止引擎</button>' +
          '</div>' +
        '</div>' +
        '<div class="btn-row" style="margin-top:10px">' +
          '<button class="btn btn--ghost btn--sm" data-action="engine-log">运行日志</button>' +
          '<button class="btn btn--ghost btn--sm" data-action="share-code">分享配置码</button>' +
        '</div>' +
      '</section>' +

      '<div class="section-label">引擎参数</div>' +
      '<section class="card">' +
        '<div class="input-row">' + field('轮询间隔(秒)', '', '5') + field('最大并发', '', '3') + '</div>' +
      '</section>' +

      '<div class="section-label">玩法配置 <span class="play-cfg__enabled" data-play-enabled-count>已启用 0 / 12</span></div>' +
      '<section class="play-panel" id="playPanel">' +
        '<div class="play-loading" data-play-loading>正在加载玩法配置…</div>' +
      '</section>' +
      '<div id="playCfgSheet" class="play-sheet"></div>';
    },

    /* ---------- 算法大厅 ---------- */
    algo: function () {
      return '' +
      '<h1 class="view__title">算法大厅</h1>' +
      '<p class="view__sub">pc28.ai 实时公式 · 100期回测</p>' +
      /* 数据源状态条 */
      '<div class="algo-src" data-algo-src>' +
        '<span class="algo-src__dot"></span>' +
        '<span data-algo-srctext>正在连接 pc28.ai…</span>' +
      '</div>' +
      /* 当前使用算法 */
      '<div class="section-label">当前使用</div>' +
      '<section class="card" data-algo-cur><div class="list">' +
        '<div class="algo-empty">加载中…</div>' +
      '</div></section>' +
      /* 三种算法卡片 */
      '<div class="section-label">可用算法 <span class="algo-cnt" data-algo-cnt></span></div>' +
      '<div data-algo-list>' +
        '<section class="card"><div class="algo-loading" data-algo-loading>正在加载算法…</div></section>' +
      '</div>' +
      /* 最新开奖 + 预测 */
      '<div class="section-label">最新一期</div>' +
      '<section class="card" data-algo-latest><div class="algo-loading">--</div></section>' +
      /* 操作 */
      '<div class="btn-row" style="margin-top:14px">' +
        '<button class="btn btn--ghost" data-action="algo-refresh">刷新数据</button>' +
        '<button class="btn btn--primary" data-action="algo-save">应用算法</button>' +
      '</div>';
    },

    /* ---------- 计划大厅 ---------- */
    plan: function () {
      return '' +
      '<h1 class="view__title">计划大厅</h1>' +
      '<p class="view__sub">投注计划模板</p>' +
      '<section class="card">' +
        '<div class="card__head"><div class="card__title">当前计划</div>' + badge('无', 'off') + '</div>' +
        '<div class="list">' +
          listItem('📋', '平推计划', '固定金额连续投注', '', { action: 'plan-pick', chev: true }) +
          listItem('📈', '倍投计划', '亏损加倍追回', '', { action: 'plan-pick', chev: true }) +
          listItem('🔁', '追号计划', '按序列递增投注', '', { action: 'plan-pick', chev: true }) +
          listItem('➕', '新建计划', '自定义投注序列', '', { action: 'plan-new', chev: true }) +
        '</div>' +
      '</section>' +
      '<div class="section-label">计划明细</div>' +
      '<section class="card"><div class="list">' +
        listItem('📄', '共 14 条', '计划步骤记录', '', { action: 'log-14', chev: true }) +
      '</div></section>' +
      '<div class="btn-row" style="margin-top:14px">' +
        '<button class="btn btn--primary btn--block" data-action="plan-save">保存计划</button>' +
      '</div>' +
      '<div class="btn-row">' +
        '<button class="btn btn--ghost" data-action="plan-clear">清空计划</button>' +
      '</div>';
    },

    /* ---------- 策略大厅 ---------- */
    strategy: function () {
      return '' +
      '<h1 class="view__title">策略大厅</h1>' +
      '<p class="view__sub">风控与下注策略</p>' +
      '<section class="card"><div class="list">' +
        listItem('🎯', '稳健策略', '低风险 · 小额平推', badge('使用中', 'on'), { action: 'stg-pick', chev: true }) +
        listItem('⚖️', '平衡策略', '中风险 · 倍投 3 期', badge('未启用', 'off'), { action: 'stg-pick', chev: true }) +
        listItem('', '激进策略', '高风险 · 高倍追号', badge('未启用', 'off'), { action: 'stg-pick', chev: true }) +
        listItem('🛡️', '自定义策略', '手写条件规则', badge('未启用', 'off'), { action: 'stg-pick', chev: true }) +
      '</div></section>' +
      '<div class="section-label">风控参数</div>' +
      '<section class="card">' +
        '<div class="list">' +
          switchRow('🛑', '止盈止损', '达到阈值自动停止', true, 'stg-stoploss') +
          switchRow('⏳', '连亏暂停', '连亏 5 期暂停 10 分钟', false, 'stg-pause') +
          switchRow('📵', '断网保护', '断线自动停止投注', true, 'stg-offline') +
        '</div>' +
      '</section>' +
      '<div class="btn-row" style="margin-top:14px">' +
        '<button class="btn btn--primary btn--block" data-action="stg-save">保存策略</button>' +
      '</div>';
    },

    /* ---------- 开奖走势 ---------- */
    chart: function () {
      return '' +
      '<h1 class="view__title">开奖走势</h1>' +
      '<p class="view__sub">余额与开奖数据可视化</p>' +
      '<section class="card">' +
        '<div class="chart-tabs">' +
          '<button class="chart-tab is-active" data-tab="balance">余额走势</button>' +
          '<button class="chart-tab" data-tab="profit">盈亏</button>' +
          '<button class="chart-tab" data-tab="issue">开奖</button>' +
        '</div>' +
        '<div class="chart-canvas"><canvas id="chartCanvas" width="640" height="260"></canvas></div>' +
        '<div class="chart-legend">' +
          '<span><i style="background:#6366f1"></i>当前值</span>' +
          '<span><i style="background:#ffb7c5"></i>趋势线</span>' +
          '<span><i style="background:#6ee7d7"></i>均值</span>' +
        '</div>' +
      '</section>' +
      '<div class="section-label">数据统计</div>' +
      '<section class="card"><div class="stat-grid stat-grid--3">' +
        stat('盈亏统计', '+0.00', '今日', 'up') +
        stat('余额极值', '0.00', '历史') +
        stat('投注统计', '0 注', '累计') +
      '</div></section>' +
      '<div class="section-label">开奖记录</div>' +
      '<section class="card"><div class="list">' +
        listItem('🎰', '共 26 条', '历史开奖结果', '', { action: 'log-26', chev: true }) +
      '</div></section>' +
      '<div class="btn-row" style="margin-top:14px">' +
        '<button class="btn btn--ghost btn--block" data-action="chart-refresh">刷新数据</button>' +
      '</div>';
    },

    /* ---------- 间隔计算器 ---------- */
    interval: function () {
      return '' +
      '<h1 class="view__title">间隔计算器</h1>' +
      '<p class="view__sub">计算两期开奖的时间间隔</p>' +
      '<section class="card">' +
        '<div class="input-row">' + field('起始期号', '', '20250101') + field('结束期号', '', '20250120') + '</div>' +
        '<div class="card__divider"></div>' +
        '<div class="stat-grid">' +
          stat('总期数', '—', '待计算') +
          stat('平均间隔', '—', '秒/期') +
        '</div>' +
        '<div class="btn-row" style="margin-top:12px">' +
          '<button class="btn btn--primary btn--block" data-action="interval-calc">开始计算</button>' +
        '</div>' +
      '</section>' +
      '<div class="section-label">计算结果</div>' +
      '<section class="card"><div class="list">' +
        listItem('⏱️', '暂无结果', '点击上方按钮开始计算', '', {}) +
      '</div></section>';
    },

    /* ---------- 帮助中心 ---------- */
    help: function () {
      return '' +
      '<h1 class="view__title">帮助中心</h1>' +
      '<p class="view__sub">常见问题与使用说明</p>' +
      '<section class="card"><div class="list">' +
        '<div class="faq-item" data-action="faq"><div class="faq-q">如何绑定 Telegram 账号？<span>›</span></div><div class="faq-a">进入「①绑定账号」，填写手机号、验证码与 API 凭证后保存并连接。</div></div>' +
        '<div class="faq-item" data-action="faq"><div class="faq-q">引擎启动后没有投注？<span>›</span></div><div class="faq-a">请检查投注窗口是否正确、玩法开关是否启用、余额是否充足。</div></div>' +
        '<div class="faq-item" data-action="faq"><div class="faq-q">配置码怎么用？<span>›</span></div><div class="faq-a">在「投注配置」页点击「分享配置码」导出，另一台设备用「导入配置码」还原。</div></div>' +
        '<div class="faq-item" data-action="faq"><div class="faq-q">如何续费？<span>›</span></div><div class="faq-a">点击首页的「剩余 1 小时」或「续费卡密」按钮，输入卡密即可。</div></div>' +
      '</div></section>' +
      '<div class="btn-row" style="margin-top:14px">' +
        '<button class="btn btn--ghost btn--block" data-action="contact">联系客服</button>' +
      '</div>';
    },

    /* ---------- 邀请奖励 ---------- */
    invite: function () {
      return '' +
      '<h1 class="view__title">邀请奖励</h1>' +
      '<p class="view__sub">邀请好友获取延长时长</p>' +
      '<section class="card">' +
        '<div class="balance">' +
          '<div class="balance__label">我的邀请码</div>' +
          '<div class="balance__num" style="font-size:30px">TGAUTO</div>' +
          '<div class="balance__foot">每邀请 1 位好友延长 24 小时</div>' +
        '</div>' +
        '<div class="card__divider"></div>' +
        '<div class="stat-grid stat-grid--3">' +
          stat('已邀请', '0', '人') +
          stat('获得时长', '0', '小时') +
          stat('累计奖励', '0.00', 'USDT') +
        '</div>' +
        '<div class="btn-row" style="margin-top:12px">' +
          '<button class="btn btn--primary btn--block" data-action="invite-copy">复制邀请码</button>' +
        '</div>' +
      '</section>' +
      '<div class="section-label">邀请记录</div>' +
      '<section class="card"><div class="list">' +
        listItem('🎁', '暂无邀请记录', '分享邀请码开始获取奖励', '', {}) +
      '</div></section>';
    },

    /* ---------- 设置 ---------- */
    setting: function () {
      return '' +
      '<h1 class="view__title">设置</h1>' +
      '<p class="view__sub">账号、主题与系统偏好</p>' +

      '<section class="card"><div class="list">' +
        listItem('👤', '账号绑定', '管理 Telegram 账号', '', { goto: 'bind', chev: true }) +
        listItem('🔑', '修改密码', '默认 admin / admin123', '', { action: 'pwd', chev: true }) +
      '</div></section>' +

      '<div class="section-label">外观</div>' +
      '<section class="card"><div class="list">' +
        listItem('🌗', '主题模式', '当前：亮色', '<button class="btn btn--ghost btn--sm" data-action="theme">切换</button>', {}) +
        listItem('🌸', '樱花特效', '飘落花瓣动画', '<button class="switch is-on" data-switch="fx-sakura"><i></i></button>', {}) +
        listItem('✨', '点击特效', '触摸涟漪反馈', '<button class="switch is-on" data-switch="fx-click"><i></i></button>', {}) +
      '</div></section>' +

      '<div class="section-label">系统</div>' +
      '<section class="card"><div class="list">' +
        listItem('⚡', '启动时自动开启引擎', '打开页面即运行', '<button class="switch" data-switch="sys-auto"><i></i></button>', {}) +
        listItem('🔔', '投注通知', '每笔投注弹出提示', '<button class="switch is-on" data-switch="sys-notify"><i></i></button>', {}) +
        listItem('🔊', '声音提示', '开奖与中奖音效', '<button class="switch" data-switch="sys-sound"><i></i></button>', {}) +
      '</div></section>' +

      '<div class="section-label">数据</div>' +
      '<section class="card"><div class="list">' +
        listItem('📤', '分享配置码', '导出当前全部配置', '', { action: 'share-code', chev: true }) +
        listItem('📥', '导入配置码', '从配置码还原', '', { action: 'import-code', chev: true }) +
        listItem('🧹', '清空缓存', '重置本地数据', '', { action: 'clear-cache', chev: true }) +
      '</div></section>' +

      '<div class="section-label">关于</div>' +
      '<section class="card"><div class="list">' +
        listItem('ℹ️', '版本', 'tgauto v2.0 · iOS UI', '', {}) +
        listItem('❓', '帮助中心', '常见问题', '', { goto: 'help', chev: true }) +
      '</div></section>' +

      '<div class="btn-row" style="margin-top:14px">' +
        '<button class="btn btn--danger btn--block" data-action="logout">退出登录</button>' +
      '</div>';
    }
  ,
  follow: function () {
    return '' +
      '<section class="card fw-card">' +
        '<div class="card__head">' +
          '<div class="card__title">跟投模式配置</div>' +
          '<div class="fw-headstat" data-fw-head></div>' +
        '</div>' +
        '<p class="fw-tip">指定监控群里的某个人，实时抓取其最新一期下注，按 1:1 或倍率跟着下同样的注。</p>' +
        '<div class="fw-list" data-fw-list>' +
          '<div class="fw-empty">正在加载跟投配置…</div>' +
        '</div>' +
        '<div class="fw-stats" data-fw-stats></div>' +
        '<div class="btn-row" style="margin-top:14px">' +
          '<button class="btn btn--ghost" data-action="fw-add">+ 添加任务</button>' +
          '<button class="btn btn--primary" data-action="fw-save">保存并启用</button>' +
        '</div>' +
      '</section>';
  }
,
};

/* =====================================================================
   控制层：状态 / 渲染调度 / 事件绑定
   ===================================================================== */

var STATE = {
  view: 'home',
  theme: 'light',
  engineRunning: false,
  engineLoaded: false,   /* 引擎状态是否已从后端同步过 */
  tgAuthorized: false,   /* TG 是否真实授权（后端 authorized 为准） */
  switches: {
    'play-normal': true,
    'play-plan': false,
    'play-chase': false,
    'auto-boot': false,
    'notify-bet': true,
    'sound': false,
    'sakura': true,
    'click-fx': true
  },
  chartType: 'balance',
  bindTab: 'phone',
  cc: '+86',
  ccQuery: '',
  twoFA: false,
  tgBound: false,
  tgAvatar: '',
  winCount: 0,
  winList: [],
  winResults: [],
  winSearching: false,
  winSearched: false,
  winLoaded: false,
  safeShown: false,
  qrImage: '',
  qrState: 'idle',
  qrError: '',
  qrTimer: null,
  qrPoller: null,
  qrBusy: false,
  codeVal: '',
  codeTimer: null
};

var VIEW_TITLE = {
  home: '首页', bind: '绑定账号', config: '投注配置', engine: '投注引擎',
  algo: '算法大厅', plan: '计划大厅', strategy: '策略大厅', chart: '开奖走势',
  interval: '间隔计算器', help: '帮助中心', invite: '邀请奖励', setting: '设置',
  follow: '跟投模式'
};

/* ---------- Toast ---------- */
function toast(msg, type, ms) {
  var wrap = $('#toastWrap');
  if (!wrap) return;
  var el = document.createElement('div');
  el.className = 'toast' + (type ? ' toast--' + type : '');
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(function () {
    el.classList.add('is-out');
    setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 320);
  }, ms || 1900);
}

/* ---------- 渲染 ---------- */
function renderView(name) {
  var page = $('#page');
  if (!page) return;
  var fn = VIEWS[name] || VIEWS.home;
  STATE.view = name;
  page.innerHTML = '<div class="view is-active" data-page="' + name + '">' + fn() + '</div>';
  page.scrollTop = 0;
  window.scrollTo(0, 0);

  $$('#tabbar .tab').forEach(function (t) {
    t.classList.toggle('is-active', t.dataset.view === name);
  });
  $$('#drawer .drawer__item').forEach(function (t) {
    t.classList.toggle('is-active', t.dataset.view === name);
  });

  syncSwitches();
  if (name === 'chart') drawChart();
  if (name === 'home' || name === 'engine') syncEngineUI();
  /* 首页必须同步拉取当期开奖，否则开奖卡永远空白（原 window.renderView hook 因 IIFE 作用域失效） */
  if (name === 'home' && typeof syncHomeUI === 'function') syncHomeUI();
  /* 首页重绘后，让 TgBal 模块把币种入口/余额重新写回新 DOM（避免被重建清空） */
  if (name === 'home' && window.TgBal && typeof window.TgBal.repaint === 'function') {
    setTimeout(function () { window.TgBal.repaint(); }, 0);
  }
  if (name === 'bind') {
    if (!STATE.safeShown) openModal();
    if (STATE.tgBound && !STATE.winLoaded) {
      STATE.winLoaded = true;
      loadWinList();
    }
    if (STATE.bindTab === 'qr') {
      /* 已登录成功则不再重新出码，避免重绘把 connected 刷回 pending */
      if (STATE.tgBound) { stopQrPoll(); }
      else fetchQr(false);
    } else {
      stopQrPoll();
    }
  } else {
    stopQrPoll();
  }
}

/* ---------- Telegram 扫码登录（对接本地后端 8899） ---------- */
/* 后端跑在 8899，前端静态页在 8898，跨端口需要绝对 URL。
   若同源部署（后端直接托管页面），把 API_BASE 改成空字符串即可。 */
var API_BASE = (function () {
  if (window.TGAUTO_API_BASE !== undefined) return window.TGAUTO_API_BASE;
  /* 同源模式：静态页与 /api 都走 8898（serve.py 反向代理到 8899），
     彻底避免跨端口 CORS / 手机浏览器 Private Network Access 拦截 */
  return '';
})();
/* 首页重绘时同步拉真实数据 */
STATE._homeHooked = true;
var _origRender = window.renderView;
if (typeof _origRender === 'function') {
  window.renderView = function (name) {
    _origRender(name);
    if (name === 'home' && typeof syncHomeUI === 'function') syncHomeUI();
  };
}
/* 统一 POST JSON 封装 */
function apiPost(path, payload) {
  return fetch(API_BASE + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload || {})
  }).then(function (r) { return r.json(); });
}
/* 统一 GET JSON 封装 */
function apiGet(path) {
  return fetch(API_BASE + path, { cache: 'no-store' })
    .then(function (r) { return r.json(); });
}
/* 数字安全格式化 */
function fmtNum(v, dp) {
  var n = Number(v);
  if (!isFinite(n)) n = 0;
  return n.toFixed(dp == null ? 2 : dp);
}
/* 时间戳 -> 相对时长（分钟/小时） */
function fmtAgo(ts) {
  var t = Number(ts);
  if (!isFinite(t) || t <= 0) return '0 分钟';
  if (t > 1e12) t = t / 1000;
  var sec = Math.floor(Date.now() / 1000 - t);
  if (sec < 0) sec = 0;
  if (sec < 60) return sec + ' 秒';
  if (sec < 3600) return Math.floor(sec / 60) + ' 分钟';
  if (sec < 86400) return Math.floor(sec / 3600) + ' 小时';
  return Math.floor(sec / 86400) + ' 天';
}
/* 拉取已添加的投注窗口列表 */
function loadWinList() {
  fetch(API_BASE + '/api/tg/bet_window/list').then(function (r) { return r.json(); })
    .then(function (r) {
      STATE.winList = (r && r.data) || [];
      renderView('bind');
    })
    .catch(function () { toast('窗口列表加载失败', 'warn'); });
}
/* ---------- 账号信息持久化 ---------- */
var ACCT_KEY = 'tgauto-account';
/* HTML 转义，防止账号昵称/用户名破坏结构 */
function escHtml(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
    if (c === '&') return '&amp;';
    if (c === '<') return '&lt;';
    if (c === '>') return '&gt;';
    if (c === '"') return '&quot;';
    return '&#39;';
  });
}
/* 把账号信息写入 localStorage */
function saveAccount() {
  try {
    localStorage.setItem(ACCT_KEY, JSON.stringify({
      bound: !!STATE.tgBound,
      id: STATE.tgId || '',
      name: STATE.tgName || '',
      user: STATE.tgUser || '',
      phone: STATE.tgPhone || '',
      avatar: STATE.tgAvatar || '',
      bindAt: STATE.tgBindAt || '',
      lastAt: STATE.tgLastAt || ''
    }));
  } catch (e) {}
}
/* 从 localStorage 恢复账号信息 */
function restoreAccount() {
  try {
    var raw = localStorage.getItem(ACCT_KEY);
    if (!raw) return;
    var d = JSON.parse(raw) || {};
    if (!d.bound) return;
    STATE.tgId = d.id || '';
    STATE.tgName = d.name || '';
    STATE.tgUser = d.user || '';
    STATE.tgPhone = d.phone || '';
    STATE.tgAvatar = d.avatar || '';
    STATE.tgBindAt = d.bindAt || '';
    STATE.tgLastAt = d.lastAt || '';
    STATE.tgBound = true;
  } catch (e) {}
}
/* 从后端拉取真实账号信息并落盘持久化 */
function syncAccount() {
  return fetch(API_BASE + '/api/tg/account').then(function (r) { return r.json(); })
    .then(function (j) {
      if (!j || j.code !== 0 || !j.data) {
        /* 后端已无有效账号（TG 掉线/未授权）→ 清除过期缓存，避免显示假在线 */
        clearAccount();
        return false;
      }
      var d = j.data;
      STATE.tgBound = true;
      STATE.tgId = d.tg_id || d.id || '';
      STATE.tgName = d.nickname || d.first_name || d.username || '';
      STATE.tgUser = d.username || '';
      STATE.tgPhone = d.phone_masked || d.phone || '';
      STATE.tgAvatar = d.avatar || '';
      STATE.tgBindAt = d.bound_at || STATE.tgBindAt || '';
      STATE.tgLastAt = d.last_login || '';
      saveAccount();
      return true;
    })
    .catch(function () { return false; });
}
/* 退出登录：清本地账号信息 */
function clearAccount() {
  try { localStorage.removeItem(ACCT_KEY); } catch (e) {}
  STATE.tgBound = false;
  STATE.tgId = ''; STATE.tgName = ''; STATE.tgUser = '';
  STATE.tgPhone = ''; STATE.tgAvatar = ''; STATE.tgBindAt = ''; STATE.tgLastAt = '';
  STATE.winLoaded = false; STATE.winList = [];
}
/* 登录成功后统一处理：拉真实信息 -> 持久化 -> 重绘 */
function afterLogin() {
  STATE.tgBound = true;
  saveAccount();
  renderView('bind');
  syncAccount().then(function (ok) {
    renderView('bind');
    if (ok && !STATE.winLoaded) { STATE.winLoaded = true; loadWinList(); }
  });
}

function stopQrPoll() {
  if (STATE.qrPoller) {
    clearInterval(STATE.qrPoller);
    STATE.qrPoller = null;
  }
  if (STATE.qrTimer) {
    clearInterval(STATE.qrTimer);
    STATE.qrTimer = null;
  }
}

/* 只更新二维码区域，不整页重绘，避免闪烁与焦点丢失 */
function renderQrBox() {
  var box = $('#qrBox');
  var tip = $('#qrTip');
  if (box) {
    box.setAttribute('data-qr-state', STATE.qrState);
    if (STATE.qrImage && STATE.qrState !== 'expired') {
      var img = $('#qrImg');
      if (!img) {
        box.innerHTML = '<img class="qr-img" id="qrImg" alt="Telegram 登录二维码">';
        img = $('#qrImg');
      }
      if (img && img.getAttribute('src') !== STATE.qrImage) {
        img.setAttribute('src', STATE.qrImage);
      }
    } else if (STATE.qrState === 'connected') {
      box.innerHTML = '<div class="qr-done">✔</div><div class="qr-done-txt">已绑定 Telegram</div>';
    } else {
      box.innerHTML = '<div class="qr-loading"></div>';
    }
  }
  if (tip) {
    tip.textContent =
      STATE.qrState === 'pending' ? '二维码有效期 60 秒，请尽快扫描' :
      STATE.qrState === 'expired' ? '二维码已过期，请点击刷新' :
      STATE.qrState === 'scaned'  ? '扫描成功，请在手机上确认登录' :
      STATE.qrState === 'connected' ? '登录成功 ✔' :
      STATE.qrState === '2fa'     ? '该账号开启了两步验证，请输入二级密码' :
      STATE.qrState === 'error'   ? (STATE.qrError || '二维码获取失败') :
      '正在获取二维码…';
  }
}

/* 请求后端生成二维码。force=true 时强制重建（刷新按钮）。 */
function fetchQr(force) {
  if (STATE.qrBusy) return;
  STATE.qrBusy = true;
  stopQrPoll();

  var loginUrl = API_BASE + '/api/tg/qr_login';
  var req = fetch(loginUrl, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}'
  }).then(function (r) { return r.json(); });

  if (!force) {
    STATE.qrState = 'idle';
    STATE.qrImage = '';
    renderQrBox();
  }

  req.then(function (j) {
    STATE.qrBusy = false;
    if (!j || j.code !== 0 || !j.data || !j.data.qr_url) {
      STATE.qrState = 'error';
      STATE.qrError = (j && j.msg) || '后端未返回二维码';
      STATE.qrImage = '';
      renderQrBox();
      toast(STATE.qrError, 'error');
      return;
    }
    var token = j.data.qr_url;
    /* 给 img 加时间戳破缓存，避免浏览器复用旧图 */
    STATE.qrImage = API_BASE + '/api/tg/qr_image?t=' + Date.now();
    STATE.qrState = 'pending';
    STATE.qrError = '';
    renderQrBox();
    startQrPoll();
    /* 60 秒后本地标记过期（后端 expires=60） */
    STATE.qrTimer = setTimeout(function () {
      if (STATE.qrState === 'pending') {
        STATE.qrState = 'expired';
        STATE.qrImage = '';
        renderQrBox();
      }
    }, 60000);
  }).catch(function (e) {
    STATE.qrBusy = false;
    STATE.qrState = 'error';
    STATE.qrError = '连不上后端（' + API_BASE + '），请确认已启动 api.py';
    STATE.qrImage = '';
    renderQrBox();
    toast(STATE.qrError, 'error', 2600);
  });
}

/* 轮询扫码状态：pending → scaned → connected / expired / 2fa */
function startQrPoll() {
  if (STATE.qrPoller) return;
  STATE.qrPoller = setInterval(function () {
    fetch(API_BASE + '/api/tg/qr_status').then(function (r) {
      return r.json();
    }).then(function (j) {
      var d = (j && j.data) || {};
      var st = d.status || 'idle';
      if (st === STATE.qrState) return;

      if (st === 'connected') {
        stopQrPoll();
        STATE.qrState = 'connected';
        afterLogin();
        renderQrBox();
        toast('Telegram 绑定成功 ✔', 'ok', 2600);
        /* 延迟重绘以刷新账号信息，但保留 connected 态，避免二维码回退 */
        setTimeout(function () {
          STATE.qrImage = '';
          renderView('bind');
          STATE.qrState = 'connected';
          renderQrBox();
        }, 900);
      } else if (st === 'pending') {
        if (STATE.qrState === 'scaned') {
          STATE.qrState = 'pending';
          renderQrBox();
        }
      } else if (st === 'expired') {
        stopQrPoll();
        STATE.qrState = 'expired';
        STATE.qrImage = '';
        renderQrBox();
      } else if (st === '2fa' || st === 'password') {
        stopQrPoll();
        STATE.qrState = '2fa';
        STATE.twoFA = true;
        renderQrBox();
      }
    }).catch(function () { /* 轮询失败静默重试 */ });
  }, 2000);
}

/* ---------- 弹窗 ---------- */
function openModal() {
  var m = $('#safeModal');
  if (m) m.classList.add('is-open');
}
function closeModal() {
  var m = $('#safeModal');
  if (m) m.classList.remove('is-open');
}

/* ---------- 开关状态同步 ---------- */
function syncSwitches() {
  $$('.switch[data-key]').forEach(function (sw) {
    var k = sw.dataset.key;
    sw.classList.toggle('is-on', !!STATE.switches[k]);
  });
}

/* ---------- 引擎 UI ---------- */
/* ====================================================================
 * 首页数据回填：拉真实后端数据（统计 / 记录 / 账号 / 开奖）
 * 首页只在 #page 重绘后调用，选择器全部走 data-home-*
 * ==================================================================== */
function syncHomeUI() {
  var q = function (sel) { return document.querySelector(sel); };
  var setTxt = function (sel, v) { var el = q(sel); if (el) el.textContent = v; };
  var setHtml = function (sel, v) { var el = q(sel); if (el) el.innerHTML = v; };
  var setCls = function (sel, add, del) {
    var el = q(sel); if (!el) return;
    if (add) el.classList.add(add);
    if (del) el.classList.remove(del);
  };

  /* ---------- ① 账号条 ---------- */
  var acc = STATE.account || {};
  /* 兼容：优先用后端同步来的 STATE.tg* ，回退到 STATE.account */
  if (!acc.name && STATE.tgName) acc = {
    name: STATE.tgName, user: STATE.tgUser, phone: STATE.tgPhone, avatar: STATE.tgAvatar
  };
  var name = acc.name || acc.user || '';
  if (name) {
    setTxt('[data-home-name]', name);
    setTxt('[data-home-sub]', acc.user ? ('@' + acc.user) : (acc.phone || 'Telegram 账号'));
    setHtml('[data-home-avatar]', acc.avatar
      ? '<img src="' + API_BASE + acc.avatar + '" alt="">' : '👤');
    setTxt('[data-home-tgbadge]', '已绑定');
    setCls('[data-home-tgbadge]', 'badge--on', 'badge--off');
  } else {
    setTxt('[data-home-name]', '未登录');
    setTxt('[data-home-sub]', '请先绑定 Telegram 账号');
    setTxt('[data-home-tgbadge]', '未绑定');
    setCls('[data-home-tgbadge]', 'badge--off', 'badge--on');
  }
  setTxt('[data-home-vip]', 'VIP ' + (STATE.vipExpire || '—'));

  /* ---------- ② 资产总览 ---------- */
  apiGet('/api/betting/stats').then(function (r) {
    if (!r || r.code !== 0 || !r.data) return;
    var d = r.data;
    var profit = Number(d.profit) || 0;
    var sign = profit >= 0 ? '+' : '';
    /* 余额区（[data-home-balance] / [data-home-balance-foot]）由 TgBal 模块统一写入，
       此处不再覆盖，否则会把币种单位改回 USDT。仅在 TgBal 尚未接管时兜底一次。 */
    if (!window.TgBal || !window.TgBal.state || !window.TgBal.state.owned) {
      setHtml('[data-home-balance]',
        fmtNum(d.balance) + '<span class="balance__unit" data-balance-unit>USDT</span>');
      setTxt('[data-home-balance-foot]',
        '累计盈亏 ' + sign + fmtNum(profit) + ' · 胜率 ' + fmtNum(d.win_rate, 1) + '%');
    }
    setHtml('[data-home-profit]', sign + fmtNum(profit));
    var pEl = q('[data-home-profit]');
    if (pEl) {
      pEl.style.color = profit >= 0 ? '' : 'var(--c-danger)';
    }
    setHtml('[data-home-rate]', fmtNum(d.win_rate, 1) + '%');
    setHtml('[data-home-total]', (Number(d.total) || 0) + ' 注');
  }).catch(function () {});

  /* ---------- ③ 引擎状态（额外补充 meta 三行真值） ---------- */
  apiGet('/api/engine/log?limit=1').then(function (r) {
    if (!r || r.code !== 0) return;
    var running = !!r.running;
    /* 唯一真源：/api/engine/log 一次拿到 running + 今日投注 + 盈亏 + 主币种 */
    STATE.engineRunning = running;                          /* 同步全局态，解决 badge 与大字打架 */
    setTxt('[data-home-engine-state]', running ? '运行中' : '空闲');
    setTxt('[data-home-engine-runtime]', fmtAgo(r.started_at));
    setTxt('[data-home-engine-sub]', running ? '正在自动投注' : '等待启动');
    setTxt('[data-home-engine-desc]',
      running ? '运行中 · 已连接 Telegram' : '等待启动 · 常规玩法已就绪');
    /* badge 与大字共用同一份 running，不再各画各的（此前 badge 走 STATE.engineRunning 会假 false） */
    $$('.badge[data-engine-badge]').forEach(function (b) {
      b.textContent = running ? '运行中' : '未启动';
      b.className = 'badge ' + (running ? 'badge--run' : 'badge--off');
    });
    /* 今日投注 + 今日盈亏：此前 data-home-engine-today 从来没被任何代码填充，永远显示硬编码 0 注 */
    var _tb = Number(r.today_bets) || 0;
    var _tp = Number(r.today_profit) || 0;
    setHtml('[data-home-engine-today]',
      _tb + ' 注 · ' + (_tp >= 0 ? '+' : '') + _tp.toFixed(2));
  }).catch(function () {});

  /* ---------- ④ 当期开奖（对接 pc28 /api/lottery/status，字段由服务端算好） ---------- */
  refreshHomeIssue();

/** 只负责把"剩余秒数"画到开奖条上，不碰数据 */
function paintHomeCountdown() {
  var s = Math.max(0, parseInt(STATE.homeCountdownLeft, 10) || 0);
  var mm = String(Math.floor(s / 60)).padStart(2, '0');
  var ss = String(s % 60).padStart(2, '0');
  setTxt('[data-home-countdown]', mm + ':' + ss);
}

/** 拉一次 /api/lottery/status，刷新整条开奖信息并重置倒计时；归零后会再调自己 */
function refreshHomeIssue() {
  apiGet('/api/lottery/status').then(function (r) {
    var it = (r && r.latest) || null;
    if (!it) return;
    /* 期号 */
    setTxt('[data-home-qishu]', String(it.issue || it.qishu || '------'));
    /* 三球：color 0=绿 1=红 2=蓝（服务端按和值给），中间夹 + 号 */
    var nums = it.nums || [it.num1, it.num2, it.num3];
    var c = (it.color === 1) ? 'iball--red'
          : (it.color === 2) ? 'iball--blue'
          : 'iball--green';
    var html = '';
    for (var i = 0; i < 3; i++) {
      if (i > 0) html += '<span class="issue-bar__op">+</span>';
      var n = nums[i];
      if (n == null || n === '') { html += '<span class="iball iball--empty">-</span>'; continue; }
      html += '<span class="iball ' + c + '">' + escHtml(String(n)) + '</span>';
    }
    setHtml('[data-home-balls]', html);
    /* 和值 / 单双 / 大小 —— 直接用服务端算好的字段 */
    setTxt('[data-home-sum]', it.sum != null ? it.sum : '--');
    setTxt('[data-home-size]', it.big_small || '--');
    setTxt('[data-home-parity]', it.odd_even || '--');
    /* 倒计时 = 距离"下一期开奖"还剩多少秒；每秒自减，归零拉新一期 */
    var nxt = (r && r.next) || null;
    var left = (nxt && (nxt.left != null ? nxt.left : null));
    if (left == null && typeof r.countdown === 'number') left = r.countdown;
    /* 用 next 时间戳校准，避免网络延迟导致的偏差 */
    var serverNext = (r && r.data && r.data.next) || (nxt && nxt.time) || null;
    if (serverNext) {
      var byTs = Math.round(Number(serverNext) - Date.now() / 1000);
      if (isFinite(byTs)) left = byTs;
    }
    if (left != null) {
      STATE.homeCountdownLeft = Math.max(0, parseInt(left, 10) || 0);
      paintHomeCountdown();
      if (STATE.homeCdTimer) clearInterval(STATE.homeCdTimer);
      STATE.homeCdTimer = setInterval(function () {
        if (STATE.homeCountdownLeft > 0) {
          STATE.homeCountdownLeft--;
          paintHomeCountdown();
        } else {
          /* 归零 → 新一期已开，重新拉一次 */
          clearInterval(STATE.homeCdTimer);
          STATE.homeCdTimer = null;
          refreshHomeIssue();
        }
      }, 1000);
    }
    /* 顶部 badge 状态同步（引擎跑没跑） */
    if (typeof r.running === 'boolean') {
      setTxt('[data-home-engine-state]', r.running ? '运行中' : '空闲');
    }
  }).catch(function (e) {
    console.error('[home] 开奖拉取失败', API_BASE, e);
  });
}

  /* ---------- ⑤ 最近投注 ---------- */
  apiGet('/api/records?limit=5').then(function (r) {
    var el = q('[data-home-records]');
    if (!el) return;
    var list = (r && r.data) || [];
    if (!list.length) { el.innerHTML = '<div class="empty">暂无投注记录</div>'; return; }
    el.innerHTML = list.map(function (it) {
      var win = it.status === 'win';
      var profit = Number(it.profit) || 0;
      var sign = profit >= 0 ? '+' : '';
      var sub = '第' + escHtml(it.issue || '—') + '期 · ' +
                escHtml(it.text || '') + ' → ' + escHtml(it.actual || '—') +
                ' · ' + fmtNum(it.amount) + 'U';
      var right = '<div class="rec__right ' + (win ? 'is-win' : 'is-lose') + '">' +
                    '<div class="rec__profit">' + sign + fmtNum(profit) + '</div>' +
                    '<div class="rec__tag">' + (win ? '赢' : '输') + '</div>' +
                  '</div>';
      return listItem(win ? '✔' : '✕', '第' + (it.issue || '—') + '期', sub, right,
        { cls: 'rec-item' });
    }).join('');
  }).catch(function () {
    var el = q('[data-home-records]');
    if (el) el.innerHTML = '<div class="empty">投注记录加载失败</div>';
  });
}
function syncEngineUI() {
  var running = STATE.engineRunning;
  $$('.badge[data-engine-badge]').forEach(function (b) {
    b.textContent = running ? '运行中' : '未启动';
    b.className = 'badge ' + (running ? 'badge--run' : 'badge--off');
  });
  $$('[data-engine-desc]').forEach(function (d) {
    d.textContent = '状态：' + (running ? '运行中' : '未启动');
  });
  var pill = $('#statusPill');
  if (pill) {
    var auth = !!STATE.tgAuthorized;
    pill.classList.toggle('status-pill--off', !auth);
    var t = pill.querySelector('.status-pill__text');
    if (t) {
      t.textContent = auth
        ? (running ? 'TG 在线 · 引擎运行中' : 'TG 在线 · 引擎空闲')
        : 'TG 未登录';
    }
  }
  $$('[data-action="engine-start"]').forEach(function (b) {
    b.disabled = running;
    b.style.opacity = running ? .45 : 1;
  });
  $$('[data-action="engine-stop"]').forEach(function (b) {
    b.disabled = !running;
    b.style.opacity = !running ? .45 : 1;
  });
}

/* ---------- 主题 ---------- */
function setTheme(t) {
  STATE.theme = t;
  document.documentElement.setAttribute('data-theme', t);
  var txt = $('#drawerThemeText');
  if (txt) txt.textContent = t === 'dark' ? '暗色' : '亮色';
  try { localStorage.setItem('tgauto-theme', t); } catch (e) {}
}
function toggleTheme() {
  setTheme(STATE.theme === 'dark' ? 'light' : 'dark');
  toast('已切换为' + (STATE.theme === 'dark' ? '暗色' : '亮色') + '模式', 'ok', 1200);
}

/* ---------- 樱花 ---------- */
function initSakura() {
  var field = $('#sakuraField');
  if (!field) return;
  var n = 14;
  for (var i = 0; i < n; i++) {
    var p = document.createElement('i');
    p.className = 'sakura';
    p.style.left = (Math.random() * 100).toFixed(1) + '%';
    p.style.animationDelay = (-Math.random() * 12).toFixed(1) + 's';
    p.style.animationDuration = (9 + Math.random() * 8).toFixed(1) + 's';
    p.style.transform = 'scale(' + (0.5 + Math.random() * 0.9).toFixed(2) + ')';
    p.style.opacity = (0.35 + Math.random() * 0.5).toFixed(2);
    field.appendChild(p);
  }
}

/* ---------- 点击特效 ---------- */
function initClickFx() {
  document.addEventListener('click', function (e) {
    if (!STATE.switches['click-fx']) return;
    var d = document.createElement('span');
    d.className = 'click-ripple';
    d.style.left = e.clientX + 'px';
    d.style.top = e.clientY + 'px';
    document.body.appendChild(d);
    setTimeout(function () { if (d.parentNode) d.parentNode.removeChild(d); }, 620);
  }, true);
}

/* ---------- 走势图 ---------- */
function drawChart() {
  var cv = $('#chartCanvas');
  if (!cv || !cv.getContext) return;
  var ctx = cv.getContext('2d');
  var W = cv.width, H = cv.height;
  ctx.clearRect(0, 0, W, H);

  var pts = [];
  var v = 100;
  for (var i = 0; i < 24; i++) {
    if (STATE.chartType === 'balance') v += (Math.random() - 0.42) * 9;
    else if (STATE.chartType === 'profit') v = (Math.random() - 0.45) * 80;
    else v = Math.floor(Math.random() * 10);
    pts.push(v);
  }
  var min = Math.min.apply(null, pts), max = Math.max.apply(null, pts);
  var span = (max - min) || 1;
  var pad = 18;
  var xs = function (i) { return pad + i * (W - pad * 2) / (pts.length - 1); };
  var ys = function (val) { return H - pad - (val - min) / span * (H - pad * 2); };

  var g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, 'rgba(99,102,241,0.34)');
  g.addColorStop(1, 'rgba(99,102,241,0)');
  ctx.beginPath();
  ctx.moveTo(xs(0), ys(pts[0]));
  for (var j = 1; j < pts.length; j++) ctx.lineTo(xs(j), ys(pts[j]));
  ctx.lineTo(xs(pts.length - 1), H - pad);
  ctx.lineTo(xs(0), H - pad);
  ctx.closePath();
  ctx.fillStyle = g;
  ctx.fill();

  ctx.beginPath();
  ctx.moveTo(xs(0), ys(pts[0]));
  for (var k = 1; k < pts.length; k++) ctx.lineTo(xs(k), ys(pts[k]));
  ctx.strokeStyle = '#6366f1';
  ctx.lineWidth = 2.4;
  ctx.lineJoin = 'round';
  ctx.stroke();

  ctx.beginPath();
  ctx.arc(xs(pts.length - 1), ys(pts[pts.length - 1]), 4.2, 0, Math.PI * 2);
  ctx.fillStyle = '#6366f1';
  ctx.fill();
  ctx.strokeStyle = '#fff';
  ctx.lineWidth = 2;
  ctx.stroke();
}

/* ---------- 抽屉 ---------- */
function openDrawer() {
  var d = $('#drawer'), m = $('#drawerMask');
  if (d) d.classList.add('is-open');
  if (m) m.classList.add('is-open');
}
function closeDrawer() {
  var d = $('#drawer'), m = $('#drawerMask');
  if (d) d.classList.remove('is-open');
  if (m) m.classList.remove('is-open');
}

/* ---------- 轮盘 ---------- */
function buildWheel() {
  var wheel = $('#wheel');
  if (!wheel || wheel.dataset.built) return;
  var items = [
    { v: 'home', i: '🏠', t: '首页' },
    { v: 'bind', i: '🔗', t: '绑定' },
    { v: 'config', i: '⚙️', t: '配置' },
    { v: 'engine', i: '🚀', t: '引擎' },
    { v: 'algo', i: '🧠', t: '算法' },
    { v: 'chart', i: '📈', t: '走势' }
  ];
  var R = 118;
  items.forEach(function (it, idx) {
    var a = (idx * (360 / items.length) - 90) * Math.PI / 180;
    var el = document.createElement('button');
    el.className = 'wheel__item';
    el.dataset.view = it.v;
    el.style.left = (160 + Math.cos(a) * R) + 'px';
    el.style.top = (160 + Math.sin(a) * R) + 'px';
    el.innerHTML = '<span>' + it.i + '</span><em>' + it.t + '</em>';
    wheel.appendChild(el);
  });
  wheel.dataset.built = '1';
}
function toggleWheel(open) {
  var w = $('#wheel'), m = $('#wheelMask');
  var on = typeof open === 'boolean' ? open : !(w && w.classList.contains('is-open'));
  if (w) w.classList.toggle('is-open', on);
  if (m) m.classList.toggle('is-open', on);
  $$('#wheel .wheel__item').forEach(function (x) {
    x.classList.toggle('is-active', x.dataset.view === STATE.view);
  });
}

/* ---------- 吸附球拖拽 ---------- */
function initOrb() {
  var orb = $('#orbTrigger');
  if (!orb) return;
  var startY = 0, curY = 0, dragging = false, moved = 0, base = 0;

  function setY(y) {
    var h = orb.offsetHeight || 112;
    var min = 8, max = window.innerHeight - h - 8;
    if (y < min) y = min;
    if (y > max) y = max;
    orb.style.top = y + 'px';
    orb.style.transform = 'none';
  }

  orb.addEventListener('touchstart', function (e) {
    var t = e.touches[0];
    dragging = true; moved = 0;
    startY = t.clientY;
    base = orb.getBoundingClientRect().top;
    curY = base;
    orb.classList.add('is-drag');
  }, { passive: true });

  orb.addEventListener('touchmove', function (e) {
    if (!dragging) return;
    var t = e.touches[0];
    var dy = t.clientY - startY;
    moved = Math.abs(dy);
    setY(base + dy);
  }, { passive: true });

  orb.addEventListener('touchend', function () {
    orb.classList.remove('is-drag');
    if (moved < 10) { toggleWheel(true); }
    else { try { localStorage.setItem('tgauto-orb-y', orb.style.top); } catch (e) {} }
    dragging = false;
  });

  orb.addEventListener('click', function (e) {
    if (moved >= 10) { e.preventDefault(); return; }
    toggleWheel(true);
  });

  try {
    var saved = localStorage.getItem('tgauto-orb-y');
    if (saved) orb.style.top = saved;
  } catch (e) {}
}

/* ---------- 行情条 ---------- */
function initTicker() {
  var roll = $('#tickerRoll');
  if (!roll) return;
  var data = [
    '🥇 第 20260930-0892 期 · 开奖 8 7 3',
    '📊 常规玩法 命中率 68.4%',
    '🚀 引擎待启动',
    '💰 账户余额 0.00 USDT',
    '⏱ 计划间隔 平均 62s'
  ];
  var html = data.map(function (s) { return '<span class="ticker__item">' + s + '</span>'; }).join('');
  roll.innerHTML = html + html;
}

/* ---------- 开关点击 ---------- */
function onSwitchClick(sw) {
  var k = sw.dataset.key;
  if (!k) return;
  STATE.switches[k] = !STATE.switches[k];
  sw.classList.toggle('is-on', STATE.switches[k]);
  var name = sw.dataset.name || k;
  toast(name + (STATE.switches[k] ? ' 已开启' : ' 已关闭'), 'ok', 1200);
  if (k === 'sakura') {
    var f = $('#sakuraField');
    if (f) f.style.display = STATE.switches[k] ? '' : 'none';
  }
}

/* ---------- 全局事件委托 ---------- */
/* 兼容性 closest：SVG 子元素在部分 WebView 里 closest 行为不一致，统一向上爬 */
function _closest(el, sel) {
  while (el && el.nodeType === 1) {
    if (el.matches && el.matches(sel)) return el;
    if (el.msMatchesSelector && el.msMatchesSelector(sel)) return el;
    if (el.webkitMatchesSelector && el.webkitMatchesSelector(sel)) return el;
    el = el.parentElement || el.parentNode;
  }
  return null;
}

/* 从事件目标安全取元素（过滤文本节点） */
function _targetOf(e) {
  var t = e.target;
  if (t && t.nodeType === 3) t = t.parentElement;
  return t;
}

function bindGlobal() {
  document.addEventListener('click', function (e) {
    var el0 = _targetOf(e);
    if (!el0) return;

    /* 开关 */
    var sw = _closest(el0, '.switch');
    if (sw && !sw.disabled) { onSwitchClick(sw); return; }

    /* 导航入口：只认 tab / drawer__item / [data-view] 且必须是导航类容器，
       绝不能命中 .view 视图体本身，否则会触发整页重建（点击"失效"的根因） */
    var nav = _closest(el0, '.tab[data-view],.drawer__item[data-view],[data-view]');
    if (nav && !nav.classList.contains('switch')) {
      /* 排除视图内部区域，防止自匹配重入 */
      var insidePage = _closest(el0, '#page');
      var isNavEntry = nav.classList.contains('tab') ||
                       nav.classList.contains('drawer__item') ||
                       nav.hasAttribute('data-view-role');
      if (!insidePage || isNavEntry) {
        var v = nav.getAttribute('data-view');
        if (v && VIEWS[v] && v !== STATE.view) {
          renderView(v);
          closeDrawer();
          toggleWheel(false);
          return;
        }
        if (v && VIEWS[v]) return;
      }
    }

    /* 视图内跳转：用 [data-goto] 显式标记，避免和导航入口混淆 */
    var go = _closest(el0, '[data-goto]');
    if (go) {
      var gv = go.getAttribute('data-goto');
      if (VIEWS[gv]) { renderView(gv); closeDrawer(); return; }
    }

    /* 动作按钮 */
    var act = _closest(el0, '[data-action]');
    if (act) { handleAction(act.getAttribute('data-action'), act); return; }

    /* 图表切换 */
    var ct = _closest(el0, '.chart-tab');
    if (ct) {
      STATE.chartType = ct.getAttribute('data-type') || 'balance';
      $$('.chart-tab').forEach(function (x) { x.classList.toggle('is-active', x === ct); });
      drawChart();
      return;
    }

    /* 折叠 */
    var fc = _closest(el0, '.collapse');
    if (fc) { fc.classList.toggle('is-open'); return; }

    /* FAQ */
    var fq = _closest(el0, '.faq-item');
    if (fq) { fq.classList.toggle('is-open'); return; }

    /* 点击区号弹层外部：关闭弹层（且不吞掉这次点击的其它行为） */
    var pop = $('#ccPop');
    if (pop && pop.classList.contains('is-open') && !_closest(el0, '#ccSelect')) {
      pop.classList.remove('is-open');
    }
  });

  /* 输入类事件委托：区号搜索框输入即过滤 */
  document.addEventListener('input', function (e) {
    var el = _targetOf(e);
    if (!el) return;
    var s = _closest(el, '[data-action="cc-search"]');
    if (s) { handleAction('cc-search', s); }
  });
}

/* ---------- Action 处理 ---------- */
function handleAction(action, el) {
  switch (action) {
    case 'engine-start':
      /* 委托给 TgBal 模块：先弹主币种选择卡片，确认后才真启动。
         兜底：如果模块还没就绪，回退到原假动作。 */
      if (window.TgBal && typeof window.TgBal.startFlow === 'function') {
        window.TgBal.startFlow();
      } else {
        STATE.engineRunning = true;
        STATE.engineLoaded = true;
        syncEngineUI();
        syncTgStatus();
        toast('引擎已启动 🚀', 'ok');
      }
      break;
    case 'engine-stop':
      STATE.engineRunning = false;
      STATE.engineLoaded = true;
      syncEngineUI();
      syncTgStatus();
      toast('引擎已停止', 'warn');
      break;
    case 'share-code':
      copyText('TGAUTO-2.0-XXXX-XXXX');
      break;
    case 'import-code':
      toast('请粘贴配置码（示例：TGAUTO-2.0-XXXX）', 'ok');
      break;
    case 'renew':
      toast('续费入口：请输入卡密', 'ok');
      break;
    case 'copy-invite':
      copyText('TGAUTO');
      break;
    case 'refresh-chart':
      drawChart();
      toast('数据已刷新', 'ok', 1100);
      break;
    case 'save-ok':
      toast('保存成功 ✔', 'ok');
      break;
    case 'calc-interval':
      toast('开始计算…', 'ok', 1100);
      break;
    case 'toggle-theme':
      toggleTheme();
      break;
    case 'logout':
      toast('已退出登录', 'warn');
      break;

    /* ---- 绑定账号流程 ---- */
    case 'safe-ok':
      STATE.safeShown = true;
      closeModal();
      toast('已了解资金防护说明', 'ok');
      break;
    case 'bind-tab':
      STATE.bindTab = el && el.getAttribute('data-tab') === 'qr' ? 'qr' : 'phone';
      renderView('bind');
      break;
    case 'cc-toggle': {
      var pop = $('#ccPop');
      if (pop) {
        var opened = pop.classList.toggle('is-open');
        if (opened) {
          var si = $('#ccSearch');
          if (si) { try { si.focus(); } catch (e) {} }
        }
      }
      break;
    }
    case 'cc-search': {
      /* 输入即过滤：只重绘列表区，不整页重渲，避免丢焦点与滚动位置 */
      STATE.ccQuery = el ? (el.value || '') : '';
      var pop2 = $('#ccPop');
      if (pop2) {
        pop2.innerHTML = buildCCList();
        pop2.classList.add('is-open');
        var si2 = $('#ccSearch');
        if (si2) {
          try { si2.focus(); } catch (e) {}
          try { si2.setSelectionRange(si2.value.length, si2.value.length); } catch (e) {}
        }
      }
      break;
    }
    case 'cc-pick': {
      var cc = el && el.getAttribute('data-cc');
      var iso = el && el.getAttribute('data-iso');
      var nm = el && el.getAttribute('data-name');
      if (cc) {
        STATE.cc = cc;
        STATE.ccName = nm || '';
        STATE.ccIso = iso || '';
        /* 局部更新：只改标签与选中态，不整页重渲 */
        var lbl = $('#ccLabel');
        if (lbl) lbl.textContent = cc;
        var pop3 = $('#ccPop');
        if (pop3) {
          pop3.classList.remove('is-open');
          var opts = pop3.querySelectorAll('.select__opt');
          for (var oi = 0; oi < opts.length; oi++) {
            var oc = opts[oi].getAttribute('data-cc');
            if (oc === cc) opts[oi].classList.add('is-active');
            else opts[oi].classList.remove('is-active');
          }
        }
        toast('已选择 ' + cc + (nm ? ' ' + nm : ''), 'ok', 1200);
      }
      break;
    }
    case 'send-code': {
      var pi0 = $('#phoneInput');
      STATE.phoneVal = pi0 ? pi0.value.trim() : '';
      if (!STATE.phoneVal) { toast('请先输入手机号', 'warn'); break; }
      var scBtn = el;                       /* 当前按钮：用于禁用/倒计时 */
      if (scBtn && scBtn.disabled) break;
      var phone = (STATE.cc || '+86') + STATE.phoneVal;
      if (scBtn) { scBtn.disabled = true; scBtn.textContent = '发送中…'; }
      fetch(API_BASE + '/api/tg/send_code', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ phone: phone, code: STATE.cc || '+86', number: STATE.phoneVal })
      }).then(function (r) { return r.json(); }).then(function (j) {
        if (!j || j.code !== 0) {
          var m = (j && j.msg) || '发送失败';
          toast(m, 'error', 2600);
          if (scBtn) { scBtn.disabled = false; scBtn.textContent = '获取验证码'; }
          return;
        }
        /* 已是已授权会话 -> 直接算登录成功 */
        if (j.data && j.data.mode === 'reuse') {
          afterLogin();
          toast('该账号已登录，无需验证码 ✔', 'ok', 2600);
          return;
        }
        toast('验证码已发送至 ' + phone, 'ok', 2400);
        /* 60 秒倒计时 */
        var n = 60;
        if (scBtn) { scBtn.textContent = n + 's'; }
        STATE.codeTimer = setInterval(function () {
          n--;
          if (scBtn) scBtn.textContent = n + 's';
          if (n <= 0) {
            clearInterval(STATE.codeTimer);
            STATE.codeTimer = null;
            if (scBtn) { scBtn.disabled = false; scBtn.textContent = '获取验证码'; }
          }
        }, 1000);
      }).catch(function () {
        toast('连不上后端（' + API_BASE + '），验证码发送失败', 'error', 2600);
        if (scBtn) { scBtn.disabled = false; scBtn.textContent = '获取验证码'; }
      });
      break;
    }
    case 'bind-login': {
      var pi = $('#phoneInput');
      var ci = $('#codeInput');
      STATE.phoneVal = pi ? pi.value.trim() : '';
      STATE.codeVal  = ci ? ci.value.trim() : '';
      if (!STATE.phoneVal) { toast('请先输入手机号', 'warn'); break; }
      /* 两步验证密码页：提交二级密码 */
      if (STATE.twoFA) {
        var pw1 = $('#pwdInput');
        if (pw1 && !pw1.value) { toast('请输入两步验证密码', 'warn'); break; }
        var btn2 = el;
        if (btn2) { btn2.disabled = true; btn2.textContent = '校验中…'; }
        fetch(API_BASE + '/api/tg/verify_2fa', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ password: (pw1 ? pw1.value : '') })
        }).then(function (r) { return r.json(); }).then(function (j) {
          if (btn2) { btn2.disabled = false; btn2.textContent = '确认登录'; }
          if (!j || j.code !== 0) { toast((j && j.msg) || '二级密码错误', 'error', 2600); return; }
          STATE.twoFA = false; STATE.bindTab = 'phone';
          afterLogin();
          toast('绑定成功 ✔', 'ok', 2600);
        }).catch(function () {
          if (btn2) { btn2.disabled = false; btn2.textContent = '确认登录'; }
          toast('连不上后端，二级密码校验失败', 'error', 2600);
        });
        break;
      }
      if (!STATE.codeVal) { toast('请先获取并输入验证码', 'warn'); break; }
      var btn1 = el;
      if (btn1) { btn1.disabled = true; btn1.textContent = '登录中…'; }
      fetch(API_BASE + '/api/tg/verify_code', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code: STATE.codeVal, phone: (STATE.cc || '+86') + STATE.phoneVal })
      }).then(function (r) { return r.json(); }).then(function (j) {
        if (btn1) { btn1.disabled = false; btn1.textContent = '登录'; }
        /* code=2 -> 需要二级密码 */
        if (j && j.code === 2) {
          STATE.twoFA = true;
          renderView('bind');
          toast((j.msg) || '该账号开启了两步验证，请输入密码', 'warn', 2600);
          return;
        }
        if (!j || j.code !== 0) { toast((j && j.msg) || '验证失败', 'error', 2600); return; }
        STATE.twoFA = false; STATE.bindTab = 'phone';
        afterLogin();
        toast('绑定成功 ✔', 'ok', 2600);
      }).catch(function () {
        if (btn1) { btn1.disabled = false; btn1.textContent = '登录'; }
        toast('连不上后端，验证码校验失败', 'error', 2600);
      });
      break;
    }
    case 'bind-2fa': {
      var pw = $('#pwdInput');
      if (pw && !pw.value) { toast('请输入两步验证密码', 'warn'); break; }
      var b2 = el;
      if (b2) { b2.disabled = true; b2.textContent = '校验中…'; }
      fetch(API_BASE + '/api/tg/verify_2fa', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password: (pw ? pw.value : '') })
      }).then(function (r) { return r.json(); }).then(function (j) {
        if (b2) { b2.disabled = false; b2.textContent = '确认登录'; }
        if (!j || j.code !== 0) { toast((j && j.msg) || '二级密码错误', 'error', 2600); return; }
        STATE.tgBound = true;
        STATE.twoFA = false;
        STATE.bindTab = 'phone';
        renderView('bind');
        toast('绑定成功 ✔', 'ok');
      }).catch(function () {
        if (b2) { b2.disabled = false; b2.textContent = '确认登录'; }
        toast('连不上后端，二级密码校验失败', 'error', 2600);
      });
      break;
    }
    case 'qr-refresh':
      fetchQr(true);
      break;
    case 'tg-logout':
      clearAccount();
      renderView('bind');
      toast('已退出账号', 'warn');
      break;
    case 'win-search':
      var kwEl = $('#winSearch');
      var kw = (kwEl && kwEl.value || '').trim();
      if (!kw) { toast('请输入群链接 / @用户名 / 群ID', 'warn'); break; }
      STATE.winSearching = true; STATE.winSearched = false;
      renderView('bind');
      apiPost('/api/tg/search', { keyword: kw }).then(function (r) {
        STATE.winSearching = false; STATE.winSearched = true;
        var d = (r && r.data) || {};
        STATE.winResults = d.list || [];
        if (r && r.code === 0 && STATE.winResults.length) toast('找到 ' + STATE.winResults.length + ' 个结果', 'ok');
        else toast((r && r.msg) || '未找到结果', 'warn');
        renderView('bind');
      }).catch(function (e) {
        STATE.winSearching = false; STATE.winSearched = true;
        toast('搜索失败：' + e.message, 'warn');
        renderView('bind');
      });
      break;
    case 'win-add':
      if (!el) break;
      var tEl = el.querySelector('.list-item__title');
      apiPost('/api/tg/bet_window/add', {
        id: el.getAttribute('data-wid'),
        name: decodeURIComponent(el.getAttribute('data-wname') || '') || (tEl ? tEl.textContent.trim() : ''),
        username: decodeURIComponent(el.getAttribute('data-wuser') || ''),
        kind: el.getAttribute('data-wkind') || ''
      }).then(function (r) {
        toast((r && r.msg) || '已添加', r && r.code === 0 ? 'ok' : 'warn');
        if (r && r.code === 0) { STATE.winResults = []; STATE.winSearched = false; loadWinList(); }
        else renderView('bind');
      }).catch(function (e) { toast('添加失败：' + e.message, 'warn'); });
      break;
    case 'win-del':
      if (!el) break;
      var did = el.getAttribute('data-wid');
      apiPost('/api/tg/bet_window/del', { id: did }).then(function (r) {
        toast((r && r.msg) || '已删除', r && r.code === 0 ? 'ok' : 'warn');
        loadWinList();
      }).catch(function (e) { toast('删除失败：' + e.message, 'warn'); });
      break;
    case 'win-refresh':
      loadWinList();
      break;
    case 'win-open':
      toast('打开窗口设置', 'ok');
      break;
    /* ---------- 算法大厅 ---------- */
    case 'algo-use':
      if (window.AlgoHall && window.AlgoHall.use) {
        window.AlgoHall.use(el.getAttribute('data-algo-type'));
      } else {
        toast('算法模块未就绪', 'warn');
      }
      break;
    case 'algo-refresh':
      if (window.AlgoHall && window.AlgoHall.load) {
        toast('正在刷新算法数据…', 'ok', 1000);
        window.AlgoHall.load(true);
      } else {
        toast('算法模块未就绪', 'warn');
      }
      break;
    case 'algo-save':
      if (window.AlgoHall && window.AlgoHall.use) {
        var _t = window.AlgoHall.useType;
        var _n = (window.AlgoHall.types[_t] || {}).name || _t;
        toast('已应用「' + _n + '」算法，下注将使用该公式', 'ok', 1600);
      } else {
        toast('算法模块未就绪', 'warn');
      }
      break;
    /* ---------- 跟投模式 ---------- */
    case 'fw-add':
    case 'fw-del':
    case 'fw-mode':
    case 'fw-extract':
    case 'fw-save':
    case 'fw-toggle':
    case 'fw-retry':
      if (window.FollowMode && typeof window.FollowMode.action === 'function') {
        window.FollowMode.action(action, el);
      } else {
        toast('跟投模块未就绪', 'warn');
      }
      break;
    default:
      toast('功能已预留：' + action, 'ok', 1200);
  }
}

function copyText(text) {
  var ok = false;
  try {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    ok = document.execCommand('copy');
    document.body.removeChild(ta);
  } catch (e) { ok = false; }
  toast(ok ? '已复制：' + text : '复制内容：' + text, 'ok', 1400);
}

/* ---------- 顶部/抽屉固定按钮 ---------- */
function bindChrome() {
  var bm = $('#btnMenu'); if (bm) bm.addEventListener('click', openDrawer);
  var bc = $('#btnDrawerClose'); if (bc) bc.addEventListener('click', closeDrawer);
  var dm = $('#drawerMask'); if (dm) dm.addEventListener('click', closeDrawer);
  var bt = $('#btnTheme'); if (bt) bt.addEventListener('click', toggleTheme);
  var bdt = $('#btnDrawerTheme');
  if (bdt) bdt.addEventListener('click', function (e) { e.preventDefault(); toggleTheme(); });

  var o = $('#orbTrigger'); if (o) o.addEventListener('click', function () {});
  var wm = $('#wheelMask');
  if (wm) wm.addEventListener('click', function () { toggleWheel(false); });
  var hub = $('#wheelHub');
  if (hub) hub.addEventListener('click', function () { toggleWheel(false); });

  var nav = $('#navbar');
  if (nav) {
    var last = window.scrollY;
    window.addEventListener('scroll', function () {
      var y = window.scrollY;
      nav.classList.toggle('is-hidden', y > last && y > 80);
      last = y;
    }, { passive: true });
  }
}

/* ---------- 抽屉底部主题文案 ---------- */
function initDrawerMeta() {
  var txt = $('#drawerThemeText');
  if (txt) txt.textContent = STATE.theme === 'dark' ? '暗色' : '亮色';
}

/* ---------- 启动 ---------- */
function boot() {
  try {
    var saved = localStorage.getItem('tgauto-theme');
    if (saved === 'dark' || saved === 'light') STATE.theme = saved;
  } catch (e) {}
  setTheme(STATE.theme);

  bindChrome();
  bindGlobal();
  initOrb();
  initTicker();
  initSakura();
  initClickFx();
  buildWheel();
  initDrawerMeta();
  /* 恢复上次登录的账号信息（本地持久化） */
  restoreAccount();
  /* 静默向后端核验一次：老代码 my_tg.session 若已授权，刷新后直接进已登录态 */
  syncAccount().then(function (ok) {
    if (ok) { renderView('bind'); if (!STATE.winLoaded) { STATE.winLoaded = true; loadWinList(); } }
    syncTgStatus();
  });
  syncEngineState();
  renderView('home');
}

/* 拉取 TG 真实授权状态，驱动顶部 pill */
function syncTgStatus() {
  return apiGet('/api/tg/status').then(function (r) {
    var auth = !!(r && r.code === 0 && r.data && r.data.authorized);
    STATE.tgAuthorized = auth;
    /* 后端判定未授权 → 清掉可能残留的假登录态 */
    if (!auth && STATE.tgBound) clearAccount();
    syncEngineUI();
    return auth;
  }).catch(function () { syncEngineUI(); });
}

/* 拉取引擎真实运行状态（刷新后也能正确显示） */
function syncEngineState() {
  return apiGet('/api/engine/log?limit=1').then(function (r) {
    if (r && r.code === 0) {
      STATE.engineRunning = !!r.running;
      STATE.engineLoaded = true;
      syncEngineUI();
      if (STATE.view === 'home' || STATE.view === 'engine') syncHomeUI();
    }
  }).catch(function () {});
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot);
} else {
  boot();
}
})();

/* ==================================================================
   💰 余额查询 + 主币种选择模块（独立挂载，不侵入上方 IIFE）
   ------------------------------------------------------------------
   流程：
   ① 页面加载 -> 拉 /api/settings/main_coin
   ② 后端未设主币种 -> 首次自动弹窗让用户选
   ③ 选完 POST 存后端 -> 之后不再自动弹
   ④ 点首页「账户余额」右侧币种 -> 随时手动改
   ⑤ 选完 / 手动刷新 -> 调 /api/tg/query_balance 拉真实余额
   ================================================================== */
(function () {
  'use strict';

  /* 目标群（余额机器人所在群，与投注窗口共用） */
  var BAL_TARGET = '@hxjsnjdks';

  /* 币种图标本地映射（后端 /icons 静态目录） */
  var COIN_ICONS = {
    USDT: '/icons/USDT.svg',
    CNY: '/icons/CNY.svg',
    KKCOIN: '/icons/KKCOIN.png',
    TRX: '/icons/TRX.png'
  };

  var MAIN_COINS = ['USDT', 'CNY', 'KKCOIN', 'TRX'];

  var balState = {
    mainCoin: '',        // 后端已保存的主币种
    balances: {},        // 上次解析到的余额表
    loading: false,
    popOpen: false,
    askedThisSession: false,
    raw: '',             // 投注窗口余额机器人原始回复
    pendingCoin: '',     // 弹窗内待确认的币种
    startAfterConfirm: false,
    owned: false         // 余额区是否已由本模块接管写入
  };

  function $(sel) { return document.querySelector(sel); }

  function toast(msg, type, ms) {
    if (typeof window.toast === 'function') { return window.toast(msg, type, ms); }
    /* 兜底 */
    try { console.log('[bal]', msg); } catch (e) {}
  }

  function iconOf(coin) { return COIN_ICONS[coin] || ''; }

  /* ---------- ① 主币种弹窗 ---------- */
  function ensurePop() {
    var pop = document.getElementById('coinPop');
    if (pop) return pop;
    pop = document.createElement('div');
    pop.id = 'coinPop';
    pop.className = 'coin-pop';
    pop.innerHTML =
      '<div class="coin-pop__mask" data-action="coin-close"></div>' +
      '<div class="coin-pop__panel">' +
        '<div class="coin-pop__hd">' +
          '<div class="coin-pop__title">启动引擎</div>' +
          '<div class="coin-pop__sub" id="coinPopSub">投注窗口返回 4 种货币</div>' +
        '</div>' +
        '<div class="coin-pop__list" id="coinPopList"></div>' +
        '<button class="coin-pop__raw-toggle" data-action="coin-raw">' +
          '<span id="coinRawArrow">▾</span> 查看投注窗口原始回复' +
        '</button>' +
        '<pre class="coin-pop__raw" id="coinPopRaw" hidden></pre>' +
        '<div class="coin-pop__ft">' +
          '<button class="btn btn--ghost" data-action="coin-close">取消</button>' +
          '<button class="btn btn--primary" id="coinConfirm" data-action="coin-confirm">确认启动</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(pop);
    return pop;
  }

  /* 弹窗内"待选择"的币种（未点确认前不落库）
     注意：不回退到 mainCoin —— 每次启动引擎都必须让用户重新选一次 */
  function pendingCoin() { return balState.pendingCoin || ''; }

  function renderPopList() {
    var list = document.getElementById('coinPopList');
    if (!list) return;
    var cur = pendingCoin();
    var coins = [];
    for (var k in balState.balances) {
      if (MAIN_COINS.indexOf(k) >= 0) coins.push(k);
    }
    /* 以固定顺序展示：有余额的在前，未返回的也列出来但显示 — */
    coins = MAIN_COINS.filter(function (c) { return coins.indexOf(c) >= 0 || true; });
    var html = '';
    for (var i = 0; i < coins.length; i++) {
      var coin = coins[i];
      var amt = balState.balances[coin];
      var amtTxt = (amt === undefined || amt === null) ? '—' : String(amt);
      var ico = iconOf(coin);
      var active = (coin === cur);
      html +=
        '<button class="coin-row' + (active ? ' is-active' : '') + '" ' +
                'data-action="coin-pick-row" data-coin="' + coin + '">' +
          '<img class="coin-row__ico" src="' + ico + '" alt="">' +
          '<span class="coin-row__name">' + coin + '</span>' +
          '<span class="coin-row__amt">' + amtTxt + '</span>' +
          '<span class="coin-row__tick">' + (active ? '✓' : '') + '</span>' +
        '</button>';
    }
    list.innerHTML = html;
    /* 同步确认按钮：每次启动必须手动选一次，"无默认勾选"= 未选时按钮禁用 */
    setConfirmEnabled(!!cur);
    var sub = document.getElementById('coinPopSub');
    if (sub) {
      var n = 0;
      for (var c2 in balState.balances) if (MAIN_COINS.indexOf(c2) >= 0) n++;
      sub.textContent = cur
        ? ('已选 ' + cur + ' · 投注窗口返回 ' + (n || 0) + ' 种货币')
        : ('投注窗口返回 ' + (n || 0) + ' 种货币 · 请选择主币种');
    }
    var rawEl = document.getElementById('coinPopRaw');
    if (rawEl && !rawEl.hidden) {
      rawEl.textContent = balState.raw || '（暂无原始回复）';
    }
  }

  function openPop() {
    var pop = ensurePop();
    renderPopList();
    pop.classList.add('is-open');
    balState.popOpen = true;
  }

  /* 以 loading 态弹出卡片：列表显示"查询中…"，确认按钮禁用 */
  function openPopLoading() {
    var pop = ensurePop();
    var list = document.getElementById('coinPopList');
    if (list) list.innerHTML = '<div class="coin-pop__loading">正在查询余额…</div>';
    var sub = document.getElementById('coinPopSub');
    if (sub) sub.textContent = '正在向投注窗口查询余额…';
    var rawEl = document.getElementById('coinPopRaw');
    if (rawEl) { rawEl.hidden = true; rawEl.textContent = ''; }
    var arrow = document.getElementById('coinRawArrow');
    if (arrow) arrow.textContent = '▾';
    setConfirmEnabled(false);
    pop.classList.add('is-open');
    balState.popOpen = true;
  }

  /* 确认按钮可用性：没选币种就禁用，保证"每次必须选一次" */
  function setConfirmEnabled(on) {
    var btn = document.getElementById('coinConfirm');
    if (!btn) return;
    btn.disabled = !on;
    btn.setAttribute('aria-disabled', on ? 'false' : 'true');
  }

  function closePop() {
    var pop = document.getElementById('coinPop');
    if (pop) pop.classList.remove('is-open');
    balState.popOpen = false;
    balState.pendingCoin = '';
    balState.startAfterConfirm = false;
  }

  /* 展开/收起投注窗口原始回复 */
  function toggleRaw() {
    var pre = document.getElementById('coinPopRaw');
    var arrow = document.getElementById('coinRawArrow');
    if (!pre) return;
    var willShow = pre.hidden;
    pre.hidden = !willShow;
    pre.textContent = balState.raw || '（暂无原始回复，请稍后重试）';
    if (arrow) arrow.textContent = willShow ? '▴' : '▾';
  }

  /* ---------- 引擎启动 ---------- */
  function doStartEngine() {
    var btn = document.getElementById('coinConfirm');
    if (btn) { btn.disabled = true; btn.textContent = '启动中…'; }
    return fetch('/api/betting/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({})
    }).then(function (r) { return r.json(); })
      .then(function (r) {
        if (btn) { btn.disabled = false; btn.textContent = '确认启动'; }
        if (r && r.code === 0) {
          closePop();
          if (typeof window.syncEngineUI === 'function') {
            /* 交由主 IIFE 的 STATE 控制视觉状态 */
          }
          var st = document.getElementById('coinPop');
          toast('引擎已启动 🚀', 'ok');
          if (window.STATE) { window.STATE.engineRunning = true; }
          if (typeof window.__tgSyncEngine === 'function') window.__tgSyncEngine();
          return true;
        }
        toast((r && r.msg) || '启动失败', 'error', 2600);
        return false;
      })
      .catch(function (e) {
        if (btn) { btn.disabled = false; btn.textContent = '确认启动'; }
        toast('启动请求失败：' + (e && e.message ? e.message : e), 'error', 2800);
        return false;
      });
  }

  /* 点击"启动引擎"：先实时查一次余额（查到结果后才弹窗让用户选币种）-> 确认后才真正启动
     顺序：发"余额" -> 读回复解析 -> 弹卡片(币种+金额已就位) -> 用户选 -> 确认启动
     强制实时查询：清掉 loading 锁与缓存标记，绝不复用上一次结果 */
  function startFlow() {
    balState.pendingCoin = '';          /* 每次都要重选，不沿用上次 */
    balState.startAfterConfirm = true;
    balState.balances = {};             /* 清掉旧余额，避免误显示上一次数据 */
    balState.raw = '';
    balState.loading = false;           /* 强制放行，保证这次真的发请求 */
    balState.askedThisSession = false;
    toast('正在查询余额…', 'info', 1500);
    /* 注意：这里不弹卡片 —— 等查到结果再弹，避免先出现 loading 窗 */
    queryBalance(undefined, true).then(function (data) {
      if (!data) {
        /* 查询失败：不弹卡片，首页余额栏已显示失败原因，用户可再点一次 */
        toast('余额查询失败，未启动引擎', 'error', 2600);
        return;
      }
      openPop();                        /* 结果已就位，此刻才弹卡片 */
    });
  }

  /* 确认启动：保存所选币种 -> 启动引擎 */
  function confirmStart() {
    var coin = pendingCoin();
    if (!coin) { toast('请先选择主币种', 'warn', 2000); setConfirmEnabled(false); return; }
    var btn = document.getElementById('coinConfirm');
    if (btn && btn.disabled) return;   /* 未选 / 查询中，直接忽略点击 */
    saveMainCoin(coin).then(function (ok) {
      if (!ok) return;
      return doStartEngine();
    });
  }

  /* ---------- ② 同步首页展示 ---------- */
  function syncHeader() {
    var nameEl = $('[data-coin-pick-name]');
    var icoEl = $('[data-coin-ico]');
    var unitEl = $('[data-balance-unit]');
    var coin = balState.mainCoin;
    if (nameEl) nameEl.textContent = coin || '选择币种';
    if (unitEl) unitEl.textContent = coin || '—';
    if (icoEl) {
      if (coin && COIN_ICONS[coin]) {
        icoEl.src = COIN_ICONS[coin];
        icoEl.hidden = false;
      } else {
        icoEl.hidden = true;
      }
    }
  }

  function syncAmount(data) {
    var numEl = $('[data-home-balance]');
    var footEl = $('[data-home-balance-foot]');
    var unitEl = $('[data-balance-unit]');
    if (!data) return;
    var main = data.main || balState.mainCoin || '—';
    var amt = data.main_amount;
    balState.owned = true;   /* 标记余额区已由本模块接管，主 IIFE 的 syncHomeUI 不再覆盖 */
    if (numEl) {
      numEl.innerHTML = (amt === undefined || amt === null ? '0.00' : String(amt)) +
        '<span class="balance__unit" data-balance-unit>' + main + '</span>';
    }
    if (unitEl) unitEl.textContent = main;
    if (footEl) {
      var parts = [];
      if (data.nick) parts.push('账号 ' + data.nick);
      if (data.main_selected) parts.push('已按所选币种显示');
      else parts.push('按默认优先级显示');
      footEl.textContent = parts.join(' · ');
    }
    /* 机器人回复原文：写入折叠块，有内容才显示入口 */
    syncRaw(data.raw !== undefined ? data.raw : balState.raw);
  }

  /* 写入/更新余额卡里的「机器人回复原文」折叠块 */
  function syncRaw(raw) {
    var wrap = $('[data-home-balance-raw]');
    var body = $('[data-home-balance-raw-body]');
    if (!wrap || !body) return;
    var txt = (raw === undefined || raw === null) ? '' : String(raw).trim();
    balState.raw = txt;
    if (!txt) { wrap.hidden = true; body.textContent = ''; return; }
    body.textContent = txt;
    wrap.hidden = false;
  }

  /* 展开/收起首页余额卡的原文 */
  function toggleHomeRaw() {
    var body = $('[data-home-balance-raw-body]');
    var chev = $('[data-raw-chev]');
    if (!body) return;
    var open = body.hasAttribute('hidden');
    if (open) body.removeAttribute('hidden');
    else body.setAttribute('hidden', '');
    if (chev) chev.textContent = open ? '收起 ▴' : '展开 ▾';
  }

  /* ---------- ③ 网络请求 ---------- */
  function loadMainCoin() {
    return fetch('/api/settings/main_coin', { cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (r) {
        if (r && r.data) {
          balState.mainCoin = r.data.mainCoin || '';
        }
        syncHeader();
        return balState.mainCoin;
      })
      .catch(function () { return ''; });
  }

  function saveMainCoin(coin) {
    return fetch('/api/settings/main_coin', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ coin: coin })
    }).then(function (r) { return r.json(); })
      .then(function (r) {
        if (r && r.code === 200) {
          balState.mainCoin = coin;
          syncHeader();
          return true;
        }
        toast((r && r.message) || '保存币种失败', 'error', 2200);
        return false;
      });
  }

  /* 统一写首页余额脚注：每次都实时取节点，避免首页重绘后写到已废弃的旧节点 */
  function setFoot(txt) {
    var el = $('[data-home-balance-foot]');
    if (el) el.textContent = txt;
  }
  /* 请求序号：只认最新一次请求的结果/失败，防止并发相互覆盖 */
  var _balSeq = 0;

  function queryBalance(coin, force) {
    if (balState.loading && !force) return Promise.resolve();
    balState.loading = true;
    var mySeq = ++_balSeq;
    setFoot('正在查询余额…');
    var body = { target: BAL_TARGET, wait: 5 };
    if (coin || balState.mainCoin) body.main_coin = coin || balState.mainCoin;

    /* 客户端超时兜底：后端 ask_balance 超时口径 = min(max(wait,3)+4, 18)s，
       含 TG 发送+等回复+解析，实测 6~17s。这里给 20s 必须大于后端 18s，
       否则后端还在跑就被 abort，会误报"超时"且结果被丢弃。
       超时后主动中止，绝不让 loading 永久为 true 把脚注卡在"正在查询余额…" */
    var ctrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    var timer = setTimeout(function () { try { if (ctrl) ctrl.abort(); } catch (e) {} }, 20000);

    var opt = {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    };
    if (ctrl) opt.signal = ctrl.signal;

    return fetch('/api/tg/query_balance', opt)
      .then(function (r) { return r.json(); })
      .then(function (r) {
        clearTimeout(timer);
        if (mySeq !== _balSeq) return null;   /* 已有更新的请求，丢弃本次结果 */
        balState.loading = false;
        if (r && r.code === 0 && r.data) {
          balState.balances = r.data.balances || {};
          if (r.data.main_coin) balState.mainCoin = r.data.main_coin;
          /* 记住上次结果，供首页 DOM 重绘后 repaint 还原 */
          balState.lastAmount = r.data.main_amount;
          balState.lastNick = r.data.nick || '';
          balState.raw = r.data.raw || '';
          syncHeader();
          syncAmount(r.data);
          if (balState.popOpen) renderPopList();
          return r.data;
        }
        setFoot((r && r.msg) || '余额查询失败');
        toast((r && r.msg) || '余额查询失败', 'error', 2600);
        return null;
      })
      .catch(function (e) {
        clearTimeout(timer);
        if (mySeq !== _balSeq) return null;
        balState.loading = false;
        var isAbort = e && (e.name === 'AbortError' || /abort/i.test(String(e.message || '')));
        setFoot(isAbort ? '余额查询超时，点击右上角币种重试' : '余额查询请求失败');
        toast(isAbort ? '余额查询超时，请重试' : ('余额查询请求失败：' + (e && e.message ? e.message : e)), 'error', 2800);
        return null;
      });
  }

  /* ---------- ④ 对外动作 ---------- */
  /* 首页重绘后把币种入口/余额重新写回新 DOM */
  function repaint() {
    syncHeader();
    if (balState.owned) {
      syncAmount({
        main: balState.mainCoin,
        main_amount: balState.lastAmount,
        main_selected: !!balState.mainCoin,
        nick: balState.lastNick
      });
      /* 重绘后脚注被模板重置，按当前真实状态补写，避免又显示默认文案 */
      if (balState.loading) {
        setFoot('正在查询余额…');
      } else if (balState.lastNick || balState.lastAmount !== undefined) {
        /* syncAmount 已写脚注；此处兜底保证不被主 IIFE 覆盖 */
        var f = $('[data-home-balance-foot]');
        if (f && (f.textContent || '').indexOf('账号') < 0 && balState.lastNick) {
          setFoot('账号 ' + balState.lastNick + (balState.mainCoin ? ' · 已按所选币种显示' : ''));
        }
      }
      /* 重绘后原文块被模板重置为 hidden，按缓存还原 */
      if (balState.raw) syncRaw(balState.raw);
    }
  }

  function pickCoin() {
    loadMainCoin().then(function () {
      queryBalance().then(function () { openPop(); });
    });
  }

  function chooseCoin(coin) {
    if (MAIN_COINS.indexOf(coin) < 0) return;
    saveMainCoin(coin).then(function (ok) {
      closePop();
      if (ok) { queryBalance(coin); }
    });
  }

  /* ---------- ⑤ 事件委托（独立于主 IIFE） ---------- */
  document.addEventListener('click', function (e) {
    var t = e.target;
    if (t && t.nodeType === 3) t = t.parentElement;
    if (!t) return;
    var el = t.closest ? t.closest('[data-action]') : null;
    if (!el) return;
    var act = el.getAttribute('data-action');
    if (act === 'engine-start') {
      /* 拦截"启动引擎"：先弹主币种选择卡片，确认后才真启动 */
      e.preventDefault();
      e.stopPropagation();
      startFlow();
      return;
    }
    if (act === 'coin-confirm') { e.preventDefault(); confirmStart(); return; }
    if (act === 'raw-toggle') { e.preventDefault(); toggleHomeRaw(); return; }
    if (act === 'coin-raw') { e.preventDefault(); toggleRaw(); return; }
    if (act === 'coin-pick-row') {
      e.preventDefault();
      balState.pendingCoin = el.getAttribute('data-coin');
      renderPopList();
      return;
    }
    if (act === 'coin-pick') { e.preventDefault(); pickCoin(); return; }
    if (act === 'coin-choose') {
      e.preventDefault();
      chooseCoin(el.getAttribute('data-coin'));
      return;
    }
    if (act === 'coin-close') { e.preventDefault(); closePop(); return; }
  }, true);   /* 捕获阶段，抢在主 IIFE 的委托之前拦掉 engine-start */

  /* ---------- ⑥ 启动 ---------- */
  function bootBal() {
    loadMainCoin().then(function (coin) {
      if (!coin && !balState.askedThisSession) {
        /* 首次：没有主币种 -> 先实时查一次余额，查到结果再自动弹窗 */
        balState.askedThisSession = true;
        queryBalance(undefined, true).then(function () { openPop(); });
      } else if (coin) {
        /* 老用户：静默拉一次余额 */
        queryBalance(coin, true);
      }
    });
  }
  /* 页面重新可见（切回前台/切回首页）时，若余额区仍停在"正在查询"或为空，自动补一次 */
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState !== 'visible') return;
    var foot = $('[data-home-balance-foot]');
    if (!foot) return;
    var t = foot.textContent || '';
    if (t.indexOf('正在查询') >= 0 || t.indexOf('点击右侧币种') >= 0) {
      balState.loading = false;
      queryBalance(balState.mainCoin, true);
    }
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bootBal);
  } else {
    setTimeout(bootBal, 0);
  }

  /* 暴露供调试 */
  window.TgBal = {
    pick: pickCoin,
    refresh: queryBalance,
    state: balState,
    open: openPop,
    close: closePop,
    repaint: repaint,
    startFlow: startFlow,
    confirmStart: confirmStart
  };
})();

/* =====================================================================
 * 玩法配置模块（复刻 ft-28 战神飞投 · 投注引擎配置区）
 * 数据源：GET /api/play/config
 * 保存：  POST /api/play/config
 * ===================================================================== */
(function () {
  var PC = {
    loaded: false, loading: false,
    plays: [], enums: {}, ranges: {}, bools: {},
    draft: {}, curKey: ''
  };
  window.PlayCfg = PC;

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/\"/g, '&quo' + 't;');
  }
  function playByKey(k) {
    for (var i = 0; i < PC.plays.length; i++) { if (PC.plays[i].key === k) return PC.plays[i]; }
    return null;
  }

  /* ---------- 拉取配置 ---------- */
  PC.load = function (force) {
    var host = document.querySelector('[data-play-loading]');
    if (PC.loaded && !force) { PC.paint(); return; }
    var url = API_BASE + '/api/play/config';
    PC.loading = true;
    if (host) { host.textContent = '正在加载玩法配置…'; host.className = 'play-loading'; }
    var done = false;
    var timer = setTimeout(function () {
      if (done) return;
      done = true; PC.loading = false;
      var h = document.querySelector('[data-play-loading]');
      if (h) { h.textContent = '玩法配置加载失败（超时 8s） · ' + url; h.className = 'play-loading play-loading--err'; }
      console.error('[PlayCfg] timeout', url);
    }, 8000);
    fetch(url, { cache: 'no-store' })
      .then(function (r) { return r.text().then(function (t) { return { s: r.status, t: t }; }); })
      .then(function (res) {
        var h = document.querySelector('[data-play-loading]');
        if (res.s !== 200) {
          done = true; clearTimeout(timer); PC.loading = false;
          if (h) { h.textContent = '玩法配置加载失败 HTTP ' + res.s + ' · ' + url; h.className = 'play-loading play-loading--err'; }
          return;
        }
        var r;
        try { r = JSON.parse(res.t); } catch (pe) {
          done = true; clearTimeout(timer); PC.loading = false;
          if (h) { h.textContent = '玩法配置加载失败 JSON 解析失败 · ' + url; h.className = 'play-loading play-loading--err'; }
          return;
        }
        var d = (r && r.data) || {};
        PC.plays = d.plays || [];
        PC.enums = d.enums || {};
        PC.ranges = d.ranges || {};
        PC.bools = d.bools || {};
        PC.loaded = true;
        done = true; clearTimeout(timer); PC.loading = false;
        if (!PC.plays.length) {
          if (h) { h.textContent = '后端未返回玩法数据 · ' + url; h.className = 'play-loading play-loading--err'; }
          return;
        }
        PC.paint();
      })
      .catch(function (err) {
        done = true; clearTimeout(timer); PC.loading = false;
        var h = document.querySelector('[data-play-loading]');
        var msg = (err && err.message) ? err.message : String(err);
        if (h) { h.textContent = '玩法配置加载失败 · ' + url + ' · ' + msg; h.className = 'play-loading play-loading--err'; }
        console.error('[PlayCfg] fetch error', url, err);
      });
  };
  /* ---------- 渲染 12 卡网格 ---------- */
  PC.paint = function () {
    var panel = document.getElementById('playPanel');
    if (!panel || !PC.plays.length) return;
    var h = '';
    var on = 0;
    for (var i = 0; i < PC.plays.length; i++) {
      var p = PC.plays[i];
      if (p.enabled) on++;
      var no = p.no ? (p.no < 10 ? '0' + p.no : String(p.no)) : '';
      var chips = '';
      var sum = p.summary || [];
      for (var j = 0; j < sum.length; j++) {
        chips += '<span class="pcard__chip"><i>' + esc(sum[j][0]) + '</i>' + esc(sum[j][1]) + '</span>';
      }
      if (!chips) chips = '<span class="pcard__chip pcard__chip--off">未配置</span>';
      h += '<article class="pcard' + (p.enabled ? ' is-on' : '') + '" data-play-card="' + esc(p.key) + '">' +
        '<header class="pcard__head">' +
          '<span class="pcard__no">' + no + '</span>' +
          '<span class="pcard__icon">' + (p.icon || '🎲') + '</span>' +
          '<span class="pcard__title">' + esc(p.title) + '</span>' +
          '<button class="switch' + (p.enabled ? ' is-on' : '') + '" data-play-switch="' + esc(p.key) + '" data-name="' + esc(p.title) + '"><i></i></button>' +
        '</header>' +
        '<div class="pcard__chips">' + chips + '</div>' +
        '<footer class="pcard__foot">' +
          '<span class="pcard__desc">' + esc(p.desc || '') + '</span>' +
          '<button class="pcard__gear" data-play-cfg="' + esc(p.key) + '" aria-label="配置">⚙</button>' +
        '</footer>' +
      '</article>';
    }
    panel.innerHTML = h;
    var cnt = document.querySelector('[data-play-enabled-count]');
    if (cnt) cnt.textContent = '已启用 ' + on + ' / ' + PC.plays.length;
  };

  /* ---------- 切换开关（立即保存） ---------- */
  PC.toggle = function (key, btn) {
    var p = playByKey(key);
    if (!p) return;
    p.enabled = !p.enabled;
    if (btn) btn.classList.toggle('is-on', p.enabled);
    var card = document.querySelector('[data-play-card="' + key + '"]');
    if (card) card.classList.toggle('is-on', p.enabled);
    var on = 0;
    for (var i = 0; i < PC.plays.length; i++) { if (PC.plays[i].enabled) on++; }
    var cnt = document.querySelector('[data-play-enabled-count]');
    if (cnt) cnt.textContent = '已启用 ' + on + ' / ' + PC.plays.length;
    saveEnabled();
  };
  function saveEnabled() {
    var en = {};
    for (var i = 0; i < PC.plays.length; i++) en[PC.plays[i].key] = !!PC.plays[i].enabled;
    apiPost('/api/play/config', { all: {}, enabled: en })
      .then(function () {})
      .catch(function () { toast('玩法开关保存失败', 'warn'); });
  }

  /* ---------- 字段控件渲染 ---------- */
  function ctrlHtml(key, fname, f) {
    var v = f.value;
    if (f.type === 'bool') {
      return '<button type="button" class="switch' + (v ? ' is-on' : '') + '" data-pf-bool="' + esc(fname) + '"><i></i></button>';
    }
    if (f.type === 'enum') {
      var opts = f.options || [];
      var s = '<div class="pfield__seg" data-pf-enum="' + esc(fname) + '">';
      for (var i = 0; i < opts.length; i++) {
        var o = opts[i];
        var ov = (o && o.v != null) ? o.v : o;
        var ol = (o && o.label != null) ? o.label : o;
        s += '<button type="button" class="pfield__segbtn' + (String(ov) === String(v) ? ' is-active' : '') + '" data-val="' + esc(ov) + '">' + esc(ol) + '</button>';
      }
      return s + '</div>';
    }
    if (f.type === 'multi') {
      var mo = f.options || [];
      var arr = (v instanceof Array) ? v : (v ? String(v).split(',') : []);
      var m = '<div class="pfield__multi" data-pf-multi="' + esc(fname) + '">';
      for (var k = 0; k < mo.length; k++) {
        var mv = (typeof mo[k] === 'object') ? mo[k].v : mo[k];
        var ml = (typeof mo[k] === 'object') ? mo[k].label : mo[k];
        var sel = false;
        for (var t = 0; t < arr.length; t++) { if (String(arr[t]) === String(mv)) { sel = true; break; } }
        m += '<button type="button" class="pfield__chip' + (sel ? ' is-active' : '') + '" data-val="' + esc(mv) + '">' + esc(ml) + '</button>';
      }
      return m + '</div>';
    }
    /* num / text */
    var extra = '';
    if (f.min != null) extra += ' min="' + f.min + '"';
    if (f.max != null) extra += ' max="' + f.max + '"';
    var hint = '';
    if (f.min != null || f.max != null) {
      hint = '<span class="pfield__hint">' + (f.min != null ? f.min : '') + ' ~ ' + (f.max != null ? f.max : '') + '</span>';
    }
    return '<input class="input pfield__input" id="pf_' + esc(key) + '_' + esc(fname) + '" data-pf-input="' + esc(fname) + '" ' +
      'type="' + (f.type === 'num' ? 'number' : 'text') + '"' + extra + ' value="' + esc(v) + '">' + hint;
  }

  /* ---------- 打开配置浮层 ---------- */
  PC.open = function (key) {
    var p = playByKey(key);
    if (!p) { toast('玩法不存在', 'warn'); return; }
    PC.curKey = key;
    PC.draft = {};
    var fields = p.fields || [];
    var cfg = p.config || {};
    for (var i = 0; i < fields.length; i++) {
      var f = fields[i];
      var fv = cfg[f.name];
      if (fv === undefined || fv === null) {
        if (f.type === 'multi') fv = (f.options && f.options.length) ? [f.options[0].v || f.options[0]] : [];
        else if (f.type === 'bool') fv = false;
        else fv = '';
      }
      PC.draft[f.name] = (fv instanceof Array) ? fv.slice() : fv;
    }
    renderSheet(p, fields);
  };

  function renderSheet(p, fields) {
    var sheet = document.getElementById('playCfgSheet');
    if (!sheet) return;
    var h = '<div class="play-sheet__mask"></div>' +
      '<div class="play-sheet__panel">' +
        '<header class="play-sheet__head">' +
          '<div class="play-sheet__title"><span>' + (p.icon || '') + '</span>' + esc(p.title) + '</div>' +
          '<button class="play-sheet__close" data-play-close="1">✕</button>' +
        '</header>' +
        '<div class="play-sheet__body">';
    if (!fields.length) {
      h += '<div class="pfield__empty">该玩法暂无可配置参数</div>';
    }
    for (var i = 0; i < fields.length; i++) {
      var f = fields[i];
      var fv = { value: PC.draft[f.name], type: f.type, options: f.options, min: f.min, max: f.max };
      h += '<div class="pfield" data-pfield="' + esc(f.name) + '">' +
        '<div class="pfield__top"><span class="pfield__label">' + esc(f.label || f.name) + '</span>' +
        (f.type === 'bool' ? '' : '<span class="pfield__type">' + esc(f.type) + '</span>') + '</div>' +
        '<div class="pfield__ctrl">' + ctrlHtml(p.key, f.name, fv) + '</div>' +
      '</div>';
    }
    h += '</div>' +
        '<footer class="play-sheet__foot">' +
          '<button class="btn btn--ghost" data-play-close="1">取消</button>' +
          '<button class="btn btn--primary" data-play-save="' + esc(p.key) + '">保存配置</button>' +
        '</footer>' +
      '</div>';
    sheet.innerHTML = h;
    setTimeout(function () { sheet.classList.add('is-open'); }, 10);
  }

  PC.close = function () {
    var sheet = document.getElementById('playCfgSheet');
    if (!sheet) return;
    sheet.classList.remove('is-open');
    setTimeout(function () { sheet.innerHTML = ''; }, 220);
  };

  /* ---------- 保存当前浮层 ---------- */
  PC.save = function () {
    var key = PC.curKey;
    if (!key) return;
    var p = playByKey(key);
    if (!p) return;
    var payload = {};
    var fields = p.fields || [];
    for (var i = 0; i < fields.length; i++) {
      var f = fields[i];
      var val = PC.draft[f.name];
      if (f.type === 'num' && val !== '' && val != null) val = Number(val);
      payload[f.name] = val;
    }
    var body = {};
    body[key] = payload;
    apiPost('/api/play/config', body)
      .then(function (r) {
        if (!r || r.code !== 200) { toast((r && r.msg) || '保存失败', 'warn'); return; }
        var d = r.data || {};
        var np = d.plays || [];
        if (np.length) {
          PC.plays = np;
          PC.enums = d.enums || PC.enums;
          PC.ranges = d.ranges || PC.ranges;
          PC.bools = d.bools || PC.bools;
        }
        PC.paint();
        PC.close();
        toast(p.title + ' 配置已保存', 'ok');
      })
      .catch(function () { toast('保存失败，请检查后端服务', 'warn'); });
  };

  /* ---------- 浮层内部交互（捕获阶段委托） ---------- */
  document.addEventListener('click', function (e) {
    var el = e.target;
    function up(sel) {
      var n = el;
      while (n && n.nodeType === 1) {
        if (n.matches && n.matches(sel)) return n;
        if (n.msMatchesSelector && n.msMatchesSelector(sel)) return n;
        if (n.webkitMatchesSelector && n.webkitMatchesSelector(sel)) return n;
        n = n.parentElement || n.parentNode;
      }
      return null;
    }
    if (!el || el.nodeType !== 1) return;
    /* 加载失败卡片：点击重试 */
    var ldErr = up('.play-loading--err');
    if (ldErr) { PC.load(true); return; }
    if (up('.play-sheet__mask') || up('[data-play-close]')) { PC.close(); return; }

    var gear = up('[data-play-cfg]');
    if (gear) { PC.open(gear.getAttribute('data-play-cfg')); return; }

    var sw = up('[data-play-switch]');
    if (sw) { PC.toggle(sw.getAttribute('data-play-switch'), sw); return; }

    var sv = up('[data-play-save]');
    if (sv) { PC.save(); return; }

    var seg = up('button[data-val]');
    if (seg) {
      var wrap = up('[data-pf-enum]');
      if (wrap) {
        var fn = wrap.getAttribute('data-pf-enum');
        PC.draft[fn] = seg.getAttribute('data-val');
        var btns = wrap.querySelectorAll('button[data-val]');
        for (var i = 0; i < btns.length; i++) btns[i].classList.toggle('is-active', btns[i] === seg);
        return;
      }
      var mw = up('[data-pf-multi]');
      if (mw) {
        var mn = mw.getAttribute('data-pf-multi');
        var mv = seg.getAttribute('data-val');
        var arr = (PC.draft[mn] instanceof Array) ? PC.draft[mn].slice() : [];
        var idx = -1;
        for (var j = 0; j < arr.length; j++) { if (String(arr[j]) === String(mv)) { idx = j; break; } }
        if (idx >= 0) arr.splice(idx, 1); else arr.push(mv);
        PC.draft[mn] = arr;
        seg.classList.toggle('is-active', idx < 0);
        return;
      }
    }

    var bs = up('[data-pf-bool]');
    if (bs) {
      var bn = bs.getAttribute('data-pf-bool');
      PC.draft[bn] = !PC.draft[bn];
      bs.classList.toggle('is-on', !!PC.draft[bn]);
      return;
    }
  }, true);

  document.addEventListener('input', function (e) {
    var el = e.target;
    if (!el || !el.getAttribute) return;
    var fn = el.getAttribute('data-pf-input');
    if (fn) PC.draft[fn] = el.value;
  }, true);

  /* ---------- 引擎页渲染后自动挂载 ---------- */
  var _rv = window.renderView || renderView;
  window.renderView = function (name) {
    _rv(name);
    if (name === 'engine') { PC.load(false); }
  };
  /* 兜底：无论 renderView 包装是否生效，只要 #playPanel 出现就自动拉取 */
  function _bootWatch() {
    var panel = document.getElementById('playPanel');
    if (panel) { PC.load(false); return; }
    if (typeof MutationObserver !== 'undefined' && document.body) {
      var mo = new MutationObserver(function () {
        if (document.getElementById('playPanel')) {
          mo.disconnect();
          PC.load(false);
        }
      });
      mo.observe(document.body, { childList: true, subtree: true });
    }
    /* 再次兜底：轮询 2s，最多 30s */
    var tries = 0;
    var iv = setInterval(function () {
      tries++;
      if (document.getElementById('playPanel')) { clearInterval(iv); PC.load(false); }
      if (tries > 15) clearInterval(iv);
    }, 2000);
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { setTimeout(_bootWatch, 0); });
  } else {
    setTimeout(_bootWatch, 0);
  }
  /* 暴露给用户手动排障 */
  window.__pcDebug = function () {
    return {
      loaded: PC.loaded, loading: PC.loading,
      plays: PC.plays.length,
      panel: !!document.getElementById('playPanel'),
      apiBase: API_BASE,
      url: API_BASE + '/api/play/config',
      href: location.href
    };
  };
})();

/* ============================================================
   算法大厅模块（ALGO）
   数据源：/api/algorithms/smart-prediction（pc28.ai 真算法）
   - 大小 dx / 单双 ds / 杀组 sz
   - 展示真公式 + 100期回测率 + 下一期预测
   ============================================================ */
(function () {
  var ALGO = {
    loaded: false, loading: false,
    types: {
      dx: { key: 'dx', name: '大小', icon: '📊' },
      ds: { key: 'ds', name: '单双', icon: '⚖️' },
      sz: { key: 'sz', name: '杀组', icon: '🎯' }
    },
    cache: {},        /* type -> smart-prediction data */
    curType: 'dx',    /* 当前查看类型 */
    useType: 'dx'     /* 当前应用于下注的算法 */
  };
  window.AlgoHall = ALGO;

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '"');
  }
  function $q(sel) { return document.querySelector(sel); }

  /* ---------- 拉单个类型的预测 ---------- */
  ALGO.loadType = function (type) {
    var url = API_BASE + '/api/algorithms/smart-prediction?type=' + type;
    return fetch(url, { cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (r) {
        if (r && r.code === 0 && r.data) { ALGO.cache[type] = r.data; return r.data; }
        throw new Error((r && r.msg) || '接口返回异常');
      });
  };

  /* ---------- 全部加载并渲染 ---------- */
  ALGO.load = function (force) {
    if (ALGO.loaded && !force) { ALGO.paint(); return; }
    ALGO.loading = true;
    var lt = $q('[data-algo-loading]');
    if (lt) lt.textContent = '正在拉取 pc28.ai 算法…';
    var types = ['dx', 'ds', 'sz'];
    var jobs = types.map(function (t) {
      return ALGO.loadType(t).catch(function (e) {
        console.error('[AlgoHall] load ' + t + ' failed', e);
        return null;
      });
    });
    Promise.all(jobs).then(function () {
      ALGO.loading = false;
      ALGO.loaded = true;
      ALGO.paint();
    });
  };

  /* ---------- 渲染 ---------- */
  ALGO.paint = function () {
    var listHost = $q('[data-algo-list]');
    if (!listHost) return;
    var types = ['dx', 'ds', 'sz'];
    var okCnt = 0;
    var h = '';
    for (var i = 0; i < types.length; i++) {
      var t = types[i];
      var meta = ALGO.types[t];
      var d = ALGO.cache[t];
      if (!d) {
        h += '<section class="card algo-card algo-card--err">' +
          '<div class="algo-card__head"><span class="algo-card__icon">' + meta.icon + '</span>' +
          '<span class="algo-card__name">' + meta.name + '</span>' +
          '<span class="algo-card__rate">--</span></div>' +
          '<div class="algo-card__desc">拉取失败 · pc28.ai 未响应</div></section>';
        continue;
      }
      okCnt++;
      var best = d.best || {};
      var bt = best.backtest || {};
      var rate = bt.rate != null ? bt.rate : 0;
      var isUse = (ALGO.useType === t);
      var txt = best.predict_text || '--';
      var val = best.predict_value != null ? best.predict_value : '--';
      h += '<section class="card algo-card' + (isUse ? ' is-use' : '') + '" data-algo-card="' + t + '">' +
        '<div class="algo-card__head">' +
          '<span class="algo-card__icon">' + meta.icon + '</span>' +
          '<span class="algo-card__name">' + meta.name + '</span>' +
          (isUse ? '<span class="algo-card__badge">使用中</span>' : '') +
          '<span class="algo-card__rate">' + rate.toFixed(1) + '%</span>' +
        '</div>' +
        '<div class="algo-card__formula"><code>' + esc(best.formula || '') + '</code></div>' +
        '<div class="algo-card__row">' +
          '<span class="algo-card__kv"><i>下期预测</i><b class="algo-hit">' + esc(txt) + '</b></span>' +
          '<span class="algo-card__kv"><i>预测值</i><b>' + esc(val) + '</b></span>' +
          '<span class="algo-card__kv"><i>回测</i><b>' + (bt.hit != null ? bt.hit : '--') + '/' + (bt.total != null ? bt.total : 100) + '</b></span>' +
        '</div>' +
        '<div class="algo-card__foot">' +
          '<span class="algo-card__claim">标称 ' + (best.accuracy_claim != null ? best.accuracy_claim : '--') + '%</span>' +
          '<button class="btn btn--sm' + (isUse ? ' is-on' : '') + '" data-action="algo-use" data-algo-type="' + t + '">' +
            (isUse ? '已应用' : '应用此算法') +
          '</button>' +
        '</div>' +
      '</section>';
    }
    listHost.innerHTML = h;

    /* 计数 */
    var cnt = $q('[data-algo-cnt]');
    if (cnt) cnt.textContent = okCnt + '/' + types.length;

    /* 顶部数据源状态 */
    var srcBox = $q('[data-algo-src]');
    var srcTxt = $q('[data-algo-srctext]');
    if (srcBox && srcTxt) {
      if (okCnt > 0) {
        srcBox.className = 'algo-src is-ok';
        srcTxt.textContent = 'pc28.ai 已连接 · ' + okCnt + ' 个算法可用';
      } else {
        srcBox.className = 'algo-src is-err';
        srcTxt.textContent = 'pc28.ai 连接失败，请检查网络后重试';
      }
    }

    /* 当前使用卡片 */
    ALGO.paintCur();

    /* 最新一期 */
    ALGO.paintLatest();
  };

  /* ---------- 当前使用 ---------- */
  ALGO.paintCur = function () {
    var host = $q('[data-algo-cur] .list');
    if (!host) return;
    var d = ALGO.cache[ALGO.useType];
    var meta = ALGO.types[ALGO.useType] || { name: '--', icon: '🧠' };
    if (!d) {
      host.innerHTML = '<div class="algo-empty">' + meta.icon + ' ' + meta.name + ' · 数据未就绪</div>';
      return;
    }
    var best = d.best || {};
    var bt = best.backtest || {};
    host.innerHTML =
      '<div class="algo-cur">' +
        '<span class="algo-cur__icon">' + meta.icon + '</span>' +
        '<div class="algo-cur__mid">' +
          '<div class="algo-cur__name">' + meta.name + '算法</div>' +
          '<div class="algo-cur__desc">' + esc(best.formula || '') + '</div>' +
        '</div>' +
        '<div class="algo-cur__right">' +
          '<b>' + (bt.rate != null ? bt.rate.toFixed(1) : '--') + '%</b>' +
          '<i>回测命中</i>' +
        '</div>' +
      '</div>';
  };

  /* ---------- 最新一期 ---------- */
  ALGO.paintLatest = function () {
    var host = $q('[data-algo-latest]');
    if (!host) return;
    var d = ALGO.cache[ALGO.useType] || ALGO.cache['dx'];
    if (!d) { host.innerHTML = '<div class="algo-loading">暂无数据</div>'; return; }
    var nums = d.latest_nums || [];
    var balls = '';
    for (var i = 0; i < nums.length; i++) {
      balls += '<span class="algo-ball">' + esc(nums[i]) + '</span>';
    }
    if (!balls) balls = '<span class="algo-ball algo-ball--sum">' + esc(d.latest_sum || '--') + '</span>';
    else balls += '<span class="algo-ball algo-ball--sum">= ' + esc(d.latest_sum || '--') + '</span>';
    host.innerHTML =
      '<div class="algo-latest">' +
        '<div class="algo-latest__issue">' +
          '<span>第 ' + esc(d.latest_issue || '--') + ' 期</span>' +
          '<span class="algo-latest__time">' + esc(d.latest_time || '') + '</span>' +
        '</div>' +
        '<div class="algo-latest__balls">' + balls + '</div>' +
        '<div class="algo-latest__next">下期 <b>' + esc(d.next_issue || '--') + '</b> · ' +
          ALGO.types[ALGO.useType].name + '预测 <b class="algo-hit">' + esc((d.best || {}).predict_text || '--') + '</b></div>' +
      '</div>';
  };

  /* ---------- 切换应用算法 ---------- */
  ALGO.use = function (type) {
    if (!ALGO.types[type]) return;
    ALGO.useType = type;
    try { localStorage.setItem('algo_use_type', type); } catch (e) {}
    ALGO.paint();
    if (window.toast) toast('已应用「' + ALGO.types[type].name + '」算法', 'ok');
  };

  /* ---------- 挂载：view 渲染后自动加载 ---------- */
  var _rv = window.renderView || renderView;
  window.renderView = function (name) {
    _rv(name);
    if (name === 'algo') { ALGO.load(false); }
  };
  /* 兜底：只要 [data-algo-list] 出现就加载 */
  function _algoBootWatch() {
    if ($q('[data-algo-list]')) { ALGO.load(false); return true; }
    return false;
  }
  if (typeof MutationObserver !== 'undefined' && document.body) {
    var _mo = new MutationObserver(function () {
      if (_algoBootWatch()) { _mo.disconnect(); }
    });
    _mo.observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { setTimeout(_algoBootWatch, 0); });
  } else {
    setTimeout(_algoBootWatch, 0);
  }

  /* 恢复上次选择 */
  try {
    var _saved = localStorage.getItem('algo_use_type');
    if (_saved && ALGO.types[_saved]) ALGO.useType = _saved;
  } catch (e) {}

  window.__algoDebug = function () {
    return {
      loaded: ALGO.loaded, loading: ALGO.loading,
      useType: ALGO.useType,
      cached: Object.keys(ALGO.cache),
      host: !!$q('[data-algo-list]'),
      url: API_BASE + '/api/algorithms/smart-prediction'
    };
  };
})();

/* ============================================================
   跟投模式模块（mk44）
   ============================================================ */

/* ============================================================
   跟投模式（自动跟注）  mk44
   - 指定监控群里的某个人，实时抓其最新一期下注，跟着下一样的注
   - 对接后端 /api/follow/{config,save,extract,toggle,stats}
   ============================================================ */
(function () {
  var FOLLOW = {
    loaded: false, loading: false,
    enabled: false, attached: false,
    maxTasks: 10,
    tasks: [],
    stats: null,
    drafts: {},        /* key: taskIndex + '.' + field -> value */
    busy: false
  };
  window.FollowMode = FOLLOW;
  function _FW_BASE() {
    if (typeof window.API_BASE === 'string') return window.API_BASE;
    try { if (typeof API_BASE === 'string') return API_BASE; } catch (e) {}
    return '';
  }


  function $q(sel) { return document.querySelector(sel); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '"');
  }
  function toast2(m, t) { if (window.toast) { try { toast(m, t); } catch (e) {} } }

  FOLLOW.blankTask = function (idx) {
    return {
      id: idx, name: '任务' + idx, enabled: true,
      group: '', user: '', mode: 'ratio', ratio: 100,
      maxAmount: 0, minAmount: 0, target: ''
    };
  };

  /* ---------- 拉取配置 ---------- */
  FOLLOW.load = function (force) {
    if (FOLLOW.loading) return;
    if (FOLLOW.loaded && !force) { FOLLOW.paint(); return; }
    FOLLOW.loading = true;
    var lt = $q('[data-fw-loading]');
    if (lt) lt.textContent = '正在加载跟投配置…';
    fetch(_FW_BASE() + '/api/follow/config', { cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (r) {
        FOLLOW.loading = false;
        if (r && r.code === 0 && r.data) {
          FOLLOW.enabled = !!r.data.enabled;
          FOLLOW.attached = !!r.data.attached;
          FOLLOW.maxTasks = r.data.maxTasks || 10;
          FOLLOW.tasks = (r.data.tasks || []).slice();
          FOLLOW.stats = r.data.stats || null;
          FOLLOW.loaded = true;
          FOLLOW.paint();
        } else {
          FOLLOW.error((r && r.msg) || '接口返回异常');
        }
      })
      .catch(function (e) {
        FOLLOW.loading = false;
        FOLLOW.error('加载失败: ' + e.message);
      });
  };

  FOLLOW.error = function (m) {
    var host = $q('[data-fw-list]');
    if (host) {
      host.innerHTML = '<section class="card fw-err">' +
        '<div class="fw-err__t">加载失败</div>' +
        '<div class="fw-err__m">' + esc(m) + '</div>' +
        '<button class="btn btn--sm" data-action="fw-retry">重试</button></section>';
    }
    var lt = $q('[data-fw-loading]');
    if (lt) lt.textContent = '加载失败';
  };

  /* ---------- 渲染 ---------- */
  FOLLOW.paint = function () {
    var host = $q('[data-fw-list]');
    if (!host) return;
    var h = '';
    if (!FOLLOW.tasks.length) {
      h += '<section class="card fw-empty">' +
        '<div class="fw-empty__ico">🎯</div>' +
        '<div class="fw-empty__t">还没有跟投任务</div>' +
        '<div class="fw-empty__m">点击下方「＋ 添加任务」，填写要监控的群与用户，<br>对方一下注，我们就跟着下一样的注。</div>' +
        '</section>';
    } else {
      for (var i = 0; i < FOLLOW.tasks.length; i++) {
        h += FOLLOW.taskCard(FOLLOW.tasks[i], i);
      }
    }
    host.innerHTML = h;
    FOLLOW.paintHead();
  };

  FOLLOW.taskCard = function (t, i) {
    var idx = i + 1;
    var isRatio = (t.mode !== 'multiple');
    return '<section class="card fw-task" data-fw-task="' + i + '">' +
      '<div class="fw-task__head">' +
        '<span class="fw-task__idx">任务 ' + idx + '</span>' +
        '<label class="fw-switch">' +
          '<input type="checkbox" data-fw-field="enabled" data-fw-i="' + i + '"' + (t.enabled ? ' checked' : '') + '>' +
          '<span class="fw-switch__track"></span>' +
        '</label>' +
        (FOLLOW.tasks.length > 1 ? '<button class="fw-del" data-action="fw-del" data-fw-i="' + i + '" title="删除任务">✕</button>' : '') +
      '</div>' +

      '<div class="field">' +
        '<label class="field__label">监控群</label>' +
        '<input class="input" data-fw-field="group" data-fw-i="' + i + '" placeholder="群链接 / @username / 数字群ID" value="' + esc(t.group) + '">' +
      '</div>' +

      '<div class="field">' +
        '<label class="field__label">监控用户</label>' +
        '<div class="input-row">' +
          '<input class="input" data-fw-field="user" data-fw-i="' + i + '" placeholder="@username 或 数字 TG ID" value="' + esc(t.user) + '">' +
          '<button class="btn btn--ghost btn--sm" data-action="fw-extract" data-fw-i="' + i + '">测试提取</button>' +
        '</div>' +
      '</div>' +

      '<div class="field">' +
        '<label class="field__label">跟投金额</label>' +
        '<div class="seg fw-seg">' +
          '<button class="seg__item' + (isRatio ? ' is-active' : '') + '" data-action="fw-mode" data-fw-i="' + i + '" data-mode="ratio">1:1 跟投</button>' +
          '<button class="seg__item' + (!isRatio ? ' is-active' : '') + '" data-action="fw-mode" data-fw-i="' + i + '" data-mode="multiple">倍率跟投</button>' +
        '</div>' +
      '</div>' +

      '<div class="field fw-ratio-wrap"' + (isRatio ? ' style="display:none"' : '') + '>' +
        '<label class="field__label">跟投倍率（%）<span class="fw-hint">100 = 原样，50 = 跟一半</span></label>' +
        '<input class="input" type="number" inputmode="numeric" data-fw-field="ratio" data-fw-i="' + i + '" min="1" max="1000" value="' + esc(t.ratio) + '">' +
      '</div>' +

      '<div class="fw-grid2">' +
        '<div class="field">' +
          '<label class="field__label">单注上限<span class="fw-hint">0=不限</span></label>' +
          '<input class="input" type="number" inputmode="numeric" data-fw-field="maxAmount" data-fw-i="' + i + '" min="0" value="' + esc(t.maxAmount) + '">' +
        '</div>' +
        '<div class="field">' +
          '<label class="field__label">单注下限<span class="fw-hint">0=不限</span></label>' +
          '<input class="input" type="number" inputmode="numeric" data-fw-field="minAmount" data-fw-i="' + i + '" min="0" value="' + esc(t.minAmount) + '">' +
        '</div>' +
      '</div>' +

      '<div class="field">' +
        '<label class="field__label">独立下发目标<span class="fw-hint">留空=用全局投注窗口群</span></label>' +
        '<input class="input" data-fw-field="target" data-fw-i="' + i + '" placeholder="留空即可" value="' + esc(t.target) + '">' +
      '</div>' +

      '<div class="fw-task__foot" data-fw-result="' + i + '"></div>' +
    '</section>';
  };

  FOLLOW.paintHead = function () {
    var st = $q('[data-fw-status]');
    if (st) {
      if (FOLLOW.enabled && FOLLOW.attached) {
        st.className = 'fw-status is-on';
        st.textContent = '监听中';
      } else if (FOLLOW.enabled) {
        st.className = 'fw-status is-warn';
        st.textContent = '已启用 · 未挂载';
      } else {
        st.className = 'fw-status is-off';
        st.textContent = '未启用';
      }
    }
    var cnt = $q('[data-fw-cnt]');
    if (cnt) cnt.textContent = FOLLOW.tasks.length + '/' + FOLLOW.maxTasks;
    var addBtn = $q('[data-action="fw-add"]');
    if (addBtn) addBtn.disabled = (FOLLOW.tasks.length >= FOLLOW.maxTasks);
    var tog = $q('[data-action="fw-toggle"]');
    if (tog) tog.textContent = FOLLOW.enabled ? '关闭跟投' : '开启跟投';
    FOLLOW.paintStats();
  };

  FOLLOW.paintStats = function () {
    var host = $q('[data-fw-stats]');
    if (!host) return;
    var s = FOLLOW.stats;
    if (!s) { host.innerHTML = ''; return; }
    host.innerHTML =
      '<span class="fw-stat"><i>命中</i><b>' + (s.hits || 0) + '</b></span>' +
      '<span class="fw-stat"><i>跟出</i><b>' + (s.sent || 0) + '</b></span>' +
      '<span class="fw-stat"><i>跳过</i><b>' + (s.skipped || 0) + '</b></span>' +
      '<span class="fw-stat"><i>异常</i><b>' + (s.errors || 0) + '</b></span>';
  };

  /* ---------- 表单收集 ---------- */
  FOLLOW.collect = function () {
    return FOLLOW.tasks.filter(function (t) {
      return String(t.group || '').trim() && String(t.user || '').trim();
    });
  };

  FOLLOW.setField = function (i, field, val) {
    if (!FOLLOW.tasks[i]) return;
    if (field === 'enabled') FOLLOW.tasks[i].enabled = !!val;
    else if (field === 'ratio' || field === 'maxAmount' || field === 'minAmount') {
      FOLLOW.tasks[i][field] = parseInt(val, 10) || 0;
    } else FOLLOW.tasks[i][field] = val;
  };

  /* ---------- 保存 ---------- */
  FOLLOW.save = function (silent) {
    if (FOLLOW.busy) return Promise.resolve(null);
    var valid = FOLLOW.collect();
    if (!valid.length) {
      toast2('请至少填写一个任务的监控群与用户', 'err');
      return Promise.resolve(null);
    }
    FOLLOW.busy = true;
    return fetch(_FW_BASE() + '/api/follow/save', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tasks: FOLLOW.tasks, enabled: FOLLOW.enabled })
    }).then(function (r) { return r.json(); })
      .then(function (r) {
        FOLLOW.busy = false;
        if (r && r.code === 0) {
          if (!silent) toast2('跟投配置已保存', 'ok');
          return FOLLOW.load(true);
        }
        toast2((r && r.msg) || '保存失败', 'err');
        return null;
      })
      .catch(function (e) {
        FOLLOW.busy = false;
        toast2('保存失败: ' + e.message, 'err');
        return null;
      });
  };

  /* ---------- 开关 ---------- */
  FOLLOW.toggle = function () {
    var target = !FOLLOW.enabled;
    if (target) {
      var valid = FOLLOW.collect();
      if (!valid.length) { toast2('请先填写监控群与用户', 'err'); return; }
    }
    FOLLOW.busy = true;
    /* 先保存当前表单，再切换，保证后端拿到最新任务 */
    var chain = FOLLOW.save(true) || Promise.resolve(null);
    chain.then(function () {
      return fetch(_FW_BASE() + '/api/follow/toggle', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: target })
      }).then(function (r) { return r.json(); });
    }).then(function (r) {
      FOLLOW.busy = false;
      if (r && r.code === 0) {
        toast2(r.msg || '已切换', 'ok');
      } else {
        toast2((r && r.msg) || '切换失败', 'err');
      }
      return FOLLOW.load(true);
    }).catch(function (e) {
      FOLLOW.busy = false;
      toast2('切换失败: ' + e.message, 'err');
    });
  };

  /* ---------- 测试提取 ---------- */
  FOLLOW.extract = function (i) {
    var t = FOLLOW.tasks[i];
    if (!t) return;
    if (!String(t.group || '').trim()) { toast2('请先填写监控群', 'err'); return; }
    if (!String(t.user || '').trim()) { toast2('请先填写监控用户', 'err'); return; }
    var box = $q('[data-fw-result="' + i + '"]');
    if (box) box.innerHTML = '<span class="fw-res is-loading">正在提取对方最近一期下注…</span>';
    fetch(_FW_BASE() + '/api/follow/extract', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ group: t.group, user: t.user })
    }).then(function (r) { return r.json(); })
      .then(function (r) {
        if (r && r.code === 0 && r.data) {
          var d = r.data;
          if (box) {
            box.innerHTML = '<span class="fw-res is-ok">✓ 提取成功</span>' +
              '<div class="fw-res__detail">' +
              '<span>群：' + esc(d.group_title || t.group) + '</span>' +
              '<span>用户：' + esc(d.user_name || t.user) + '</span>' +
              '<span>期号：' + esc(d.issue || '--') + '</span>' +
              '<span>识别注：<code>' + esc(d.bet_text || '--') + '</code></span>' +
              '</div>';
          }
          toast2('提取成功', 'ok');
        } else {
          if (box) box.innerHTML = '<span class="fw-res is-err">✗ ' + esc((r && r.msg) || '未提取到有效投注') + '</span>';
          toast2((r && r.msg) || '未提取到有效投注', 'err');
        }
      })
      .catch(function (e) {
        if (box) box.innerHTML = '<span class="fw-res is-err">✗ 请求失败: ' + esc(e.message) + '</span>';
      });
  };

  /* ---------- 刷新统计 ---------- */
  FOLLOW.refreshStats = function () {
    fetch(_FW_BASE() + '/api/follow/stats', { cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (r) { if (r && r.code === 0) { FOLLOW.stats = r.data; FOLLOW.paintStats(); } })
      .catch(function () {});
  };

  /* ---------- 输入绑定（事件委托） ---------- */
  document.addEventListener('input', function (e) {
    var el = e.target;
    if (!el || !el.getAttribute) return;
    var f = el.getAttribute('data-fw-field');
    if (!f) return;
    var i = parseInt(el.getAttribute('data-fw-i'), 10);
    if (isNaN(i)) return;
    if (f === 'enabled') FOLLOW.setField(i, 'enabled', el.checked);
    else FOLLOW.setField(i, f, el.value);
  }, true);

  document.addEventListener('change', function (e) {
    var el = e.target;
    if (!el || !el.getAttribute) return;
    var f = el.getAttribute('data-fw-field');
    if (f === 'enabled') {
      var i = parseInt(el.getAttribute('data-fw-i'), 10);
      FOLLOW.setField(i, 'enabled', el.checked);
    }
  }, true);

  /* ---------- 挂载 ---------- */
  var _rv = window.renderView || renderView;
  window.renderView = function (name) {
    _rv(name);
    if (name === 'follow') { FOLLOW.load(false); }
  };
  function _fwBootWatch() {
    var host = $q('[data-fw-list]');
    if (host) { FOLLOW.load(false); return true; }
    return false;
  }
  if (typeof MutationObserver !== 'undefined' && document.body) {
    var _mo = new MutationObserver(function () { if (_fwBootWatch()) { _mo.disconnect(); } });
    _mo.observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { setTimeout(_fwBootWatch, 0); });
  } else {
    setTimeout(_fwBootWatch, 0);
  }

  /* ---------- 动作分发（供 handleAction 代理） ---------- */
  FOLLOW.action = function (action, el) {
    var i = parseInt((el && el.getAttribute ? el.getAttribute('data-fw-i') : 0), 10);
    if (isNaN(i)) i = 0;
    switch (action) {
      case 'fw-add':
        if (FOLLOW.tasks.length >= FOLLOW.maxTasks) { toast2('最多 ' + FOLLOW.maxTasks + ' 个任务', 'err'); return; }
        FOLLOW.tasks.push(FOLLOW.blankTask(FOLLOW.tasks.length + 1));
        FOLLOW.paint();
        break;
      case 'fw-del':
        if (FOLLOW.tasks.length <= 1) { toast2('至少保留一个任务', 'err'); return; }
        FOLLOW.tasks.splice(i, 1);
        FOLLOW.paint();
        FOLLOW.save(true);
        break;
      case 'fw-mode':
        FOLLOW.setField(i, 'mode', (el && el.getAttribute) ? el.getAttribute('data-mode') : 'ratio');
        FOLLOW.paint();
        break;
      case 'fw-extract':
        FOLLOW.extract(i);
        break;
      case 'fw-save':
        FOLLOW.save(false);
        break;
      case 'fw-toggle':
        FOLLOW.toggle();
        break;
      case 'fw-retry':
        FOLLOW.load(true);
        break;
      default:
        break;
    }
  };

  /* ---------- 点击委托兜底（防止 handleAction 未接住） ---------- */
  document.addEventListener('click', function (e) {
    var el = e.target;
    while (el && el !== document.body) {
      if (el.getAttribute) {
        var a = el.getAttribute('data-action');
        if (a && a.indexOf('fw-') === 0) { FOLLOW.action(a, el); return; }
      }
      el = el.parentNode;
    }
  }, true);

  window.__fwDebug = function () {
    return {
      loaded: FOLLOW.loaded, enabled: FOLLOW.enabled, attached: FOLLOW.attached,
      tasks: FOLLOW.tasks.length, maxTasks: FOLLOW.maxTasks,
      host: !!$q('[data-fw-list]'), url: _FW_BASE() + '/api/follow/config'
    };
  };
})();
