import { nextTick, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage } from 'element-plus';
import { fetchWageScheme } from '@/api/workshopReporting';
import type { WageScheme } from '@/types/workshopReporting';
import { wageActionError } from '../wage-list/scheme-display';
import type { OperationPicker } from './use-operation-picker';
import type { SchemeLines } from './use-scheme-lines';
import type { SchemeScope } from './use-scheme-scope';
import { savedLine } from './wage-line';

interface LoadingTargets {
  lines: SchemeLines;
  picker: OperationPicker;
  source: Ref<{ id: string; status: string }>;
  etag: Ref<string>;
}

/** 读取方案和选项，并在任务单、车间、工艺、方案变化时清理不再匹配的内容 */
export function useSchemeLoading(scope: SchemeScope, { lines, picker, source, etag }: LoadingTargets) {
  const { form, context, groupId, isChange, selectedCraftId } = scope;
  const route = useRoute();
  const loading = ref(false);
  const hydrating = ref(false);
  const loadError = ref('');
  /** 被退回的方案，退回时写的原因 */
  const returnReason = ref('');
  /** 选项有三处会重新读取，共用一个序号，只采用最后一次的结果 */
  let contextRequestSequence = 0;

  function nextRequest() {
    contextRequestSequence += 1;
    return contextRequestSequence;
  }

  function failContext(error: unknown) {
    context.value = null;
    ElMessage.error(wageActionError(error));
  }

  watch(
    () => form.scheduleProductId,
    async (value, previous) => {
      if (hydrating.value || value === previous) return;
      if (form.craftIds.length || form.lines.length) {
        ElMessage.warning('排产产品已切换，原车间、工艺和工价明细已清空，请重新选择。');
      }
      form.workshopId = '';
      form.craftIds = [];
      form.operationProductName = '';
      form.lines = [];
      const current = nextRequest();
      loading.value = true;
      try {
        const nextContext = await scope.readContext(value || undefined);
        if (current === contextRequestSequence) context.value = nextContext;
      } catch (error) {
        if (current === contextRequestSequence) failContext(error);
      } finally {
        if (current === contextRequestSequence) loading.value = false;
      }
    }
  );

  watch(
    () => form.workshopId,
    (value, previous) => {
      if (loading.value || !previous || value === previous) return;
      if (form.craftIds.length || form.lines.length) {
        ElMessage.warning('车间已切换，原工艺和工价明细已清空，请重新选择。');
      }
      form.craftIds = [];
      form.operationProductName = '';
      form.lines = [];
    }
  );

  watch(
    scope.craftOptions,
    options => {
      if (!form.craftIds.length && options.length === 1) form.craftIds = [options[0].id];
    },
    { immediate: true }
  );

  watch(selectedCraftId, async (craft, previous) => {
    picker.metalOperationPickerVisible.value = false;
    picker.operationManagerVisible.value = false;
    if (!craft || craft === previous || !form.scheduleProductId || isChange.value || hydrating.value) return;
    const current = nextRequest();
    try {
      const next = await scope.readContext(form.scheduleProductId);
      if (current !== contextRequestSequence || craft !== selectedCraftId.value) return;
      context.value = next;
      picker.openNewWagePicker();
    } catch (error) {
      if (current === contextRequestSequence) failContext(error);
    }
  });

  watch(
    () => [...form.craftIds],
    (craftIds, previous) => {
      const currentCraft = (context.value?.crafts || []).find(item => item.id === craftIds[0]);
      const isCurrentMetal = scope.isMetalCraft(currentCraft);
      if (isCurrentMetal && currentCraft) form.operationProductName = currentCraft.name;
      if (loading.value || !previous.length) return;
      // 同名方案在不同工艺下有各自的工序，切换后必须重新选用
      if (!isCurrentMetal && craftIds[0] !== previous[0]) form.operationProductName = '';
      const kept = form.lines.filter(line => craftIds.includes(line.craft_id));
      const removedCount = form.lines.length - kept.length;
      if (removedCount) {
        form.lines = kept;
        ElMessage.warning(`工艺已变化，已清除 ${removedCount} 条不再匹配的工价明细。`);
      }
    }
  );

  watch(
    () => form.operationProductName,
    (value, previous) => {
      if (scope.isMetalWorkshop.value || loading.value || hydrating.value || value === previous) return;
      if (previous && form.lines.some(lines.lineStarted)) {
        ElMessage.warning('工价方案已更换，请重新填写本方案的明细。');
      }
      const operations = value ? scope.operationOptions(selectedCraftId.value) : [];
      form.lines = operations.map(lines.emptyLine);
    }
  );

  async function readScheme(): Promise<WageScheme> {
    const id = String(route.params.schemeId);
    const { data: scheme, etag: version } = await fetchWageScheme(id);
    etag.value = version;
    source.value = { id, status: scheme.status };
    groupId.value = scheme.task_member_ids?.length ? scheme.id : undefined;
    form.scheduleProductId = scheme.schedule_product_id || '';
    form.workshopId = scheme.workshop.id;
    form.craftIds = scheme.crafts.map(item => item.id);
    form.operationProductName = scheme.operation_product_name;
    form.remark = scheme.remark;
    form.lines = scheme.lines.map(line => savedLine(line, scheme.status));
    const returned = scheme.events?.filter(event => event.action === 'RETURNED').at(-1);
    returnReason.value = scheme.status === 'RETURNED' ? returned?.comment || '没写原因，可以问一下退回的人。' : '';
    return scheme;
  }

  /** 方案里存的是部件编号，换成当前 BOM 的行；找不到的保留编号，由用户重新选 */
  function linkBomLines(scheme: WageScheme) {
    form.lines.forEach((line, index) => {
      if (line.savedCuttingComponents?.length) {
        line.bom_line_ids = line.savedCuttingComponents.map(
          item => lines.bomLineId(item.component_identity) || item.component_identity
        );
        return;
      }
      line.bom_line_id = lines.bomLineId(scheme.lines[index]?.bom_component_identity);
      if (scope.isSewingCraft.value && line.bom_line_id) lines.bomChanged(line);
    });
  }

  /** 从作业计划带着产品打开时，按整单范围直接弹出选择窗口 */
  async function openPickerForScope(isLatest: () => boolean) {
    // 等唯一工艺自动选中
    await nextTick();
    if (context.value?.task_member_ids && !route.query.craft_id && form.craftIds[0]) {
      const scoped = await scope.readContext(form.scheduleProductId);
      if (!isLatest()) return;
      context.value = scoped;
    }
    picker.openNewWagePicker();
  }

  async function load() {
    const current = nextRequest();
    const isLatest = () => current === contextRequestSequence;
    hydrating.value = true;
    loading.value = true;
    loadError.value = '';
    try {
      const scheme = isChange.value ? await readScheme() : null;
      const nextContext = await scope.readContext(form.scheduleProductId || undefined);
      if (!isLatest()) return;
      context.value = nextContext;
      if (scheme) linkBomLines(scheme);
      else if (scope.scheduleProduct.value) await openPickerForScope(isLatest);
    } catch (error) {
      if (isLatest()) loadError.value = wageActionError(error);
    } finally {
      if (isLatest()) {
        hydrating.value = false;
        loading.value = false;
      }
    }
  }

  return { loading, loadError, returnReason, load };
}
