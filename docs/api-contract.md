# 生产版本接口契约

生图类型与图片回传增量见[生图任务 v1](image-tasks.md)。旧节点不加 `image_protocol=1` 只收到文本任务，图片不占用旧节点协议。

本文件保留既有节点兼容契约；自主验证与审核增量详见 [专项接口说明](acceptance-and-verification.md)。[原版契约](source/api-contract-baseline.md)仅保留作历史对照。实际节点验证范围见各版本的[历史证据](index.md)，不能将旧快照当作当前账号状态。时间戳均为 Unix 秒；浏览器按用户系统时区展示。

## 身份与兼容边界

- 管理员：`Authorization: Bearer <EXEC_TOKEN>`，保留旧全局执行用途以兼容当前路径。双用途是已知过渡限制。
- 普通节点：`Authorization: Bearer <nodes.token>`，解析为唯一账号；执行、回传、用量均核对身份。
- 轮询：`/poll/<handle>` 是能力凭据，响应仍含任务标题和正文，不是公开地址。无缓存，应用访问日志不记录句柄；nginx 日志脱敏另行实施。
- 旧全局执行身份：显式 `LEGACY_ACCOUNT`，空值记为 `__legacy_global__`。本次发布保留空值，不自动映射为 Yara。未映射身份仅能领取公共池任务，用量必须明确账号；它不与其他节点合并槽位。实名核对前不增加别名节点或据此计算额外执行容量，后续映射属于独立配置变更。

保留原请求路径及成功字段；新增字段可被旧节点忽略。以下错误行为已经改变，必须联调：暂停/占用/非本人领取拒绝，执行端不能直接验收，历史无归属执行不能直接回传，重复创建返回 409，非法输入返回结构化错误。

## 请求与响应

POST 要求 JSON 对象，普通请求正文最多 512 KiB，图片上传 `/api/tasks/images` 例外为 6 MiB；非 JSON 415，格式/字段无效 400，过大 413。错误为 `{"error":"可读说明","code":"稳定错误码"}`，常见状态是 401 身份无效、403 非本人操作、404 不存在、409 状态冲突、503 数据库暂不可用。503 或网络中断不证明操作未发生，需查询/幂等重试。

| 接口 | 调用方和字段 | 响应与状态语义 |
|---|---|---|
| `GET /`、`/static/*` | 公开 | HTML/静态资源；只读类型白名单与目录边界，不暴露数据库和配置 |
| `GET /api/task-definition` | 公开 | 保留 `task_types,fields,constraints`，task_types含整理/摘要/改写/生图，新增 `image_protocol:1`；分别说明文本及图片边界 |
| `GET /poll/<handle>` | 句柄 | 原 `has_task,poll_interval`；有任务时 `dispatch_id,title,details`；暂停、占用、自主资格未通过或无合适任务返回 false；interval为30秒，返回值不诊断具体原因。加 `?image_protocol=1` 才包含生图候选 |
| `GET /api/status` | 管理员或发布者（仅所属任务） | 保留 `tasks` 最近 50、`nodes`、`usage`；新增全量 `summary`、按状态各 5 条 `focus`、最近 8 条 `events`、`updated_at,legacy_mapped` |
| `GET /api/tasks` | 管理员或发布者（仅所属任务）；`q,status,assignee,page,limit` | `tasks,total,page,limit`；标题字面搜索，page 1–100000，limit 1–100；按创建时间/ID 倒序 |
| `GET /api/tasks/<id>` | 管理员或发布者（仅所属任务） | `task,executions,events,review,image,artifacts`；列表task带task_type，非所属或不存在404 |
| `POST /api/tasks` | 管理员或发布者；`title,details,assignee?` | 原 `id,dispatch_id,status:queued`；文本标题1–160、正文1–50000字符，拒绝正文HTTP(S)/www链接；排序规则自动生成正文。生图用 `task_type:image,image,generation_authorized,assignee,criteria`，详见生图协议 |
| `POST /api/tasks/claim` | 节点/旧全局；`dispatch_id` | 原 `already_claimed,id,title,details`，新增 `attempt_id,epoch,executor`；同身份重复返回原记录和当前 `status`；生图须 `image_protocol:1`，返回结构化image |
| `POST /api/tasks/finish` | 领取者；`dispatch_id,result,status?,attempt_id?,epoch?` | `{"ok":true}`；只允许 pending_acceptance，结果最多 200000 字符；文本可选代次字段若提供必须吻合；生图必须提供attempt_id/epoch且图片传齐，摘要绑定图片清单 |
| `POST /api/tasks/accept` | 管理员或所属发布者（禁止自审）；`id` | 仅待验收→已验收；图片首次验收另须完整 `reviewed_images`；重复已验收幂等成功；其他状态409 |
| `GET /api/nodes/<编码账号>` | 管理员 | 原 `account,poll_handle,exec_token`；新增/统一 `poll_url,credential_version,install_instruction,step1,step2,verification,image_generation`，不修改凭据 |
| `POST /api/nodes` | 管理员；`account,mode?` | 相同配置字段；只创建，已有账号 409；mode 默认 reminder，可选 autonomous/unknown |
| `POST /api/nodes/rotate` | 管理员；`account,credential_version,confirm:true` | 返回新配置、版本加一；缺确认 400、版本变化或执行中 409；旧 token/句柄立即失效 |
| `POST /api/nodes/toggle` | 管理员；`account,accept_on` | `{"ok":true}`，0/1 或布尔；既有执行可恢复领取及完成，不能新领；账号不存在 404 |
| `POST /api/usage` | 节点/管理员；`pct,account?,reset_at?` | `{"ok":true}`；节点仅自己，管理员可指定；pct 有限数值 0–100；写入服务端时间和来源 node/manual |

