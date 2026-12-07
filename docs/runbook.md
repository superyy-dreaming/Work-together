# 开发、备份、发布与回滚

生产操作必须有用户发布授权，并记录具体提交和验证结果；本手册本身不构成授权。当前是Python包、静态资源和审核过的内部文档，不能只覆盖原server.py。常规发布按本节及第10节执行；第4节首次安装及第6节原单文件回退只作历史说明，不用于当前生图版本直接回退。

## 1. 发布门槛与基线

```sh
python3 scripts/check_drift.py
python3 scripts/check_docs.py
git status --short
git remote -v
python3 scripts/check.py
/opt/homebrew/bin/python3.10 scripts/check.py
python3 scripts/check_frontend.py
```

有远端先 fetch 并比较；有冲突或同功能区修改先确认方案。`check_drift.py` 自动读取生产记录：尚未建立 `docs/source/production-release.json` 时检查原单文件；建立后检查 current 指向、实际进程入口、manifest、全部运行文件及意外文件。0=完全匹配且服务正常；2=变化；1=核对失败/未知。非 0 不覆盖。生产记录只能在实际切换并验证后更新。

业务或结构变更的额外门槛（纯文档兼容更新例外见第11节）：逐一记录节点的服务端协议验证和真实运行证据，不能把模拟请求当作 Muse 客户端通过；所有历史 running 已完成或有批准的恢复方案，无未知执行/回传。旧全局凭据若尚未完成实名核对，保留 `LEGACY_ACCOUNT` 空值和独立 `__legacy_global__` 身份，仅接公共池任务，不与任何账号合并槽位；确认实际归属后再单独变更。存在重复接入同一执行端的可能时，不得发布定向任务或按两个独立容量调度。服务器 Python 为 3.10.12，本机 3.10.17 通过不能替代服务器候选包冒烟。

## 2. 构建与候选包演练

```sh
python3 scripts/package.py
python3 scripts/verify_package.py .local/releases/填入文件名.tar.gz
/opt/homebrew/bin/python3.10 scripts/verify_package.py .local/releases/填入文件名.tar.gz
```

打包要求干净提交、全部回归和 ES module 语法通过。白名单包含app下Python模块、static资源、图标许可、指定的根README/规则/设计文档和docs维护文档。只公开一个指定接入Markdown，不放开任意.md文件。内部文档不含原始用户计划、DB、环境文件、日志、凭据和开发接口。manifest 记录文件 SHA-256 与提交。

`deployable:true` 仅代表代码构建门槛已过；仍有 `production_approved:false`，不能替代真实节点证据和发布授权。`--baseline-snapshot` 用于工作区候选检查，产生 `deployable:false`，不得部署。

验包器在临时目录创建新库，检查资源并运行发布→领取→重复回传→验收。不得对生产 DB 运行它。

## 3. 一致性备份

开发数据演练：

```sh
python3 - <<'PY'
from datetime import datetime, timezone
from scripts.dev import DEV, STATE_ROOT
from scripts.sqlite_backup import snapshot, restore_check
folder = STATE_ROOT / "backup-drills" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
folder.mkdir(parents=True, mode=0o700)
print(snapshot(DEV / "mvp.db", folder / "snapshot.db"))
print(restore_check(folder / "snapshot.db", folder / "restored.db"))
PY
```

生产备份在服务器本机执行，不下载 DB。发布授权后，把审查过的 scripts 下 `__init__.py, common.py, package.py, verify_package.py, sqlite_backup.py` 放入独立 `/opt/mvp-tools/scripts/`，不混入应用代码。未来操作示例：

```sh
umask 077
BACKUP_ID="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_DIR="/var/backups/mvp/verified-${BACKUP_ID}"
install -d -m 0700 "$BACKUP_DIR"
python3 /opt/mvp-tools/scripts/sqlite_backup.py snapshot \
  --source /opt/mvp/mvp.db --destination "$BACKUP_DIR/snapshot.db"
python3 /opt/mvp-tools/scripts/sqlite_backup.py restore-check \
  --source "$BACKUP_DIR/snapshot.db" --destination "$BACKUP_DIR/restored.db"
```

