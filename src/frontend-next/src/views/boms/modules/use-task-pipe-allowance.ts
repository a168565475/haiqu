import { computed, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { fetchBomTaskPipePreview, saveBomTaskPipeAllowance } from '@/api/boms';
import { apiErrorMessage } from '@/utils/api-error';
import { useAuthStore } from '@/stores/auth';
import type { BomTaskPipePreview, TaskPipeGroup } from '@/types/bom';

/** 整单余量：每种原管填一个总数，全部加在最后一款 */
export function useTaskPipeAllowance(bomId: () => string, onSaved: () => void) {
  const auth = useAuthStore();
  const data = ref<BomTaskPipePreview>();
  const loadError = ref('');
  const saveError = ref('');
  const saving = ref(false);
  const drafts = ref<Record<string, string>>({});
  let controller: AbortController | undefined;

  const canEdit = computed(() => auth.hasPermission('boms.change_bom'));
  const missingBoms = computed(() =>
    data.value ? data.value.product_count - data.value.draft_count - data.value.verified_count : 0
  );

  function apply(result: BomTaskPipePreview) {
    data.value = result;
    drafts.value = Object.fromEntries(result.groups.map(group => [group.id, String(group.allowance_bars ?? '')]));
  }

  async function load() {
    controller?.abort();
    const current = new AbortController();
    controller = current;
    data.value = undefined;
    loadError.value = '';
    saveError.value = '';
    try {
      const result = await fetchBomTaskPipePreview(bomId(), current.signal);
      if (!current.signal.aborted) apply(result);
    } catch (cause) {
      if (current.signal.aborted) return;
      loadError.value = apiErrorMessage(cause, {
        forbidden: '当前账号没有查看 BOM 的权限。',
        fallback: '整单管材读取失败，请重试。'
      });
    }
  }

  watch(
    bomId,
    (_, __, onCleanup) => {
      load();
      onCleanup(() => controller?.abort());
    },
    { immediate: true }
  );

  /** 不能填的原因；空文字表示可以填 */
  function lockedReason(group: TaskPipeGroup) {
    if (group.locked_reason) return group.locked_reason;
    if (group.boms.some(bom => bom.verified) && !auth.hasPermission('boms.verify_bom')) {
      return '有 BOM 已确认，需要确认 BOM 的权限才能改';
    }
    return '';
  }

  const isChanged = (group: TaskPipeGroup) => drafts.value[group.id] !== String(group.allowance_bars ?? '');
  const isValid = (group: TaskPipeGroup) => /^\d{1,6}$/.test(drafts.value[group.id] ?? '');
  const changedGroups = computed(() => data.value?.groups.filter(isChanged) ?? []);
  const canSave = computed(() => changedGroups.value.length > 0 && changedGroups.value.every(isValid));

  /** 正在填写的结果：没改的行照已保存的显示，改了的行只有末款有余量 */
  function shownGroup(group: TaskPipeGroup) {
    if (!isChanged(group) || !isValid(group) || group.base_bars === null) return group;
    const extra = Number(drafts.value[group.id]);
    return {
      ...group,
      allowance_bars: extra,
      total_bars: group.base_bars + extra,
      boms: group.boms.map((bom, index) => {
        const bars = index === group.boms.length - 1 ? extra : 0;
        return { ...bom, allowance_bars: bars, total_bars: (bom.base_bars ?? 0) + bars };
      })
    };
  }

  const shownGroups = computed(() => data.value?.groups.map(shownGroup) ?? []);

  const totals = computed(() => {
    const sum = (field: 'base_bars' | 'allowance_bars' | 'total_bars') => {
      const values = shownGroups.value.map(group => group[field]);
      return values.includes(null) ? null : values.reduce<number>((result, value) => result + (value ?? 0), 0);
    };
    // 旧 BOM 可能只有总根数，已知合计按每种管的已知数相加
    const known = shownGroups.value.reduce((result, group) => result + (group.total_bars ?? group.known_total_bars), 0);
    return { base_bars: sum('base_bars'), allowance_bars: sum('allowance_bars'), total_bars: sum('total_bars'), known };
  });

  function setDraft(id: string, value: string) {
    drafts.value[id] = value
      .replace(/\D/g, '')
      .slice(0, 6)
      .replace(/^0+(?=\d)/, '');
  }

  async function save() {
    if (!data.value || !canSave.value || saving.value) return;
    saving.value = true;
    saveError.value = '';
    try {
      const allowances = changedGroups.value.map(group => ({
        id: group.id,
        allowance_bars: Number(drafts.value[group.id])
      }));
      apply(await saveBomTaskPipeAllowance(bomId(), { revision: data.value.revision, allowances }));
      ElMessage.success('整单余量已保存。');
      onSaved();
    } catch (cause) {
      saveError.value = apiErrorMessage(cause, {
        fallback: '余量没有保存，请重试。'
      });
    } finally {
      saving.value = false;
    }
  }

  /** 填了没保存就关闭时先问一声 */
  async function confirmClose() {
    if (saving.value) return false;
    if (!changedGroups.value.length) return true;
    try {
      await ElMessageBox.confirm('填写的余量还没有保存，确定关闭吗？', '余量未保存', {
        confirmButtonText: '不保存，关闭',
        cancelButtonText: '继续填写',
        type: 'warning'
      });
      return true;
    } catch {
      return false;
    }
  }

  return {
    data,
    loadError,
    saveError,
    saving,
    drafts,
    canEdit,
    missingBoms,
    shownGroups,
    totals,
    canSave,
    load,
    lockedReason,
    setDraft,
    save,
    confirmClose
  };
}
