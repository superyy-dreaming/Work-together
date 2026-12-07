# 专业运维控制台设计系统

状态：现行设计约束。四页、联系观测、自主验证、审核及生图界面均已实现；各版本验证范围见[文档索引](docs/index.md)。安全重派尚未实现。

## 设计判断

**Design Read：** 公司内部任务运维工具；使用者为发布者、验收人和运维人员；体验模式为 Operate。替换既有视觉，保留产品事实、任务语义与兼容 API。采用 OJO `app-ui-ux-best-practices` 的 Convention Track，参考 GitHub Primer 的 PageLayout、表单、状态标签和降级体验模式，不使用 GitHub 品牌。

| 设计维度 | 选择 | 依据 |
|---|---|---|
| Energy | 安静，少量高对比强调 | 运维需要长时间扫描和定位异常 |
| Finish | 精确对齐、清晰边界、无纹理 | 操作可信度来自状态与布局稳定 |
| Density | 中高密度，区域间 24px | 首屏需容纳待验收和异常，不让接入表单占屏 |
| Weight | 轻边框，标题中等字重 | 保持任务内容为主，避免重阴影争夺注意力 |
| Seriousness | 明确、审慎 | 凭据轮换与任务重派有实际影响 |

现有栈为标准库 Python + SQLite，HTML/CSS/ES modules 已拆入 `app/static`。原生表单与 dialog 处理交互，无前端框架。使用 Octicons 19.43.0 的静态 SVG 子集，保留 MIT 许可及来源记录；未安装 npm 运行依赖、Tailwind 或 React。

## 信息层级与布局

导航：工作台、任务中心、账号中心、接入与设置。工作台使用紧凑的全量摘要行，然后是待核对提示、待验收与执行队列；详情承载正文、结果和执行记录。摘要使用后端全量统计，更新时间在页脚；任务搜索和分页覆盖全量记录。

详细交互及各页线框见 [console-wireframes](docs/console-wireframes.md)。

| 宽度 | 导航 | 主内容 | 详情 |
|---|---|---|---|
| 375px | 顶部菜单，原生按钮打开；同级链接纵列 | 16px 页边距，任务行转纵向条目；工具栏换行 | 独立视图与返回按钮，恢复列表位置 |
| 768px | 顶栏导航 | 24px 边距，任务列表全宽 | 点开进入详情视图，不挤压列表 |
| 1024px | 200px 侧导航 | 列表为主，24px 内边距 | 默认收起，打开替换主区；避免三栏过窄 |
| 1440px | 228px 侧导航 | 主列表 minmax(0,1fr) | 340px 详情栏；两内容区间隔 22px |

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

联系状态与任务状态分离：顶栏明确为“管理界面已连接”，账号中心展示“Muse 联系”，设置页优先展示现有账号的联系证据，再展示创建入口。使用“尚未收到轮询 / 最近有联系 / 联系待确认 / 观测暂不可用”；刷新失败显示“状态待刷新”并保留带时间的旧证据。绿色只代表展示窗口内请求到达，不用“在线”暗示自主能力。页面空闲时每 30 秒刷新；隐藏、编辑输入、复制选区、打开弹窗或证据详情时暂停，手动刷新一直可用。旧全局入口可展开核对，不与其他账号暗中合并。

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

实现采用紧凑的运维密度：主标题 28px（手机 24px），区域标题 17px，正文 14px，详情 13px，元信息 11–12px；手机输入控件 16px。数字 `font-variant-numeric:tabular-nums`。中文不加装饰性字间距，标题不强制断行；字体可随浏览器缩放。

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

该工具不需要摄影、营销插画或伪造产品截图。账号以文字标识，图标使用 Octicons 子集，版本及 SHA-512 记录在 `docs/octicons-source.json`，许可在 `app/static/icons/LICENSE.txt`。没有手绘 SVG 图标。

## 原设计能力来源与适配（历史依据）

- 已读取本地 OJO `app-ui-ux-best-practices` 及相关 token、组件、动效、审查参考；官方仓库已核对。未安装/升级技能，未宣称本地与远端逐字一致。
- 已使用 ui-ux-pro-max 的基线研究与 impeccable `shape` 的需求/状态/布局规划方法。先前生成的玻璃与营销建议不符合已确认的 Operate 场景，未采用。
- 用户明确要求系统字体和不加依赖，优先于 OJO 中外部字体与 Tailwind 配方建议；未调用 emfont 或安装字体。没有 Firecrawl 工具，参考资料通过官方网页读取；没有提取 Figma 像素参数。
- 原控制台设计阶段已读取并应用 impeccable 的 `new-work`、`operate` 与 `craft-floor`，使用 CUA 的浏览器与 Playwright 定位能力完成真实页面验收；未使用 Playwright CLI，也未引入前端组件框架。详细证据见对应日期的控制台交付记录。

官方参考（核对日期 2026-12-06）：

- <https://github.com/touchine-ojo/OJO-Design-Skills>
- <https://primer.style/product/components/page-layout/>
- <https://primer.style/product/ui-patterns/forms/>
- <https://primer.style/product/ui-patterns/degraded-experiences/>
- <https://primer.style/product/getting-started/foundations/responsive/>


## 自主验证与审核界面增量

沿用 OJO/Primer 操作型语言。设置页左列先显示联系与配置，再展示所选账号的独立验证；右列保留新账号表单并增加发布者与审核收件箱。手机顺序纵排，新增表单均有顶部标签、邻近错误和 44px 操作目标。证据表单与正在复制的凭据不被定时刷新清空。

新账号模式写作“申请自主执行（待验证）”。资格状态与联系颜色分离；历史模式不冒充授权证据。发布策略用单选下拉，规则任务切换到专门输入并要求明确授权，避免自由文本要求被规则误放行。任务详情分别呈现预检、AI 建议、人工决定与保留的决定历史。本段为验证与审核界面的约束；生图图片展示见下节，未新增视觉运行依赖。

## 生图增量

Operate / Redesign-Preserve。任务发布先选文本或生图；生图才显示提示词、比例、张数、避免内容和单次授权。原生 dialog 保持键盘与焦点语义，沿用浅色系统 token。图片列表带类型标签；详情预留图片区域，显示实际上传图片、尺寸、说明、下载和逐张核对控件。手机单列，宽详情按可用宽度排列；错误可重试、加载不假装已有图片，全部核对前验收禁用。不引入图库、前端框架或视觉依赖，不生成装饰素材。

## 接入文档阅读页

Read / Preserve。公开接入指南沿用现有浅色 token、系统字体及文档宽度；标题、目录、协议示例与模式分支优先清晰。单列正文，手机减小页边距，长代码块独立滚动，顶部提供返回、下载及详细协议链接，交互目标44px并保留键盘焦点；无动画和新运行依赖。正文由同一 Markdown 生成，源码与发布后的页面一起核对。

## 账号状态增量

账号中心各屏宽均保留平台执行占用和剩余用量；768–1199px使用双列字段、手机纵排，不隐藏核心状态。采样未知、异常、过期分别标明，余额与周期和来源同屏；只展示已授权的实际数据，不把管理员连接或旧入口联系伪装新节点联通。