`mode` 不安装 hook，也不改变 Muse 授权。历史节点无新验证登记时保持原路径；新申请 autonomous 的节点以及主动建立验证会话的节点，需要通过资格门槛才能新领取生产任务。来源 `node` 仅表示节点提交，不能据此认定是官方自动采集。历史 usage 来源为 unknown。

## 状态与事务

```text
queued → [claim] running → [finish] pending_acceptance → [人工或获授权规则验收] accepted
```

claim 在 `BEGIN IMMEDIATE` 中检查指定账号、暂停、执行占用并创建唯一执行记录；部分唯一索引限制每执行者一个 running。相同身份重试恢复同一 attempt，其他身份不能获取恢复内容。`already_claimed:true` 不是新的执行许可；节点须按 attempt 持久化去重，平台不承诺模型只被唤醒一次或任意副作用 exactly-once。

finish 在同一事务内核对执行者、可选代次、任务 running，再保存结果与 SHA-256 摘要。重复的相同结果成功且不更改任务时间，包括管理员验收之后；不同结果返回 `result_conflict`。完成后释放执行槽，验收是单独的业务阶段。

## 数据升级

保留原 `tasks / nodes / usage / node` 表，新增 `node_settings / executions / events / usage_meta / schema_migrations` 及索引。首次连接在事务中初始化，失败整体回滚。

- 当前 epoch 固定为 1，每个 dispatch 只对应一个 execution。此结构是安全重派的基础，不是完整重派实现。
- 不凭 assignee 推断历史执行者；旧 running 仍保留原时间和状态，读接口返回 `needs_review:true`。
- 指定账号存在旧 running 时保守占槽。旧公共池 running 无法归属具体账号，升级前必须由执行端核对，不能仅靠数据库升级解决。
- 历史回传若缺 execution 返回 `untracked_execution`，不会凭空补授权。应在切换前完成原执行，无法完成时暂停发布并设计受审查的迁移/恢复路径。
- 原 `node` 表的 weekly_limit 等字段仍未参与调度，不能声称周上限已生效。

## 节点接入验收

提醒模式在负责人确认后做定向生产测试；新申请自主模式先经独立验证门槛，再做生产测试。已授权的同范围操作不要求重复确认，但平台模式字段不代替运行环境权限。

每个节点记录：真实账号/模式/凭据类型、明确映射、请求与响应样例（脱敏）、测试任务 ID、重复 claim/finish、暂停、跨账号拒绝、批准卡数和回退配置。服务端兼容测试与真实客户端证据分别登记。自主接入验收要求零批准卡；提醒模式人工确认不计为自主通过。账号历史联调与批准卡证据见对应日期发布记录；未有新证据时不能宣布全部节点通过。

