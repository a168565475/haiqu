import { computed, inject, provide, ref } from 'vue';
import type { InjectionKey } from 'vue';
import { onPageReturn } from '@/composables/usePageActive';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { legacyPipeCuttingValues } from '@/utils/bomCuttingQuantities';
import { blankLine } from '../bomEditorHelpers';
import { componentStructureMessage } from './component-structure';
import { useMissingSpecification } from './missing-specification';
import { isPipeCuttingLine, normalizeTubeCutPieceCount } from './cutting-lines';
import { useBomDocument } from './use-bom-document';
import { useBomLoading } from './use-bom-loading';
import { useBomSave } from './use-bom-save';
import { useChangeReason } from './use-change-reason';
import { useConfirmedProblems } from './use-confirmed-problems';
import { useEditingLine } from './use-editing-line';
import { useFabricSources } from './use-fabric-sources';
import { useLegacyLineOptions } from './use-legacy-line-options';
import { useHardwareRows } from './use-hardware-rows';
import { useLineCopy } from './use-line-copy';
import { useLineDrawer } from './use-line-drawer';
import { useLineErrors } from './use-line-errors';
import { useLineProblems } from './use-line-problems';
import { displayLineImages, useLineImages } from './use-line-images';
import { useLineValidation } from './use-line-validation';
import { usePendingCatalog } from './use-pending-catalog';
import { useProductConfirm } from './use-product-confirm';
import { useReferenceOptions } from './use-reference-options';
import { useRetiredNames } from './use-retired-names';
import { useSectionLines } from './use-section-lines';
import { useTubeRows } from './use-tube-rows';

/** 把编辑页的各部分接在一起，页面和子组件只用这一个对象 */
export function useBomEditor() {
  const document = useBomDocument();
  const references = useReferenceOptions();
  const product = useProductConfirm(document, references);
  const loading = useBomLoading(document, product);
  const sources = useFabricSources(document);
  const catalog = usePendingCatalog(document);
  const retired = useRetiredNames(document);
  const editing = useEditingLine(document, sources);
  const images = useLineImages(document, editing);
  const validation = useLineValidation(document, sources);
  const drawer = useLineDrawer({ document, editing, sources, images, validation, references });
  const tubes = useTubeRows(document, editing);
  const hardware = useHardwareRows(document, editing);
  /** 去“原料管理”改过资料再回到本页时，已打开过的品名选择要重新读取 */
  const catalogRefreshKey = ref(0);
  onPageReturn(() => {
    catalogRefreshKey.value += 1;
  });
  const specification = useMissingSpecification();
  const errors = useLineErrors({ document, validation, tubes, specification });
  const problems = useLineProblems({ document, validation, specification, errors });
  const reason = useChangeReason();
  useUnsavedChanges(
    () => document.hasUnsavedLines(),
    () => document.bom.value !== null
  );

  return {
    ...document,
    ...references,
    ...useLegacyLineOptions(references.editorReferenceOptions),
    ...product,
    ...loading,
    ...sources,
    ...catalog,
    ...retired,
    ...editing,
    ...images,
    ...validation,
    ...drawer,
    ...tubes,
    ...hardware,
    ...errors,
    ...problems,
    ...reason,
    ...useConfirmedProblems(document, problems),
    rememberTemplate: specification.rememberTemplate,
    ...useLineCopy(document, tubes, hardware),
    ...useSectionLines({ document, editing, images, references }),
    ...useBomSave({ document, sources, catalog, retired, product, tubes, problems, reason }),
    structureMessage: computed(() => componentStructureMessage(document.bom.value, document.sections.value)),
    catalogRefreshKey,
    blankLine,
    displayLineImages,
    isPipeCuttingLine,
    legacyPipeCuttingValues,
    normalizeTubeCutPieceCount
  };
}

export type BomEditor = ReturnType<typeof useBomEditor>;

const editorKey: InjectionKey<BomEditor> = Symbol('bom-editor');

/** 页面把编辑器交给下面的表格和弹窗，省去逐层传几十个参数 */
export function provideBomEditor(editor: BomEditor) {
  provide(editorKey, editor);
}

export function injectBomEditor() {
  const editor = inject(editorKey);
  if (!editor) throw new Error('BOM 编辑器组件只能用在编辑页内');
  return editor;
}
