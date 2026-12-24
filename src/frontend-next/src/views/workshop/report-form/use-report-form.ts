import { inject, provide, ref } from 'vue';
import type { InjectionKey } from 'vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useReportLines } from './use-report-lines';
import { useReportLoading } from './use-report-loading';
import { useReportSave } from './use-report-save';
import { useReportSource } from './use-report-source';

export function useReportForm() {
  const source = useReportSource();
  const lines = useReportLines(source);
  const loading = useReportLoading(source, lines);
  const { markSaved } = useUnsavedChanges(
    () => source.form,
    () => !loading.loading.value
  );
  const submitted = ref(false);
  const saving = useReportSave(source, lines, {
    etag: loading.etag,
    markSaved: () => {
      markSaved();
      submitted.value = true;
    }
  });
  return { ...source, ...lines, ...loading, ...saving, submitted };
}

export type ReportForm = ReturnType<typeof useReportForm>;
const formKey: InjectionKey<ReportForm> = Symbol('work-report-form');

/** 资料区、明细表和单元格浮层共用同一份填写状态 */
export function provideReportForm(form: ReportForm) {
  provide(formKey, form);
}

export function injectReportForm() {
  const form = inject(formKey);
  if (!form) throw new Error('报工组件只能用在报工填写页内');
  return form;
}
