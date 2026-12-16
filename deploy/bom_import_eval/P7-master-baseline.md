# BOM 集成分支的 109 个未通过方法复核

本机 master 固定为 `08cf201d377f046eb14b63553af7664c9a92153c`，集成基线为 `5eeddb16beab8c37cce50a247bbc9c730f27a996`。从上轮全量报告提取完整 Django 方法路径，按方法去重。未用上轮合并前分支代替 master。

导出 master 原提交的整个后端，在本机隔离的空 PostgreSQL 库应用该提交的迁移。运行同一 Django DiscoverRunner 的 109 个选定方法。环境只允许测试库，使用内存缓存和邮件后端，共用本机五份只读采购模板。迁移往返测试在临时库执行。109 个方法均实际加载和执行。计入子测试后 master 有 54 条断言失败和 59 条错误，集成版有 55 条断言失败和 58 条错误。以完整方法名求差集。

| 模块 | 上轮集成未通过 | master 也未通过 | 仅集成失败 |
|---|---:|---:|---:|
| boms |36|36|0|
| procurement |73|73|0|
| 合计 |109|109|0|

以下按用户要求列为历史问题。本次不改这些问题。相同方法未通过不能说明具体异常相同。尤其 test_bom_api 的三个确认场景，master 在管材余量或部位组成上失败，集成分支先在适用件数被拦。此处不推断 109 以外的测试状态。

## 仅集成失败

无。

## master 也未通过

用例方法可按下表逐个传给已配置隔离库的 Django 测试运行器。真实异常详情在本机报告。

