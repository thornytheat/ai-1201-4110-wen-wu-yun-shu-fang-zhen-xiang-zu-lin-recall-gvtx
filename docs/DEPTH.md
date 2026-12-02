# 文物运输防震箱租赁召回业务模块和回归

- 领域为 AI/ML - 搜索与推荐。
- 展务运输协调员由防震运输箱租赁履约单元生成通过内尺寸和档期校验的租箱候选。
- 状态路径为 档期版 → 文字和配套召回 → 内尺寸及黑名单 → 档期和成本 → 租箱候选。

## 功能模块

| 模块 | 工作内容 | 入口 | 核心文件 | 测试 |
| --- | --- | --- | --- | --- |
| M1 租箱变更簿 | 租箱变更簿 | `/api/crates/availability` | `src/crate_hire/crate_turnovers/contracts.py` `src/crate_hire/crate_turnovers/index_storage.py` `src/crate_hire/crate_turnovers/service.py` | `tests/test_crate_turnovers.py` |
| M2 展品长边录入 | 展品长边录入 | `/api/crates/availability` | `src/crate_hire/cargo_dimensions/contracts.py` `src/crate_hire/cargo_dimensions/formulation.py` `src/crate_hire/cargo_dimensions/service.py` | `tests/test_cargo_dimensions.py` |
| M3 租箱多路召回 | 租箱多路召回 | `/api/crates/availability` | `src/crate_hire/lease_channels/contracts.py` `src/crate_hire/lease_channels/matching.py` `src/crate_hire/lease_channels/service.py` | `tests/test_lease_channels.py` |
| M4 有效衬垫净尺寸 | 有效衬垫净尺寸 | `/api/crates/availability` | `src/crate_hire/padding_clearance/contracts.py` `src/crate_hire/padding_clearance/conditions.py` `src/crate_hire/padding_clearance/service.py` | `tests/test_padding_clearance.py` |
| M5 排期冲突 | 排期冲突 | `/api/crates/availability` | `src/crate_hire/rental_intervals/contracts.py` `src/crate_hire/rental_intervals/observations.py` `src/crate_hire/rental_intervals/service.py` | `tests/test_rental_intervals.py` |
| M6 租箱权衡 | 租箱权衡 | `/api/crates/availability` | `src/crate_hire/rental_tradeoffs/contracts.py` `src/crate_hire/rental_tradeoffs/selection.py` `src/crate_hire/rental_tradeoffs/service.py` | `tests/test_rental_tradeoffs.py` |
| M7 租箱候选 | 租箱候选 | `/api/crates/availability` | `src/crate_hire/packing_offer/contracts.py` `src/crate_hire/packing_offer/receipt.py` `src/crate_hire/packing_offer/service.py` | `tests/test_packing_offer.py` |

## 边界条件与证据

| 类型 | 触发 | 影响 | 处理 | 处理位置 | 测试 |
| --- | --- | --- | --- | --- | --- |
| TRAP-54 | 发布版本与倒排错配 | 变更后历史版误用新倒排 | 按历史版本读取索引并验证回滚 | `src/crate_hire/crate_turnovers/index_storage.py` | `tests/test_crate_turnovers.py::TestReleaseLedger::test_release_restores_previous_postings` |
| TRAP-45 | Unicode 展开偏移 | 用归一化字符位置切原文 | 保留原始字符区间 | `src/crate_hire/cargo_dimensions/formulation.py` | `tests/test_cargo_dimensions.py::TestQueryIntake::test_offsets_point_back_to_original_input` |
| TRAP-53 | 批次内输入顺序变化 | 同一个检索被同批其他记录影响 | 按独立查询评分并确定性打破并列 | `src/crate_hire/lease_channels/matching.py` | `tests/test_lease_channels.py::TestRetrieval::test_permuting_visible_records_keeps_same_order` |
| TRAP-44 | 异常行污染候选 | 无效时钟越过资格筛选 | 逐条掩码和记录原因 | `src/crate_hire/padding_clearance/conditions.py` | `tests/test_padding_clearance.py::TestEligibility::test_malformed_dates_are_masked_independently` |
| TRAP-42 | 观察数据发生在请求以后 | 未来记录抬高线上值 | 观测和接收时间同时对齐 | `src/crate_hire/rental_intervals/observations.py` | `tests/test_rental_intervals.py::TestOperationalSignals::test_invalid_source_clock_is_excluded` |
| TRAP-32 | 无效排序数值 | NaN 破坏顺序和 JSON | 在排序前拦截非有限值 | `src/crate_hire/rental_tradeoffs/selection.py` | `tests/test_rental_tradeoffs.py::TestLiveSelection::test_irrelevant_numeric_outlier_does_not_propagate` |
| TRAP-19 | 异常发布中的业务前置条件 | 按正常流程继续下发项目 | 输出领域兜底或对应经核验的备用估算 | `src/crate_hire/packing_offer/receipt.py` | `tests/test_packing_offer.py::TestIssuedResult::test_malformed_input_yields_an_auditable_fallback` |
