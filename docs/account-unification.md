# 账号统一与用量采集

## 展示口径

账号中心始终显示本平台执行槽：0/1 空闲、1/1 执行中及对应任务。历史归属不明、异常多执行或数据缺失显示待核对；刷新失败保留数据并标注待刷新。不能根据失联释放任务，不代表 Muse 的其他任务或设备 CPU 占用。

用量以原始已用百分比计算剩余，明确周期、采样时间、来源和重置时间；到达重置时间后剩余显示未知，上一周期记录保留。来源未提供周期不得猜测。附加额度按原始单位单独展示，不与周期额度相加。旧 /api/usage 记录标为节点上报，不能证明采集自动化。

## 节点身份与采集协议

GET /api/nodes/self 使用普通执行 token，返回 account、credential_version、mode、accept_on、permissions、execution、usage_collection 以及本账号的迁移进度；无凭据内容。管理员 token 不能用作此接口的节点身份。

POST /api/usage/report 只接收当前账号执行 token，账号由鉴权解析。成功样例：

```json
{"sample_id":"唯一采样ID","credential_version":1,"sampled_at":1796616000,"state":"ok","source":"实际工具名","source_type":"structured_tool","adapter_version":"实际适配器版本","period":"weekly","metering":"metered","used_pct":23,"reset_at":"2026-12-08T18:59:00+08:00","additional":{"remaining":3000000000,"unit":"tokens"}}
```

sampled_at 为真实采样 Unix 秒；source_type 限 official_api / structured_tool；period 限 weekly / monthly / daily / custom / unknown；metering 为 metered / unmetered / unknown。非 metered 不填 used_pct；附加额度与 reset_at 未知时省略。重置时间须带时区，不能早于采样。采样时间不超过服务端未来5分钟（只用于识别时钟异常）。禁止猜测私有接口、读取窗口或截图、推算消耗、为采集唤醒模型。

失败状态为 unavailable / unsupported / auth_required，仅携带采样标识、版本、来源、时间和 reason，不能夹带旧用量。相同账号采样ID+相同内容幂等；冲突409。采样按时间排序，晚到的旧值不覆盖新值；凭据轮换后的旧采样不能伪装当前采集。失败不删除最近成功值，不改变执行或审核状态。

GET /api/status 的节点新增 execution 和 usage_status。采集成功30分钟后标记待更新，属于展示窗口，不改变任务业务状态。来源与“近期结构化上报”仅陈述接收到的数据，不代表平台证明该来源是官方或后台自然触发已验收。

## 采集运行器

`scripts/collect_usage.py` 在执行节点本机运行，需要当前用户持有的0600 JSON配置、独立0700状态目录。它只做一次检查与回传，调度由节点已有的后台机制承载。无结构化来源时只报告 unsupported，不启动模型。

```sh
python3 scripts/collect_usage.py --config /受保护目录/本账号配置.json --state-dir /受保护目录/采集状态
python3 scripts/collect_usage.py --config /受保护目录/本账号配置.json --state-dir /受保护目录/采集状态 --event task_completed
```

配置沿用 account、platform_url、exec_token。可选 usage_source 包含 name、version、type（structured_tool或official_api）、no_model_call:true、command（绝对路径可执行程序及参数数组）。这是运维审核后的本机适配器命令，不可接受任务卡或接口下发的任意命令。此标志不代替来源审核。

适配器 stdout 必须为 JSON，包含与本账号匹配的 account 和上述 period/metering/used_pct/reset_at/additional。运行器记录采样发生时间；适配器必须现场读取，不得返回无日期缓存。未取得可靠来源前，不填写假命令，不能宣称接通。

初次立即采集，随后15分钟，任务完成事件最多每分钟触发一次；同机加锁防重复。回传前保存采样，网络结果未知优先幂等重传，不重复调用采集器。401/403、协议错误或凭据版本冲突停止并记录 halted；核对配置后以新状态目录恢复，旧目录留证。运行器不输出令牌或来源原文。服务端不强制外部调度间隔。

## Yara 迁移机制（内部）

用户确认 Yara 就是 bigyaya@be-my.love。只对该确认建立 `__legacy_global__` 到规范账号的关联，不修改 executions/events/任务正文，不转移用量证据、不自动提升自主或生图资格。

- POST /api/maintenance/dispatch：管理员提交 frozen、当前 version、reason，可选 allowed_dispatch。乐观版本检查；冻结时禁止新领取，已有执行的重试和finish继续。只允许一个指定迁移账号的排队任务作为例外。
- POST /api/migration/begin：管理员提交 account、confirm_same_identity:true。必须先冻结新派发，且旧/新身份无 running 或历史未追踪执行。重复同一目标幂等，不同目标拒绝。
- 开始后旧入口只返回 has_task:false / code:legacy_retiring，不再领取；迁移账号先只接指定验证任务，其他账号可解除冻结继续工作。原队列保留。定向验证经当前凭据实际执行并验收后，link_ready=true，独立账号恢复正常队列；这只证明任务链路，不等于自然触发核验或旧凭据退休。
- POST /api/migration/canary：管理员绑定迁移之后创建的定向待领取任务 dispatch_id，一次只能绑定一项。原有业务任务不被替换、取消或变作验证任务。
- POST /api/migration/verify：task_id、natural_poll_confirmed:true、natural_poll_evidence。必须有当前凭据至少两次普通入口轮询、迁移后由规范身份领取并验收的绑定任务；额外由负责人核对自然运行证据，服务器模拟请求不能算通过。
- verify之后方可停止旧hook、更换管理员令牌、移除POLL_HANDLE，再 POST /api/migration/retire {old_hook_stopped:true}。退役检查新管理员指纹与原指纹不同、目标凭据版本未变。旧句柄返回410；管理员不再拥有执行身份；旧令牌对管理和执行均失效。

历史入口联系和完成任务放在规范账号的迁移详情，独立入口联系仍按其实际凭据记录。统一占用和防自审同时覆盖历史别名，不能用换一个会话或令牌自审。

## 验收与未决外部条件

自动测试可证明服务端隔离、状态保存、回传协议和页面展示，不能证明真实 Muse 工具可用。交付应分开记录：代码验证、生产发布、规范身份自然执行验证、自动采集来源和连续后台采样验证。

没有结构化来源或无法控制旧hook时，保留明确的待接通/迁移中状态，不提前退役或修改管理员令牌。已退休的旧令牌不能为回滚重新启用。原始记录、队列、图片都不得回滚覆盖。
