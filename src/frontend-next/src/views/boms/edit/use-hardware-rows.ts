import { ref, shallowRef } from 'vue';
import type { BomLineInput } from '@/types/bom';
import { useHardwareWeightPreview } from '../useHardwareWeightPreview';
import { apiError } from './bom-request';
import type { BomDocument } from './use-bom-document';
import type { EditingLine } from './use-editing-line';
import { useRowScopes } from './use-row-scopes';

/** 五金在表格里换了品名或规格后，按公式计算的重量自动重算；手填的重量不动 */
export function useHardwareRows(document: BomDocument, editing: EditingLine) {
  const { rowOf } = useRowScopes(document, editing, {
    matches: section => section.title === '五金件',
    setup: line => useHardwareWeightPreview(shallowRef(line), ref(true), apiError)
  });

  return {
    calculateHardware: async (line: BomLineInput) => {
      await rowOf(line)?.calculate();
    },
    hardwareLoading: (line: BomLineInput) => rowOf(line)?.loading.value ?? false,
    hardwareWeightProblem: (line: BomLineInput) => rowOf(line)?.error.value ?? '',
    /** 手填重量后又换了材质或规格，提醒核对 */
    hardwareWeightReminder: (line: BomLineInput) => rowOf(line)?.manualNotice.value ?? ''
  };
}

export type HardwareRows = ReturnType<typeof useHardwareRows>;
