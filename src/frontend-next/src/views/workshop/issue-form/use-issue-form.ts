import type { Ref } from 'vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useIssueContext } from './use-issue-context';
import { useIssueLoading } from './use-issue-loading';
import type { InitialPicker } from './use-issue-loading';
import { useIssueSave } from './use-issue-save';
import { useSetCounts } from './use-set-counts';

/** 新增、直接领料、修改三个路由共用的领料表单 */
export function useIssueForm(partitions: Ref<InitialPicker | null>) {
  const context = useIssueContext();
  const sets = useSetCounts(context);
  const loading = useIssueLoading(context, sets, partitions);
  const { markSaved } = useUnsavedChanges(
    () => [context.form, context.selected, context.allocations],
    () => !loading.loading.value
  );
  return { ...context, ...sets, ...loading, ...useIssueSave(context, sets, { ...loading, markSaved }) };
}

export type IssueForm = ReturnType<typeof useIssueForm>;
