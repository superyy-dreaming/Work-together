# Muse Together 开发基线

公司内部的 Muse 账号任务平台。不做积分和结算，仅管理任务、执行与用量。当前仓库是线上 MVP 的可追溯基线，以及后续开发所需的测试、设计和运维准备。

**准备工作已建立；业务缺陷尚未修复；本轮没有部署。** 6 项缺陷回归应当失败，正式发布必须等它们通过。

## 快速开始

在项目根目录执行，要求 Python 3.10 或以上，无须安装第三方依赖：

```sh
python3 scripts/dev.py start
python3 scripts/dev.py status
python3 scripts/smoke.py
```

打开 `http://127.0.0.1:18180`。以下命令显示开发数据库和凭据文件的绝对路径，不输出凭据值：

```sh
python3 scripts/dev.py paths
```

管理员令牌位于该 `credentials.json` 的 `admin_token`。这是随机生成的本地测试值，不能用于生产。界面保留线上原样，**其接入指令和部分展示地址仍硬编码生产域名，禁止把本地页面生成的指令交给真实 Muse 账号**。当前联调使用本地 HTTP 测试；修复网站时应消除这一耦合。

```sh
python3 scripts/dev.py stop
python3 scripts/dev.py reset --confirm-dev-reset
python3 scripts/dev.py start
```

`reset` 只允许固定开发目录、有效标记、服务停止、目录无未知文件时执行。它会更换全部测试凭据，清除本地样例修改，不操作生产。重复 `start` 保留原数据与凭据。

### 数据位置

源码保留在当前项目。运行数据在 `~/.local/state/muse-together/<项目路径哈希>/dev/`，权限目标为目录 0700、文件 0600。项目路径变化后视为新的开发实例，旧数据保留，需在原项目路径执行停止。

本项目位于 ExFAT 外置盘，实测初始化 SQLite 报 `SQLITE_READONLY_DBMOVED`。因此开发数据库固定放在用户目录，不通过修改 journal、锁或重试掩盖问题。参见 [文件系统约束](docs/agent-filesystem.md)。`.local/` 仅保存可再生成的测试报告和代码归档。

样例包含两个虚构账号（自主执行、提醒模式）与三种任务（待领取、执行中、待验收）。**mode 只在 fixtures 元数据中，现有数据库没有模式字段**；未启动真实 Muse，也未伪造用量。

## 测试

```sh
python3 scripts/check.py --suite baseline
python3 scripts/check.py --suite tooling
python3 scripts/check.py --suite regressions
python3 scripts/check.py
```

| 组 | 当前预期 | 作用 |
|---|---|---|
| baseline | 8 项通过 | 现有接口、权限入口和正常生命周期 |
| tooling | 7 项通过 | 配置隔离、样例保留、重建边界、备份恢复、打包白名单 |
| regressions | 6 项失败 | 真实暴露业务缺陷，退出码为 1 |
| all（默认） | 退出码为 1 | 正式发布门槛，不能跳过缺陷组 |

可加 `--report .local/reports/result.json` 保存结构化结果。详细方法和限制见 [测试说明](docs/testing.md)。

本机使用 `python3`（3.13.3）和 `/opt/homebrew/bin/python3.10` 分别验证。服务器为 3.10.12，本地 3.10 小版本记录在 [交付记录](docs/delivery.md)，不能将本地测试表述为生产运行验证。

## 工程结构

```text
app/server.py                 线上原始源码，本轮保持字节不变
scripts/dev.py                本地隔离启动、停止、样例重建
scripts/check.py              测试入口
scripts/check_drift.py         SSH 只读核对线上版本
scripts/sqlite_backup.py       一致性快照与隔离恢复校验
scripts/package.py            源码白名单打包、发布测试门槛
scripts/smoke.py               公开 GET 可用性检查
tests/                        临时数据库上的真实 HTTP 测试
PRODUCT.md / DESIGN.md        产品边界与控制台设计系统
docs/source/                  原始资料与线上版本指纹
docs/api-contract.md          现有接口和后续兼容约束
docs/backlog.md                固定优先级的开发清单
docs/console-wireframes.md    四个页面的线框和交互状态
docs/runbook.md                备份、发布、验证与回滚
docs/delivery.md               本轮实际验证证据
```

## 协作与发布

由当前仓库统一维护平台与网站代码；卢贝负责 Muse 账号接入、授权验证及联调。禁止多方直接修改生产文件。原始产品计划仅作证据，新的优先级以 [backlog](docs/backlog.md) 为准。

线上：SSH 别名 `bravo-hk`；应用 `/opt/mvp/server.py`；数据库 `/opt/mvp/mvp.db`；环境文件 `/opt/mvp/.env`；服务 `mvp-platform`；nginx 反代 18080。仓库不包含生产数据库和凭据。

```sh
python3 scripts/check_drift.py
```

发现服务器变化先比对；有同功能区修改或冲突时保留双方版本并由维护者确定合并方案。设置 Git 远端后，每次提交和推送前须 fetch。当前未创建远端。

发布前遵循 [runbook](docs/runbook.md)，正式包只收源码和静态资源。代码回滚与数据库恢复严格分开，不用旧数据库覆盖新任务。

下一轮顺序：**领取与回传正确性 → 执行记录及安全重派 → 专业运维控制台 → 鉴权定型与用量自动化。**
