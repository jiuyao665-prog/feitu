# 飞投 / FT28 预测投注系统

一套 PC28 / 幸运28 类彩票的**开奖采集 — 算法预测 — 自动投注 — 用户与卡密管理**全链开源源码，含三个独立子项目：

| 目录 | 作用 | 技术栈 |
|---|---|---|
| `n28-frontend/` | 用户端 SPA（登录 / 注册 / 仪表盘） | 纯静态 HTML + JS |
| `tgauto/` | 主服务：开奖源、算法引擎、投注引擎、TG Bot、后台 API | Python / Flask / Telethon |
| `water/` | 水群助手：TG 多账号托管、AI 自动回复、WebApp 前端 | Python / Flask / Telethon / SQLite |

## ⚠️ 开源版说明

本仓库已做好隐私清洗，**默认不含**：

- 任何真实用户 / 管理员账号、密码哈希、登录 IP 日志
- Telegram 会话文件（`*.session`）、真实 UID 与手机号
- 数据库文件、审计日志、历史 `.bak` 备份
- 真实 SMTP 授权码、TG Bot Token、支付网关 Key、上游 API Key

代码中的真实标识符已替换为占位值（如 `1000000001`、`testuser01`），仅用于阅读，**跑起来需自行配置**。

## 环境变量

运行前必须提供下列参数（否则对应功能不可用）：

```bash
# tgauto/web/tgbot.py
export TG_BOT_TOKEN="123456:AAxxxx"

# tgauto/web/okpay_pay.py、test_pay_*.py
export OKPAY_TOKEN="your-okpay-token"

# tgauto/web/mailer.py
export SMTP_HOST="smtp.qq.com"
export SMTP_PORT="465"
export SMTP_USER="you@example.com"
export SMTP_PASS="smtp-auth-code"

# water/app.py、water/bot.py
export WATER_BOT_TOKEN="123456:AAxxxx"
```

Telethon 多账号需把 `*.session` 放进 `water/data/`，文件名格式 `u<tg_uid>.session`。
上游 28 数据源 `yu28` 的 Key 写入 `tgauto/web/yu28_key.txt`。

## 启动

### 主服务（tgauto）

```bash
cd tgauto/web
pip install -r requirements.txt
python3 api.py          # 默认 127.0.0.1:8899
```

`tgauto/` 根目录下的独立脚本：

- `pc28_source.py` / `n28_engine.py` —— 开奖采集与引擎核心
- `random_kill.py` —— 杀组合 / 随机压制
- `dragon_predict.py` —— 龙虎预测
- `autoreply.py` —— TG 自动回复

### 水群助手（water）

```bash
cd water
pip install flask telethon requests
python3 app.py
```

### 用户端（n28-frontend）

静态文件，起任意 http 服务即可：

```bash
cd n28-frontend && python3 -m http.server 8080
```

## 目录结构

```
tgauto/web/            主服务后端
  api.py               主 API 入口（Flask）
  admin_api.py         后台 API
  admin_site.py        后台静态页
  tgbot.py             TG Bot 命令处理
  tg_api.py            Telethon 封装（登录 / 建群 / 发言）
  engine_*.py          投注引擎调度与状态
  algo_store.py        算法库 CRUD
  card_store.py        卡密生成与核销
  bet_store.py         投注记录存储
  report_store.py      战绩与报表
  *_config.json        算法 / 赔率 / 投注 / 追号等配置（保留）
  test_*.py            各模块自测脚本
water/                 水群助手
  app.py               WebApp 后端
  worker.py            多账号托管 worker
  store.py             SQLite 数据层
  ai_client.py         AI 接口封装
  persona.py           人格设定
  tgdevice.py          TG 设备参数
```

## 数据文件策略

配置文件（`algos_store.json`、`bet_config.json`、`odds_config.json`、`play_default.json` 等）已保留，是**结构性默认值**，用于理解算法与参数体系。真实用户数据全部走 `.gitignore`，首次启动由程序自行生成。

## License

MIT，见 `LICENSE`。
