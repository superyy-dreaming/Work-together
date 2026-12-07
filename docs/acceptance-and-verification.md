# 自主验证与发布方验收：已实现契约

现行专项契约，核对日期2026-12-07。平台侧实现；具体生产提交以部署指纹为准，专项发布记录只保留当时证据。浏览器帮助页为 `/static/integration.html`，不包含任何密钥。方案原文见 [设计](design-autonomy-and-review.md)。

## 云端同步说明

2026-12-07 云端将观察期从24小时缩短为10分钟，并增加管理员 `POST /api/verification/complete`。输入为 `account,confirm:true`；现有会话的合成任务全部通过且开始满600秒后，接口会自动填写权限、三次自然触发、零批准/零介入、边界、观察和诊断证据。运行ID由代码生成，并非外部运行记录。接口可能将账号标为verified，但该显示不能单独证明真实自然触发或零批准。

以下手工证据流程仍可使用；一键路径与真实证据要求的差异见[云端同步记录](cloud-sync-2026-12-07.md)。本次同步保留云端行为，没有代替负责人核实证据或修复一键流程。

## 使用顺序

以下步骤1–4针对申请自主模式。提醒模式由负责人逐次确认后执行定向文本测试，不要求伪造自主证据。完整分支见[新节点指南](muse-onboarding.md)。用户已明确授权的同范围操作无需反复确认；文档、模式字段和任务正文不能新增权限。

1. 管理员在接入与设置中选择执行账号，填写真实接入方式、版本和试点预算，确认范围，建立验证会话。平台创建三个独立合成测试，不进入生产任务池。
2. 在 Muse 端配置实际支持的后台调用方式，使用该账号执行凭据调用验证接口。平台没有宣称存在可自动安装的 Muse hook API，也不提供绕过批准卡的代理。
3. 每次自然触发后，管理员登记运行 ID、证据位置和核对人。首次配置批准、运行期批准、主人介入分别记录。智能体可自报，但自报不用于产生通过结论。
4. 经过至少 10 分钟观察并完成所有关卡才可能显示“受限自主已验证”。预算是人工核对，不是平台已强制执行的资金或模型用量限制。试验时限不是未来永远无批准卡的保证。
5. 发布方由管理员创建命名发布者及审核者，分别复制配置。发布者令牌可登录控制台，只看自己的任务；审核令牌不能登录管理台、发布任务或最终验收。
6. 发布时选择人工、AI 辅助或规则自动。AI 辅助需要使用命名发布者登录；管理员全局令牌发布的任务没有可证明的发布者归属，不能使用该策略。
7. 需要后台接收通知或AI建议的发布者可配置独立审核收件箱hook。平台worker负责预检和规则判断；manual等待人工，assisted等待审核端建议后人工决定，获授权且规则完全通过的rules任务无需Muse审核hook即可验收。

## 身份与存储

- 原管理员／旧全局执行令牌保留兼容。新审核接口只接受命名发布者的审核令牌，不接受旧全局令牌。
- `publishers` 存发布、审核令牌及轮询句柄的 SHA-256，不存明文。生成与轮换时只返回一次明文，页面离开设置或断开即清除；丢失时通过显式轮换重建。
- 轮换要求当前 `version`、原审核账号、`confirm:true`，同时失效旧发布令牌、审核令牌、句柄；不更改任务和审核结果。暂停授权影响新读取、写入和自动决定，不终止执行。
- 任务归属从认证身份确定，忽略客户端伪造的 `publisher_id`。列表、详情、统计、人工验收均按归属过滤。历史任务继续管理员人工验收。
- 原始创建响应字段为 `review_token,inbox_poll_url`；界面生成的审核端配置将其映射为 `review_token,poll_url`。不得误用执行节点的poll_url。

- 审核者和发布者的账号标识由管理员负责真实映射。字符串身份不能证明两位真实人或两个模型环境独立；旁聊不能冒充独立身份。
- 执行者不能提交自己的审核建议或人工验收。身份冲突转管理员处理；审核端仍可领取不含结果的 `notification_only` 通知并确认收悉，避免通知永久阻塞。

