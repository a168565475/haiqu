import { computed, onMounted, reactive, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import {
  createProductionOrderFromSalesOrder,
  createProductionTask,
  fetchProductionTaskOptions,
  reserveProductionTaskContractNumber,
  submitProductionTask
} from '@/api/productionTasks';
import { recoverSavedProductionTaskImport } from '@/api/productionTaskImports';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { createClientUuid } from '@/utils/clientUuid';
import { sumAmounts4 } from '@/utils/salesCny';
import { useAuthStore } from '@/stores/auth';
import type ProductionTaskImportPanel from '@/components/production/ProductionTaskImportPanel.vue';
import type { ProductionTaskOptions } from '@/types/productionTask';
import type { ImportPayload, ProductionTaskImport } from '@/types/productionTaskImport';
import { taskWriteResultNotice } from '../productionTaskDisplay';
import { deliveryMethodLabels } from '../task-labels';
import { taskWriteError } from '../task-write-error';
import { newPlan } from './create-model';
import type { ManualProduct } from './create-model';
import { planProblem } from './create-validation';
import { importedForm } from './import-mapping';
import { useManualProducts } from './use-manual-products';
import { useSourceOrder } from './use-source-order';

/** 1 选择产品，3 生产安排，编号沿用旧页。核对和提交在弹窗里完成 */
export type CreateStep = 1 | 3;

type ImportPanel = InstanceType<typeof ProductionTaskImportPanel>;

/** 新建生产任务单：从销售订单、手动录入或文件导入 */
export function useTaskCreate(importPanel: Readonly<Ref<ImportPanel | null>>) {
  const route = useRoute();
  const router = useRouter();
  const auth = useAuthStore();

  const manualMode = computed(() => route.name === 'production-task-manual-create');
  const importId = computed(() => (typeof route.query.import_id === 'string' ? route.query.import_id : ''));
  const appliedImportId = ref('');
  const importActive = computed(() => manualMode.value && typeof route.query.import_id === 'string');
  const canImport = computed(() => auth.moduleCan('production_task_imports.import_production_task'));

  const loading = ref(false);
  const submitting = ref(false);
  const activeStep = ref<CreateStep>(1);
  const reviewVisible = ref(false);
  const saveError = ref('');
  const options = ref<ProductionTaskOptions | null>(null);
  const taskNumberSuffix = ref('');
  const plan = reactive(newPlan());
  // 同一次填写反复提交只会建一张单
  const requestKey = createClientUuid();

  const pmcApproval = computed(() => options.value?.production_task_pmc_approval_enabled !== false);
  const taskNumber = computed(() => `HT${taskNumberSuffix.value}`);

  const source = useSourceOrder({
    options,
    plan,
    loading,
    restart: () => {
      activeStep.value = 1;
    }
  });
  const manual = useManualProducts({
    options,
    importActive,
    clearImportedImage: key => importPanel.value?.clearSelectedImage(key)
  });
  const { order, colorLines, selectedBatch, salesOrderLine } = source;
  const { manualProducts } = manual;
  const { markSaved } = useUnsavedChanges(
    () => [source.selectedOrderId.value, colorLines.value, manualProducts.value, plan, taskNumberSuffix.value],
    () => !loading.value && Boolean(options.value)
  );

  watch(
    () => plan.includesTax,
    value => {
      if (!value) plan.taxRate = null;
    }
  );

  const productSummaries = computed(() =>
    manualMode.value ? manual.manualSummaries.value : source.sourceSummaries.value
  );
  const currentAmount = computed(() => sumAmounts4(productSummaries.value.map(row => row.amount)));
  const currentQuantity = computed(() =>
    manualMode.value ? manual.manualSummary.value : source.productionSummary.value
  );
  const setRequirement: typeof source.setSourceRequirement = (...change) =>
    manualMode.value ? manual.setManualRequirement(...change) : source.setSourceRequirement(...change);

  const productsProblem = () => (manualMode.value ? manual.manualProblem() : source.sourceProblem());
  const scheduleProblem = () => planProblem(plan, taskNumberSuffix.value, manualMode.value ? manualProducts.value : []);
  function passes(...checks: Array<() => string>) {
    for (const check of checks) {
      const problem = check();
      if (problem) {
        ElMessage.warning(problem);
        return false;
      }
    }
    return true;
  }

  function nextStep() {
    if (!passes(activeStep.value === 1 ? productsProblem : scheduleProblem)) return;
    if (activeStep.value === 1) activeStep.value = 3;
    else {
      saveError.value = '';
      reviewVisible.value = true;
    }
  }
  function previousStep() {
    activeStep.value = 1;
  }

  const currencyId = () => options.value?.currencies.find(row => row.code === 'CNY')?.id || '';
  function manualProductInput({
    item,
    key,
    details,
    packagingMethod
  }: ManualProduct): ImportPayload['products'][number] {
    const color = manual.catalogColors.value.find(row => row.id === item.product_color_id);
    return {
      client_key: key,
      product_id: item.product_id || null,
      product_catalog_id: item.product_catalog_id || null,
      product_selection: item.product_selection || null,
      product_category_id: item.product_category_id ?? null,
      product_color_id: item.product_color_id || null,
      color_code: color?.color_code || '',
      customer_product_name: item.product_description,
      customer_specification: item.specification,
      customer_color: item.color,
      material: item.material,
      quantity: String(item.quantity),
      unit_id: item.product_unit_id || null,
      currency_id: currencyId(),
      unit_price: String(item.target_unit_price),
      exchange_rate: '1.00000000',
      retained_image_ids: [],
      details,
      special_requirements: item.notes,
      packaging_method: packagingMethod
    };
  }

  function manualPayload(): ImportPayload {
    return {
      task_number: taskNumber.value,
      order_source: plan.isRepeat ? 'REPEAT' : 'NEW',
      order_number: taskNumber.value,
      order_date: plan.orderDate,
      delivery_date: plan.deliveryDate,
      salesperson_id: plan.salespersonId,
      follower_ids: [...plan.followerIds],
      currency_id: currencyId(),
      includes_tax: plan.includesTax,
      tax_rate: plan.includesTax ? plan.taxRate : null,
      order_tolerance_percent: plan.tolerance,
      is_repeat_order: plan.isRepeat,
      preproduction_sample_required: plan.preproductionSample,
      delivery_method: plan.deliveryMethod,
      special_requirements_html: '',
      freight_amount: '0',
      other_fee_amount: '0',
      delivery_batches: [],
      planned_start_date: plan.plannedStartDate || null,
      planned_end_date: plan.plannedEndDate || null,
      production_priority: plan.productionPriority,
      production_batch_number: plan.productionBatchNumber,
      products: manualProducts.value.map(manualProductInput)
    };
  }

  async function saveManual() {
    if (importActive.value) {
      // 上次提交可能已成功但没收到结果，先找回，避免重复建单
      const existing = await recoverSavedProductionTaskImport(importId.value);
      if (existing) return existing;
    }
    const reviewed = importActive.value ? await importPanel.value?.saveReview(true) : null;
    if (importActive.value && !reviewed) throw new Error('请重新读取并核对导入记录。');
    const reserved = await reserveProductionTaskContractNumber(plan.orderDate);
    const images: Record<string, File[]> = {};
    manualProducts.value.forEach(row => {
      if (row.file) images[row.key] = [row.file];
    });
    return createProductionTask(
      {
        ...manualPayload(),
        contract_number: reserved.contract_number,
        contract_number_token: reserved.token,
        ...(reviewed ? { import_object_id: reviewed.data.id, result_revision: reviewed.data.result_revision } : {})
      },
      images,
      {},
      reviewed?.etag
    );
  }

  function saveFromOrder() {
    return createProductionOrderFromSalesOrder({
      request_key: requestKey,
      task_number: taskNumber.value,
      delivery_batch_id: selectedBatch.value!.id,
      follower_ids: [...plan.followerIds],
      delivery_date: plan.deliveryDate,
      includes_tax: plan.includesTax,
      tax_rate: plan.includesTax ? plan.taxRate : null,
      order_tolerance_percent: plan.tolerance,
      is_repeat_order: plan.isRepeat,
      delivery_method: plan.deliveryMethod,
      lines: colorLines.value.map(line => ({
        delivery_batch_line_id: line.sourceLineId,
        quantity: line.quantity,
        special_requirements: line.specialRequirements.trim() || salesOrderLine(line)?.quality_requirements || '',
        packaging_method: line.packagingMethod.trim() || salesOrderLine(line)?.packaging_requirements || ''
      })),
      planned_start_date: plan.plannedStartDate || null,
      planned_end_date: plan.plannedEndDate || null,
      production_priority: plan.productionPriority,
      production_batch_number: plan.productionBatchNumber.trim()
    });
  }

  async function submitToPmcOrWarn(created: Awaited<ReturnType<typeof saveFromOrder>>) {
    const { id, task_number: createdNumber } = created.data;
    try {
      const submitted = await submitProductionTask(id, created.etag);
      ElMessage.success(`生产任务单 ${submitted.data.task_number} 已提交 PMC。`);
    } catch (error) {
      ElMessage.warning(
        taskWriteResultNotice(error, createdNumber, '提交 PMC') ??
          `生产任务单已保存为草稿，但提交 PMC 失败：${taskWriteError(error)}`
      );
    }
  }

  async function save(submitToPmc: boolean) {
    if (importActive.value && (submitToPmc || !appliedImportId.value)) {
      ElMessage.warning('请先填入并核对导入内容，本次只能保存草稿。');
      return;
    }
    if (submitting.value || !passes(productsProblem, scheduleProblem)) return;
    submitting.value = true;
    saveError.value = '';
    let createdId = '';
    try {
      const created = manualMode.value ? await saveManual() : await saveFromOrder();
      createdId = created.data.id;
      if (submitToPmc && pmcApproval.value) {
        await submitToPmcOrWarn(created);
      } else {
        const outcome = pmcApproval.value ? '已保存为草稿' : '已创建，状态为待检验';
        ElMessage.success(`生产任务单 ${created.data.task_number} ${outcome}。`);
      }
      reviewVisible.value = false;
      markSaved();
      await router.replace({ name: 'production-task-detail', params: { taskId: createdId } });
    } catch (error) {
      if (createdId) return;
      saveError.value = taskWriteResultNotice(error, taskNumber.value, '建单') ?? taskWriteError(error);
      // 窗口开着时错误一直留在窗口里，不用提示条，免得没看到就消失
      if (!reviewVisible.value) ElMessage.error(saveError.value);
    } finally {
      submitting.value = false;
    }
  }

  function clearImportForm() {
    manual.clearManual();
    appliedImportId.value = '';
    taskNumberSuffix.value = '';
    activeStep.value = 1;
    // 误差必须由导入内容或人工填写，不能默认成 0
    Object.assign(plan, newPlan(), { tolerance: '' });
    manual.editManual();
  }

  function applyImport(record: ProductionTaskImport) {
    clearImportForm();
    const imported = importedForm(record, manual.newManualDetails);
    taskNumberSuffix.value = imported.taskNumberSuffix;
    Object.assign(plan, imported.plan);
    manualProducts.value = imported.products;
    appliedImportId.value = record.id;
    if (manualProducts.value[0]) manual.editManual(manualProducts.value[0]);
  }

  const employeeNames = (ids: string[], missing: string) =>
    ids.map(id => options.value?.employees.find(row => row.id === id)?.display_name || missing).join('、');
  /** 订单上的业务员不在候选里时也要显示姓名，不能露出编号 */
  const salespersonOptions = computed(() => {
    const available = options.value?.salespeople || [];
    const current = order.value?.salesperson;
    return !current || available.some(row => row.id === current.id) ? available : [...available, current];
  });
  const salespersonName = (id: unknown) =>
    salespersonOptions.value.find(row => row.id === id)?.display_name || '未选择';

  function importedUnit(field: string) {
    const row = manualProducts.value.find(item => field.startsWith(`products.${item.key}.`));
    return (row && manual.manualUnitName(row.item)) || '未填写';
  }
  /** 导入核对表里“当前填写值”的显示文字 */
  function importDisplayValue(field: string, value: unknown) {
    if (field === 'salesperson_id') return salespersonName(value);
    if (field === 'follower_ids') return employeeNames(value as string[], '已失效') || '未选择';
    if (field.endsWith('.unit_id')) return importedUnit(field);
    if (typeof value === 'boolean') return value ? '是' : '否';
    if (field === 'delivery_method') return deliveryMethodLabels[value === 'SINGLE' ? 'SINGLE' : 'SPLIT'];
    return value === null || value === undefined || value === '' ? '空（请核对）' : String(value);
  }

  async function reloadSource() {
    activeStep.value = 1;
    order.value = null;
    colorLines.value = [];
    try {
      await source.loadOrders();
      if (!source.hasSalesContext.value) await source.openOnlyOrder();
    } catch (error) {
      source.sourceLoadError.value = taskWriteError(error);
    }
  }

  watch(manualMode, async value => {
    if (!options.value) return;
    activeStep.value = 1;
    if (value) {
      if (!manual.categories.value.length) manual.loadCatalog();
      return;
    }
    source.copyOrderToPlan();
    if (source.orderChoices.value.length) return;
    try {
      await source.loadOrders();
    } catch (error) {
      ElMessage.error(taskWriteError(error));
    }
  });

  watch(
    () => [route.query.sales_order_id, route.query.delivery_batch_id],
    () => {
      if (options.value && !manualMode.value) reloadSource();
    }
  );

  onMounted(async () => {
    loading.value = true;
    try {
      const [taskOptions] = await Promise.all([
        fetchProductionTaskOptions(),
        manualMode.value ? undefined : source.loadOrders()
      ]);
      options.value = taskOptions;
      if (manualMode.value) manual.loadCatalog();
      else if (!source.hasSalesContext.value) await source.openOnlyOrder();
    } catch (error) {
      ElMessage.error(taskWriteError(error));
    } finally {
      loading.value = false;
    }
  });

  const openMode = (name: 'production-task-create' | 'production-task-manual-create') =>
    router.push({ name, query: route.query });
  const backToList = () => router.push({ name: 'production-tasks' });

  return {
    ...source,
    ...manual,
    manualMode,
    appliedImportId,
    importActive,
    canImport,
    loading,
    submitting,
    activeStep,
    reviewVisible,
    saveError,
    options,
    taskNumberSuffix,
    taskNumber,
    plan,
    pmcApproval,
    productSummaries,
    currentAmount,
    currentQuantity,
    setRequirement,
    nextStep,
    previousStep,
    manualPayload,
    saveManual,
    save,
    clearImportForm,
    applyImport,
    importDisplayValue,
    employeeNames,
    salespersonName,
    salespersonOptions,
    openMode,
    backToList
  };
}