必须得到 integrity=ok、逻辑摘要一致、verified=true。失败停止，不能直接 cp 活跃 DB。记录时间、源代码版本、schema 版本、备份路径及报告。旧线上 timer 的直接复制逻辑尚未更换，应作为单独运维变更处理。

## 4. 历史操作：首次从单文件切换为版本目录

目标结构：

```text
/opt/mvp/server.py                  原版，保留用于代码回退
/opt/mvp/mvp.db                     唯一生产 DB，路径不变
/opt/mvp/.env                       凭据，不入发布包
/opt/mvp/releases/<批准的编号>/app/ 新完整代码
/opt/mvp/current                    指向当前完整版本
```

先在操作单写明：批准提交、包哈希、发布编号、原代码哈希、现有 systemd 配置摘要和回退联系人。以下作为 root 或具备对应权限的运维执行，采用 `bash -euo pipefail`，任一步非 0 停止。

1. 首次升级停止派发并核对已有执行。旧 running 未核对时不切换；无任务窗口可在停止旧服务后再次读取数据库，确认无 queued/running，再生成最终快照。若存在活动任务，恢复旧服务并停止切换，不能改写任务状态来强行通过。
2. 取得备份并验证恢复。保存 `systemctl cat mvp-platform` 到服务器受限目录；不得把可能含凭据的配置直接贴入共享日志。
3. 将已核验候选包上传到 `/opt/mvp/incoming/`。在服务器先运行隔离包验证：

```sh
python3 /opt/mvp-tools/scripts/verify_package.py /opt/mvp/incoming/填入批准的包.tar.gz
```

4. 展开到新的、尚不存在的版本目录，不覆盖 current。使用相同的白名单解包函数，例如：

```sh
python3 - <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0, "/opt/mvp-tools")
from scripts.verify_package import unpack_verified
bundle = Path("/opt/mvp/incoming/填入批准的包.tar.gz")
target = Path("/opt/mvp/releases/填入批准的版本编号")
target.mkdir(parents=True, exist_ok=False)
manifest = unpack_verified(bundle, target)
if manifest.get("baseline_snapshot") or manifest.get("dirty") or not manifest.get("deployable"):
    raise SystemExit("拒绝部署非正式包")
(target / "release-manifest.json").write_text(json.dumps(manifest, indent=2))
PY
```

将版本目录设为 root 所有、目录 0755/文件 0644，服务用户 yara 只读。禁止在源码树中写 DB。再次核对原 `/opt/mvp/server.py` 哈希、批准提交及每个清单哈希；若与操作单不一致则停止。

5. 首次切换须确认 `/opt/mvp/current` 和专用 drop-in 均不存在，避免覆盖未知配置。将 target 的绝对路径记入 `RELEASE_DIR`，再设置完整版本链接：

```sh
test ! -e /opt/mvp/current
test ! -L /opt/mvp/current
test ! -e /opt/mvp/current.next
ln -s "$RELEASE_DIR" /opt/mvp/current.next
mv -T /opt/mvp/current.next /opt/mvp/current
install -d -m 0755 /etc/systemd/system/mvp-platform.service.d
test ! -e /etc/systemd/system/mvp-platform.service.d/40-muse-release.conf
cat > /etc/systemd/system/mvp-platform.service.d/40-muse-release.conf <<'CONF'
[Service]
ExecStart=
ExecStart=/usr/bin/env MVP_DB=/opt/mvp/mvp.db PORT=18080 /usr/bin/python3 /opt/mvp/current/app/server.py
CONF
systemctl daemon-reload
systemctl restart mvp-platform
systemctl is-active mvp-platform
curl --fail --silent --show-error http://127.0.0.1:18080/api/task-definition
```

保留原 unit 的用户、EnvironmentFile、工作目录和其他约束；发布前审查它们是否适配新目录。显式固定 DB/端口，凭据仍来自原环境文件。`LEGACY_ACCOUNT` 的实际值需完成台账核对后纳入同一次批准配置变更，不在手册中猜写。

新版本首次连接只新增表和索引，不改变旧表字段；迁移失败不继续放流。后续版本切换先保存 `readlink -f /opt/mvp/current`，以同一文件系统上的临时链接加 `mv -T` 原子替换 current，再重启。不要逐个复制运行中的静态文件。

## 5. 放流前验证