| 测试方法 | master 记录 |
|---|---|
| `apps.boms.tests.test_bom_api.BomApiTests.test_edit_then_verify_requires_etag_and_quantity_reason` | FAIL |
| `apps.boms.tests.test_bom_api.BomApiTests.test_packaging_and_cutting_sources_are_authoritative_and_round_trip` | FAIL |
| `apps.boms.tests.test_bom_api.BomApiTests.test_plastic_picker_and_editor_reference_options_are_bom_scoped` | FAIL |
| `apps.boms.tests.test_bom_api.BomApiTests.test_verify_allows_any_production_task_status` | FAIL |
| `apps.boms.tests.test_bom_api.BomApiTests.test_verify_uses_quantity_difference_reason_saved_with_draft` | FAIL |
| `apps.boms.tests.test_cutting_specification.CuttingSpecificationTests.test_independent_verify_accepts_saved_valid_specification` | FAIL |
| `apps.boms.tests.test_cutting_specification.CuttingSpecificationTests.test_independent_verify_rejects_saved_legacy_placeholder_without_writes` | FAIL |
| `apps.boms.tests.test_cutting_specification.CuttingSpecificationTests.test_pending_cutting_keeps_edited_line_specification_after_confirmed_save` | FAIL |
| `apps.boms.tests.test_cutting_usage.CuttingUsageBomTests.test_fabric_snapshot_remains_authoritative_and_partial_pipe_edit_requires_completion` | FAIL |
| `apps.boms.tests.test_cutting_usage.CuttingUsageBomTests.test_legacy_save_confirm_and_copy_do_not_guess_or_change_old_cutting_quantities` | FAIL |
| `apps.boms.tests.test_cutting_usage.CuttingUsageBomTests.test_save_and_verify_with_no_current_or_historical_meters` | FAIL |
| `apps.boms.tests.test_cutting_usage.CuttingUsageBomTests.test_stable_cutting_omitted_fields_keep_snapshot_and_cannot_clear_source` | FAIL |
| `apps.boms.tests.test_cutting_usage.CuttingUsageBomTests.test_stable_cutting_source_preserves_edited_attributes_ids_and_usage` | FAIL |
| `apps.boms.tests.test_cutting_usage.CuttingUsageBomTests.test_verify_copy_and_order_sync_keep_historical_meters_without_recalculation` | FAIL |
| `apps.boms.tests.test_fabric_material_sync.FabricMaterialSyncApiTests.test_new_cutting_links_in_same_save_and_material_inheritance_is_preserved` | FAIL |
| `apps.boms.tests.test_loading_read_api.BomLoadingReadTests.test_compact_relations_preserve_complete_list_and_detail_payloads` | ERROR |
| `apps.boms.tests.test_loading_read_api.BomLoadingReadTests.test_filter_options_only_read_active_finished_categories` | ERROR |
| `apps.boms.tests.test_loading_read_api.BomLoadingReadTests.test_missing_bom_permission_cannot_read` | ERROR |
| `apps.boms.tests.test_loading_read_api.BomLoadingReadTests.test_read_api_rejects_invalid_parameters_and_hidden_detail` | ERROR |
| `apps.boms.tests.test_loading_read_api.BomLoadingReadTests.test_stats_filters_empty_and_status_independence` | ERROR |
| `apps.boms.tests.test_loading_read_api.BomLoadingReadTests.test_stats_use_one_query_and_keep_scope_and_duplicate_values_in_sum` | ERROR |
| `apps.boms.tests.test_material_flow_bom.MaterialFlowBomTests.test_legacy_parameter_change_recalculates_without_extra_allowance` | FAIL |
| `apps.boms.tests.test_material_flow_migration.MaterialFlowMigrationTests.test_old_bom_lines_get_independent_ids_without_converting_stock` | ERROR |
| `apps.boms.tests.test_pipe_catalog_contract.PipeCatalogContractTests.test_new_profile_catalog_selection_rejects_non_root_unit_id` | FAIL |
| `apps.boms.tests.test_pipe_catalog_contract.PipeCatalogContractTests.test_other_categories_keep_name_specific_units` | FAIL |
| `apps.boms.tests.test_pipe_catalog_contract.PipeCatalogContractTests.test_root_not_yet_allowed_uses_existing_preview_option_path` | FAIL |
| `apps.boms.tests.test_pipe_material_matches.PipeMaterialValidationTests.test_missing_pipe_source_names_missing_link_without_claiming_unit_missing` | ERROR |
| `apps.boms.tests.test_product_entry_draft.BomProductEntryDraftTests.test_bom_attribute_reselection_only_writes_production_snapshot_after_verify` | FAIL |
| `apps.boms.tests.test_product_entry_draft.BomProductEntryDraftTests.test_failed_bom_validation_does_not_create_catalog` | FAIL |
| `apps.boms.tests.test_product_entry_draft.BomProductEntryDraftTests.test_manual_production_to_bom_confirms_without_old_product_and_preserves_snapshot` | FAIL |
| `apps.boms.tests.test_product_entry_draft.BomProductEntryDraftTests.test_product_review_rejects_removed_selected_color` | FAIL |
| `apps.boms.tests.test_product_entry_draft.BomProductEntryDraftTests.test_review_only_saves_draft_and_verify_creates_final_catalog` | FAIL |
| `apps.boms.tests.test_product_writeback.BomProductWritebackTests.test_new_product_requires_product_creation_permission` | FAIL |
| `apps.boms.tests.test_product_writeback.BomProductWritebackTests.test_new_product_review_audit_failure_rolls_back_product_and_bom` | FAIL |
| `apps.boms.tests.test_product_writeback.BomProductWritebackTests.test_new_product_review_creates_and_links_only_bom_and_filters_by_reviewed_category` | FAIL |
| `apps.boms.tests.test_product_writeback.BomProductWritebackTests.test_new_product_stale_retry_does_not_create_duplicate_product` | FAIL |
| `apps.procurement.tests.test_auxiliary_source_quantity.AuxiliarySourceQuantityTests.test_legacy_consumption_and_other_sections_keep_existing_rules` | FAIL |
| `apps.procurement.tests.test_catalog_pipe_weight_flow.CatalogPipeWeightFlowTests.test_catalog_group_purchase_prices_kg_and_credits_counted_roots` | FAIL |
| `apps.procurement.tests.test_catalog_pipe_weight_flow.CatalogPipeWeightFlowTests.test_catalog_quality_requires_consistent_roots_and_weight_and_all_return_has_no_stock` | FAIL |
| `apps.procurement.tests.test_catalog_pipe_weight_flow.CatalogPipeWeightFlowTests.test_positive_return_weight_with_zero_reference_roots_is_recorded` | FAIL |
| `apps.procurement.tests.test_catalog_pipe_weight_flow.CatalogPipeWeightFlowTests.test_weight_only_partial_return_preserves_remaining_stock` | FAIL |
| `apps.procurement.tests.test_catalog_purchase_flow.CatalogPurchaseFlowTests.test_group_batch_progress_keeps_original_meter_quantity` | FAIL |
| `apps.procurement.tests.test_catalog_purchase_flow.CatalogPurchaseFlowTests.test_historical_pipe_attribute_length_is_preserved` | ERROR |
| `apps.procurement.tests.test_catalog_purchase_flow.CatalogPurchaseFlowTests.test_invalid_return_roots_roll_back_and_original_return_states_complete` | ERROR |
| `apps.procurement.tests.test_catalog_purchase_flow.CatalogPurchaseFlowTests.test_missing_excess_and_wrong_length_receipts_do_not_create_rows` | ERROR |
| `apps.procurement.tests.test_catalog_purchase_flow.CatalogPurchaseFlowTests.test_ordinary_pipe_receiving_quality_return_and_print_preserve_root_meter_flow` | ERROR |
| `apps.procurement.tests.test_pipe_purchase_flow.NonPipeInventoryRegressionTests.test_partial_receipt_remains_eligible_and_supports_pinyin_search` | FAIL |
| `apps.procurement.tests.test_pipe_purchase_flow.NonPipeInventoryRegressionTests.test_quality_return_is_deducted_before_inventory_and_frees_remaining_quantity` | ERROR |
| `apps.procurement.tests.test_pipe_purchase_flow.PipePurchaseFlowTests.test_all_rejected_creates_return_without_available_stock` | FAIL |
| `apps.procurement.tests.test_pipe_purchase_flow.PipePurchaseFlowTests.test_pending_receipt_does_not_credit_and_quality_creates_root_meter_balance` | FAIL |
| `apps.procurement.tests.test_pipe_purchase_flow.PipeReceiptConcurrencyTests.test_manual_and_quality_with_shared_unit_and_zone_do_not_deadlock` | ERROR |
| `apps.procurement.tests.test_pipe_weight_flow.PipeWeightReceivingTests.test_all_returned_and_invalid_root_input_do_not_create_stock` | FAIL |
| `apps.procurement.tests.test_pipe_weight_flow.PipeWeightReceivingTests.test_quality_keeps_remaining_weight_and_read_detail_uses_weight_fields` | FAIL |
| `apps.procurement.tests.test_purchase_group_bar_display.PurchaseGroupBarDisplayTests.test_drafts_archived_orders_and_unconfirmed_inbounds_do_not_contribute` | ERROR |
| `apps.procurement.tests.test_purchase_group_bar_display.PurchaseGroupBarDisplayTests.test_empty_pipe_totals_are_zero_and_non_pipe_totals_are_null` | ERROR |
| `apps.procurement.tests.test_purchase_group_bar_display.PurchaseGroupBarDisplayTests.test_existing_source_mismatch_does_not_expose_partial_root_totals` | ERROR |
| `apps.procurement.tests.test_purchase_group_bar_display.PurchaseGroupBarDisplayTests.test_inbound_identity_mismatch_preserves_existing_unknown_state` | ERROR |
| `apps.procurement.tests.test_purchase_group_bar_display.PurchaseGroupBarDisplayTests.test_large_root_sum_serializes_as_exact_string` | ERROR |
| `apps.procurement.tests.test_purchase_group_bar_display.PurchaseGroupBarDisplayTests.test_missing_accepted_roots_stay_unknown_without_changing_meter_progress` | ERROR |
| `apps.procurement.tests.test_purchase_group_bar_display.PurchaseGroupBarDisplayTests.test_missing_purchase_roots_stay_unknown_without_changing_completion` | ERROR |
| `apps.procurement.tests.test_purchase_group_bar_display.PurchaseGroupBarDisplayTests.test_sums_saved_roots_with_accepted_roots_without_deducting_returns_twice` | ERROR |
| `apps.procurement.tests.test_purchase_group_in_progress.PurchaseGroupInProgressTests.test_active_orders_count_until_quality_is_confirmed` | ERROR |
| `apps.procurement.tests.test_purchase_group_in_progress.PurchaseGroupInProgressTests.test_closed_draft_and_archived_batches_have_no_in_progress_quantity` | ERROR |
| `apps.procurement.tests.test_purchase_group_in_progress.PurchaseGroupInProgressTests.test_each_batch_is_clamped_before_summing` | ERROR |
| `apps.procurement.tests.test_purchase_group_in_progress.PurchaseGroupInProgressTests.test_empty_pipe_is_zero_and_general_material_has_no_bar_count` | ERROR |
| `apps.procurement.tests.test_purchase_group_in_progress.PurchaseGroupInProgressTests.test_exact_strings_preserve_large_roots_and_small_decimal_remainders` | ERROR |
| `apps.procurement.tests.test_purchase_group_in_progress.PurchaseGroupInProgressTests.test_existing_source_mismatch_does_not_expose_partial_in_progress_totals` | ERROR |
| `apps.procurement.tests.test_purchase_group_in_progress.PurchaseGroupInProgressTests.test_unknown_accepted_roots_preserve_known_quantity_and_progress` | ERROR |
| `apps.procurement.tests.test_purchase_group_in_progress.PurchaseGroupInProgressTests.test_unknown_purchase_roots_remain_null_in_any_order` | ERROR |
| `apps.procurement.tests.test_purchase_group_legacy_migration.PurchaseGroupLegacyMigrationTests.test_empty_legacy_order_is_unknown_and_schema_rollback_preserves_original_rows` | ERROR |
| `apps.procurement.tests.test_purchase_group_legacy_migration.PurchaseGroupLegacyMigrationTests.test_forward_marks_unresolved_history_unknown_without_guessing_identity` | ERROR |
| `apps.procurement.tests.test_purchase_group_legacy_migration.PurchaseGroupLegacyMigrationTests.test_forward_preserves_fulfilment_and_number_only_identity_can_append_batch` | ERROR |
| `apps.procurement.tests.test_purchase_group_legacy_migration.PurchaseGroupLegacyMigrationTests.test_multiple_saved_products_or_boms_are_unknown_and_cannot_append_batches` | ERROR |
| `apps.procurement.tests.test_purchase_group_legacy_migration.PurchaseGroupLegacyMigrationTests.test_sample_purchase_and_source_binding_are_unchanged` | ERROR |
| `apps.procurement.tests.test_purchase_group_legacy_migration.PurchaseGroupLegacyMigrationTests.test_schema_rollback_rechecks_new_batches_after_data_migration_was_reversed` | ERROR |
| `apps.procurement.tests.test_purchase_groups.PurchaseGroupApiTests.test_deleting_legacy_first_batch_refreshes_group_etag_and_preserves_source` | FAIL |
| `apps.procurement.tests.test_purchase_groups.PurchaseGroupApiTests.test_pipe_batch_uses_frozen_root_meter_snapshot_and_net_good_meters` | FAIL |
| `apps.procurement.tests.test_purchase_order_api.PurchaseOrderApiTests.test_auxiliary_quantity_change_preserves_other_fabric_section_purchase_rules` | FAIL |
| `apps.procurement.tests.test_purchase_order_api.PurchaseOrderApiTests.test_confirm_generate_edit_preview_publish_and_version_purchase_sheet` | ERROR |
| `apps.procurement.tests.test_purchase_order_api.PurchaseOrderApiTests.test_source_and_options_return_contract_and_cny_default` | FAIL |
| `apps.procurement.tests.test_purchase_progress_api.ConcurrentPublishingTests.test_simultaneous_final_publications_start_purchasing_once` | FAIL |
| `apps.procurement.tests.test_purchase_progress_api.PurchaseProgressInventoryTests.test_purchasing_receiving_completion_and_badge` | FAIL |
| `apps.procurement.tests.test_purchase_progress_api.PurchaseProgressInventoryTests.test_purchasing_returns_still_require_completion_and_remark` | ERROR |
| `apps.procurement.tests.test_purchase_progress_api.SampleProgressTests.test_sample_publication_and_scoped_badge` | FAIL |
| `apps.procurement.tests.test_purchase_request_flow.PurchaseRequestFlowApiTests.test_confirmed_bom_to_purchase_request_and_one_supplier_order` | FAIL |
| `apps.procurement.tests.test_purchase_request_quantities.PurchaseRequestQuantityTests.test_allocate_cancel_etags_and_stale_read_object_cannot_bypass_live_limit` | ERROR |
| `apps.procurement.tests.test_purchase_request_quantities.PurchaseRequestQuantityTests.test_context_serializes_multiple_lines_without_queries_and_preserves_quantity_strings` | ERROR |
| `apps.procurement.tests.test_purchase_request_quantities.PurchaseRequestQuantityTests.test_original_confirmed_bom_to_supplier_order_flow` | ERROR |
| `apps.procurement.tests.test_purchase_request_quantities.PurchaseRequestQuantityTests.test_snapshot_uses_one_fresh_query_after_allocations_change` | ERROR |
| `apps.procurement.tests.test_purchase_request_quantities.PurchaseRequestQuantityTests.test_status_refresh_uses_current_totals_and_plain_instances_stay_live` | ERROR |
| `apps.procurement.tests.test_purchase_sheet_download_layout.PurchaseSheetExcelDownloadTests.test_pdf_routes_and_permissions_are_removed` | FAIL |
| `apps.procurement.tests.test_sample_pipe_weight_purchase.SamplePipeWeightValueTests.test_update_serializer_distinguishes_omitted_parameter_from_clear` | FAIL |
| `apps.procurement.tests.test_supplier_category_source.SampleSupplierCategorySourceTests.test_existing_purchase_preview_keeps_supplier_categories` | ERROR |
| `apps.procurement.tests.test_supplier_category_source.SampleSupplierCategorySourceTests.test_six_sample_categories_match_supplier_options` | ERROR |
| `apps.procurement.tests.test_tracking_queries.TrackingQueryTests.test_tube_quantities_keep_roots_and_mark_missing_root_basis` | FAIL |
| `apps.procurement.tests.test_weight_purchase_read_contracts.HardwareWeightReadContractTests.test_arrival_remaining_and_risk_use_kg` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.HardwareWeightReadContractTests.test_bom_weight_is_compared_to_roots_times_unit_weight` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.HardwareWeightReadContractTests.test_group_completion_matches_return_weight` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.HardwareWeightReadContractTests.test_group_missing_weight_is_unknown` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.HardwareWeightReadContractTests.test_group_progress_and_remaining_use_accepted_kg` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.HardwareWeightReadContractTests.test_missing_arrival_weight_is_unknown_without_meter_fallback` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.HardwareWeightReadContractTests.test_non_pipe_kg_material_keeps_original_quantity_fields` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.WeightPurchaseReadContractTests.test_arrival_remaining_and_risk_use_kg` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.WeightPurchaseReadContractTests.test_bom_weight_is_compared_to_roots_times_unit_weight` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.WeightPurchaseReadContractTests.test_group_completion_matches_return_weight` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.WeightPurchaseReadContractTests.test_group_missing_weight_is_unknown` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.WeightPurchaseReadContractTests.test_group_progress_and_remaining_use_accepted_kg` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.WeightPurchaseReadContractTests.test_missing_arrival_weight_is_unknown_without_meter_fallback` | ERROR |
| `apps.procurement.tests.test_weight_purchase_read_contracts.WeightPurchaseReadContractTests.test_non_pipe_kg_material_keeps_original_quantity_fields` | ERROR |
