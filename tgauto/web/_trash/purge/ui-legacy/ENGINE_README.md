# 引擎区复刻 · 接入说明

复刻依据：`战神飞投 - 算法 预测 自动投注 (1).mht` 快照（引擎页）
范围：**仅"投注引擎"区域**，不含侧栏 / 登录 / 开奖 / 算法大厅等其他区块。

## 产物

| 文件 | 大小 | 作用 |
|---|---|---|
| `engine_section.html` | 3814 B | 引擎区静态骨架（控制卡 / 投注窗口 / Tab / 空 grid） |
| `engine_section.css` | 6675 B | 深色主题样式，色值取自快照 |
| `engine_adapter.js` | 10480 B | 渲染 12 卡 + 交互（开关 / Tab 高亮 / 计数） |

## 快照对齐点

1. **12 张策略卡全量同屏渲染**，Tab 只做高亮 + 滚动定位，不做过滤。
2. **12 个 `data-flip-id` 顺序逐字对齐**：
   `regular, follow_draw, follow_bet, algorithm_hall, smart_predict, ball_bet,
   dragon_catcher, missing_chase, rule_engine, rule_pool, mean_strategy, corr_chase`
3. **分组**：常规玩法 = 前 4 张；计划玩法 = 中间 4 张；追号玩法 = 后 4 张。
4. **深色主题**：底 `#1A2332` / 边 `#1E3A5F` / 内陷 `#0F1A2E` / 主文 `#F8FAFC`
   / 次文 `#94A3B8` / 弱文 `#64748B` / 主色 `#A855F7` / 成功 `#22C55E`。

## 接入方式（两种，任选）

### A. 独立页面（推荐先做视觉核对）
浏览器打开 `http://127.0.0.1:8899/engine_preview.html`。
该页 XHR 载入骨架 → 动态挂载 `engine_adapter.js` → `TGEngine.boot()`。

### B. 嵌入主站 `web/index.html`
在目标位置放入 `<div id="tgEngineHost"></div>`，然后：

```html
<link rel="stylesheet" href="engine_section.css">
<script src="engine_adapter.js"></script>
<script>
  // 骨架已由构建期内联则跳过此段；否则：
  fetch('engine_section.html').then(r => r.text()).then(t => {
    document.getElementById('tgEngineHost').innerHTML = t;
    window.TGEngine.boot();   // 必须显式调用：骨架注入晚于脚本加载
  });
</script>
```

**注意**：`engine_adapter.js` 加载时若 `#engGrid` 已存在会自动 boot；
若骨架是后注入的，必须在注入完成后手动 `TGEngine.boot()`，否则不会渲染。

## 已通过的自动校验

- `verify_engine.js` —— 产物 vs 快照逐字比对：**PASS 20 / FAIL 0**
  （卡数、flip-id 顺序、12 卡名、Tab 名、控制卡文本、每卡结构、开关交互、分组各 4）
- `verify_preview.js` —— 预览页端到端（含 XHR 注入时序）：**PASS 20 / FAIL 0**
- `verify_assets.js` —— 三件套自包含、无外部依赖、12 卡 id 齐全：**✅**

## 已知边界

- 沙箱内无真实浏览器，**视觉呈现（间距 / 圆角 / 阴影 / 字号）未经截图核对**，
  只能保证 DOM 结构、类名、文案、交互逻辑与快照一致。
- 开关的后端联动（`/api/strategies`）尚未接入，当前为纯前端状态。
- `SHAPE_NUM` 号码映射仍为占位值，待用竞品真实 1~27 映射核对。