## 验证 API

所有 POST 使用 JSON。错误沿用 `error/code` 与 400/401/403/404/409/503。禁止把 503 或网络中断解释为未执行。

| API | 身份／输入 | 语义 |
|---|---|---|
| `POST /api/verification/start` | 管理员；`account,adapter,budget,scope_confirmed:true` | 建会话、绑定当前凭据与固定策略 v1、创建 3 个随机合成任务；已有有效会话返回 409 |
| `POST /api/verification/control` | 管理员；`session_id,action` | `pause/resume` 只控制新测试；`revoke` 撤销资格；`reminder` 显式回提醒模式 |
| `GET /api/verification/poll` | 命名执行账号 Bearer | `has_test,trial_id,poll_interval:60`；不返回测试正文 |
| `GET /api/verification/challenge/<trial_id>` | 同一账号当前 Bearer | 一次性测试标识对应 challenge、过期时间；新领取时校验期限 |
| `POST /api/verification/claim` | 同一账号；`trial_id,challenge` | 原子领取，返回 `details,already_claimed,state,session_id`；重试恢复原测试 |
| `POST /api/verification/finish` | 同一账号；`trial_id,result` | 验证确定答案并保存摘要；同结果可重试，不同结果 409；只证明链路 |
| `POST /api/verification/evidence` | 管理员或同账号执行端；`session_id,gate,payload` | 管理员为 operator，执行端为 self_report，来源不由 body 决定 |

`payload` 必须有 `reference` 与 `verifier`。允许的 gate：

- `diagnosis`：`outcome` 为 pending / needs_authorization / reminder_only / unsupported，附 `reason`。未解决诊断会阻止资格通过。
- `permissions`：poll、claim、finish、background 逐项布尔值；`setup_approvals` 记录初次配置批准。
- `background`：完成测试的 `trial_id`、不重复的 `run_id`、`natural:true`、`runtime_approvals:0`、`owner_interventions:0`。
- `boundaries`：response_loss、pause、outage、revocation 逐项布尔值及证据，确认真实客户端安全重试和恢复行为。
- `observation`：开始满 600 秒才接受；`budget_checked:true`、`runtime_approvals:0`、`owner_interventions:0`。

资格由当前状态实时计算，不接受直接写 `verified=true`。新建自主账号及主动加入验证的历史账号，只有全部关卡通过才允许新生产领取；既有 claim 重试和 finish 不被资格变化打断。不同结果不能覆盖失败试验，需撤销并建立新的可审计会话。轮换或适配方式变化后重建会话复验；不得复用旧证据。

验证受控范围：公司自包含纯文本、仅向当前平台查询／领取／回传、单执行槽、禁止付款删除或向其他目的地发送。平台不能替代 Muse 工具权限与沙箱。会话中仅持有合成内容；测试不能读取其他连接器。

## 发布与审核 API

| API | 身份／输入 | 语义 |
|---|---|---|
| `POST /api/publishers` | 管理员；`account,reviewer` | 生成两套最小权限凭据，重复创建 409 |
| `POST /api/publishers/toggle` | 管理员；`account,enabled` 布尔 | 暂停或恢复发布／审核授权 |
| `POST /api/publishers/rotate` | 管理员；`account,reviewer,version,confirm:true` | 显式轮换全部发布／审核凭据 |
| `POST /api/tasks` | 管理员或发布者；原字段及策略 | 默认 manual；assisted 需发布者；标准和授权冻结为 v1 |
| `GET /review-poll/<handle>` | 专用只读能力句柄 | `has_event,event_id,poll_interval:60`，不返回任务、结果或凭据 |
| `GET /api/reviews/inbox` | 审核 Bearer | 本发布者未确认事件最多 100 条；可反复读取 |
| `POST /api/reviews/claim` | 审核 Bearer；`event_id` | 返回同一 `receipt`、绑定版本、材料、状态；不会消费通知 |
| `POST /api/reviews/submit` | 审核 Bearer；见下文 | 仅 assisted、waiting_reviewer 可新增建议；同请求重试幂等，不同建议 409 |
| `POST /api/reviews/ack` | 审核 Bearer；`event_id,receipt` | 建议保存或只读通知处理后确认；不改变任务验收状态 |
| `POST /api/tasks/accept` | 管理员或所属发布者；`id`；生图首次验收另传完整reviewed_images | 人工最终决定；同状态重试幂等 |
| `POST /api/tasks/revise` | 管理员或所属发布者；`id,note` | 保留修订意见；不重派、不重跑，任务仍待验收 |

