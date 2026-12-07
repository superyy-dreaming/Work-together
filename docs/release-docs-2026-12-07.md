# 接入文档统一发布记录

历史发布证据：2026-12-07 12:00:12（北京时间）。应用及文档提交 `5ec99dfcd1f263422615a078a6825d9352241215`。仅描述本次版本和验收时点，未来状态以部署指纹为准。

## 交付入口

- 在线指南：`https://ifif.1mindtech.com/static/muse-onboarding.html`。
- 同源下载：`https://ifif.1mindtech.com/static/muse-onboarding.md`。
- 详细协议：`https://ifif.1mindtech.com/static/integration.html`。
- 服务器README：`/opt/mvp/README.md` → `/opt/mvp/current/README.md`；完整维护文档目录为`/opt/mvp/current/docs/`。阅读相对链接时以完整current目录为根。

## 已统一内容

项目用途和已有能力、提醒/自主接入分支、授权范围、30秒生产与60秒验证/审核轮询、联系/执行/回传/验收/资格区别、文本/生图边界、图片上传例外、人工/辅助/规则审核、失败与重试语义。更新README、产品/界面说明、开发与测试清单、运维流程及复制配置说明。历史设计、交付与发布记录保留原事实并注明适用范围。

接入Markdown为唯一正文来源，同源生成HTML和下载副本。公开说明不含真实账号凭据、运维路径或业务历史。26份内部文档随包部署，HTTP不可直接读取。

## 发布与数据保护

- release：`/opt/mvp/releases/20261207T035919Z-5ec99df`。
- previous：`/opt/mvp/releases/20261207T031313Z-8aabe39`。
- 发布包SHA-256：`e49fa54dab88de08735efa25a527e12d2024ca47906e567377d6fa7bc8635717`。
- manifest SHA-256：`6856657aec025cc74d3eb0b0f71dd88f7d9f326934a96509b20ddcd85e96adb3`。
- 完整包70个文件，其中内部文档26份。
- 一致性备份及隔离恢复：`/var/backups/mvp/verified-20261207T035919Z-5ec99df` 中的 `snapshot.db`、`restored.db`；恢复校验通过，包含图片BLOB。
- 初次无活动任务门槛阻止了切换，线上未动。核对后采用runbook第11节的纯文档兼容更新流程：固定核心模块哈希、比对业务AST、审查仅有的静态GET变更，并新增真实子进程重启恢复测试。
- 切换时有2项queued、1项running，原样保留；停双服务后及恢复服务前数据库逻辑摘要一致，无结构迁移、任务状态改写或凭据轮换。
- 发布后schema仍为1/2/3/4，未追踪running为0。Web、worker、nginx均active，worker ready，应用启动后未发现运行异常。
- nginx及worker unit未变更。重启窗口可能暂时中断HTTP，不能据此声称零停机或实际Muse客户端已自动恢复；平台的幂等恢复经隔离测试确认。

## 验证证据

- Python3.13.3与3.10.17各94项测试通过，其中8项文档测试；9项Node测试和9个ES模块语法通过。
- 本地双Python候选包验证通过；服务器以yara/Python3.10.12隔离验包通过。
- 四尺寸375/768/1024/1440px无横向溢出，正文16px，导航目标44px；目录Enter展开与锚点跳转正常，下载字节与源文档相同。
- 真实浏览器验证公网指南、Markdown下载、协议返回指南链接成功。
- 公开HTML、Markdown、协议页均200且哈希匹配；内部README、runbook直接读取404。编码越界路径在应用直连返回404，在公网由nginx先返回400，二者均拒绝访问，不能把分层拒绝误判成资料泄露。
- 设计检测器缺少HTML解析模块，已明确记录降级，未声称自动视觉检查全通过；实际浏览器补验正文对比约14.84:1、导航约4.88:1及可见焦点。
- 更新后的漂移检查覆盖70文件、进程入口、nginx、worker unit与稳定README链接。

## 回滚

本次与previous的业务逻辑和schema兼容。必要时按runbook记录切回previous并恢复双服务，不还原旧数据库。previous尚无根README，需撤下本次创建的稳定链接或保留明确的维护说明入口，不能留下悬空链接。数据库恢复仍须独立授权。

本记录形成于发布后，服务器副本保存在本次备份目录的release-note.md；不修改已经发布的不可变release。仓库白名单纳入它供下次打包使用。
