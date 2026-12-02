# 文物运输防震箱租赁召回接口与数据

双路召回后先裁剪净空间，合并库房开放与停用区间，再排序费用和办理等待时间。

## 请求与回复

`POST /api/crates/availability` 传入 `query`、整数 Unix 秒 `at`、可选 `request_id`、`limit`、`revision`、`previous` 和 `options`。`depot` 选择查询区，示例用 `quayside`。`options.fragile_cargo_need` 可加边界条件。`freight_band_filter` 只能选择发布配置登记的来源。完整可运行请求在 `sample_data/request.json`。

输出结果包含判定时刻、发布版、当前生效版、状态、候选脱落原因与结果凭据。每个 `transit_crate` 都指向明确的行版本。业务测量字段可随记录携带 `shock_tolerance_g`、`inner_carton_cm`、`lining_grade_percent`、`warehouse_queue_minutes`。额外计算值 `attenuated_shock_g` 的单位是 `g`，并注明规则版本和参与计算的观察批次。

搜索尽量使用发布版与请求时刻确定的输入。相同请求标识携带不同内容或跨当前版本重放时返回 409。分页游标随目录版本失效。问答引用以 Unicode 字符位置切取原文。

## 发布与查询状态

持久化采用加锁、写入临时文件并同步后原子替换的 JSON。`base` 控制预期版本，`operation_id` 使写入可重试。`upsert` 写入完整行，`remove` 从目录中撤下，`ban` 是不可由回滚恢复的撤销。`settings` 是合并进版本配置的完整顶层字段集合。普通有效窗口统一使用左闭右开区间。`POST /api/rollbacks` 需要 `base`、`to` 与 `operation_id`，回滚生成新版本。

`GET /healthz` 返回就绪状态和版本。`GET /routes` 返回已启用接口。读取请求须用 `application/json`，变更通过环境变量配置的操作员凭据授权。成功为 200，校验错误包含 `error` 与 `message`，过期游标和状态冲突为 409。
