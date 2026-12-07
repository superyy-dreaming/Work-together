# Muse Together

公司内部的账号任务控制台，服务于发布者、验收人和运维人员。管理纯文本任务、执行记录、接单开关和上报用量，不做积分或结算。

**2026-12-07 已发布工作台重设计、6 项原有缺陷修复及执行记录基础。旧入口真实节点已完成发布前后任务链路；Alpha 提醒模式的人工执行仍待联调，零批准卡未核实。** 证据见 [生产发布记录](docs/release-2026-12-07.md)；[本地开发交付](docs/delivery-console.md)和[准备阶段记录](docs/delivery.md)保留原始阶段状态。

**同日新增自主接入验证与发布方审核闭环，已发布生产。** 支持独立证据关卡、审核收件箱、AI 辅助建议及显式授权的 JSON 排序自动验收；Muse 真实后台联调仍待完成。见 [专项发布记录](docs/release-governance-2026-12-07.md)。

## 启动与验证

要求 Python 3.10+，运行无第三方依赖。前端语法检查及正式打包额外需要开发机上的 Node.js，生产不需要 Node。

```sh
python3 scripts/dev.py start
python3 scripts/dev.py status
python3 scripts/smoke.py
python3 scripts/dev.py paths
```

打开 `http://127.0.0.1:18180`。使用 `paths` 返回的 `credentials.json` 内 `admin_token` 连接。这是本地随机测试凭据，只保留在当前浏览器页面内存，刷新后需重新连接。页面注明“本地开发 · 合成数据”，配置地址使用当前站点 origin。

```sh
python3 scripts/check.py
python3 scripts/check_frontend.py
/opt/homebrew/bin/python3.10 scripts/check.py
```

全部组必须通过，不能跳过缺陷组。详见 [测试说明](docs/testing.md)。

停止和显式重建合成样例：

```sh
python3 scripts/dev.py stop
python3 scripts/dev.py reset --confirm-dev-reset
python3 scripts/dev.py start
```

重复启动保留数据。重建仅能作用于有有效标记的固定开发目录，要求服务停止且无未知文件；会清除测试修改并更换测试凭据。

## 数据与源码

运行数据位于 `~/.local/state/muse-together/<项目路径哈希>/dev/`。项目源码所在 ExFAT 盘不用于 SQLite；处理规则见 [文件系统说明](docs/agent-filesystem.md)。项目路径改变后视为新开发实例，旧数据不会被接管。

样例包括两个虚构账号和待领取、执行中、待验收任务。模式初始化到 `node_settings`，没有真实 Muse 连接，也不伪造用量。旧版运行任务缺少执行记录时标为“历史执行待核对”，不补造执行身份。

```text
app/server.py                 HTTP 路由、输入与静态资源边界
app/service.py                身份、事务、领取回传及查询
app/storage.py                保留旧表的增量结构
app/static/                   四页控制台、CSS、ES modules、Octicons
scripts/dev.py                隔离开发环境
scripts/check*.py             测试、前端语法、生产只读指纹核对
scripts/package.py            干净提交的源码白名单打包
scripts/verify_package.py     临时目录验包与 HTTP 全链路冒烟
scripts/sqlite_backup.py       Backup API 快照与恢复验证
tests/                        临时 SQLite 上的真实 HTTP 回归
PRODUCT.md / DESIGN.md        产品边界与 OJO 控制台规范
docs/api-contract.md          已实现契约及兼容性变更
docs/backlog.md                当前进度与后续顺序
docs/runbook.md                多文件版本的发布与回滚
docs/source/                  原始资料与生产基线指纹
```

## 当前边界

- 每个账号一个执行槽；领取与身份绑定，相同领取恢复同一记录，完成重试不改写结果。
- 管理员或任务所属发布者可以人工验收；规则排序任务可在显式授权后由独立 worker 验收。AI 辅助只提交建议。创建已有账号返回冲突，轮换是独立操作。
- 全量统计与分页来自数据库；用量标明来源、上报时间和重置时间，未知不显示零。
- 执行记录包含 `attempt_id / epoch / executor`；目前每任务一代，没有心跳、停止确认或安全重派。
- 旧全局 token 暂兼容管理员与执行端双用途；`LEGACY_ACCOUNT` 未配置时明确记录为未映射身份。权限彻底拆分属于下一阶段。
- 字符串校验不是执行沙箱；付款、删除、外发、命令执行等边界还须执行端能力控制。

## 协作与发布

本仓库统一维护平台与网站；卢贝负责账号接入、授权验证及真实节点联调。原始文档仅是参考，不是生产修改授权。

线上 SSH：`bravo-hk`；生产入口 `/opt/mvp/current/app/server.py`，current 指向完整版本目录。原 `/opt/mvp/server.py` 保留用于代码回退。数据库 `/opt/mvp/mvp.db`、环境文件 `/opt/mvp/.env`、服务 `mvp-platform` 与 nginx 反代 18080 保持原路径；systemd 通过独立 drop-in 切换入口。

```sh
python3 scripts/check_drift.py
```

发布前重新核对指纹；有 Git 远端时先 fetch，冲突保留双方并确认处理方案。当前未创建远端。发布包验收与生产发布是两个独立步骤，详见 [runbook](docs/runbook.md)。

在“接入与设置”选择账号并查看配置后，可点“复制全部接入配置”取得该账号的完整 JSON：账号、模式、接单开关、凭据版本、平台与接口地址、轮询句柄、执行令牌及接入步骤。只复制该账号的执行凭据，不包含管理员令牌。浏览器拒绝复制时可展开内容手动复制；复制不会安装 hook、轮换凭据或更改账号状态。

“管理界面已连接”只表示管理数据读取成功。Muse 是否有联系请看“账号中心 → Muse 联系”或“接入与设置 → 选择账号”：最近 3 分钟内收到有效轮询显示“最近有联系”，超出窗口显示“联系待确认”，当前凭据没有记录则显示“尚未收到轮询”。时间窗口只影响展示，不改变接单或任务状态。历史领取、回传、验收另列；手动轮询也会计入，不能代替 Muse 自主执行与零批准卡验证。旧全局入口单独显示，凭据轮换后重新积累轮询证据。

下一步：**补齐 Alpha 人工联调及旧入口实名台账 → 停止核对及安全重派 → 控制台持续完善 → 鉴权定型与用量自动化**。


## 自主验证与发布方验收

在“接入与设置”选择账号后可建立独立验证会话，记录授权、三次后台运行、边界演练和 24 小时观察证据。历史自主标签不自动通过；新申请自主的账号在资格通过前不能领取生产任务，可显式转为提醒模式。当前已领取任务仍可回传。

管理员可生成发布者和审核者的两套最小权限凭据。用发布者令牌登录控制台后只查看和验收所属任务。发布时选择人工、AI 辅助或 JSON 排序规则自动验收。所有新任务的结果与审核作业同事务保存；关闭网页不丢审核，独立 `mvp-review` 进程处理规则。`dev.py start/stop` 同时管理本地审核进程。

使用与接口细节见 [自主验证和验收实现说明](docs/acceptance-and-verification.md)。这里实现的是平台协议，不是 Muse hook 安装器；真实自然触发、持续授权和零批准卡仍须账号端验证。
