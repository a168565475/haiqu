import { computed, reactive, ref } from 'vue';
import { issueSetQuantity, sewingSetQuantity, uniqueIssueColor, validSetCount } from '@/utils/materialIssueQuantities';
import { useAssemblySetCounts } from '@/utils/useAssemblySetCounts';
import type { MaterialIssue, MaterialIssueLineType, SewingSetCount, SewingSetInputs } from '@/types/materialIssue';
import type { IssueContext } from './use-issue-context';

/** 按订单套数推算申请数量：普通单一个参考数，车缝按颜色分填，装配再把管材和车缝分开 */
export function useSetCounts(context: IssueContext) {
  const { selected, selectedRows, recordedRows, shownProducts, products, taskAssembly, taskSewing, taskRaw } = context;

  const referenceSetInput = ref('');
  const sewingCounts = reactive<SewingSetInputs>({ RAW: {}, SEMI: {} });

  const referenceSets = computed(() =>
    validSetCount(referenceSetInput.value) ? Number(referenceSetInput.value) : null
  );
  const invalidSewingCount = computed(() =>
    Object.values(sewingCounts).some(group => Object.values(group).some(value => value && !validSetCount(value)))
  );
  const assembly = useAssemblySetCounts(
    computed(() => (taskAssembly.value ? selectedRows.value : [])),
    selected,
    referenceSetInput
  );
  const referenceColorId = computed(() => (taskAssembly.value ? assembly.rawColor : ''));

  const commonOrderUnit = computed(() => {
    const unit = shownProducts.value[0]?.unit;
    return taskRaw.value && products.value.some(item => item.unit !== unit) ? '' : unit;
  });
  const orderUnit = computed(
    () => products.value.find(item => item.id === referenceColorId.value)?.unit || commonOrderUnit.value
  );

  function changeReferenceSets(value: string) {
    const previous = referenceSets.value;
    referenceSetInput.value = value.trim();
    if (!referenceSets.value || referenceSets.value === previous) return;
    for (const row of taskAssembly.value ? assembly.raw : selectedRows.value) {
      const suggested = issueSetQuantity(row, referenceSets.value, referenceColorId.value);
      if (suggested !== null) selected[row.requirement_id] = suggested;
    }
  }

  function confirmColors(type: MaterialIssueLineType, counts: Record<string, string>) {
    const previous = sewingCounts[type];
    // 不覆盖未改色的实领量，尤其是再次打开弹窗、从辅料切到裁片时
    const changedRows = selectedRows.value.filter(
      row => row.line_type === type && row.product_color_options?.some(({ id }) => counts[id] !== previous[id])
    );
    for (const row of changedRows) {
      const suggestion = sewingSetQuantity(row, counts);
      if (suggestion !== null) selected[row.requirement_id] = suggestion;
      else if (selected[row.requirement_id] === sewingSetQuantity(row, previous)) selected[row.requirement_id] = '';
    }
    sewingCounts[type] = counts;
    referenceSetInput.value = '';
  }

  function savedCounts(type: MaterialIssueLineType): SewingSetCount[] {
    const rows = recordedRows.value.filter(row => row.line_type === type);
    const ids = new Set(rows.flatMap(row => row.product_color_options?.map(option => option.id) || []));
    return Object.entries(sewingCounts[type])
      .filter(([id]) => ids.has(id))
      .map(([id, count]) => ({ product_line_id: id, count: count ? Number(count) : null }));
  }

  /** 提交内容里的套数部分 */
  function setCountPayload(): Record<string, unknown> {
    if (taskSewing.value && Object.values(sewingCounts).some(group => Object.keys(group).length)) {
      return {
        sewing_set_counts: savedCounts('RAW'),
        sewing_piece_set_counts: savedCounts('SEMI'),
        reference_set_count: null
      };
    }
    return {
      ...(context.useReferenceSets.value ? { reference_set_count: referenceSets.value } : {}),
      ...(taskAssembly.value ? { assembly_set_counts: assembly.payload } : {})
    };
  }

  function restoreSewing(issue: MaterialIssue, type: MaterialIssueLineType) {
    const rows = selectedRows.value.filter(row => row.line_type === type);
    const ids = new Set(rows.flatMap(row => row.product_color_options?.map(option => option.id) || []));
    const saved =
      type === 'SEMI' ? (issue.sewing_piece_set_counts ?? issue.sewing_set_counts) : issue.sewing_set_counts;
    if (saved) {
      sewingCounts[type] = Object.fromEntries(
        saved
          .filter(item => ids.has(item.product_line_id))
          .map(item => [item.product_line_id, String(item.count ?? '')])
      );
      return;
    }
    // 旧单没有分组张数。多色只恢复可识别的颜色，保留每行实领，不把整单参考数重复带给每个颜色
    const color = uniqueIssueColor(rows);
    sewingCounts[type] = color
      ? { [color]: referenceSetInput.value }
      : Object.fromEntries([...ids].map(id => [id, '']));
  }

  /** 还原原单的套数；要在申请数量还原之后调用 */
  function restoreSetCounts(issue: MaterialIssue) {
    if (taskAssembly.value) {
      assembly.restore(issue);
    } else if (taskSewing.value) {
      restoreSewing(issue, 'RAW');
      restoreSewing(issue, 'SEMI');
    }
  }

  return {
    referenceSetInput,
    referenceSets,
    sewingCounts,
    invalidSewingCount,
    assembly,
    referenceColorId,
    commonOrderUnit,
    orderUnit,
    changeReferenceSets,
    confirmColors,
    setCountPayload,
    restoreSetCounts
  };
}

export type SetCounts = ReturnType<typeof useSetCounts>;
