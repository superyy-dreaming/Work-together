# 生图任务生产发布记录

> 历史记录：仅描述本文日期、提交及当时验证范围；测试数量、账号状态和待办不是当前状态。当前入口见[文档索引](index.md)与[接口契约](api-contract.md)。

状态：已于 2026-12-07 11:15（北京时间）发布并验证。应用提交 `8aabe3986ff01dcfdcd53a55315a6fb8fb6060c7`。

## 版本与恢复点

- current：`/opt/mvp/releases/20261207T031313Z-8aabe39`，42 个运行文件。
- previous：`/opt/mvp/releases/20261207T005225Z-5fc5f78`。
- 发布包 SHA-256：`c685d6dd5c53252b374a25b64769a432bd507df1d12fd429fd4143fa1b8b2bb6`。
- manifest SHA-256：`fc3f0b8dcca7d2bc40a982a433fd222c3e7d63e1e0dced830ecf6052c371bc30`。
- 备份目录：`/var/backups/mvp/verified-20261207T031313Z-8aabe39`。发布前 `snapshot.db` 和隔离 `restored.db`；发布后另存含图片的 `with-images.db` 和 `with-images-restored.db`，均验证通过。
- 独立验包工具：`/opt/mvp-tools/20261207T031313Z-8aabe39`。
- 双服务与 nginx 均 active；worker ready；本次启动后的应用日志无 Traceback、Exception 或 OperationalError。

## 变更与保护

增加文字生图发布、账号单次授权、图片协议 v1、PNG 回传、私有预览下载和逐张人工验收。schema 4 只增加两张表；迁移前后原业务表行数和内容摘要一致，保留原账号配置、凭据和任务。

nginx 仅新增 `/api/tasks/images` 精确 location，上传上限 6m。原站点配置保存于备份目录的 `nginx.before.conf`；worker unit 未改变。nginx 语法检查后 reload。

- 原 nginx SHA-256：`92bc3cfb45015e712f193d87afc1a831443066ec6a6b3cf8d1f8286e45f2e369`。
- 新 nginx SHA-256：`c8662348f9baa5227531829019b1d3fe7fb79accf8add244f022bc86f9fcd88c`。
- 新漂移检查同时覆盖运行文件、Web/worker 入口、worker unit 和 nginx 配置。

## 验证

- Python 3.13.3 与 3.10.17 各 86 项通过；9 项前端测试和9个模块语法通过。
- 本地双 Python 候选包验证通过；服务器以 yara / Python 3.10.12 完整隔离验包通过。
- 本地浏览器完成发布、图片预览、下载和人工验收；375/768/1024/1440px 无横向溢出，控制台无新增错误。生产公开页面和图片协议帮助页正常。
- 生产合成任务 `f0fa113b2a4646d6`，产物 `55c2849cb7c6f0540311534c3355de79`。上传 1770843 字节 PNG，经公网 HTTPS，超过原代理默认的 1 MiB 限制。
- 图片 SHA-256：`4dadffd41a492343ff6f60c535d14466030c560f28310c879e391fd3ab82abb5`。上传/完成重试幂等，下载字节一致，未授权读取拒绝，缺少逐张确认的验收拒绝，人工确认后 accepted。
- 账号“生图发布自检（非 Muse）”已暂停；这是协议合成样本，不是 Muse 模型产物，不登记为生图自主资格通过。
- 冒烟前后原业务不变；最终共15项任务，3项待验收、12项已验收、无 queued/running。
- 发布后含图片的 Backup API 快照及隔离恢复通过。公开 GET 冒烟已同步新增任务类型；旧工具最初因写死三种类型报错，更新后本地及生产均通过。

## 回滚与剩余联调

保留 previous 和数据库，回滚执行 [runbook 第9节](runbook.md)。旧代码不能识别图片隔离与逐张验收；必须停止外部流量和双服务、核对图片任务状态，不能直接切回后开放派发。数据库恢复需要独立授权。

真实 Muse 生图工具权限、PNG 输出适配、自然 hook 触发及批准卡计数仍待卢贝按 [生图协议](image-tasks.md) 联调。本次不安装真实账号 hook，不调用生成模型、不调整其资格。
