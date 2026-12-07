# 测试与发布门槛

每项 HTTP 测试使用独立临时 SQLite、随机凭据和回环随机端口。加载前显式覆盖 `MVP_DB / EXEC_TOKEN / POLL_HANDLE / PORT / LEGACY_ACCOUNT`，加载后恢复调用者环境。测试直接使用真实 handler，连接由应用自身在事务结束时关闭，不再通过夹具替应用补关连接。

```sh
python3 scripts/build_docs.py --check
python3 scripts/check_docs.py
python3 scripts/check.py --report .local/reports/result.json
/opt/homebrew/bin/python3.10 scripts/check.py
python3 scripts/check_frontend.py
```

`check.py` 可用 `--suite baseline|regressions|reliability|tooling|review|autonomy|images|docs`；默认全部执行，拒绝空组、skip 和 expectedFailure。Node.js 仅用于开发机前端检查，服务器仍为纯 Python。

`check_frontend.py` 同时执行 `tests/frontend/*.test.mjs`，使用 Node 内置测试模块验证完整配置、账号隔离、地址及剪贴板成功/失败语义。正式打包会运行这组检查；生产不需要 Node.js。

| 组 | 范围 |
|---|---|
| baseline | 8 项原接口鉴权、发布/轮询/领取/回传/验收、暂停轮询及公开资源 |
| regressions | 6 项原缺陷断言，全部必须通过 |
| reliability | 跨身份回传/恢复拒绝、自然并发、单槽、重启恢复、完成重试、代次检查、轮换、全量统计/分页、输入与旧库升级 |
| tooling | 环境隔离、样例保留、重建边界、WAL 快照、恢复摘要、打包边界、完整版本、worker、nginx与内部文档漂移检测 |
| review | 发布者隔离、审核身份、规则完整校验、事务回滚、通知确认、轮换、决定历史及并发 worker |
| images | PNG校验、归属、单次授权、执行代次、重试、图片计数、私有读取与快照恢复 |
| docs | 同源生成、链接、公开白名单、下载、接口示例、发布文档隔离 |
| autonomy | 独立测试、当前凭据、自然触发证据、观察期、自报不能通过、暂停撤权及已领取任务收尾 |

R01–R06 原版失败证据保留在 [准备交付](delivery.md)。原测试断言不反转、不放宽。R05 的调度 seam 仅在无事务保护的 SELECT 后等待；新实现已开启 `BEGIN IMMEDIATE`，另以 8 个不同节点抢同一任务、同一节点抢两任务的真实 HTTP 并发覆盖事务不变量。

## 候选包验证

干净提交后：

```sh
python3 scripts/package.py
python3 scripts/verify_package.py .local/releases/填入生成的文件名.tar.gz
/opt/homebrew/bin/python3.10 scripts/verify_package.py .local/releases/填入生成的文件名.tar.gz
```

验包器拒绝链接、越界路径、未知文件、重复条目和错误哈希；写入新的临时目录，显式配置随机凭据与测试库，检查所有静态资源，再运行发布、领取、两次相同回传和验收，以及独立审核进程、发布者收件箱及验证任务领取、生图回传与逐张验收，以及公开指南/下载一致性和内部文档不可公开读取。它不访问生产，也不会把合成数据写入现有开发库。`production_approved:false` 明确表示不能据此声称生产已获准发布。

## 页面验收

使用真实开发服务器，按 375、768、1024、1440 **CSS px** 检查；不能把窗口物理像素直接当 CSS 尺寸。检查未连接、错误令牌、空搜索、正常列表、详情返回、发布、验收、暂停/恢复、遮蔽凭据、轮换取消、键盘焦点、长账号、页面无横向溢出与控制台新增错误。

固定浅色内部工具，不假称已验证独立深色主题。`prefers-reduced-motion` 下关闭 dialog 动画。页面按钮最小 44px；真实视觉与 DOM 尺寸证据见 [历史控制台交付](delivery-console.md)。

可复用经验：无 `package.json` 的浏览器 ES modules 不依赖 `node --check 文件.js` 的自动模块识别，统一通过 `node --input-type=module --check` 的 stdin 检查。语法通过仍不替代浏览器运行验收。

## 不在本地测试证明范围内

真实 Muse hook、零批准卡、外部副作用 exactly-once、安全停止与重派、用量真实性、生产数据恢复、服务器 3.10.12 全链路均需独立证据。本机 3.10.17 与 3.13.3 通过不等于生产验证完成。

官方依据：Python 标准库 `unittest`、`sqlite3.Connection.backup` 和 SQLite Online Backup API；没有 pytest、npm 构建或外部 lint，因此不声称这些检查通过。

## 文档检查边界

`build_docs.py` 只接受接入指南使用的标题、段落、无序列表、HTTPS链接与代码围栏，所有文本经HTML转义；不是通用Markdown引擎，不支持执行嵌入HTML。`check_docs.py` 检查同源、受控链接、关键说明和敏感值模式；人工仍须核对职责、历史范围和授权语义。完整测试包含新接口示例的真实HTTP验证，文档工具不访问生产写接口。公开文档浏览器验收覆盖四尺寸、目录、键盘和下载；不要求给无业务改动的文档发布创建真实任务。
