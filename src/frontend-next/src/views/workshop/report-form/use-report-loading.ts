import { ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage } from 'element-plus';
import { fetchPriceContext, fetchReportingContext, fetchWorkReport } from '@/api/workshopReporting';
import type { ReportLines } from './use-report-lines';
import { errorText } from './use-report-source';
import type { ReportSource } from './use-report-source';

/** 读取原报工、报工范围和适用工价方案；范围或日期变化后按新方案重新生成工序行 */
export function useReportLoading(source: ReportSource, lines: ReportLines) {
  const route = useRoute();
  const { isEdit, context, scheme, form, scheduleProduct, craftOptions, employeeOptions } = source;
  const loading = ref(false);
  const etag = ref('');
  /** 没有取得适用工价方案的原因 */
  const priceError = ref('');
  /** 编辑回填期间，范围变化不能触发重新生成 */
  const hydrating = ref(false);
  let priceRequestSequence = 0;

  function fetchScheme(product: NonNullable<typeof scheduleProduct.value>) {
    return fetchPriceContext({
      product_line_id: product.product_line_id,
      schedule_product_id: product.id,
      workshop_id: form.workshopId,
      craft_id: form.craftId,
      production_date: form.productionDate
    });
  }

  async function loadPrice() {
    if (hydrating.value) return;
    priceRequestSequence += 1;
    const current = priceRequestSequence;
    scheme.value = null;
    priceError.value = '';
    if (!scheduleProduct.value || !form.workshopId || !form.craftId || !form.productionDate) {
      form.lines = [];
      return;
    }
    try {
      const result = await fetchScheme(scheduleProduct.value);
      if (current !== priceRequestSequence) return;
      if (form.lines.some(line => line.workshop_employee_id || line.quantity)) {
        ElMessage.warning('报工范围或日期已变化，原填写行已按新适用方案重新生成。');
      }
      scheme.value = result;
      lines.buildInitialLines(result);
    } catch (error) {
      if (current !== priceRequestSequence) return;
      priceError.value = errorText(error);
      ElMessage.warning(priceError.value);
    }
  }

  async function loadReport() {
    const { data, etag: version } = await fetchWorkReport(String(route.params.reportId));
    etag.value = version;
    source.savedReporter.value = data.recorder;
    form.scheduleProductId = data.schedule_product_id;
    form.workshopId = data.workshop.id;
    form.craftId = data.scope_craft.id;
    form.productionDate = data.production_date;
    context.value = await fetchReportingContext(form.scheduleProductId, 'work_report');
    if (!scheduleProduct.value) throw new Error('原排产产品已不可访问。');
    scheme.value = await fetchScheme(scheduleProduct.value);
    form.lines = data.lines.map(item => ({
      ...lines.emptyEntry(item.scheme_line_id, item.workshop_employee_id, item.production_line),
      quantity: item.quantity
    }));
    lines.inactiveEmployeeNames.value = Object.fromEntries(
      data.lines.filter(item => item.workshop_employee_id).map(item => [item.workshop_employee_id, item.employee_name])
    );
    lines.originalQuantityBySchemeLine.value = data.lines.reduce<Record<string, number>>((values, item) => {
      values[item.scheme_line_id] = (values[item.scheme_line_id] || 0) + Number(item.quantity);
      return values;
    }, {});
  }

  async function load() {
    loading.value = true;
    hydrating.value = true;
    try {
      if (isEdit.value) await loadReport();
      else context.value = await fetchReportingContext(form.scheduleProductId || undefined, 'work_report');
    } catch (error) {
      ElMessage.error(errorText(error));
    } finally {
      hydrating.value = false;
    }
    if (!isEdit.value && context.value) await loadPrice();
    loading.value = false;
  }

  /** 关闭员工管理后更新员工名单，已填的行不动；刚离岗的员工仍显示姓名 */
  async function refreshEmployees() {
    const current = context.value;
    if (!current) return;
    try {
      const updated = await fetchReportingContext(form.scheduleProductId || undefined, 'work_report');
      if (context.value !== current) return;
      lines.inactiveEmployeeNames.value = {
        ...lines.inactiveEmployeeNames.value,
        ...Object.fromEntries(employeeOptions.value.map(item => [item.id, item.name]))
      };
      context.value = { ...current, employees: updated.employees };
    } catch (error) {
      ElMessage.error(errorText(error));
    }
  }

  watch(() => [form.scheduleProductId, form.workshopId, form.craftId, form.productionDate], loadPrice);
  watch(
    craftOptions,
    options => {
      if (!form.craftId && options.length === 1) form.craftId = options[0].id;
    },
    { immediate: true }
  );

  return { loading, etag, priceError, load, refreshEmployees };
}

export type ReportLoading = ReturnType<typeof useReportLoading>;
