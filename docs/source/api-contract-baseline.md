# 生产原版接口契约（历史快照）

> 历史原版接口，仅用于追溯；当前契约见[现行接口](../api-contract.md)。

基于 `docs/source/production-baseline.json` 的原始源码。下表是**当前事实**，不是安全正确性承诺。时间戳为 Unix 秒浮点数，JSON 请求默认空对象；当前解析和类型校验宽松，异常输入的稳定错误协议尚未建立。

## 调用方与凭据

| 类型 | 当前机制 | 限制 |
|---|---|---|
| 管理员 | `Authorization: Bearer <EXEC_TOKEN>` | 全局 token，也能调用执行接口 |
| 普通节点 | `Authorization: Bearer <nodes.token>` | 当前只校验存在，不绑定执行者 |
| 轮询 | `/poll/<handle>` 的句柄 | 属于能力凭据，会泄露 title/details，不能作为公开 URL |
| 旧全局节点 | 环境 `POLL_HANDLE` + 全局 token | 保留兼容；真实账号映射尚待与卢贝核对 |

公共响应：大多成功为 HTTP 200；鉴权失败 `401 {"error":"unauthorized"}`；未知路由 404。不能只看 HTTP 200，`ok:false` 仍表示操作未生效。

## 现有接口

| 请求 | 调用方/请求字段 | 正常响应 | 写入与异常 |
|---|---|---|---|
| `GET /` | 公开 | HTML | 内联 CSS/JS，部分接入文案硬编码生产域名 |
| `GET /api/task-definition` | 公开 | `task_types,fields,constraints` | 文案宣称无附件、链接、命令；服务端未完整实现 |
| `GET /poll/<handle>` | 句柄 | `has_task,poll_interval`；有任务额外 `dispatch_id,title,details` | 先筛 queued 与指定账号/公共池；paused 返回 false；未知句柄 404；固定间隔 30；不写领取状态、无缓存头 |
| `GET /api/status` | 管理员 | `{tasks:[],usage:[],nodes:[]}` | tasks 最近 50 条，非全量；nodes 不含凭据；无分页和全量统计 |
| `GET /api/nodes/<URL编码账号>` | 管理员 | `account,poll_handle,exec_token` | 404 unknown account；读取现有明文凭据 |
| `POST /api/tasks` | 管理员；`title,details,assignee` | `id,dispatch_id,status:"queued"` | 小写 `http://`、`https://` 拒绝 400；其他任务约束未充分校验 |
| `POST /api/tasks/claim` | 节点/管理员；`dispatch_id` | 首次 `already_claimed:false,id,title,details` | queued→running；未知派发 404；竞争下未检查 UPDATE rowcount |
| 同上重试 | 同上 | `already_claimed:true,id,status` | 无任务内容、无执行者，不证明该调用方拥有本次执行 |
| `POST /api/tasks/finish` | 节点/管理员；`dispatch_id,result,status?` | `{ok:boolean}` | 仅更新 running；status 默认 pending_acceptance，但任意字符串可写；未知/重复为 ok:false |
| `POST /api/tasks/accept` | 管理员；`id` | `{ok:boolean}` | pending_acceptance→accepted；未知/重复为 false |
| `POST /api/nodes` | 管理员；`account` | `account,poll_handle,exec_token,poll_url,install_instruction,step1,step2` | 新增或**直接轮换已有凭据**；空账号 400；既有 accept_on 保留 |
| `POST /api/nodes/toggle` | 管理员；`account,accept_on` | `{ok:boolean}` | 按 truthiness 转 1/0；仅控制轮询，不阻止直接 claim |
| `POST /api/usage` | 节点/管理员；`account,pct,reset_at` | `{ok:true}` | 任意 account 可写；account 默认 yara；reported 为服务端时间，无范围/来源校验 |

示例只使用测试占位符，不包含真实凭据：

```json
{"dispatch_id":"fixture-dispatch","result":"## 摘要\n测试内容"}
```

成功完成返回 `{"ok":true}`；不能把它解释为已验收。

## 数据与状态

当前四张表：

- `tasks(id,title,details,assignee,status,dispatch_id,result,created,updated)`：没有实际执行者、attempt、幂等摘要、心跳。
- `nodes(account,handle,token,accept_on,created)`：账号主键，handle 唯一；无模式/槽位字段。
- `usage(account,pct,reset_at,reported)`：账号主键；无来源和“未知”的结构化状态。
- `node(account,accept_on,weekly_limit,taken_week,busy)`：遗留表；当前 handler 未使用，不能在 UI 宣称这些约束已生效。

正常意图：

```text
queued --claim--> running --finish--> pending_acceptance --admin accept--> accepted
```

实际实现可被 `finish.status` 破坏。没有失败、取消、重派接口，不能把这些当作已有能力。

## 第一期目标契约（待实现）

1. 鉴权返回稳定执行身份；事务内同时核对 assignee、暂停与槽位。暂停和跨账号领取拒绝（403/409），不修改状态。
2. claim 原子争抢，rowcount 决定是否获准执行。同一身份的重试可恢复同一执行记录；其他身份不能以已领取响应恢复执行。
3. finish 只允许执行端合法状态，管理员验收独立。相同身份/派发/内容重复回传成功且不改时间；内容不同或旧执行拒绝并给可诊断冲突。
4. 接入首次创建与轮换拆开。重复创建可返回已有记录或 409，绝不轮换；轮换需独立操作并明确会使旧句柄/凭据失效。
5. HTTP/状态错误、请求 ID 与审计有稳定契约；输入类型、长度、状态枚举及用量范围统一验证。客户端不能依赖异常栈。

## 执行记录、安全重派（先于启用重派）

建议持久化 `task_id, attempt_id, epoch, executor_id, dispatch_id, status, claimed_at, heartbeat_at, finished_at, result_digest`；派发编号唯一，执行者与代次成为写入条件。具体迁移在下一轮评审。

控制面负责授权和派发；数据面保存产物；业务面处理完成和验收；观测面记录心跳/用量/日志；清理面按所有权、代次和保留策略处理记录。观测失败不能代替业务失败。

超时只增加“执行状态待核对”标记。恢复核对需证明旧执行停止或被隔离，并拒绝旧 epoch 的回传；然后才允许新 attempt。仅生成新 dispatch_id 不能停止旧执行，不能承诺任意副作用 exactly-once。

## 兼容发布

保留 `/poll/<handle>`、claim、finish 路径。阶段性增加可选字段，先验证两个现有节点可忽略字段，再切换要求。旧全局 token 不能被自动假定成 Yara 身份；先完成台账映射，再提供有审计的过渡路径。

每个节点记录：版本、模式、身份映射、试验任务 ID、重复 claim/finish 结果、暂停验证、正常运行批准卡数、可回退配置。没有单节点证据不得全量切换。

“一次性设置可授权，正常运行零批准卡、零主人介入”仅对自主模式验收；提醒模式保留人工确认，不计为自主接入通过。
