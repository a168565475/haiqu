import { computed, reactive, ref } from 'vue';
import { useRoute } from 'vue-router';
import { apiErrorMessage } from '@/utils/api-error';
import { useAuthStore } from '@/stores/auth';
import type { ReportingContext, WageScheme } from '@/types/workshopReporting';
import { shanghaiToday } from './report-rows';
import type { EntryLine } from './report-rows';

export const errorText = (error: unknown) => apiErrorMessage(error, { fallback: '操作失败。' });

/** 报工范围：日期、产品、车间、工艺，以及由它们决定的员工和工艺选项 */
export function useReportSource() {
  const route = useRoute();
  const auth = useAuthStore();
  const isEdit = computed(() => Boolean(route.params.reportId));
  const context = ref<ReportingContext | null>(null);
  const scheme = ref<WageScheme | null>(null);
  const form = reactive({
    scheduleProductId: String(route.query.schedule_product_id || ''),
    workshopId: String(route.query.workshop_id || ''),
    craftId: String(route.query.craft_id || ''),
    productionDate: shanghaiToday(),
    lines: [] as EntryLine[]
  });

  const scheduleProduct = computed(() => {
    if (context.value?.schedule_product?.id === form.scheduleProductId) return context.value.schedule_product;
    return context.value?.schedule_products.find(item => item.id === form.scheduleProductId) || null;
  });
  const employeeOptions = computed(
    () => context.value?.employees.filter(item => item.workshop_id === form.workshopId) || []
  );
  const craftOptions = computed(() => context.value?.crafts.filter(item => item.workshop_id === form.workshopId) || []);
  const isAssembly = computed(
    () =>
      scheme.value?.scope_craft.plan_category === 'ASSEMBLY' ||
      route.query.plan_category === 'ASSEMBLY' ||
      craftOptions.value.some(item => item.id === form.craftId && item.plan_category === 'ASSEMBLY') ||
      context.value?.workshops.find(item => item.id === form.workshopId)?.name === '装配车间'
  );
  const reportCategory = computed(
    () =>
      scheme.value?.scope_craft.plan_category ??
      craftOptions.value.find(item => item.id === form.craftId)?.plan_category ??
      route.query.plan_category
  );
  const isSewing = computed(() => reportCategory.value === 'SEWING');
  const canManageEmployees = computed(
    () =>
      !isEdit.value &&
      Boolean(form.workshopId) &&
      (auth.user?.is_superuser || auth.hasPermission('workshop_config.view_workshopemployee'))
  );
  /** 改已有的报工时，负责人是当初报工的人，不是正在改的人 */
  const savedReporter = ref('');
  const reporterName = computed(() =>
    isEdit.value ? savedReporter.value : auth.user?.employee?.display_name || auth.user?.display_name || ''
  );
  const schemeLine = (id: string) => scheme.value?.lines.find(item => item.id === id);

  return {
    isEdit,
    context,
    scheme,
    form,
    scheduleProduct,
    employeeOptions,
    craftOptions,
    isAssembly,
    reportCategory,
    isSewing,
    canManageEmployees,
    savedReporter,
    reporterName,
    schemeLine
  };
}

export type ReportSource = ReturnType<typeof useReportSource>;
