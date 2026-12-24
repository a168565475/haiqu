import { effectScope, onScopeDispose, ref, watch } from 'vue';
import type { EffectScope } from 'vue';
import type { BomLineInput, BomSectionInput } from '@/types/bom';
import type { BomDocument } from './use-bom-document';
import type { EditingLine } from './use-editing-line';

/**
 * 给表格里能直接编辑的每一行各配一套重算状态，行增减时自动建立和清理。
 * 编辑窗口打开时由窗口负责重算，这里全部停下，避免窗口写回时把手填的重量清掉。
 */
export function useRowScopes<State>(
  { sections, canEdit }: BomDocument,
  { lineDrawerVisible }: EditingLine,
  { matches, setup }: { matches: (section: BomSectionInput) => boolean; setup: (line: BomLineInput) => State }
) {
  // 用普通 Map 按行对象取值，增减时靠 version 通知表格重画
  const rows = new Map<BomLineInput, { scope: EffectScope; state: State }>();
  const version = ref(0);

  function track(line: BomLineInput) {
    const scope = effectScope(true);
    rows.set(line, { scope, state: scope.run(() => setup(line))! });
    version.value += 1;
  }

  function release(line: BomLineInput) {
    rows.get(line)?.scope.stop();
    rows.delete(line);
    version.value += 1;
  }

  watch(
    () =>
      canEdit.value && !lineDrawerVisible.value
        ? sections.value.filter(matches).flatMap(section => [...section.lines])
        : [],
    current => {
      const kept = new Set(current);
      [...rows.keys()].filter(line => !kept.has(line)).forEach(release);
      current.filter(line => !rows.has(line)).forEach(track);
    },
    { immediate: true, flush: 'sync' }
  );
  onScopeDispose(() => [...rows.keys()].forEach(release));

  return {
    rowOf: (line: BomLineInput) => (version.value >= 0 ? rows.get(line)?.state : undefined),
    trackedLines: () => [...rows.keys()]
  };
}