```sh
curl --fail --silent --show-error http://127.0.0.1:18080/static/app.js >/dev/null
python3 scripts/smoke.py --url https://ifif.1mindtech.com
ssh bravo-hk 'systemctl is-active mvp-platform nginx'
```

本机浏览器检查页面、连接、任务详情、图标和表单；服务器受控查看日志。每个真实节点的合成任务结果分别登记；claim/finish 重试、暂停拦截和跨账号隔离在隔离库完成，生产仅对明确标记的测试任务验收。提醒模式尚未经过人工确认重测时，明确登记为待联调，不宣称自主运行或零批准卡。请求只使用测试任务，凭据不放命令参数或截图。公开 GET 通过不能替代节点流程。完成后更新全包漂移检查及正式发布记录，再恢复新派发。

日志的起始时间使用带时区的时间或 `journalctl --since @<Unix秒>`。不要把 UTC 字符串去掉时区后交给服务器解析，否则可能读到切换前日志并误判本次发布异常。导出日志前遮蔽轮询句柄、令牌和客户端地址。

## 6. 代码回滚的历史路径及限制

新代码无法启动、兼容性异常或新增回归时，保持停派，保存当前 DB 一致性快照及错误证据。**代码回滚不覆盖数据库**，保留新任务和产物。

首次切换回原单文件：确认当前 drop-in 确为本次创建，将它移动到受限回滚目录（不删除其他配置），daemon-reload 并重启原 unit。命令中的备份位置必须唯一：

```sh
mv /etc/systemd/system/mvp-platform.service.d/40-muse-release.conf \
  "$BACKUP_DIR/40-muse-release.conf.disabled"
systemctl daemon-reload
systemctl restart mvp-platform
systemctl is-active mvp-platform
```

current 链接可保留用于调查；原 unit 继续运行原 `/opt/mvp/server.py`。本轮新增表对原 schema 读取兼容，但旧代码不维护 executions/events；回退期间只能停派与核对，不能恢复自动接单后再直接切回新版。若旧代码已继续写入，必须先核对记录差异和执行状态。

后续包到包回滚：恢复已记录的 previous 链接后重启，不更换 DB。每次迁移都需重新评估旧代码兼容，不能把本轮增量兼容当永久承诺。

## 7. 数据恢复独立处理

只有负责人明确批准恢复时点和可接受数据损失后，才能处理 DB 恢复。先保留当前快照、停派停写、确认无旧进程连接，隔离验证目标快照，比较并制定新任务回补方案。事故操作单明确文件路径、owner/mode、WAL/SHM/journal 保留与切换步骤。没有这些信息不提供一键覆盖生产 DB。

依据：Python `sqlite3.Connection.backup` 与 SQLite Online Backup API。源码和普通配置可以复制；活跃数据库使用一致性快照。

## 8. 自主验证／审核版本的额外发布步骤（首次安装部分仅供追溯）

此版本同时有 Web 与规则审核进程，必须以同一完整应用版本运行。发布前执行新 review、autonomy 测试组；验包器会实际创建审核作业并在独立 Python 进程验收，不能只检查语法。

首次安装 `ops/mvp-review.service` 前确认服务器该路径不存在；若存在先核对指纹，不覆盖未知配置。服务以 yara 运行，只能写 `/opt/mvp` 下运行数据，不读取 `.env`，所有执行令牌显式为空，禁用网络地址族。安装配置与程序切换是同一发布操作。

```sh
# 在服务器安装经过核对的 unit，首次安装前检查不存在。
test ! -e /etc/systemd/system/mvp-review.service
install -o root -g root -m 0644 /已核对路径/mvp-review.service /etc/systemd/system/mvp-review.service
systemctl daemon-reload
systemctl enable --now mvp-review
systemctl is-active mvp-platform mvp-review
```

切换前同时停止 Web 和已有 worker，确认无 queued/running 执行，再做 Backup API 快照和恢复校验。以 yara 执行新版 `storage.initialize`，比较所有旧业务表的行数与内容哈希；迁移只允许新增表和 schema_migrations 记录。然后原子切换 current，先启动 Web，再启动 worker。工作台 `review_worker.state` 应为 ready，服务返回的静态文件须与 manifest 一致。

