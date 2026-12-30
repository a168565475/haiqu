import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import {
  createWageScheme,
  createWageSchemeChange,
  fetchWageScheme,
  submitWageScheme,
  updateWageScheme
} from '@/api/workshopReporting';
import { saveOperationPrices } from '@/api/operationSchemes';
import { useAuthStore } from '@/stores/auth';
import type { Versioned, WageScheme, WageSchemeInput, WageSchemeLineInput } from '@/types/workshopReporting';
import { wageActionError } from '../wage-list/scheme-display';
import { linesProblem, partsProblem, scopeProblem } from './submit-check';
import type { SchemeLines } from './use-scheme-lines';
import type { SchemeScope } from './use-scheme-scope';
import type { FormLine } from './wage-line';

/** 保存方案并提交厂长审批。保存成功但提交失败时，再次提交只更新已保存的方案，不重复创建 */
export function useSchemeSubmit(
  scope: SchemeScope,
  { lineStarted, priceChanges, unpricedParts }: SchemeLines,
  onSubmitted?: () => void
) {
  const { form, context, groupId } = scope;
  const router = useRouter();
  const auth = useAuthStore();

  const canSubmit = computed(
    () => Boolean(auth.user?.is_superuser) || auth.hasPermission('workshop_reporting.submit_wagescheme')
  );
  const saving = ref(false);
  /** 打开的原方案 */
  const source = ref({ id: '', status: '' });
  const etag = ref('');
  const savedSchemeId = ref<string | null>(null);

  const filledLines = () => form.lines.filter(lineStarted);

  /** 总价由后端按单价和次数算，这里只去掉页面自己用的内容 */
  function lineInput(line: FormLine): WageSchemeLineInput {
    const {
      price,
      times,
      seededOperationId: _operation,
      seededPrice: _price,
      seededTimes: _times,
      seededBomLineId: _part,
      wholeSetPrice: _whole,
      ...input
    } = line;
    return { ...input, unit_price: price.trim(), times_per_product: Number(times) };
  }

  /** 按整张任务单建工价时，提交适用的全部排产产品 */
  function taskScope() {
    const members = context.value?.task_member_ids;
    if (!members) return {};
    const whole = members.length > 1 || groupId.value || (scope.usesParts.value && !savedSchemeId.value);
    return whole ? { task_scope: true, task_member_ids: members } : {};
  }

  function buildPayload(lines: FormLine[]): WageSchemeInput {
    const product = scope.scheduleProduct.value!;
    return {
      ...taskScope(),
      product_line_id: product.product_line_id,
      schedule_product_id: product.id,
      workshop_id: form.workshopId,
      craft_ids: form.craftIds,
      ...(scope.isMetalWorkshop.value ? {} : { operation_product_name: form.operationProductName }),
      remark: form.remark.trim(),
      history_source_scheme_id: form.historySourceSchemeId,
      lines: lines.map(lineInput)
    };
  }

  const savePrices = ref(true);
  const canSavePrices = computed(
    () =>
      !scope.isMetalWorkshop.value &&
      priceChanges.value.length > 0 &&
      (Boolean(auth.user?.is_superuser) || auth.hasPermission('workshop_config.change_operation'))
  );

  /** 工价已经交上去了，这一步没成只提醒，不影响提交 */
  async function storePrices() {
    if (!savePrices.value || !canSavePrices.value) return;
    try {
      await saveOperationPrices(scope.selectedCraftId.value, priceChanges.value);
    } catch (error) {
      ElMessage.warning(`工价已提交，但单价没有存回方案：${wageActionError(error)}`);
    }
  }

  async function finish(schemeId: string) {
    await storePrices();
    onSubmitted?.();
    ElMessage.success('工价方案已提交厂长审批。');
    return router.replace({ name: 'wage-schemes', query: { detail: schemeId } });
  }

  /** 重新读取最新版本；上次提交其实已经成功时直接结束 */
  async function finishIfPending(schemeId: string) {
    const latest = await fetchWageScheme(schemeId);
    etag.value = latest.etag;
    if (latest.data.status !== 'PENDING_APPROVAL') return false;
    await finish(latest.data.id);
    return true;
  }

  function save(payload: WageSchemeInput) {
    if (savedSchemeId.value) return updateWageScheme(savedSchemeId.value, payload, etag.value);
    if (!scope.isChange.value) return createWageScheme(payload);
    const { id, status } = source.value;
    return status === 'APPROVED'
      ? createWageSchemeChange(id, payload, etag.value)
      : updateWageScheme(id, payload, etag.value);
  }

  /** 后端可能重新归组排产产品，之后再次提交要用保存后的范围 */
  function applySaved({ data, etag: version }: Versioned<WageScheme>) {
    savedSchemeId.value = data.id;
    const current = context.value;
    if (current?.task_member_ids && current.schedule_product && data.schedule_product_id) {
      groupId.value = data.task_member_ids?.length ? data.id : undefined;
      current.task_member_ids = data.task_member_ids || [data.schedule_product_id];
      current.schedule_product = {
        ...current.schedule_product,
        id: data.schedule_product_id,
        product_line_id: data.product_line_id
      };
    }
    etag.value = version;
  }

  async function submitSaved({ data, etag: version }: Versioned<WageScheme>) {
    try {
      const submitted = await submitWageScheme(data.id, version);
      await finish(submitted.data.id);
    } catch (error) {
      try {
        if (await finishIfPending(data.id)) return;
      } catch {
        // 保留当前表单和已知版本，允许用户修正网络或业务问题后再次提交
      }
      ElMessage.warning(`提交审批失败，请修正后重试：${wageActionError(error)}`);
    }
  }

  function submitProblem(lines: FormLine[]) {
    if (!canSubmit.value) return '当前账号没有提交工价审批的权限。';
    return scopeProblem(scope) || linesProblem(scope, lines) || partsProblem(unpricedParts.value);
  }

  async function submitForApproval() {
    const lines = filledLines();
    const problem = submitProblem(lines);
    if (problem) {
      ElMessage.warning(problem);
      return;
    }
    saving.value = true;
    try {
      const payload = buildPayload(lines);
      if (savedSchemeId.value && (await finishIfPending(savedSchemeId.value))) return;
      const result = await save(payload);
      applySaved(result);
      await submitSaved(result);
    } catch (error) {
      ElMessage.error(wageActionError(error));
    } finally {
      saving.value = false;
    }
  }

  return { canSubmit, saving, savePrices, canSavePrices, source, etag, submitForApproval };
}
