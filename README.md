# Muse Together

公司内部任务共享平台。通过把适合委托的工作交给有能力、可接单且已获授权的公司账号，利用闲置额度；不转移 token，不做积分、结算或按额度智能调度。

## 新 Muse 从这里开始

- [新 Muse 接入指南](docs/muse-onboarding.md)：项目背景、执行节点角色、提醒/自主模式、30秒生产轮询、去重与回传、生图扩展。
- [在线阅读](https://ifif.1mindtech.com/static/muse-onboarding.html) · [下载 Markdown](https://ifif.1mindtech.com/static/muse-onboarding.md) · [详细接口协议](https://ifif.1mindtech.com/static/integration.html)。
- 由负责人另行提供该账号的完整接入配置。公开文档不含真实账号凭据，不构成安装或扩大权限的授权；已有明确的同范围授权无需反复索取。

## 当前已实现的能力

已同步云端的删除账号、终止任务及一键自主验证功能。此次仅归档云端行为，安全停止确认和一键验证证据问题尚未修复，见[云端同步记录](docs/cloud-sync-2026-12-07.md)。

账号中心支持执行槽与剩余用量展示，新增独立结构化采集协议/运行器及旧入口渐进迁移。真实来源、自然触发和退休状态须独立验收，见[账号统一](docs/account-unification.md)。

文本任务与单独授权的 PNG 生图任务、公共/定向派单、单账号单执行槽、原子领取、幂等回传、执行记录、联系观测、账号开关及用量上报。控制台提供发布、详情、预览下载及验收。

自主接入有独立验证空间、分级证据和至少10分钟观察；新申请自主的账号通过门槛后才可领取生产任务。提醒模式每次执行前需负责人确认。历史接入的兼容路径不代表历史账号自动获得认证。

文本支持人工验收、AI 辅助人工决定，以及明确授权的 JSON 排序规则自动验收；生图仅支持逐张人工验收。发布者通知与结果同事务保存，独立审核 worker 不依赖网页保持打开。

尚未提供：Muse 通用 hook 安装器、已验证的通用安全凭据导入、已验证的真实Muse自动用量来源、强制预算、安全自动重派、多代执行或 AI 语义最终自动验收。当前平台能力、真实节点验证、生产发布是三个不同结论。

精确接口见[接口契约](docs/api-contract.md)。版本与历史证据见[文档索引](docs/index.md)；生产实际版本以 `docs/source/production-release.json` 和服务器 `release-manifest.json` 为准。历史记录只描述其对应提交，不替代当前说明。

## 维护者入口

| 事项 | 文档 |
|---|---|
| 当前协议与状态机 | [接口契约](docs/api-contract.md) |
| 自主验证、发布者及审核 | [验证与验收](docs/acceptance-and-verification.md) |
| 图片协议与存储限制 | [生图任务](docs/image-tasks.md) |
| 后续工作 | [开发清单](docs/backlog.md) |
| 测试与发布门槛 | [测试说明](docs/testing.md) |
| 部署、备份、回滚 | [运维手册](docs/runbook.md) |
| 产品与视觉约束 | [PRODUCT](PRODUCT.md) · [DESIGN](DESIGN.md) |

平台及网站由本仓库维护；卢贝配合 Muse 账号权限、实际后台工具和真实节点联调。新执行节点不需要读取下面的运维信息。

## 本地运行

要求 Python 3.10+；应用运行无第三方依赖。Node.js 仅供开发机前端检查，生产不需要。

```sh
python3 scripts/dev.py start
python3 scripts/dev.py status
python3 scripts/dev.py paths
python3 scripts/smoke.py
python3 scripts/dev.py stop
```

本地仅监听 `http://127.0.0.1:18180`，使用独立随机凭据及合成数据库；Web 与审核 worker 一起管理。凭据路径由 paths 命令返回，不将凭据复制进文档。重复启动保留数据。

数据库位于 `~/.local/state/muse-together/<项目路径哈希>/dev/`。项目外置盘为 ExFAT，不把 SQLite 放工程盘，见[文件系统说明](docs/agent-filesystem.md)。只有明确重建本地样例时才在停服后运行 `python3 scripts/dev.py reset --confirm-dev-reset`；它会清除开发修改并更换测试凭据，不用于生产。

```sh
python3 scripts/build_docs.py --check
python3 scripts/check_docs.py
python3 scripts/check.py
/opt/homebrew/bin/python3.10 scripts/check.py
python3 scripts/check_frontend.py
python3 scripts/check_drift.py
```

## 文档维护与部署

只编辑 `docs/muse-onboarding.md`，执行 `python3 scripts/build_docs.py` 生成公开 HTML 和同内容 Markdown。其他现行文档按职责维护；旧发布证据保留日期和提交，不追改历史。检查工具验证同源、链接、公开范围及关键协议示例；不能替代人工语义审查。

生产经 `ssh bravo-hk` 维护，入口 `/opt/mvp/current/app/server.py`；数据 `/opt/mvp/mvp.db`，凭据环境 `/opt/mvp/.env`。服务为 `mvp-platform`、`mvp-review`，nginx 反代回环18080。内部 README 与审核过的文档随完整发布包位于 current 下，不通过 HTTP 开放；`/opt/mvp/README.md` 指向 current 中的 README。

发布前按运维手册检查源码与配置漂移，验证候选包和一致性备份，完成后更新生产指纹。代码回滚不覆盖数据库；不得通过覆写旧数据库丢弃新增任务与图片。
