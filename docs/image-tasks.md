# 生图任务 v1

平台新增文字生图类型：发布结构化要求、指定账号领取、真实 PNG 回传、鉴权预览下载、人工验收。平台不调用生图模型，不代替 Muse 授权，不提供参考图上传或外链抓取。既有文本任务保持原协议。

新执行节点先读[接入指南](muse-onboarding.md)；本页维护图片专项契约。当前部署状态见[文档索引](index.md)。

## 发布与授权

控制台“发布任务 → 生图”。填写提示词、避免内容、比例、1–4 张、执行账号及验收标准，并确认负责人已授权这一次任务且核对额度。发布者也可输入完整的已接入账号。

```json
{
  "title": "新品方形配图",
  "task_type": "image",
  "assignee": "已接入的公司账号",
  "generation_authorized": true,
  "review_policy": "manual",
  "criteria": "主体完整；文字准确；无水印；符合品牌色",
  "image": {
    "prompt": "完整文字提示",
    "negative_prompt": "避免出现的内容，可空",
    "aspect_ratio": "1:1",
    "count": 1
  }
}
```

使用管理员或发布者令牌 `POST /api/tasks`。支持比例 `1:1 / 4:3 / 3:4 / 16:9 / 9:16`。授权记录绑定任务、操作身份和节点凭据版本；是负责人单次确认，不是自动测得的生图资格。生图必须人工验收，不能套用 JSON 排序规则或 AI 辅助自动判定。纯文本自主验证范围保持不变。

凭据轮换使尚未领取的生图授权过期，平台停止派发并在详情说明；重新核对后发布新任务，保留原记录。暂停、槽位及既有自主门槛仍生效，完成中的图片回传不因后来暂停而丢失。

## 执行端增量

在“接入与设置”复制账号完整配置可取得可选 `image_generation` 配置。只有适配了图片协议并取得本次生图授权的节点才使用新轮询 URL。配置复制不等于 hook 已安装。

1. `GET /poll/<handle>?image_protocol=1`：可返回文本或生图。生图返回 `task_type:image` 与结构化 `image`。不加参数的旧轮询只返回文本，不会被生图排队阻塞。
2. `POST /api/tasks/claim {"dispatch_id":"…","image_protocol":1}`。保存返回的 `attempt_id,epoch,image`；同一 attempt 重试不再次生成。
3. 使用账号已获授权的工具生成图片。遇新增批准、额度不足或付款要求时停止并报告，不绕过限制、不把工具失败伪装成完成。平台本身不保证模型只调用一次，执行端须持久化执行记录。
4. 每张图片调用 `POST /api/tasks/images`，使用执行 token：

```json
{
  "dispatch_id": "原派发编号",
  "attempt_id": "原执行编号",
  "epoch": 1,
  "slot": 1,
  "alt": "对这张实际图片的准确描述",
  "png_base64": "纯 PNG base64，不含 data: 前缀"
}
```

响应 `id,sha256,slot`。`slot` 为 1 到约定张数；每槽只保存一次。相同规范化 PNG 及说明重试幂等，不同内容拒绝覆盖。上传不释放执行槽、不进入待验收。

5. 传齐后调用原 `POST /api/tasks/finish`，生图必须带 `dispatch_id,attempt_id,epoch,result`。`result` 为文字摘要；单有文字、URL 或路径不能完成生图。摘要和图片清单共同生成完成摘要，重复相同结果成功，不同结果拒绝覆盖。

所有认证仍用 `Authorization: Bearer <exec_token>`，令牌不放 URL、提示词、截图或普通日志。节点不需要管理员凭据。

## 图片、验收及安全边界

- 每张不超过 4 MiB，每边 64–4096px；首版仅 RGB/RGBA 8 位、非交错 PNG。JPEG、WebP、调色板、动画、ICC、独立透明区块不支持，需转为 sRGB RGB/RGBA PNG。比例容许像素取整的 2% 误差。
- 检查 PNG 签名、区块 CRC、完整压缩流、尺寸、扫描行过滤器和解压总量。解压分块限额，不创建巨大像素缓存；只保留绘图及颜色所需区块，剥离 EXIF/文本等元数据。
- 单次上传 JSON 上限 6 MiB，其他 JSON 仍 512 KiB。nginx 仅上传路径放宽为 6m。没有服务端 URL 下载，避免抓取外站和 SSRF。
- `GET /api/tasks/<id>` 在顶层增加 `image,artifacts`；列表增加 `task_type`，历史记录默认为 text。图片清单不含二进制。
- `GET /api/images/<id>` 返回 PNG，只允许管理员或所属发布者；执行 token、审核 token 和其他发布者不能读取。无公共图片链接、无 token 查询参数、响应不缓存。
- 页面通过鉴权请求取得 Blob，仅在当前页内存展示并提供下载；切换任务/断开撤销对象 URL。加载失败有文字和重试，不显示“已生成”占位图。
- 完成时与原文本路径一样事务保存审核作业及发布者通知。worker 只核对技术完整性，最终须人工逐张核对；`POST /api/tasks/accept` 需追加 `reviewed_images:[全部产物ID]`。通知 ack 不代表验收。
- 当前没有替换图片、删除产物、安全重派或自动返工。本次结果不可覆盖；修订沿用既有记录意见流程。

## 存储、发布与回滚

迁移 4 只新增 `image_tasks,image_artifacts` 及版本记录，不改旧表字段。PNG BLOB 与任务在同一 SQLite 数据库，Backup API 及恢复校验覆盖二进制；发布包不含产物。单任务图片最多 16 MiB，数据库容量和备份耗时须随实际规模监控。

发布前运行 `scripts/check.py`（含 images）、双 Python 验证、前端检查、候选包冒烟及生产漂移检查。候选包冒烟覆盖生图发布、旧轮询隔离、上传、读取、完成和人工验收。

旧版本不了解生图任务隔离与逐张验收。回滚前停止 Web/worker 和新流量，核对无生图 queued/running；不能让旧版重新开放图片派发/验收。保留数据库及图片，优先向前修复；恢复数据库仍需独立授权。nginx 修改与代码版本分别保留原文件和指纹，可独立恢复配置。

## 证据范围

自动测试与页面验收使用明确标记的合成 PNG，不调用生成模型、不冒充真实 Muse 生图。真实账号须由卢贝联调：权限、自然触发、一次生成、PNG 转换/回传、人工验收与批准卡计数。通过前只能声称平台协议支持。

格式依据：W3C PNG 规范 `https://www.w3.org/TR/png-3/`；上传限制依据 nginx `https://nginx.org/en/docs/http/ngx_http_core_module.html#client_max_body_size`。本轮以官方页面和本地测试核对；未新增图片解码依赖。
