# 开发、备份、发布与回滚

本轮只建立工具和操作手册，未执行生产写入。下述“未来发布”命令仅在修复通过、目标版本明确、负责人确认发布窗口后执行。不能把手册视为即时授权。

## 当前线上边界

- `ssh bravo-hk`，服务 `mvp-platform`，应用 `/opt/mvp/server.py`。
- 服务用户 `yara`，工作目录 `/opt/mvp`，环境文件 `/opt/mvp/.env`。
- SQLite `/opt/mvp/mvp.db`，应用端口 18080；nginx 反代与 HTTPS 不在本次变更中。
- 原备份脚本直接复制活跃数据库。本轮未替换该 timer；新备份方案先在隔离环境通过，正式启用需单独部署。

## 1. 开发前与发布前

```sh
python3 scripts/check_drift.py
git status --short
git remote -v
```

drift：0=远端匹配基线且服务查询成功；2=远端源码已变化；1=查询失败或状态未知。非 0 停止覆盖，获取最新源码到单独文件比较，不重写 `app/server.py` 或基线记录。

若配置远端，先 `git fetch --all --prune` 并比较本地/远端；同区域修改或冲突交由维护者选择，不自动覆盖。没有远端不伪造 fetch 成功。

## 2. 本地验收和打包

```sh
python3 scripts/check.py
python3.10 scripts/check.py
python3 scripts/dev.py start
python3 scripts/smoke.py
```

两个完整测试命令都必须成功。当前原版因 6 个缺陷不会成功，也不允许制作正式发布包。

```sh
python3 scripts/package.py
```

工具会再次运行全部测试，要求干净 Git 和已有提交，仅包含 `app/server.py` 与静态资源白名单、`release-manifest.json`。不包含数据库、环境文件、凭据、日志、测试或开发控制接口。未来新增运行模块时必须先更新白名单和此手册，不静默漏打模块。

仅归档原版时可执行：

```sh
python3 scripts/package.py --baseline-snapshot
```

这类包 manifest 明确 `deployable:false`，名称为 `baseline-*`，**不得用于部署**。此选项不表示测试通过。

## 3. 备份与隔离恢复演练

本地开发数据的可执行演练（使用 `dev.py paths` 返回的固定数据根；不读取生产）：

```sh
python3 - <<'PY'
from datetime import datetime, timezone
from scripts.dev import DEV, STATE_ROOT
from scripts.sqlite_backup import snapshot, restore_check
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
directory = STATE_ROOT / "backup-drills" / stamp
directory.mkdir(parents=True, mode=0o700)
print(snapshot(DEV / "mvp.db", directory / "snapshot.db"))
print(restore_check(directory / "snapshot.db", directory / "restored.db"))
PY
```

生产备份必须在服务器本地执行，数据库不下载到开发仓库。将已审查的 `scripts/sqlite_backup.py` 作为运维工具放入 `/opt/mvp-tools/sqlite_backup.py`，不放进应用发布包。

未来生产备份示例（先在目标主机确认工具、目录和磁盘空间）：

```sh
umask 077
BACKUP_ID="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_DIR="/var/backups/mvp/verified-${BACKUP_ID}"
install -d -m 0700 "$BACKUP_DIR"
python3 /opt/mvp-tools/sqlite_backup.py snapshot \
  --source /opt/mvp/mvp.db --destination "$BACKUP_DIR/snapshot.db"
python3 /opt/mvp-tools/sqlite_backup.py restore-check \
  --source "$BACKUP_DIR/snapshot.db" --destination "$BACKUP_DIR/restored.db"
```

目标文件已存在即拒绝覆盖；只接受 `integrity=ok`、恢复摘要一致、`verified=true`。记录备份路径、源应用哈希、schema 版本、时间、工具版本与报告。快照可能在持续写入下耗时，超限明确失败，不把部分文件登记成成功备份。

`restore-check` 的源必须是不再变化的快照。它验证表、行数和逻辑摘要，不代表业务链路通过；复杂 schema 迁移还需在隔离服务上读取该恢复副本并跑契约验证。恢复副本不得作为线上 DB 自动切换。

## 4. 未来单文件版本发布

适用于仍只有 `app/server.py` 且**没有数据库迁移**的修复。出现静态资源、多模块、systemd 变更或 schema 迁移时，应先扩展原子发布方案并演练，不能套用这段命令。

先将正式包上传到远端独立发布目录；核验 manifest 的 `deployable:true`、Git commit、每个文件 SHA-256，并确认包内路径只在白名单，无绝对路径、`..` 或链接。记录审批版本和上线前哈希，避免核对后又有人修改生产。

