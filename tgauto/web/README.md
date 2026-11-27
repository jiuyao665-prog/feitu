# 战神飞投 - 复刻版

对齐 ft-28.com 的功能与 UI 结构。

## 文件
- `index.html`   主页面（登录 + 仪表盘 SPA，单文件）
- `api.py`       后端：开奖数据 + 投注记录 + 引擎状态（Flask）
- `pc28_source.py` 开奖源（复用上级目录）

## 启动
```bash
cd /sdcard/Download/tgauto/web
pip install flask
python3 api.py
# 浏览器打开 http://127.0.0.1:8899
```

## 功能页面
1. 首页      - 开奖刮刮乐、投注记录表、余额/盈亏/中奖率统计
2. 账号绑定  - TG 连接、投注窗口
3. 投注配置  - 9 大策略开关
4. 投注引擎  - 启停、日志、余额监控
5. 算法大厅  - 算法列表、收藏、回测
6. 开奖走势  - 走势表、遗漏、大小单双统计
7. 个人中心  - 卡密激活、改密、邀请

## 后端接口（对齐原站）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET  | /api/lottery/status | 最新开奖 |
| GET  | /api/lottery/history?limit=100 | 历史 |
| GET  | /api/lottery/trend | 走势 |
| GET  | /api/lottery/omission | 遗漏 |
| GET  | /api/betting/stats | 投注统计 |
| GET  | /api/records | 投注记录 |
| POST | /api/betting/start | 启动引擎 |
| POST | /api/betting/stop | 停止引擎 |
| GET  | /api/engine/log | 引擎日志 |
| GET  | /api/site-config | 站点配置 |
| POST | /api/auth/login | 登录 |
| GET  | /api/user/info | 用户信息 |
| POST | /api/card/use | 卡密激活 |