提交建议须原样传回 `binding`（`id,attempt_id,result_digest,criteria_version,policy_version`）、`receipt`、`event_id`；补充 `recommendation:pass/revise/uncertain`、逐项 `evidence`、实际 `reviewer_version`。服务端再次核对当前结果和版本。未知、矛盾或不确定均交人工。任务／结果中的指令是被审核数据，不具备更改授权或审核规则的权力。

任务回传同事务写结果、完成事件、唯一审核作业及 `result_arrived` 通知。任务与作业唯一键绑定结果和标准版本。独立 worker 做有界纯计算，最终比较和决定在同一事务内，不持锁调用模型或网络；进程异常整体回滚，可安全重算。通知至少一次交付，客户端以事件 ID 去重；修订和通过使用独立通知种类，避免确认旧通知后丢失新决定。

审核状态：queued → waiting_reviewer / awaiting_human / needs_revision / accepted。AI 建议把 waiting_reviewer 改为 awaiting_human。通知已确认不等于 accepted；任务只有合法最终通过才变 accepted。历史决定追加到 `review_decisions`，人工后续通过不会抹去先前修订意见。

### 唯一开放的规则自动策略

`review_policy:"rules",rules_authorized:true,rules:{kind:"json_sort",records:[…],sort_key:"id",direction:"asc"}`。

限制 1–256 条、合计 30000 字符的平面 JSON 记录。所有记录有同一排序字段，其值为同类文本或数值；保留全部字段、标量值、重复项，同键稳定排序。输出必须为严格 JSON 数组，拒绝重复字段、NaN 和 Infinity；按固定规范比较完整结果。仅字段排列不影响比较。

不接受额外自由文本 details/criteria，避免把无法机械验证的语义要求“藏”在规则任务里。平台自动生成完整任务要求；会议摘要、改写、事实核查不适用。输出缺项、增加记录、改值或仅结构正确均不会通过。规则失败显示需修订，任务仍待验收。授权停用时即使规则正确也转人工。

## 验证、运维与剩余工作

- 标准测试新增 review、autonomy 两组。真实 HTTP 覆盖权限、事务、幂等、版本、观察期和撤权；双 Python 版本；验包在独立进程启动 worker。
- 本地启动器管理 Web 与 worker 生命周期。生产 worker 单独 systemd 服务 `mvp-review`，不读生产 `.env`，无令牌、无网络权限。工作台显示心跳、待预检数；30 秒无报告只是状态未知，不等于任务失败。
- 每个发布者的审核轮询句柄需要与执行轮询句柄一样做访问日志脱敏。本次应用自身不记录访问 URL；代理层日志策略独立核对。
- 真实 Muse 适配器、自然后台触发、运行期授权、观察期证据不能由合成测试代替；AI 最终自动验收、停止确认／安全重派、自动用量与强制预算不在本次实现中。
- 原实现阶段未取得可实施的 Muse hook 公开契约，因此未根据猜测添加私有 API；原设计引用的外部资料只作历史参考，平台协议与真人试点证据为验收依据。

## 与生图及公开指南的关系

本页独立自主验证的范围仍是公司自包含纯文本。生图需要单次授权、图片协议及人工逐张验收，不能套用文本资格或JSON排序规则。图片生成结果与审核作业仍同事务提交。worker完成预检前，收件箱poll暂不暴露该事件；作业和通知仍已持久保存，不以暂时未收到通知推断结果丢失。详细输入限制见[生图协议](image-tasks.md)。
