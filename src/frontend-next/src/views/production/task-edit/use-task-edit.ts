import { computed, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isAxiosError } from 'axios';
import { fetchProductionTask, fetchProductionTaskOptions, updateProductionTask } from '@/api/productionTasks';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { apiErrorMessage } from '@/utils/api-error';
import { multiplyAmount4, sumAmounts4 } from '@/utils/salesCny';
import type { ProductionTask, ProductionTaskOptions, ProductionTaskPatchInput } from '@/types/productionTask';
import {
  bomConfirmationToken,
  newForm,
  normalizeAmounts,
  normalizedRequirementsHtml,
  orderOwnedFields,
  plainFields,
  planFields,
  productPayload,
  sameRequirementsHtml,
  toEditable,
  toForm
} from './edit-model';
import type { EditForm, EditableProduct, PlainField } from './edit-model';
import { editProblem } from './edit-validation';
import { useProductEditor } from './use-product-editor';

export interface FieldChange {
  key: string;
  label: string;
  before: string;
  after: string;
  /** 会影响已关联的 BOM */
  bomImpact: boolean;
}

const sorted = (ids: string[]) => JSON.stringify([...ids].sort());

function errorText(cause: unknown) {
  if (isAxiosError(cause) && cause.response?.status === 412) return '数据已被其他人修改，请重新加载后再保存。';
  if (cause instanceof Error && !isAxiosError(cause)) return cause.message;
  return apiErrorMessage(cause, { fallback: '保存失败，请检查填写内容。' });
}