线上只用明确命名的合成自检任务验证新规则自动闭环，真实 Muse 资格不得由自检设为通过。结束后将自检账号暂停，不删除原始证据，不触碰既有账号的模式、密钥、任务或验收结论。旧节点自然轮询只证明协议与联系，不冒充完成了新验证关卡。

后续发布前，漂移检查额外核对 `mvp-review`、其进程入口和 unit SHA-256。每次发布记录当前及上一个完整版本、备份位置、unit 指纹、应用包指纹与双服务状态。

**回滚时先停止审核进程**，再恢复 previous 代码链接，数据库不回滚：

```sh
systemctl stop mvp-review
ln -s /已记录的上一个完整版本 /opt/mvp/current.rollback
mv -T /opt/mvp/current.rollback /opt/mvp/current
systemctl restart mvp-platform
systemctl is-active mvp-platform
```

若回到没有 worker 的版本，执行 `systemctl disable mvp-review`；保留 unit 和审核记录供调查，不启动指向不存在脚本的服务。若回到支持审核的版本，核对 schema 兼容后才恢复 worker。旧代码不了解资格门槛、任务所有权及审核队列，回退后只能停派和核对，不能开放新自主派发或新发布者调用。故障恢复记录新旧代码期间的业务变更，修复后重启新 worker 可继续处理已持久化审核作业；不删除队列或覆盖数据库。

数据库恢复仍须独立授权。暂停 worker 不等于取消任务，未知心跳不能直接改成任务失败。

## 9. 生图版本的发布与回滚

执行新增 images 测试组。迁移 4 只加图片要求和 PNG BLOB 表；Backup API 快照和恢复校验必须含实际图片，不另复制运行期文件。

nginx 的既有 `/` 限制不足以接收 4 MiB PNG 的 base64。保存原站点配置与 SHA-256，新增精确 `location = /api/tasks/images`，只在此设置 `client_max_body_size 6m`，继承原反代上游与 Host / X-Real-IP 设置。其余 JSON 入口保留应用 512 KiB 上限。执行 `nginx -t` 后 reload，失败恢复本次保存的原文件；不修改证书或凭据。

发布后合成冒烟须经公网 HTTPS 上传超过 1 MiB 的合成 PNG，验证代理限制、旧轮询跳过、生图领取、相同回传重试、私有读取及人工验收；测试账号随后暂停。不能把合成样本记为 Muse 模型产物或授权验证。

旧版本不识别图片类型，会错误派发或验收图片任务。代码回滚前必须关闭外部入口、停止双服务并核对无生图 queued/running；保留所有图片与新增任务。存在生图活动时优先向前修复，不能自动切回旧版后放流。数据库恢复保持独立授权。协议与限制详见[生图说明](image-tasks.md)。

## 10. 当前常规发布与文档同步

适用于已经有Web、worker、图片能力的current版本。首次安装命令不能直接复用；存在的unit、nginx及稳定文档链接先核对，不覆盖未知内容。

1. 先检查工作区与远端（有远端时fetch），运行文档检查、全套Python/前端检查、候选包双版本及服务器Python隔离验包。制作不含凭据的操作单，记录提交、包/manifest指纹、previous及当前配置指纹。
2. 重新运行全包漂移检查，核对app及内部文档、Web/worker入口、nginx、unit和README链接。任何不符先比对，不能强行覆盖。
3. 常规业务更新检查无queued/running任务后，同时停Web与worker，停服后再次核对；若有活动任务，恢复服务并停止切换，不更改其状态。
4. 在服务器用SQLite Backup API取得一致性快照并验证隔离恢复，包括图片BLOB。不下载生产DB或环境文件。
5. 将经验证包解至全新release目录；核对文件清单、权限。文档更新不得产生数据库迁移或业务表变化。需要结构变更的版本遵循专项操作单。
6. 原子切换current，依次恢复Web和worker。根README和维护文档在current中；稳定入口 `/opt/mvp/README.md` 指向 `/opt/mvp/current/README.md`。首次仅在路径不存在时创建；已经存在且不同则停止处理，不覆盖。
7. 验证公开首页、协议页、指南HTML及Markdown，下载字节与源文件一致；内部 `/README.md`、`/docs/runbook.md`、遍历路径仍404。核对双服务、worker健康和所有文件指纹。纯文档发布不需要额外创建生产合成业务任务，真实HTTP全流程在隔离验包器完成。
8. 更新生产指纹及独立发布记录，记录备份、previous、检查结果。实际发布记录本身晚于被发布版本，下一次发布再纳入包，不修改已经上线的release目录。

