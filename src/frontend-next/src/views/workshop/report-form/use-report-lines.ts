import { computed, ref } from 'vue';
import { reportLineAmount, sumWageAmounts } from '@/utils/wageMoney';
import { wageOrderQuantity } from '@/utils/wageOrderQuantity';
import type { WageScheme, WageSchemeLine, WorkReportEmployee } from '@/types/workshopReporting';
import { quantityText } from '../report-list/report-format';
import { countUnit, groupEmployees, groupEntries, reportColorInfo, submittedQuantity } from './report-rows';
import type { EntryLine, ReportRow } from './report-rows';
import type { ReportSource } from './use-report-source';

/** 工序行、员工和装配线的填写，以及数量、进度和工费计算 */
export function useReportLines(source: ReportSource) {
  const { form, scheme, scheduleProduct, employeeOptions, isAssembly, isSewing, reportCategory, schemeLine } = source;
  const inactiveEmployeeNames = ref<Record<string, string>>({});
  /** 编辑前这张报工在各工序上的数量，算剩余可报时要先扣掉 */
  const originalQuantityBySchemeLine = ref<Record<string, number>>({});
  const bulkAssemblyLine = ref<number | null>(null);
  let nextRowKey = 0;

  const commonAssemblyLine = computed(() => {
    const line = form.lines[0]?.production_line ?? null;
    return form.lines.every(entry => entry.production_line === line) ? line : null;
  });

  function emptyEntry(id: string, employee = '', line: number | null = null): EntryLine {
    nextRowKey += 1;
    return {
      key: nextRowKey,
      scheme_line_id: id,
      workshop_employee_id: employee,
      production_line: line,
      quantity: ''
    };
  }

  /** 车缝一行只报一人，其他车间一道工序可选多人、逐人填数量 */
  function allowsMultipleEmployees() {
    return isAssembly.value || reportCategory.value === 'METAL' || reportCategory.value === 'CUTTING';
  }

  /** 默认员工：先用派工名单，没派工用上次报工的人 */
  function availableRoster(line: WageSchemeLine): WorkReportEmployee[] {
    const lastEmployee = line.last_workshop_employee_id
      ? [{ workshop_employee_id: line.last_workshop_employee_id, production_line: null }]
      : [];
    const roster = line.assigned_employees ?? line.last_employees ?? lastEmployee;
    return roster.filter(member => employeeOptions.value.some(employee => employee.id === member.workshop_employee_id));
  }

  function initialEntries(line: WageSchemeLine): EntryLine[] {
    const available = availableRoster(line);
    if (isSewing.value && available.length > 1) {
      // 车缝一行只报一人：上次只有一人且还在名单里才带出，否则留空让主管选
      const last = line.last_employees?.length === 1 ? line.last_employees[0] : undefined;
      const employee = available.find(member => member.workshop_employee_id === last?.workshop_employee_id);
      return [emptyEntry(line.id, employee?.workshop_employee_id)];
    }
    const keepAll = allowsMultipleEmployees() || line.assigned_employees !== undefined;
    const selected = keepAll ? available : available.slice(0, 1);
    if (!selected.length) return [emptyEntry(line.id)];
    return selected.map(member =>
      emptyEntry(line.id, member.workshop_employee_id, isAssembly.value ? member.production_line : null)
    );
  }

  function buildInitialLines(value: WageScheme) {
    bulkAssemblyLine.value = null;
    originalQuantityBySchemeLine.value = {};
    form.lines = value.lines.filter(item => item.status === 'ACTIVE').flatMap(initialEntries);
  }

  const rowsByOperation = computed(() => groupEntries(form.lines));

  const reportRows = computed(() =>
    form.lines.flatMap<ReportRow>(entry => {
      const schemeLineId = entry.scheme_line_id;
      const line = schemeLine(schemeLineId);
      const multiple = allowsMultipleEmployees();
      const entries = multiple ? rowsByOperation.value.get(schemeLineId)! : [entry];
      if (entries[0] !== entry) return [];
      const employees = groupEmployees(entries);
      return [
        {
          key: multiple ? schemeLineId : entry.key,
          scheme_line_id: schemeLineId,
          line,
          colorInfo: reportColorInfo(line),
          multiple,
          entries: employees.flatMap(employee => employee.entries),
          employeeIds: employees.map(employee => employee.id).filter(Boolean),
          employees
        }
      ];
    })
  );

  function selectEmployees(row: ReportRow, employeeIds: string | string[]) {
    const [first] = row.entries;
    if (typeof employeeIds === 'string') {
      first.workshop_employee_id = employeeIds;
      return;
    }
    // 先填了数量再选人时，把没选人的那条给新选的员工
    const unassigned = row.entries.filter(entry => !entry.workshop_employee_id);
    const selected = employeeIds.flatMap(id => {
      const existing = row.employees.find(employee => employee.id === id);
      if (existing) return existing.entries;
      const draft = unassigned.shift();
      return [
        draft ? { ...draft, workshop_employee_id: id } : emptyEntry(row.scheme_line_id, id, bulkAssemblyLine.value)
      ];
    });
    selected.push(...unassigned);
    if (!selected.length) selected.push(emptyEntry(row.scheme_line_id, '', bulkAssemblyLine.value));
    form.lines = form.lines.flatMap(entry => {
      if (entry.key === first.key) return selected;
      return entry.scheme_line_id === row.scheme_line_id ? [] : [entry];
    });
  }

  function setAssemblyLine(line: number) {
    bulkAssemblyLine.value = line;
    form.lines.forEach(entry => {
      entry.production_line = line;
    });
  }

  function employeeName(id: string) {
    const employee = employeeOptions.value.find(item => item.id === id);
    return employee?.name || inactiveEmployeeNames.value[id] || '未选员工';
  }

  /** 已离岗但这张报工还在用的员工，下拉里要留着 */
  const unavailableEmployees = (row: ReportRow) =>
    row.employeeIds.filter(
      id => inactiveEmployeeNames.value[id] && !employeeOptions.value.some(employee => employee.id === id)
    );

  const currentSubmitted = (id: string) => submittedQuantity(rowsByOperation.value.get(id) || []);
  const baseCumulative = (id: string) =>
    Math.max(0, Number(schemeLine(id)?.cumulative_quantity || 0) - (originalQuantityBySchemeLine.value[id] || 0));

  function remainingQuantity(id: string) {
    const required = Number(schemeLine(id)?.required_quantity);
    return Number.isFinite(required) ? Math.max(0, required - baseCumulative(id)) : 0;
  }

  function overReportMessage(row: ReportRow) {
    if (!row.entries.some(entry => entry.quantity)) return '';
    const required = Number(row.line?.required_quantity);
    if (!Number.isFinite(required) || required <= 0) return '';
    const remaining = remainingQuantity(row.scheme_line_id);
    const extra = currentSubmitted(row.scheme_line_id) - remaining;
    if (extra <= 0) return '';
    return `当前最多可报 ${quantityText(remaining)}，超出 ${quantityText(extra)} ${countUnit(row.line)}`;
  }

  function progressPercent(id: string) {
    const required = Number(schemeLine(id)?.required_quantity);
    if (!Number.isFinite(required) || required <= 0) return 0;
    return Math.min(100, Math.max(0, Math.round(((baseCumulative(id) + currentSubmitted(id)) * 100) / required)));
  }

  function willCompletePlan() {
    const lines = scheme.value?.lines.filter(item => item.status === 'ACTIVE') || [];
    return (
      lines.length > 0 &&
      lines.every(line => baseCumulative(line.id) + currentSubmitted(line.id) >= Number(line.required_quantity || 0))
    );
  }

  function orderQuantity(line?: WageSchemeLine) {
    const ownQuantity = line?.source_products?.length || (line?.order_quantity ?? null) !== null;
    if (line && ownQuantity) return wageOrderQuantity(line);
    return quantityText(scheduleProduct.value?.order_quantity);
  }

  const lineAmount = (entry: EntryLine) =>
    reportLineAmount(schemeLine(entry.scheme_line_id)?.declared_price, entry.quantity);
  const rowAmount = (row: ReportRow) => sumWageAmounts(row.entries.map(lineAmount));
  const total = computed(() => sumWageAmounts(form.lines.map(lineAmount)));

  return {
    inactiveEmployeeNames,
    originalQuantityBySchemeLine,
    commonAssemblyLine,
    rowsByOperation,
    reportRows,
    emptyEntry,
    buildInitialLines,
    selectEmployees,
    setAssemblyLine,
    employeeName,
    unavailableEmployees,
    currentSubmitted,
    baseCumulative,
    remainingQuantity,
    overReportMessage,
    progressPercent,
    willCompletePlan,
    orderQuantity,
    rowAmount,
    total
  };
}

export type ReportLines = ReturnType<typeof useReportLines>;