/** 编辑生产任务单：只提交改过且允许改的字段 */
export function useTaskEdit() {
  const route = useRoute();
  const router = useRouter();
  const taskId = computed(() => (typeof route.params.taskId === 'string' ? route.params.taskId : ''));

  const task = ref<ProductionTask | null>(null);
  const options = ref<ProductionTaskOptions | null>(null);
  const etag = ref('');
  const loading = ref(true);
  const saving = ref(false);
  const loadError = ref('');
  const bomSyncMode = ref<'SYNC' | 'KEEP'>('SYNC');
  const form = reactive(newForm());
  const originalForm = ref<EditForm>(newForm());
  const products = ref<EditableProduct[]>([]);
  let saved = false;

  const isTerminal = computed(() => ['COMPLETED', 'CANCELLED'].includes(task.value?.status || ''));
  const canSave = computed(() => !isTerminal.value && task.value?.allowed_update_fields?.length !== 0);
  const sourceLocked = computed(() =>
    Boolean(task.value?.sales_order_id || task.value?.products.some(row => row.source_delivery_batch_line_id))
  );
  const planOnly = computed(() => {
    const fields = task.value?.allowed_update_fields;
    return Boolean(fields?.length && fields.every(field => planFields.includes(field)));
  });

  function canEditField(field: string) {
    if (!task.value || isTerminal.value) return false;
    return task.value.allowed_update_fields?.includes(field) ?? true;
  }

  const editor = useProductEditor({
    task,
    options,
    products,
    editable: () => canEditField('products') && !sourceLocked.value
  });

  watch(
    () => form.includes_tax,
    value => {
      if (!value) form.tax_rate = null;
    }
  );

  const followerOptions = computed(() => {
    const available = options.value?.employees || [];
    const missing = (task.value?.followers || []).filter(
      employee => form.follower_ids.includes(employee.id) && !available.some(item => item.id === employee.id)
    );
    return [...available, ...missing];
  });
  /** 原业务员不在候选里时也要显示姓名，不能露出编号 */
  const salespersonOptions = computed(() => {
    const available = options.value?.salespeople || [];
    const current = task.value?.salesperson;
    return !current || available.some(item => item.id === current.id) ? available : [...available, current];
  });
  const followerNames = (ids: string[]) =>
    ids.map(id => followerOptions.value.find(item => item.id === id)?.display_name || id).join('、') || '未设置';

  const savedProduct = (id: string) => task.value?.products.find(item => item.id === id);
  const priceChanged = (row: EditableProduct) => row.unitPriceCny !== savedProduct(row.id)?.local_unit_price;
  /** 数量以外的产品资料是否改过 */
  const detailChanged = (row: EditableProduct) =>
    JSON.stringify(row.payload) !== row.originalPayload ||
    priceChanged(row) ||
    Boolean(editor.productFiles.value[row.id]?.length) ||
    row.payload.details.some(detail => Boolean(editor.detailFiles.value[detail.client_key]));

  /** 只用已冻结的人民币单价预览金额，不重新取汇率 */
  function productAmountCny(row: EditableProduct) {
    if (row.quantity === row.originalQuantity && !priceChanged(row)) return row.lineAmountCny;
    return multiplyAmount4(row.unitPriceCny, row.quantity) ?? '—';
  }
  const totalAmountCny = computed(
    () =>
      sumAmounts4(
        products.value.map(row => {
          const amount = productAmountCny(row);
          return /^\d+\.\d{4}$/.test(amount) ? amount : null;
        })
      ) || '—'
  );
  const quantitySummary = computed(() => {
    const totals = new Map<string, number>();
    products.value.forEach(row =>
      totals.set(row.unitName, (totals.get(row.unitName) || 0) + Number(row.quantity || 0))
    );
    return [...totals].map(([unit, quantity]) => `${quantity.toLocaleString('zh-CN')} ${unit}`).join(' / ');
  });

  const requirementsChanged = computed(
    () => !sameRequirementsHtml(form.special_requirements_html, originalForm.value.special_requirements_html)
  );
  const followersChanged = computed(() => sorted(form.follower_ids) !== sorted(originalForm.value.follower_ids));
  const changedPlainFields = computed(() =>
    (Object.keys(plainFields) as PlainField[]).filter(
      key => !(sourceLocked.value && orderOwnedFields.includes(key)) && form[key] !== originalForm.value[key]
    )
  );

  function fieldText(key: PlainField, value: EditForm[PlainField]) {
    if (key === 'salesperson_id') {
      return salespersonOptions.value.find(item => item.id === value)?.display_name || '—';
    }
    if (typeof value === 'boolean') return value ? '是' : '否';
    return value === null || value === '' ? '—' : String(value);
  }

  function productChanges(current: ProductionTask): FieldChange[] {
    const bomImpact = (id: string) => Boolean(current.current_boms?.some(bom => bom.product_line_id === id));
    const quantities = products.value
      .filter(row => row.quantity !== row.originalQuantity)
      .map(row => ({
        key: `quantity-${row.id}`,
        label: `${row.productName} / ${row.colorLabel}`,
        before: `${row.originalQuantity} ${row.unitName}`,
        after: `${row.quantity} ${row.unitName}`,
        bomImpact: bomImpact(row.id)
      }));
    const details = products.value.filter(detailChanged).map(row => ({
      key: `product-${row.id}`,
      label: row.productName,
      before: row.originalPayload ? '原产品资料' : '无',
      after: '产品资料已修改',
      bomImpact: bomImpact(row.id)
    }));
    const removed = current.products
      .filter(row => !products.value.some(item => item.id === row.id))
      .map(row => ({
        key: `removed-${row.id}`,
        label: row.product_name,
        before: '原产品',
        after: '已移除',
        bomImpact: bomImpact(row.id)
      }));
    return [...quantities, ...details, ...removed];
  }

  const changes = computed<FieldChange[]>(() => {
    const current = task.value;
    if (!current) return [];
    const original = originalForm.value;
    const plain = changedPlainFields.value.map(key => ({
      key: key as string,
      label: plainFields[key] as string,
      before: fieldText(key, original[key]),
      after: fieldText(key, form[key]),
      bomImpact: false
    }));
    if (form.delivery_date !== original.delivery_date) {
      plain.push({
        key: 'delivery',
        label: '预计交期',
        before: original.delivery_date,
        after: form.delivery_date,
        bomImpact: false
      });
    }
    if (followersChanged.value) {
      plain.push({
        key: 'followers',
        label: '跟单员',
        before: current.followers.map(item => item.display_name).join('、') || '未设置',
        after: followerNames(form.follower_ids),
        bomImpact: false
      });
    }
    if (requirementsChanged.value) {
      plain.push({ key: 'requirements', label: '生产要求', before: '原要求', after: '已修改', bomImpact: false });
    }
    return [...plain, ...productChanges(current)];
  });

  const dirty = computed(() => changes.value.length > 0);
  const numberOnly = computed(() => changes.value.length === 1 && changes.value[0].key === 'task_number');
  const pmcApproval = computed(() => options.value?.production_task_pmc_approval_enabled !== false);
  const keepsStatus = computed(() => planOnly.value || numberOnly.value);
  const statusIn = (...values: string[]) => values.includes(task.value?.status || '');
  const returnsToDraft = computed(
    () => pmcApproval.value && !keepsStatus.value && statusIn('PENDING_VALIDATION', 'READY')
  );
  const returnsToInspection = computed(
    () => options.value !== null && !pmcApproval.value && !keepsStatus.value && statusIn('DRAFT', 'READY')
  );
  /** 保存后任务状态会怎样 */
  const statusEffect = computed(() => {
    if (returnsToDraft.value) return '保存后任务回到草稿，需重新提交 PMC。';
    if (returnsToInspection.value) return '保存后进入待检验。';
    return '保存后保留当前生产状态。';
  });

  function buildPatch(): ProductionTaskPatchInput {
    const current = task.value;
    if (!current) return {};
    const patch: ProductionTaskPatchInput = {};
    if (form.delivery_date !== current.delivery_date) patch.delivery_date = form.delivery_date;
    if (followersChanged.value) patch.follower_ids = [...form.follower_ids];
    if (requirementsChanged.value) {
      patch.special_requirements_html = normalizedRequirementsHtml(form.special_requirements_html);
    }
    changedPlainFields.value.forEach(key => {
      const clearable = key === 'planned_start_date' || key === 'planned_end_date';
      Object.assign(patch, { [key]: clearable ? form[key] || null : form[key] });
    });
    const productsChanged =
      products.value.length !== current.products.length ||
      products.value.some(row => row.quantity !== row.originalQuantity || detailChanged(row));
    if (productsChanged) {
      patch.products = products.value.map(row =>
        row.sourceLocked
          ? productPayload(savedProduct(row.id)!, row.quantity)
          : {
              ...row.payload,
              quantity: row.quantity,
              unit_price: row.isCny ? row.unitPriceCny : row.payload.unit_price
            }
      );
    }
    return Object.fromEntries(
      Object.entries(patch).filter(([field]) => canEditField(field))
    ) as ProductionTaskPatchInput;
  }

  function validate() {
    if (isTerminal.value) return '已完成或已取消的任务不能编辑。';
    if (!canSave.value || !task.value) return '当前任务不可编辑。';
    // 只改单号时不要求补齐旧资料
    if (numberOnly.value) return '';
    return editProblem({
      form,
      products: products.value,
      task: task.value,
      planOnly: planOnly.value,
      sourceLocked: sourceLocked.value
    });
  }

  /** 只有影响 BOM 或任务状态时才需要用户再确认，普通修改直接保存 */
  function confirmText() {
    const affected = changes.value.filter(item => item.bomImpact).length;
    if (affected) {
      let effect = '保存后保留当前生产状态；';
      if (returnsToDraft.value) effect = '保存后任务将回到草稿并重新走 PMC；';
      else if (returnsToInspection.value) effect = '保存后进入待检验；';
      const handling = bomSyncMode.value === 'SYNC' ? '同步并生成必要的新版本' : '保留当前 BOM';
      return `本次有 ${affected} 项产品变更会影响关联 BOM。${effect}请选择的 BOM 处理方式为“${handling}”。`;
    }
    if (returnsToDraft.value) return '保存后，待确认或已确认的任务将回到草稿，需要重新提交 PMC。';
    if (returnsToInspection.value) return '确认保存并进入待检验？';
    return '';
  }

  async function confirmSave() {
    const text = confirmText();
    if (!text) return true;
    try {
      await ElMessageBox.confirm(text, '确认保存修改', {
        type: 'warning',
        confirmButtonText: '确认保存',
        cancelButtonText: '取消'
      });
      return true;
    } catch {
      return false;
    }
  }

  async function submit(patch: ProductionTaskPatchInput) {
    const send = (body: ProductionTaskPatchInput) =>
      updateProductionTask(taskId.value, body, editor.productFiles.value, editor.detailFiles.value, etag.value);
    try {
      return await send(patch);
    } catch (cause) {
      const token = bomConfirmationToken(cause);
      if (!token || planOnly.value) throw cause;
      return send({ ...patch, bom_sync_mode: bomSyncMode.value, bom_sync_token: token });
    }
  }

  async function save() {
    if (saving.value) return;
    const problem = validate();
    if (problem) {
      ElMessage.warning(problem);
      return;
    }
    const patch = buildPatch();
    if (!Object.keys(patch).length) {
      ElMessage.info('没有检测到需要保存的修改。');
      return;
    }
    if (!(await confirmSave())) return;
    saving.value = true;
    try {
      const result = await submit(patch);
      saved = true;
      ElMessage.success('生产任务单修改已保存。');
      await router.replace({ name: 'production-task-detail', params: { taskId: result.data.id } });
    } catch (cause) {
      ElMessage.error(errorText(cause));
    } finally {
      saving.value = false;
    }
  }

  async function load() {
    loading.value = true;
    loadError.value = '';
    try {
      const [result, optionData] = await Promise.all([fetchProductionTask(taskId.value), fetchProductionTaskOptions()]);
      const loaded = { ...result.data, products: result.data.products.map(normalizeAmounts) };
      task.value = loaded;
      etag.value = result.etag;
      options.value = optionData;
      Object.assign(form, toForm(loaded));
      originalForm.value = toForm(loaded);
      products.value = loaded.products.map(row => toEditable(row, loaded));
    } catch (cause) {
      loadError.value = errorText(cause);
    } finally {
      loading.value = false;
    }
  }

  const back = () => router.push({ name: 'production-task-detail', params: { taskId: taskId.value } });

  // 切换页签时内容还在，只在关闭页签或离开系统时提醒
  useUnsavedChanges(() => dirty.value && !saved);

  return {
    task,
    options,
    loading,
    saving,
    loadError,
    bomSyncMode,
    form,
    products,
    isTerminal,
    canSave,
    sourceLocked,
    canEditField,
    followerOptions,
    salespersonOptions,
    productAmountCny,
    totalAmountCny,
    quantitySummary,
    changes,
    dirty,
    returnsToDraft,
    statusEffect,
    buildPatch,
    save,
    load,
    back,
    ...editor
  };
}