文档发布回滚仅在本次与previous的schema和业务协议兼容时，将current切回记录的previous并恢复双服务，保留数据库、图片和新任务。README稳定链接随current自动恢复；若previous尚无README，首次操作单需提供受控的说明入口恢复方案或撤下本次新建链接，不能留下悬空链接。只撤销本次明确创建的链接，不动其他文件。图文功能版本向更老的非图片版本回退仍受第9节限制。

## 11. 纯文档兼容更新的活动任务保护

仅在以下证据全部成立时，可保留已有queued/running任务进行短暂服务重启，不要求清空队列。这是文档发布的限定流程，不适用于一般业务修复、结构迁移、鉴权、执行代次或调度变更。

- 对照当前发布包：storage、domain、presence、autonomy、images、review、worker文件摘要完全相同；service.py去除只返回配置说明的credentials方法后，AST完全相同。server.py仅允许静态文档白名单和MIME变更，所有POST/鉴权/正文处理函数AST一致；静态GET改动逐行审查。
- 不存在未追踪的历史running任务；所有活动执行均有现行executions记录。未知归属不得套用本例外。
- 全套回归及真实子进程重启测试通过：queued/running与节点、契约、事件行不变，同一执行恢复同一attempt，原结果可完成且重试幂等，队列继续可领。
- 停双服务后获取一致性快照并验证恢复；切换前后、恢复服务前，数据库逻辑摘要必须相同。不运行迁移，不取消任务，不修改队列/模式/凭据。
- 重启窗口内HTTP请求可能超时或中断，不能宣称零停机。SQLite事务和相同claim/finish重试保护结果；后续核对服务健康及已有执行记录，无证据不得推断客户端自动恢复成功。
- 出错切回已核对兼容的previous，仅恢复代码/文档入口，不恢复旧数据库。发布记录列出活动任务数量、代码等价证据、备份和恢复测试结果。

其他发布门槛、指纹检查、公开文档隔离和用户发布授权仍适用。


## 12. 账号统一版本的发布与身份切换

此版本新增schema 5（别名、迁移记录、维护控制、用量采样），未开始迁移时旧接口行为保持。先发布代码，再单独执行身份迁移，不能直接修改历史执行者。

初次发布新维护控制时旧代码尚不识别冻结标志。仅对本次增量表迁移，在确认所有running均有execution且新版对未迁移身份语义等价、真实重启回归通过后，可短暂停止Web与worker保存一致性快照。再次核对所有旧业务表摘要；初始化仅新增空表和migration版本。预置全局frozen维护控制后切换并恢复双服务，已有任务继续回传，原queued原样保留。若出现未知执行、数据差异或测试未通过，不使用此路径，不修改任务状态来强行发布。

上线后完成别名绑定和独立canary选择，解除其他账号的全局冻结。Yara旧入口停止新派发，规范账号先只接canary，canary验收后恢复该独立账号正常队列（link_ready），其他节点恢复原队列。link_ready不替代自然运行与旧hook停用核对。获取真实自然轮询、领取、回传、验收证据后执行verify，随后才停止旧hook和轮换管理员令牌。新管理员凭据只在服务器0600受控文件保存并由负责人取用，不能进入命令参数、版本库、日志或公开响应；普通节点令牌不变。

仅在verify成功且旧/新身份无活动任务时短暂停双服务进行管理员凭据切换；保留受限环境文件备份，POLL_HANDLE清空。启动后检查新管理员可管理、旧管理员401、管理员执行403、规范节点self成功，再retire及恢复正常派发。不把模拟请求当自然验证证据。

身份迁移前回滚可恢复上一兼容代码，保留新增表和业务数据；身份关联或令牌退役后优先向前修复，旧代码会忽略单槽关联及权限收紧，不能直接切回并放流。数据恢复始终另行授权。每个阶段记录原始队列和执行摘要、控制版本、身份映射、备份和验证结果。
