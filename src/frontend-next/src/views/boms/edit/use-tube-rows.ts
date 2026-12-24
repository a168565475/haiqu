import { ref, shallowRef, watch } from 'vue';
import type { BomLineInput } from '@/types/bom';
import { supportsTubeFormula } from '../bomEditorHelpers';
import { pipeIdentityKey, resetPipeAllowance } from '../pipeAllowance';
import { useTubeFormulaPreview } from '../useTubeFormulaPreview';
import { apiError } from './bom-request';
import type { BomDocument } from './use-bom-document';
import type { EditingLine } from './use-editing-line';
import { useRowScopes } from './use-row-scopes';

const formulaKey = (line: BomLineInput) =>
  JSON.stringify([
    line.tube_shape,
    line.tube_diameter,
    line.tube_thickness,
    line.length_value,
    line.tube_cut_piece_count,
    line.source_raw_bar_length_m
  ]);
const materialKey = (line: BomLineInput) =>
  JSON.stringify(
    [line.material, line.tube_diameter, line.tube_thickness, line.tube_shape].map(text => (text ?? '').trim())
  );

/** 管材在表格里改了参数后重算重量和面积，规则与编辑窗口相同 */
export function useTubeRows(document: BomDocument, editing: EditingLine) {
  const { rowOf, trackedLines } = useRowScopes(document, editing, {
    matches: section => section.section_type === 'PROFILE',
    setup: line => {
      const row = {
        preview: useTubeFormulaPreview(shallowRef(line), ref(true), apiError),
        /** 影响重量和面积的参数改过，还没有算出新结果 */
        stale: false
      };
      watch(
        () => formulaKey(line),
        () => {
          row.stale = true;
        },
        { flush: 'sync' }
      );
      // 参数改动后不再展示旧规格；保存 BOM 时由后端按当前参数同步原料关联
      watch(
        () => materialKey(line),
        () => {
          line.specification = '';
        }
      );
      watch(
        () => pipeIdentityKey(line),
        () => {
          if (document.bom.value) resetPipeAllowance(line, document.bom.value);
        }
      );
      return row;
    }
  });

  /** 等这一行算完；返回 false 表示等待期间又改了 */
  async function settleTube(line: BomLineInput) {
    const row = rowOf(line);
    if (!row?.stale) return true;
    const key = formulaKey(line);
    if (!(await row.preview.calculate()) || key !== formulaKey(line)) return false;
    row.stale = false;
    return true;
  }

  async function settleTubes() {
    const results = await Promise.all(trackedLines().map(settleTube));
    return results.every(Boolean);
  }

  /** 新复制出的行没有保存过，要主动算一次 */
  async function calculateTube(line: BomLineInput) {
    const row = rowOf(line);
    if (!row || line.manual_tube_metrics || !supportsTubeFormula(line)) return;
    row.stale = true;
    await settleTube(line);
  }

  return {
    settleTube,
    settleTubes,
    calculateTube,
    tubeLoading: (line: BomLineInput) => rowOf(line)?.preview.loading.value ?? false,
    tubeFormulaError: (line: BomLineInput) => rowOf(line)?.preview.error.value ?? ''
  };
}

export type TubeRows = ReturnType<typeof useTubeRows>;
