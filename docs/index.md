# 文档索引与适用范围

本文是维护者索引，不作为公开接入指南。现行文档核对日期：2026-12-07。服务器实际版本以 current 中 release-manifest.json 为准；仓库核对记录为 source/production-release.json。文档描述的功能须经发布后才在生产生效。

## 现行文档

- [项目 README](../README.md)：项目概览、维护与文档入口。
- [新 Muse 接入指南](muse-onboarding.md)：新执行节点唯一推荐起点；其 HTML 和下载版同源生成。
- [接口契约](api-contract.md)：执行身份、基础 API 和状态机；[自主验证与审核](acceptance-and-verification.md)、[生图协议](image-tasks.md)分别维护专项约束。
- [产品约束](../PRODUCT.md)、[设计系统](../DESIGN.md)、[界面结构](console-wireframes.md)：功能边界与当前展示；后续目标须明确标注。
- [开发清单](backlog.md)、[测试说明](testing.md)、[运维手册](runbook.md)、[文件系统规则](agent-filesystem.md)。
- [本次文档统一说明](delivery-docs.md)：修正项、维护方式及验证记录。

发生矛盾时先核对实现、实际响应和发布指纹，再修正现行文档；不以文档为理由绕过授权或自动改变运行数据。执行 token、发布 token、审核 token 的权限不同。联系、执行、回传、验收、资格也不是同一状态。

## 历史设计与证据

以下内容只对其当时的日期、提交和范围成立。测试数量、账号联系状态、“未实现”等历史描述不可当作当前状态。

- [开发准备记录](delivery.md)、[控制台本地交付](delivery-console.md)。
- [自主与审核原设计](design-autonomy-and-review.md)、[对应交付](delivery-governance.md)。
- [生图交付](delivery-images.md)。
- [首次完整版本发布](release-2026-12-07.md)。
- [配置复制发布](release-2026-12-07-copy-config.md)、[联系观测发布](release-2026-12-07-contact.md)。
- [验证与审核发布](release-governance-2026-12-07.md)、[生图发布](release-images-2026-12-07.md)。
- [原版接口](source/api-contract-baseline.md)为本地历史对照；原始用户计划仅在仓库 source 下留存，不放入公开资源或普通部署包。

## 对外与内部边界

公开：生成的接入指南 HTML/Markdown、经过审核的接口帮助页及控制台静态资源。

内部：根 README、PRODUCT、DESIGN、AGENTS，及发布白名单中的维护文档。内部文档不放入 static，不通过 HTTP 提供。日志、数据库、凭据、原始用户资料不进入发布包。

接入指南与下载版由同一 Markdown 生成。接口帮助页使用专项契约进行人工核对，改动关键流程时同时运行文档检查和真实 HTTP 契约测试，不宣称脚本可自动发现全部语义矛盾。

- [账号统一与用量采集](account-unification.md)：规范身份、历史关联、执行占用和结构化采集协议。
- [账号统一交付](delivery-account-unification.md)：实现、验证与外部接入门槛。
- [账号统一发布](release-unification-2026-12-07.md)与[Yara剩余核对](yara-unification-handoff.md)。

- [2026-12-07云端同步](cloud-sync-2026-12-07.md)：云端就地改动、源码指纹与已知问题，区别于新版本发布。
