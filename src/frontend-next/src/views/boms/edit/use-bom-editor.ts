import { computed, inject, provide, ref } from 'vue';
import type { InjectionKey } from 'vue';
import { legacyPipeCuttingValues } from '@/utils/bomCuttingQuantities';
import { blankLine } from '../bomEditorHelpers';
import { componentStructureMessage } from './component-structure';
import { isPipeCuttingLine, normalizeTubeCutPieceCount } from './cutting-lines';
import { useBomDocument } from './use-bom-document';
import { useBomLoading } from './use-bom-loading';
import { useBomSave } from './use-bom-save';
import { useEditingLine } from './use-editing-line';
import { useFabricSources } from './use-fabric-sources';
import { useLegacyLineOptions } from './use-legacy-line-options';
import { useLineDrawer } from './use-line-drawer';
import { displayLineImages, useLineImages } from './use-line-images';
import { useLineValidation } from './use-line-validation';
import { useMaterialMaintenance } from './use-material-maintenance';
import { usePendingCatalog } from './use-pending-catalog';
import { useProductConfirm } from './use-product-confirm';
import { useReferenceOptions } from './use-reference-options';
import { useSectionLines } from './use-section-lines';

/** 把编辑页的各部分接在一起，页面和子组件只用这一个对象 */
export function useBomEditor() {
  const document = useBomDocument();
  const references = useReferenceOptions();
  const product = useProductConfirm(document, references);
  const loading = useBomLoading(document, product);
  const sources = useFabricSources(document);
  const catalog = usePendingCatalog(document);
  const editing = useEditingLine(document, sources);
  const images = useLineImages(document, editing);
  const validation = useLineValidation(document, sources);
  const drawer = useLineDrawer({ document, editing, sources, images, validation, references });

  return {
    ...document,
    ...references,
    ...useLegacyLineOptions(references.editorReferenceOptions),
    ...product,
    ...loading,
    ...sources,
    ...catalog,
    ...editing,
    ...images,
    ...validation,
    ...drawer,
    ...useSectionLines({ document, editing, images, drawer, references }),
    ...useMaterialMaintenance(document, editing),
    ...useBomSave({ document, sources, validation, catalog, product }),
    structureMessage: computed(() => componentStructureMessage(document.bom.value, document.sections.value)),
    tableFullscreen: ref(false),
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
