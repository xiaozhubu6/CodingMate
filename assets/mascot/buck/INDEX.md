# Buck 资产包

河狸吉祥物 + 品牌标记的出图结果。矢量是唯一事实源，PNG 只是给不能吃 SVG 的位置兜底。

## 重新生成

```
node assets/mascot/buck/build.mjs [svg|png|icon|all]
```

`build.mjs` 从 `brand-workshop.html` 里切出无 DOM 的生成核（`STATES` → `markSVG` 那一段）直接调用，所以**改形象只改 brand-workshop.html 的参数**，重跑这条命令即可，资产和工坊不会分叉。依赖本机 Chrome 与 PIL 做光栅化。

## 目录

```
svg/states/{state}.svg          完整体  ≥64px
svg/states/{state}--head.svg    头部档  24–63px（去手臂、去方巾下沿）
svg/states/{state}--tiny.svg    微缩头  ≤23px（再去眉毛、门牙并成一块）
svg/mark/mark.svg               标记 ≥48px，currentColor + currentStroke，单色可印
svg/mark/mark--mid.svg          标记 24–47px，去尾部缩进条
svg/mark/mark--micro.svg        标记 ≤23px，头骨填满画布
svg/mark/icon-tile.svg          渐变底板应用图标
png/{14,20,38,88}/{state}[@2x].png
icon/icon-{16,32,64,128,256,512,1024}.png
preview.png                     四个挂载点 × 六个状态，深底/奶油底各一行
```

`{state}` ∈ `idle` `working` `waiting` `approval` `done` `error`

## 挂载点

对应 [src/codingagent/server/web/index.html](../../../src/codingagent/server/web/index.html)：

| 位置 | 尺寸 | 现在写的 | 换成 |
|---|---|---|---|
| 状态栏 agent | 14px | `assets/mascot/expr-idle.png` | `buck/svg/states/{state}--tiny.svg` |
| 会话头像 | 20px | 同一张 `expr-*.png` | `buck/svg/states/{state}--tiny.svg` |
| 欢迎页 logo | 38px | `assets/mascot/codey-head.png` | `buck/svg/states/{state}--head.svg` |
| 空态插画 | 88px | `assets/mascot/expr-idle.png` | `buck/svg/states/{state}.svg` |
| favicon / 应用图标 | 16–1024 | — | `buck/icon/icon-*.png`、`buck/svg/mark/mark--micro.svg` |

**要点**：现在 14px、20px、88px 三个位置共用同一个 `expr-*.png`，一张图被拉三倍，是这次要修的点。SVG 按档位分文件，嵌入时必须按渲染尺寸选文件，不能一张通吃。

## 事件名 → 形象

`CODEY_EXPR` 有 9 个事件名，形象只有 6 个：

| 事件 | 形象 |
|---|---|
| idle / ready | `idle` |
| running / planning / reading | `working` |
| paused / waitinginput | `waiting` |
| waitingapproval | `approval` |
| completed / started | `done` |
| failed / cancelled | `error` |

## 状态怎么表达

只有四个变量在动：**眼形 / 眉角 / 体倾 / 掌型**（垂手 · 举臂 · 合十 · 抱胸 · 挥手 · 垂握）。嘴型全状态共用一条 w 笑线，不随状态改——吐舌和撇嘴只存在于位图草稿里。绘制顺序固定为身 → 臂 → 头，举手从耳侧探出而不切过脸。

## 色板

`#17191F` 深空黑 · `hsl(43 88% 55%)` 向日葵金 · `#98613E` 猴子棕 · `#F1E8D9` 奶油白

四色，无渐变无投影。唯一例外是应用图标的底板渐变，那个尺寸不需要降档。
