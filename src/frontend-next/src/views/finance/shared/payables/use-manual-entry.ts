import { computed, onMounted, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { createManualPayable, manualOptions } from '@/api/financeManualPayables';
import { createClientUuid } from '@/utils/clientUuid';
import type { ManualPayable, ManualPayableInput, ManualPayableOptions } from '@/types/financeManualPayables';
import { ledgerToday } from '../../supplierLedgerDisplay';
import { isUncertain } from '../request-error';
import { manualError } from './manual-error';
import { lineIssue, submitLines } from './manual-lines';
import { useManualGrid } from './use-manual-grid';

export type PartyArchive = 'suppliers' | 'factories';

/** 财务手录应付：整单只有一个幂等键，结果不明时按原内容重试 */
export function useManualEntry(defaultType: PartyArchive, saved: (record: ManualPayable) => void) {
  const partyType = ref<PartyArchive>(defaultType);
  const party = ref('');
  const date = ref(ledgerToday());
  const number = ref('');
  const note = ref('');
  const options = ref<ManualPayableOptions>({ suppliers: [], factories: [] });
  const loadingOptions = ref(false);
  const saving = ref(false);
  const error = ref('');
  const retryInput = ref<ManualPayableInput>();
  const requestKey = createClientUuid();
  const disabled = computed(() => saving.value || Boolean(retryInput.value));
  const entry = useManualGrid(() => disabled.value);
  const { lines, filledLines, summary, focusField } = entry;

  async function loadOptions() {
    loadingOptions.value = true;
    error.value = '';
    try {
      options.value = await manualOptions();
    } catch (cause) {
      error.value = manualError(cause, '往来单位加载失败');
    } finally {
      loadingOptions.value = false;
    }
  }

  function validateEntry(confirming: boolean) {
    if (!party.value || !date.value) return '请选择往来单位和收货日期。';
    if (!filledLines.value.length) return '请至少填写一行品名、数量和单位。';
    for (const line of filledLines.value) {
      const issue = lineIssue(line, confirming);
      if (issue) {
        focusField(line, issue.field);
        return `第 ${lines.value.indexOf(line) + 1} 行${issue.message}`;
      }
    }
    return summary.value.cents === null ? '应付合计整数部分不能超过 20 位。' : '';
  }

  const buildInput = (confirming: boolean): ManualPayableInput => ({
    request_key: requestKey,
    supplier_id: partyType.value === 'suppliers' ? party.value : null,
    factory_id: partyType.value === 'factories' ? party.value : null,
    business_date: date.value,
    document_number: number.value.trim(),
    note: note.value.trim(),
    ...(confirming ? { confirm: true } : {}),
    lines: submitLines(filledLines.value)
  });

  async function submit(confirming = false) {
    if (saving.value) return;
    error.value = validateEntry(confirming);
    if (error.value) return;
    const input = retryInput.value ?? buildInput(confirming);
    saving.value = true;
    try {
      const { record } = await createManualPayable(input);
      retryInput.value = undefined;
      ElMessage.success(input.confirm ? '手录应付已保存并确认' : '手录应付已保存');
      saved(record);
    } catch (cause) {
      if (isUncertain(cause)) retryInput.value = input;
      error.value = manualError(cause, '保存结果待核实，请以原内容重试。');
    } finally {
      saving.value = false;
    }
  }

  const pendingContent = () =>
    party.value || number.value.trim() || note.value.trim() || filledLines.value.length
      ? [party.value, number.value, note.value, filledLines.value]
      : null;

  /** 整张表格填到一半时，关闭窗口前先问 */
  async function confirmClose() {
    if (saving.value) return false;
    if (!pendingContent()) return true;
    try {
      await ElMessageBox.confirm('已填的手录内容还没有保存，确定放弃？', '放弃手录', {
        confirmButtonText: '放弃',
        cancelButtonText: '继续填写',
        type: 'warning'
      });
      return true;
    } catch {
      return false;
    }
  }

  onMounted(loadOptions);

  return {
    ...entry,
    partyType,
    party,
    date,
    number,
    note,
    options,
    loadingOptions,
    saving,
    error,
    retryInput,
    disabled,
    loadOptions,
    submit,
    pendingContent,
    confirmClose
  };
}