以下在服务器执行，所有变量均需替换成此次已核实的值：

```sh
RELEASE_DIR="/opt/mvp/releases/填入此次发布编号"
EXPECTED_OLD_SHA="填入刚核对的线上源码SHA256"
EXPECTED_NEW_SHA="填入manifest中的源码SHA256"
test -d "$RELEASE_DIR"
test "$(sha256sum /opt/mvp/server.py | cut -d ' ' -f 1)" = "$EXPECTED_OLD_SHA"
test "$(sha256sum "$RELEASE_DIR/app/server.py" | cut -d ' ' -f 1)" = "$EXPECTED_NEW_SHA"
test ! -e "$RELEASE_DIR/server.py.before"
```

上述每条非 0 都必须停止。正式执行时使用 `bash -e` 或等效逐步检查，禁止错误后继续。

维护窗口内：

1. 卢贝暂停新派发，核对当前执行和未确认回传；不将执行中的任务自动设失败。
2. 取得并校验上述数据库一致性快照。
3. 保存旧代码并原子替换新代码（同一文件系统）。

```sh
cp --preserve=mode,ownership,timestamps /opt/mvp/server.py "$RELEASE_DIR/server.py.before"
install -o yara -g "$(id -gn yara)" -m 0644 \
  "$RELEASE_DIR/app/server.py" /opt/mvp/server.py.next
mv /opt/mvp/server.py.next /opt/mvp/server.py
systemctl restart mvp-platform
systemctl is-active mvp-platform
curl --fail --silent --show-error http://127.0.0.1:18080/api/task-definition
```

保存旧代码允许直接文件复制；复制活跃数据库必须使用 Backup API。重启期间网络中断可能使节点无法判断完成结果，须已具备完成幂等才能发布相关变更。

## 5. 上线验证

```sh
python3 scripts/smoke.py --url https://ifif.1mindtech.com
ssh bravo-hk 'systemctl is-active mvp-platform nginx'
ssh bravo-hk 'journalctl -u mvp-platform -n 80 --no-pager'
```

日志只在受控终端核对，敏感字段脱敏后才能归档。随后由卢贝配合自主节点和提醒节点逐一验证：单个合成任务、claim 响应丢失重试、finish 响应丢失重试、暂停新领取、人工验收。凭据从安全来源注入，不放命令行、历史或截图。

证据必须包含版本、节点、任务 ID、批准卡情况、结果一致性和测试时间。公开 GET 通过不等于节点全链路通过。全部完成后恢复新派发，再更新基线哈希与发布记录。

## 6. 代码回滚

触发条件：新版本服务不能启动、出现新增接口不兼容或新错误，且定位为代码回退可恢复的问题。先暂停新派发；保留故障代码、日志与当前 DB 快照。

仅当 schema 与旧版本兼容时，在同一 `RELEASE_DIR` 执行：

```sh
test -f "$RELEASE_DIR/server.py.before"
install -o yara -g "$(id -gn yara)" -m 0644 \
  "$RELEASE_DIR/server.py.before" /opt/mvp/server.py.rollback
mv /opt/mvp/server.py.rollback /opt/mvp/server.py
systemctl restart mvp-platform
systemctl is-active mvp-platform
curl --fail --silent --show-error http://127.0.0.1:18080/api/task-definition
```

**回滚代码不覆盖数据库**，保留上线期间的新任务与结果。回退到已知有并发/幂等缺陷的版本时保持停派状态，核对执行中任务，不能直接恢复自动化。

## 7. 数据恢复是独立事故操作

不能因代码错误自动恢复旧数据库。必须由负责人明确批准恢复时点与允许的数据损失，保留当前 DB 的一致性快照，暂停派发并停止写入，确认没有旧进程持有连接。

先在隔离路径用 `restore-check` 验证选定快照，再核对任务差异和回补方案。由事故操作单指定切换路径、owner/mode、旧 DB 及 WAL/SHM/journal 的保留位置和验证步骤。没有这些信息，本手册刻意不提供“一键覆盖生产 DB”命令。

验收同时检查服务、读写契约、任务与结果数量、节点旧结果处理。数据恢复失败应保持停派，不反复覆盖尝试。

## 官方依据

SQLite Online Backup API 可从活跃库取得一致性快照；Python `Connection.backup` 是此处使用的接口：

- <https://www.sqlite.org/backup.html>
- <https://docs.python.org/3.10/library/sqlite3.html#sqlite3.Connection.backup>
