# 文物运输防震箱租赁召回运行演练

当展务运输协调员验证一次变更时，先用命令行运行 `PYTHONPATH=src python3 -m crate_hire demo`，核对初始回执和异常回执的 `release` 与 `state`。正常请求为 `transit box minimum:1.1m`。衬垫厚度缺失时，候选不会被提交为可租。

随后启动容器并调用 `/api/crates/availability`。用样例请求确认当前版本和 `transit_crate`，再用管理员凭据发布 `sample_data/amendment.json`。正常场景返回 `crate-reservable`。样例事故后预期状态为 `verify-crate-sizes`，恢复请求预期为 `crate-reservable`。

完成时，检查正常与事故状态的原因和观测版本都能对账。重新启动同一数据目录，确认服务继续读取最后版本。遇到 409 时先读取 `/healthz`，审查操作的版本与标识再决定重试。
