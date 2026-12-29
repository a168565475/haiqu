import { computed, inject, provide, ref, watch } from 'vue';
import type { InjectionKey } from 'vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useOperationPicker } from './use-operation-picker';
import { useSchemeLines } from './use-scheme-lines';
import { useSchemeLoading } from './use-scheme-loading';
import { useSchemeScope } from './use-scheme-scope';
import { useSchemeSubmit } from './use-scheme-submit';
import { useWageHistory } from './use-wage-history';

/** 新增、变更和修改工价方案共用的表单 */
export function useWageForm() {
  const scope = useSchemeScope();
  const lines = useSchemeLines(scope);
  const picker = useOperationPicker(scope, lines);
  // 历史和选项加载都监听车间变化，按这个先后登记
  const history = useWageHistory(scope, lines);
  const loaded = ref(false);
  const { markSaved } = useUnsavedChanges(
    () => scope.form,
    () => loaded.value
  );
  const submitted = ref(false);
  const { source, etag, ...submission } = useSchemeSubmit(scope, lines, () => {
    markSaved();
    submitted.value = true;
  });
  const loader = useSchemeLoading(scope, { lines, picker, source, etag });
  watch(loader.loading, loading => {
    if (!loading) loaded.value = true;
  });

  const title = computed(() => {
    if (!scope.isChange.value) return '新增工价方案';
    return source.value.status === 'APPROVED' ? '变更工价方案' : '修改工价申请';
  });

  /** 正在给已批准的工价改价 */
  const changingApproved = computed(() => scope.isChange.value && source.value.status === 'APPROVED');

  return { ...scope, ...lines, ...picker, ...history, ...submission, ...loader, submitted, title, changingApproved };
}

export type WageForm = ReturnType<typeof useWageForm>;

const formKey: InjectionKey<WageForm> = Symbol('wage-form');

/** 页面把表单交给下面的字段、表格和窗口，省去逐层传参数 */
export function provideWageForm(form: WageForm) {
  provide(formKey, form);
}

export function injectWageForm() {
  const form = inject(formKey);
  if (!form) throw new Error('工价表单组件只能用在工价方案页内');
  return form;
}
