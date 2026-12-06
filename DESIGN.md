# 专业运维控制台设计系统

状态：**规范已确定，尚未实现在页面中。** 此文件规定将来的界面，不描述当前内联 UI 的完成度。

## 设计判断

**Design Read：** 公司内部任务运维工具；使用者为发布者、验收人和运维人员；体验模式为 Operate。替换既有视觉，保留产品事实、任务语义与兼容 API。采用 OJO `app-ui-ux-best-practices` 的 Convention Track，参考 GitHub Primer 的 PageLayout、表单、状态标签和降级体验模式，不使用 GitHub 品牌。

| 设计维度 | 选择 | 依据 |
|---|---|---|
| Energy | 安静，少量高对比强调 | 运维需要长时间扫描和定位异常 |
| Finish | 精确对齐、清晰边界、无纹理 | 操作可信度来自状态与布局稳定 |
| Density | 中高密度，区域间 24px | 首屏需容纳待验收和异常，不让接入表单占屏 |
| Weight | 轻边框，标题中等字重 | 保持任务内容为主，避免重阴影争夺注意力 |
| Seriousness | 明确、审慎 | 凭据轮换与任务重派有实际影响 |

现有栈为标准库 Python + SQLite + 内联 HTML/CSS/JS，无前端框架、组件库、图标库、token 文件或需保留的品牌图片。本轮只新增规范；后续先拆静态资源，暂不添加 Tailwind、React 或视觉依赖。

## 信息层级与布局

导航：工作台、任务中心、账号中心、接入与设置。工作台默认先显示待处理异常与待验收；任务详情承载正文、结果和执行记录。所有统计标明范围与更新时间；后端未提供全量汇总前写“最近 50 条中的统计”，不能称“总任务数”。

详细交互及各页线框见 [console-wireframes](docs/console-wireframes.md)。

| 宽度 | 导航 | 主内容 | 详情 |
|---|---|---|---|
| 375px | 顶部菜单，原生按钮打开；同级链接纵列 | 16px 页边距，任务行转纵向条目；工具栏换行 | 独立视图与返回按钮，恢复列表位置 |
| 768px | 顶栏导航 | 24px 边距，任务列表全宽 | 点开进入详情视图，不挤压列表 |
| 1024px | 200px 侧导航 | 列表为主，24px 内边距 | 默认收起，打开替换主区；避免三栏过窄 |
| 1440px | 216px 侧导航 | 主列表 minmax(0,1fr) | 360px 详情栏；两内容区间隔 24px |

布局阈值：`<768` 手机；`768–1199` 双层导航/内容或侧导航/内容；`>=1200` 可用列表与详情并排。所有内容列 `min-width:0`，长账号换行，派发编号等宽且可复制。表格不可让整个页面横向滚动。

## 颜色 token

以下是项目 token，不宣称是 Primer 的逐字拷贝。

| Token | 值 | 用途 |
|---|---|---|
| `canvas` | `#F6F8FA` | 页面基底 |
| `surface` | `#FFFFFF` | 列表、正文、输入框 |
| `text` | `#1F2328` | 主文字 |
| `muted` | `#59636E` | 更新时间、辅助说明，仍满足正文对比度 |
| `border-subtle` | `#D1D9E0` | 非交互分隔，不作为唯一控件边界 |
| `border-control` | `#818B98` | 输入和次要按钮可感知边界 |
| `accent` / `focus` | `#0969DA` | 主操作、链接、焦点；蓝色用于熟悉的动作语义 |
| `accent-hover` | `#0550AE` | 主操作悬停 |
| `accent-active` | `#033D8B` | 主操作按下 |
| `selected-bg` | `#DDF4FF` | 当前导航与行选择，配合字重/边线 |
| `success-text` / `success-bg` | `#116329` / `#DAFBE1` | 已验收、保存成功 |
| `warning-text` / `warning-bg` | `#7D4E00` / `#FFF8C5` | 待核对、凭据操作影响 |
| `danger-text` / `danger-bg` | `#B42318` / `#FFEBE9` | 明确失败和危险操作 |
| `neutral-bg` | `#EAEEF2` | 暂停、未知、禁用 |

默认浅色，属于内部工具，不做装饰性深浅交替。后续若新增深色模式，需独立 token 与全状态验证，不自动反色。

文字最低 4.5:1；控件边界与焦点最低 3:1。状态始终用文字说明；“待核对”与“执行失败”不得共用同一文案。禁用不只调低 opacity，仍解释原因。边框分隔线不承担控件识别。

## 字体、间距与深度

