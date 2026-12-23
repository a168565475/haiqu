import { computed, ref } from 'vue';
import { ElMessage, ElMessageBox, useZIndex } from 'element-plus';
import { deleteBomDraftLineImage, deleteBomLineImage, uploadBomDraftLineImages, uploadBomLineImages } from '@/api/boms';
import type { BomDraftLineImage, BomLineImage, BomLineInput } from '@/types/bom';
import { createDraftKey } from '../bomEditorHelpers';
import { apiError } from './bom-request';
import type { BomDocument } from './use-bom-document';
import type { EditingLine } from './use-editing-line';

type CuttingDisplayImage = BomLineImage | BomDraftLineImage;

export function displayLineImages(line: BomLineInput): CuttingDisplayImage[] {
  return [...(line.images || []), ...(line.draft_images || [])];
}

function isDraftLineImage(image: CuttingDisplayImage): image is BomDraftLineImage {
  return 'draft_key' in image;
}

function imageFileIsAllowed(file: File) {
  const allowedTypes = new Set(['image/jpeg', 'image/png', 'image/gif', 'image/webp']);
  const extensionAllowed = /\.(?:jpe?g|png|gif|webp)$/i.test(file.name);
  return allowedTypes.has(file.type.toLocaleLowerCase()) || (!file.type && extensionAllowed);
}

/** 取出所选文件并清空输入框，便于再次选择同一文件 */
function takeFiles(event: Event) {
  const input = event.currentTarget as HTMLInputElement | null;
  const files = Array.from(input?.files || []);
  if (input) input.value = '';
  return files;
}

/** 每次最多 10 张，每行最多 20 张 */
function imageFilesError(files: File[], existingCount: number) {
  if (files.some(file => !imageFileIsAllowed(file))) return '仅支持 JPG、JPEG、PNG、GIF、WEBP 图片。';
  if (files.length > 10) return '单次最多上传 10 张图片，请分批选择。';
  const remaining = 20 - existingCount;
  if (files.length <= remaining) return '';
  return `每条用料明细最多上传 20 张图片，当前还可上传 ${Math.max(remaining, 0)} 张。`;
}