下一阶段先做停止核对，再实现多代执行和安全重派。超时或观测缺失只能表示待核对，不能自动释放槽位、写失败或重新派发。

## 轮询联系观测增量

`GET /poll/<handle>` 的请求、鉴权和返回字段均保持不变。有效轮询完成业务读取后，独立记录到 `poll_observations`；暂停、占用、无任务的有效请求同样计入。无效句柄、管理员刷新、查看配置不计入。只保存来源、账号、句柄 SHA-256 指纹、首次/最后联系时间和已记录次数，不保存原始句柄、令牌或 IP。

`GET /api/status` 的账号新增：

- `contact`：`state` 为 `never / recent / stale / unavailable`；`first_poll_at / last_poll_at / poll_count / observation_error_at / recent_seconds`。
- `execution_evidence.last_claim`：历史最近领取的 `task_id / claimed`，没有则 null。
- `execution_evidence.last_completed`：同一历史回传任务的 `task_id / claimed / finished / accepted_at`；验收来源为真实事件，没有则 null。
- 顶层 `contact_tracking_since` 为版本 2 迁移的启用时间；`legacy_connection` 单独提供旧全局入口的账号、映射情况、联系及执行证据。禁用旧入口时为 null。

180 秒仅是“最近有联系”的展示窗口，不是心跳租约，不参与任务生命周期、接单开关或重派。轮询只证明持有句柄的请求到达，包括人工请求，不证明响应已被执行端接收、持续在线、自主执行或零批准卡。

观测写入在独立短事务中执行，禁止等待业务写锁（该连接 `busy_timeout=0`）。数据库锁竞争或存储异常时放弃该次记录、输出不含凭据的 `poll_observation_unavailable` 日志，并在本进程将该凭据标记为 `unavailable`，业务轮询仍正常返回。下一次成功记录清除错误；重启后依持久化证据重新判断。计数仅为成功保存次数，不能用于精确用量。此策略不修改业务连接的锁等待或重试参数。

每个凭据指纹独立保存，防止轮换期间旧请求覆盖新凭据证据；历史执行证据按账号展示，不声称属于当前凭据代次。新增表与迁移版本 2 对上一个版本兼容，代码回退不覆盖数据库；整体验证和生图兼容约束仍须遵守当前运维手册。


版本 3 增量迁移仅加表和索引。旧任务不猜测发布者，不补造规则策略或审核作业。新任务均冻结 `task_contracts`，`finish` 同事务写 `review_jobs` 和 `review_inbox`；审核版本绑定与独立身份见专项说明。旧节点领取、回传及用量字段保持兼容，新申请自主的节点额外返回 `autonomy_unverified` 门槛；既有节点只有主动建立验证会话才进入该门槛。

版本4只新增image_tasks/image_artifacts，二进制图片随SQLite一致性备份保存。生图授权和旧协议隔离见[生图协议](image-tasks.md)。当前公开指南及其单个Markdown下载属于静态白名单；根README、内部docs、数据库和环境文件不经HTTP公开。

当前仍无按额度加权调度、失败/取消提交、安全重派或自动用量采集。恢复不确定执行依靠同一claim/finish重试与人工核对，不编造额外接口。


账号规范身份、渐进迁移、执行占用和独立结构化用量协议见[账号统一专项](account-unification.md)。新增接口不要求旧节点马上改变文本领取或回传；仅被明确迁移的旧全局入口停止新领取。


## 云端同步的管理操作

2026-12-07新增 `POST /api/nodes/delete`（管理员，`account,confirm:true`）、`POST /api/tasks/terminate`（管理员，`id,confirm:true`），以及 `POST /api/verification/complete`（管理员，`account,confirm:true`）。任务和执行记录增加 `terminated` 状态。

当前终止直接释放平台执行槽、拒绝旧结果，不向Muse发停止指令；不能描述为真实执行已停止。删除账号会清除接入、验证和用量记录；当前只核对指定任务的未完成状态，公共池待验收结果的执行账号检查存在缺口。一键验证会生成证据字段，不能当作外部实际采证。详细边界、同步范围与未修复项见[同步记录](cloud-sync-2026-12-07.md)。
