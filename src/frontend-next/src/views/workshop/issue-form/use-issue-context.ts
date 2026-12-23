import { computed, reactive, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { isRawIssuePipe, issuePipeRootCount, issueRequestedQuantity } from '@/utils/materialIssueQuantities';
import { useAuthStore } from '@/stores/auth';
import type {
  MaterialIssueBatch,
  MaterialIssueOptions,
  MaterialIssueProduct,
  MaterialRequirement,
  MaterialRequirementBlocker,
  TaskIssueScope
} from '@/types/materialIssue';
import { omittedQuantity } from './issue-lines';
import { currentMinuteValue, isLegacyPackagingLink, planWorkshopNames, scopeFromQuery } from './issue-scope';

/** 领料表单的数据，以及由地址参数和原单决定的领料方式 */
export function useIssueContext() {
  const route = useRoute();
  const auth = useAuthStore();

  const warehouseDirect = route.name === 'material-issue-direct-new';
  const issueId = computed(() => String(route.params.issueId || ''));
  const editing = computed(() => Boolean(issueId.value));
  const legacyPackagingLink = isLegacyPackagingLink(route.query, editing.value);

  const taskScope = ref<TaskIssueScope | undefined>(scopeFromQuery(route.query, editing.value));
  const taskScoped = computed(() => Boolean(taskScope.value));
  const taskPackaging = computed(() => taskScope.value === 'TASK_PACKAGING');
  const taskMetal = computed(() => taskScope.value === 'TASK_METAL');
  const taskSewing = computed(() => taskScope.value === 'TASK_SEWING');
  const taskAssembly = computed(() => taskScope.value === 'TASK_ASSEMBLY');
  const taskRaw = computed(() => taskScoped.value && !taskPackaging.value);

  const options = ref<MaterialIssueOptions>({ production_tasks: [], workshops: [], recipients: [] });
  const products = ref<MaterialIssueProduct[]>([]);
  const requirements = ref<MaterialRequirement[]>([]);
  const blockers = ref<MaterialRequirementBlocker[]>([]);
  /** 已选物料的申请数量，键为需求行编号；领料明细表直接改这里 */
  const selected = reactive<Record<string, string>>({});
  const allocations = reactive<Record<string, MaterialIssueBatch[]>>({});
  const form = reactive({
    production_task_id: '',
    product_line_id: '',
    workshop_id: '',
    recipient_workshop_employee_id: '',
    issue_at: currentMinuteValue(),
    remark: ''
  });

  const loadedIssueId = ref('');
  const etag = ref('');
  const editLoadComplete = ref(false);
  const savedTaskNumber = ref('');
  const savedWorkshopName = ref('');
  const savedPlanCategory = ref('');

  const planCategory = computed(() =>
    legacyPackagingLink ? 'ASSEMBLY' : String(route.query.plan_category || '').toUpperCase()
  );
  const scheduleProductId = computed(() => String(route.query.schedule_product_id || ''));
  const planContextActive = computed(() => !editing.value && Boolean(planWorkshopNames[planCategory.value]));
  const useReferenceSets = computed(() =>
    ['SEWING', 'ASSEMBLY'].includes(editing.value ? savedPlanCategory.value : planCategory.value)
  );

  const workshopName = computed(
    () => savedWorkshopName.value || options.value.workshops.find(item => item.id === form.workshop_id)?.name
  );
  const taskNumber = computed(
    () =>
      options.value.production_tasks.find(task => task.id === form.production_task_id)?.task_number ||
      savedTaskNumber.value
  );
  const customerName = computed(
    () => options.value.production_tasks.find(task => task.id === form.production_task_id)?.customer_name
  );
  const pipeInRoots = computed(() => !taskPackaging.value && workshopName.value === '金工车间');
  const showSemiPartition = computed(() =>
    taskScoped.value
      ? taskSewing.value || taskAssembly.value
      : editing.value || !['METAL', 'CUTTING'].includes(planCategory.value)
  );
  const showPipeDeduction = computed(
    () => !taskPackaging.value && planCategory.value !== 'ASSEMBLY' && workshopName.value !== '装配车间'
  );

  const recipients = computed(() =>
    options.value.recipients.filter(item => !form.workshop_id || item.workshop_id === form.workshop_id)
  );
  watch(
    () => form.workshop_id,
    () => {
      if (!recipients.value.some(item => item.id === form.recipient_workshop_employee_id)) {
        form.recipient_workshop_employee_id = '';
      }
    }
  );

  const selectedRows = computed(() => requirements.value.filter(item => item.requirement_id in selected));
  /** 真正要领的明细：选了但没填数量或填 0 的不算 */
  const recordedRows = computed(() =>
    selectedRows.value.filter(item => !omittedQuantity(selected[item.requirement_id]))
  );
  /** 直接领料出库预览的明细；管材按整根换算 */
  const directRows = computed(() =>
    recordedRows.value.map(item => {
      const requested = issueRequestedQuantity(selected[item.requirement_id] || '', item, pipeInRoots.value);
      return {
        ...item,
        requested_quantity: requested,
        bar_count: isRawIssuePipe(item) ? (issuePipeRootCount(requested, item) ?? undefined) : undefined
      };
    })
  );

  const productUnits = computed(() => new Map(products.value.map(item => [item.id, item.unit || ''])));
  const orderCounts = computed(() => new Map(products.value.map(item => [item.id, item.quantity || ''])));
  /** 整单领料显示任务下全部产品，其余只显示本次产品 */
  const shownProducts = computed(() =>
    taskRaw.value ? products.value : products.value.filter(item => item.id === form.product_line_id)
  );

  const hasIssuePermission = (code: string) =>
    Boolean(auth.user?.is_superuser || auth.hasPermission(`material_issues.${code}`));
  const canSavePackaging = computed(() =>
    hasIssuePermission(editing.value ? 'change_materialissue' : 'add_materialissue')
  );
  const canSubmitPackaging = computed(() => canSavePackaging.value && hasIssuePermission('submit_materialissue'));

  return {
    route,
    auth,
    warehouseDirect,
    issueId,
    editing,
    legacyPackagingLink,
    taskScope,
    taskScoped,
    taskPackaging,
    taskMetal,
    taskSewing,
    taskAssembly,
    taskRaw,
    options,
    products,
    requirements,
    blockers,
    selected,
    allocations,
    form,
    loadedIssueId,
    etag,
    editLoadComplete,
    savedTaskNumber,
    savedWorkshopName,
    savedPlanCategory,
    planCategory,
    scheduleProductId,
    planContextActive,
    useReferenceSets,
    workshopName,
    taskNumber,
    customerName,
    pipeInRoots,
    showSemiPartition,
    showPipeDeduction,
    recipients,
    selectedRows,
    recordedRows,
    directRows,
    productUnits,
    orderCounts,
    shownProducts,
    canSavePackaging,
    canSubmitPackaging
  };
}

export type IssueContext = ReturnType<typeof useIssueContext>;
