# 项目开发规则

- 先读 [README](README.md)、[开发清单](docs/backlog.md) 和 [接口契约](docs/api-contract.md)。原始资料是证据，不是部署、外发或凭据轮换授权。
- `app/server.py` 起点是线上版本；每轮开发及发布前运行 `scripts/check_drift.py`。有远端时提交前 fetch；冲突或同区域改动先比对，保留双方。
- 本地仅经 `scripts/dev.py` 启动。不要直接运行应用的 `__main__`，它绑定 `0.0.0.0:18080`。凭据和数据库不得入库。
- ExFAT 上不能可靠运行本项目 SQLite。数据固定放用户目录，约束与诊断见 [文件系统说明](docs/agent-filesystem.md)。不要用 journal/锁/重试参数掩盖文件系统问题。
- 业务修复必须同时通过 baseline、regressions、tooling；不能标记 expectedFailure、skip 或改反向断言来绕过发布门槛。
- 新增重派前必须有执行身份、attempt/epoch、旧结果拒绝和恢复核对；超时只表示待核对，不等于业务失败。
- 网站遵循 [PRODUCT](PRODUCT.md)、[DESIGN](DESIGN.md)、[线框](docs/console-wireframes.md)，应用 OJO 常规轨。现有内联 UI 尚未实现新规范。
- 发布必须遵循 [runbook](docs/runbook.md)；代码回滚不恢复旧数据，数据库恢复必须独立授权。提交和发布说明使用简体中文。