/** 用料图片。已保存的行直接上传；新行先暂存，保存 BOM 后转正 */
export function useLineImages({ bom, etag, sections, canEdit }: BomDocument, editing: EditingLine) {
  const { editingLineDraft, editingSection, editingSectionIndex, editingLineIndex, prepareEditingLine } = editing;
  const uploadingCuttingImagesLineId = ref('');
  const deletingCuttingImageId = ref('');
  const cleaningCuttingDraftImages = ref(false);
  const imageManagerVisible = ref(false);
  const imageManagerStandalone = ref(false);
  const imageManagerZIndex = ref(0);
  const { nextZIndex } = useZIndex();

  const imagesBusy = computed(() =>
    Boolean(uploadingCuttingImagesLineId.value || deletingCuttingImageId.value || cleaningCuttingDraftImages.value)
  );

  function replaceLineImages(lineId: string, images: BomLineImage[]) {
    for (const section of sections.value) {
      const line = section.lines.find(item => item.id === lineId);
      if (line) line.images = [...images];
    }
    if (editingLineDraft.value?.id === lineId) editingLineDraft.value.images = [...images];
  }

  function replaceDraftLineImages(draftKey: string, images: BomDraftLineImage[]) {
    for (const section of sections.value) {
      const line = section.lines.find(item => item.draft_key === draftKey);
      if (line) line.draft_images = [...images];
    }
    if (editingLineDraft.value?.draft_key === draftKey) editingLineDraft.value.draft_images = [...images];
  }

  function openLineImageManager(index?: number) {
    if (typeof index === 'number') {
      if (!canEdit.value || !prepareEditingLine(index)) return;
      imageManagerStandalone.value = true;
    } else if (!editingLineDraft.value) {
      ElMessage.error('未找到需要操作的用料明细，请重新打开编辑弹出层。');
      return;
    } else {
      imageManagerStandalone.value = false;
    }
    imageManagerZIndex.value = nextZIndex();
    imageManagerVisible.value = true;
  }

  function beforeImageManagerClose(done: () => void) {
    if (imagesBusy.value) ElMessage.warning('图片正在处理，请完成后再关闭。');
    else done();
  }

  function closeImageManager() {
    beforeImageManagerClose(() => {
      imageManagerVisible.value = false;
    });
  }

  async function uploadLineImages(event: Event) {
    const files = takeFiles(event);
    const line = editingLineDraft.value;
    const currentBom = bom.value;
    if (!files.length || !line || !editingSection.value || !currentBom) return;
    const fileError = imageFilesError(files, displayLineImages(line).length);
    if (fileError) {
      ElMessage.warning(fileError);
      return;
    }
    if (imagesBusy.value) return;
    if (!line.id && !line.draft_key) line.draft_key = createDraftKey();
    const uploadTarget = line.id || line.draft_key || '';
    if (!uploadTarget) {
      ElMessage.error('无法创建用料图片暂存标识，请关闭弹出层后重试。');
      return;
    }
    if (!line.id) {
      const targetLine = sections.value[editingSectionIndex.value]?.lines[editingLineIndex.value];
      if (targetLine) targetLine.draft_key = uploadTarget;
    }
    uploadingCuttingImagesLineId.value = uploadTarget;
    try {
      const result = line.id
        ? await uploadBomLineImages(currentBom.id, line.id, files, etag.value)
        : await uploadBomDraftLineImages(currentBom.id, uploadTarget, files, etag.value);
      if (result.etag) etag.value = result.etag;
      if (result.images) {
        if (line.id) replaceLineImages(line.id, result.images as BomLineImage[]);
        else replaceDraftLineImages(uploadTarget, result.images as BomDraftLineImage[]);
      }
      ElMessage.success(`已上传 ${files.length} 张用料图片。`);
    } catch (error) {
      ElMessage.error(apiError(error, '用料图片上传失败，请稍后重试。'));
    } finally {
      uploadingCuttingImagesLineId.value = '';
    }
  }

  async function removeLineImage(image: CuttingDisplayImage) {
    const line = editingLineDraft.value;
    const currentBom = bom.value;
    if (!line || !currentBom || imagesBusy.value) return;
    try {
      await ElMessageBox.confirm(`确定删除图片“${image.name}”吗？`, '删除用料图片', {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消'
      });
    } catch {
      return;
    }
    deletingCuttingImageId.value = image.id;
    try {
      if (isDraftLineImage(image)) {
        const result = await deleteBomDraftLineImage(currentBom.id, image.id, etag.value);
        if (result.etag) etag.value = result.etag;
        replaceDraftLineImages(
          image.draft_key,
          (line.draft_images || []).filter(item => item.id !== image.id)
        );
      } else {
        if (!line.id) throw new Error('未保存用料行不能包含正式图片。');
        const result = await deleteBomLineImage(currentBom.id, line.id, image.id, etag.value);
        if (result.etag) etag.value = result.etag;
        replaceLineImages(line.id, result.images || (line.images || []).filter(item => item.id !== image.id));
      }
      ElMessage.success('用料图片已删除。');
    } catch (error) {
      ElMessage.error(apiError(error, '用料图片删除失败，请稍后重试。'));
    } finally {
      deletingCuttingImageId.value = '';
    }
  }

  async function cleanupDraftImages(images: BomDraftLineImage[]) {
    const currentBom = bom.value;
    if (!currentBom || !images.length) return [] as string[];
    const failedIds: string[] = [];
    cleaningCuttingDraftImages.value = true;
    try {
      for (const image of images) {
        deletingCuttingImageId.value = image.id;
        try {
          // 每次删除都会更新版本号，只能逐张处理
          // eslint-disable-next-line no-await-in-loop
          const result = await deleteBomDraftLineImage(currentBom.id, image.id, etag.value);
          if (result.etag) etag.value = result.etag;
        } catch {
          failedIds.push(image.id);
        } finally {
          deletingCuttingImageId.value = '';
        }
      }
    } finally {
      cleaningCuttingDraftImages.value = false;
    }
    return failedIds;
  }

  return {
    imagesBusy,
    uploadingCuttingImagesLineId,
    deletingCuttingImageId,
    imageManagerVisible,
    imageManagerStandalone,
    imageManagerZIndex,
    replaceDraftLineImages,
    openLineImageManager,
    beforeImageManagerClose,
    closeImageManager,
    uploadLineImages,
    removeLineImage,
    cleanupDraftImages
  };
}

export type LineImages = ReturnType<typeof useLineImages>;