```css
:root {
  --font-ui: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Microsoft YaHei", system-ui, sans-serif;
  --font-code: ui-monospace, "SFMono-Regular", Consolas, monospace;
  --space-1: 4px;
  --space-2: 8px;
  --space-3: 12px;
  --space-4: 16px;
  --space-6: 24px;
  --space-8: 32px;
  --radius-control: 6px;
  --radius-panel: 8px;
  --radius-badge: 999px;
  --z-sticky: 10;
  --z-menu: 20;
  --z-dialog: 30;
}
```

标题 24/32px、600；区域标题 18/26px、600；正文与表单 16/24px、400；元信息 14/22px、400。数字 `font-variant-numeric:tabular-nums`。中文不加字间距，标题不为视觉造型强制换行。

条目最小高 64px；按钮/菜单目标至少 44×44px；表单上下间隔 16px；大区间隔 24px。页面和常规容器无阴影；菜单使用 `0 4px 12px #1F23281F`，模态层 `0 12px 32px #1F232833`。不使用噪点、玻璃、像素贴纸或重阴影。

## 组件配方

本项目采用原生 CSS token 配方，暂不引入 Tailwind。以下数值是实现约束。

| 组件 | 默认 | 悬停/按下 | 焦点 | 禁用/加载 | 成功/错误 |
|---|---|---|---|---|---|
| 主按钮 | accent 底、白字、6px 角、44px 高、16px 横 padding | hover/active token，不缩放布局 | 2px focus 外框 + 2px 白间隔 | neutral-bg 与 muted 字，显示“提交中”，固定原宽，禁止重复请求 | 结果在邻近状态区显示，不只变绿/红 |
| 次按钮 | surface、text、1px border-control | canvas / neutral-bg | 同上 | 原因相邻可读 | 错误留在原操作处 |
| 输入框 | surface、text、border-control，44px 最小高，label 在上 | 保持边界稳定 | 同上 | readonly 与 disabled 明确区分；不吞值 | danger 边框 + 文字，`aria-invalid`、`aria-describedby` |
| 导航项 | 44px 目标，text，无外框 | canvas / neutral-bg | 同上 | 不展示不存在的可用页面动作 | 当前项 selected-bg + 600 字重 + aria-current |
| 状态标签 | neutral-bg、text、12px 横 padding，文字明示 | 非交互标签无 hover | 不可点击则不进 Tab | 未知写“未上报”或“待核对” | 成功/警告/失败配对 token |
| 列表条目 | surface、底部分隔、标题为真实链接 | canvas；选中 selected-bg | 链接焦点可见 | 加载不清空已有结果，列表 `aria-busy` | 行内提示，不把列表替换为空状态 |
| 容器 | surface、8px 角、1px subtle、16/24px padding | 静态无交互 | 不进 Tab | 骨架只用于首次加载 | 局部失败显示重试入口 |

全局首次加载用文本或骨架保留尺寸；刷新失败保留上次成功内容并标明“刷新失败，上次更新…”。异步成功通过 `role=status`，紧急错误用 `role=alert`。避免不断播报轮询状态。

凭据默认遮蔽；查看、复制、轮换为不同按钮。复制为空时禁用。轮换独立确认，明确影响账号和旧凭据失效，完成后展示新配置并要求联调，不能把成功轮换等同于节点已恢复。

## 动效、资产与依赖

只对必要展开/关闭使用 120ms opacity 或 transform；hover 颜色即时切换；列表更新不跳位置。`prefers-reduced-motion:reduce` 下移除过渡，功能不受影响。不使用 spring、滚动动画或 GSAP。

该工具不需要摄影、营销插画或伪造产品截图。账号以文字标识。后续图标统一采用经版本与许可核对的一个成熟库，优先已有库；当前没有安装，线框只用文字，不手绘 SVG 图标。

## 能力来源与适配

- 已读取本地 OJO `app-ui-ux-best-practices` 及相关 token、组件、动效、审查参考；官方仓库已核对。未安装/升级技能，未宣称本地与远端逐字一致。
- 已使用 ui-ux-pro-max 的基线研究与 impeccable `shape` 的需求/状态/布局规划方法。先前生成的玻璃与营销建议不符合已确认的 Operate 场景，未采用。
- 用户明确要求系统字体和不加依赖，优先于 OJO 中外部字体与 Tailwind 配方建议；未调用 emfont 或安装字体。没有 Firecrawl 工具，参考资料通过官方网页读取；没有提取 Figma 像素参数。
- 本轮不编辑 UI，因此不运行 craft-floor 的实现流程或声称新页面通过视觉 QA。下一轮实现前读 craft-floor，完成后做有界的浏览器检查。

官方参考（核对日期 2026-12-06）：

- <https://github.com/touchine-ojo/OJO-Design-Skills>
- <https://primer.style/product/components/page-layout/>
- <https://primer.style/product/ui-patterns/forms/>
- <https://primer.style/product/ui-patterns/degraded-experiences/>
- <https://primer.style/product/getting-started/foundations/responsive/>
