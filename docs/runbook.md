# 开发、备份、发布与回滚

生产操作必须有用户发布授权，并记录具体提交和验证结果；本手册本身不构成授权。新实现是 Python 包加静态资源，不能只覆盖原 `server.py`。

## 1. 发布门槛与基线

```sh
python3 scripts/check_drift.py
git status --short
git remote -v
python3 scripts/check.py
/opt/homebrew/bin/python3.10 scripts/check.py
python3 scripts/check_frontend.py
```

有远端先 fetch 并比较；有冲突或同功能区修改先确认方案。`check_drift.py` 自动读取生产记录：尚未建立 `docs/source/production-release.json` 时检查原单文件；建立后检查 current 指向、实际进程入口、manifest、全部运行文件及意外文件。0=完全匹配且服务正常；2=变化；1=核对失败/未知。非 0 不覆盖。生产记录只能在实际切换并验证后更新。

额外门槛：逐一记录节点的服务端协议验证和真实运行证据，不能把模拟请求当作 Muse 客户端通过；所有历史 running 已完成或有批准的恢复方案，无未知执行/回传。旧全局凭据若尚未完成实名核对，保留 `LEGACY_ACCOUNT` 空值和独立 `__legacy_global__` 身份，仅接公共池任务，不与任何账号合并槽位；确认实际归属后再单独变更。存在重复接入同一执行端的可能时，不得发布定向任务或按两个独立容量调度。服务器 Python 为 3.10.12，本机 3.10.17 通过不能替代服务器候选包冒烟。

## 2. 构建与候选包演练

```sh
python3 scripts/package.py
python3 scripts/verify_package.py .local/releases/填入文件名.tar.gz
/opt/homebrew/bin/python3.10 scripts/verify_package.py .local/releases/填入文件名.tar.gz
```

打包要求干净提交、全部回归和 ES module 语法通过。白名单包含 app 下 Python 模块、static 资源和图标许可，不含 DB、环境文件、日志、凭据和开发接口。manifest 记录文件 SHA-256 与提交。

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

## 4. 首次从单文件切换为版本目录

目标结构：

```text
/opt/mvp/server.py                  原版，保留用于代码回退
/opt/mvp/mvp.db                     唯一生产 DB，路径不变
/opt/mvp/.env                       凭据，不入发布包
/opt/mvp/releases/<批准的编号>/app/ 新完整代码
/opt/mvp/current                    指向当前完整版本
```

先在操作单写明：批准提交、包哈希、发布编号、原代码哈希、现有 systemd 配置摘要和回退联系人。以下作为 root 或具备对应权限的运维执行，采用 `bash -euo pipefail`，任一步非 0 停止。

1. 停止派发并核对已有执行。旧 running 未核对时不切换；无任务窗口可在停止旧服务后再次读取数据库，确认无 queued/running，再生成最终快照。若存在活动任务，恢复旧服务并停止切换，不能改写任务状态来强行通过。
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

## 6. 代码回滚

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
