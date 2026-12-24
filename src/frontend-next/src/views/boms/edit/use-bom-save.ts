import { computed } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchBomForEdit, previewBomMaterialSave, saveBomDraft, verifyBom } from '@/api/boms';
import type { BomMaterialSaveOptions, BomMaterialSavePreview, BomSectionInput } from '@/types/bom';
import { calculateHardwareWeight } from '../useHardwareWeightPreview';
import { apiError, isTemporaryBomRequestError } from './bom-request';
import { normalizeTubeCutPieceCount, syncCuttingValues } from './cutting-lines';
import { quantityMismatchMessage } from './quantity-mismatch';
import type { BomDocument } from './use-bom-document';
import type { FabricSources } from './use-fabric-sources';
import type { LineValidation } from './use-line-validation';
import type { PendingCatalog } from './use-pending-catalog';
import type { ProductConfirm } from './use-product-confirm';
import type { RetiredNames } from './use-retired-names';
import type { LineErrorState } from './use-line-errors';
import type { TubeRows } from './use-tube-rows';

interface PendingBomSave {
  bomId: string;
  etag: string;
  sections: BomSectionInput[];
  options: BomMaterialSaveOptions;
  snapshot: string;
  showMessage: boolean;
  deletedCount: number;
}

function savedMessage({ options, deletedCount }: PendingBomSave) {
  if (options.intent === 'verify') return 'BOM 已提交。';
  return deletedCount ? `BOM 草稿已保存，已删除 ${deletedCount} 条旧明细。` : 'BOM 草稿已保存。';
}

/** 保存草稿和确认 BOM：核算 → 逐行检查 → 预检新增原料 → 写入 */
export function useBomSave(parts: {
  document: BomDocument;
  sources: FabricSources;
  validation: LineValidation;
  catalog: PendingCatalog;
  retired: RetiredNames;
  product: ProductConfirm;
  tubes: TubeRows;
  errors: LineErrorState;
}) {
  const { document } = parts;
  const { syncCuttingSourceAttributes } = parts.sources;
  const { lineFieldError } = parts.validation;
  const { pendingCatalogLines, pendingCatalogOpen, canReviewCatalog } = parts.catalog;
  const { openProductConfirmDialog } = parts.product;
  const { settleTubes } = parts.tubes;
  const { showLineErrors } = parts.errors;
  const { bom, etag, sections, pendingDeletedLineIds, quantityReason, canEdit, canVerify, selectedLineIndex } =
    document;
  const { saving, verifying, checkingHardwareWeights, applyVersioned, showSection } = document;
  const quantityMismatch = computed(() => bom.value?.quantity_requires_confirmation ?? false);

  function validateLines() {
    for (const section of sections.value) {
      if (!section.title.trim()) {
        ElMessage.warning('用料分区名称不能为空。');
        return false;
      }
      const emptyIndex = section.lines.findIndex(line => !String(line.part_name ?? '').trim());
      if (emptyIndex >= 0) {
        showSection(sections.value.indexOf(section));
        ElMessage.warning(`“${section.title}”第 ${emptyIndex + 1} 行的配件或裁片名称不能为空。`);
        return false;
      }
      for (const [index, line] of section.lines.entries()) {
        if (section.title === '裁剪明细') syncCuttingSourceAttributes(line);
        const fieldError = lineFieldError(section, line, index);
        if (fieldError) {
          showSection(sections.value.indexOf(section));
          ElMessage.warning(fieldError);
          return false;
        }
        if (section.title === '面料类' && !line.material_catalog_id && !pendingCatalogLines.value.has(line.id || ''))
          line.unit = '米';
        if (section.title === '裁剪明细' && !line.component_kind) {
          syncCuttingValues(line, bom.value?.order_quantity);
          syncCuttingSourceAttributes(line);
        }
      }
    }
    return true;
  }

  /** 预检期间本地内容、版本或数量说明变了，预检结果就作废 */
  function materialSaveSnapshotMatches(pending: PendingBomSave) {
    return (
      bom.value?.id === pending.bomId &&
      etag.value === pending.etag &&
      JSON.stringify(sections.value) === pending.snapshot &&
      (pending.options.intent !== 'verify' ||
        quantityReason.value.trim() === pending.options.quantity_confirmation_reason)
    );
  }

  async function reportBomWriteError(error: unknown, bomId: string, verifyingBom: boolean) {
    if (!isTemporaryBomRequestError(error)) {
      ElMessage.error(apiError(error));
      return;
    }
    const reviewDraft = '当前填写已保留，请先在 BOM 列表核对本单明细。';
    if (!verifyingBom) {
      ElMessage.warning(`尚未收到保存结果。${reviewDraft}`);
      return;
    }
    try {
      const latest = await fetchBomForEdit(bomId);
      if (bom.value?.id !== bomId) return;
      // 回读只证明服务器状态，不用它覆盖用户正在编辑的明细。
      ElMessage.warning(
        (latest.data.status === 'VERIFIED' ? '服务器上的 BOM 已确认。' : '尚未取得最终确认结果。') + reviewDraft
      );
    } catch (readError) {
      if (bom.value?.id === bomId)
        ElMessage.warning(`尚未收到确认结果。${reviewDraft} 回读提示：${apiError(readError)}`);
    }
  }

  async function writeMaterialSave(pending: PendingBomSave, confirmationToken?: string) {
    try {
      const options = { ...pending.options, ...(confirmationToken ? { confirmation_token: confirmationToken } : {}) };
      const result = await saveBomDraft(pending.bomId, pending.sections, pending.etag, options);
      applyVersioned(result);
      if (pending.showMessage) ElMessage.success(savedMessage(pending));
      return true;
    } catch (error) {
      await reportBomWriteError(error, pending.bomId, pending.options.intent === 'verify');
      return false;
    }
  }

  /** 保存前等表格里的管材算完，并按当前参数重算五金重量，算不出来就不能保存 */
  async function refreshWeights() {
    checkingHardwareWeights.value = true;
    try {
      if (!(await settleTubes())) {
        ElMessage.warning('管材参数刚改过，请重新保存。');
        return false;
      }
      for (const section of sections.value.filter(item => item.title === '五金件')) {
        for (const line of section.lines) {
          const unchanged = () => sections.value.includes(section) && section.lines.includes(line);
          // 逐行核算，第一条算不出来就停下
          // eslint-disable-next-line no-await-in-loop
          if (!(await calculateHardwareWeight(line, unchanged))) {
            ElMessage.warning('五金重量参数已变化，请重新核算后保存。');
            return false;
          }
        }
      }
      return true;
    } catch (error) {
      ElMessage.warning(apiError(error, '五金重量尚未计算成功，请打开编辑行补齐参数或切换手填。'));
      return false;
    } finally {
      checkingHardwareWeights.value = false;
    }
  }

  /** 要新增原料时带上预检给的确认凭据；待核选档的行不允许自动新增 */
  function creationToken(pending: PendingBomSave, preview: BomMaterialSavePreview) {
    if (!preview.new_materials.length) return undefined;
    const pendingCreation = preview.new_materials.some(row =>
      row.locations.some(location => {
        const target = pending.sections.find(section => section.title === location.section_title);
        const line = target?.lines[location.line_number - 1];
        return line?.id && !line.material_catalog_id && pendingCatalogLines.value.has(line.id);
      })
    );
    if (pendingCreation) throw new Error('待核选档行不能自动新增原料，请重新核对。');
    if (!preview.confirmation_token) throw new Error('原料新增清单缺少确认凭据，请重新检查。');
    return preview.confirmation_token;
  }

  async function startMaterialSave(intent: 'draft' | 'verify', showMessage = true) {
    if (!bom.value || saving.value || verifying.value || checkingHardwareWeights.value) return false;
    if (intent === 'draft' ? !canEdit.value : !canVerify.value) return false;
    if (!(await refreshWeights())) return false;
    for (const section of sections.value) {
      if (section.section_type === 'PROFILE') section.lines.forEach(normalizeTubeCutPieceCount);
    }
    if (!validateLines()) {
      showLineErrors();
      return false;
    }
    if (!etag.value) {
      ElMessage.error('当前页面缺少版本信息，请刷新后重试。');
      return false;
    }
    const snapshot = JSON.stringify(sections.value);
    const pending: PendingBomSave = {
      bomId: bom.value.id,
      etag: etag.value,
      sections: JSON.parse(snapshot),
      snapshot,
      showMessage,
      deletedCount: pendingDeletedLineIds.value.size,
      options: { intent, ...(intent === 'verify' ? { quantity_confirmation_reason: quantityReason.value.trim() } : {}) }
    };
    if (intent === 'draft') saving.value = true;
    else verifying.value = true;
    try {
      const preview = await previewBomMaterialSave(pending.bomId, pending.sections, pending.etag, pending.options);
      if (!materialSaveSnapshotMatches(pending)) {
        ElMessage.warning('预检期间内容已变化，请重新保存以检查最新内容。');
        return false;
      }
      return await writeMaterialSave(pending, creationToken(pending, preview));
    } catch (error) {
      if (isTemporaryBomRequestError(error))
        ElMessage.warning('保存预检未完成，还没有提交本次修改。当前填写已保留，可以重新预检。');
      else ElMessage.error(apiError(error));
      return false;
    } finally {
      saving.value = false;
      verifying.value = false;
    }
  }

  async function persistDraft(showMessage = true) {
    return startMaterialSave('draft', showMessage);
  }

  /** 确认前要换掉已停用的旧品名，切到第一处并说明换成什么 */
  function reportRetiredName() {
    const sectionIndex = sections.value.findIndex(section =>
      section.lines.some(line => line.material_catalog_archived)
    );
    const section = sections.value[sectionIndex];
    if (!section) return false;
    const lineIndex = section.lines.findIndex(line => line.material_catalog_archived);
    const line = section.lines[lineIndex]!;
    const name = parts.retired.replacementOf(line);
    showSection(sectionIndex);
    selectedLineIndex.value = lineIndex;
    ElMessage.warning(
      `“${section.title}”第 ${lineIndex + 1} 行的“${line.part_name}”已停用，请${name ? `改用“${name}”` : '重选品名'}后再确认。`
    );
    if (canReviewCatalog.value) pendingCatalogOpen.value = true;
    return true;
  }

  async function submitVerification() {
    if (bom.value && !bom.value.product_information_confirmed) {
      ElMessage.warning('请先核对本条产品信息，再确认 BOM。');
      openProductConfirmDialog();
      return;
    }
    if (!bom.value || !canVerify.value || saving.value || verifying.value) return;
    if (reportRetiredName()) return;
    if (!sections.value.some(section => section.lines.length)) {
      ElMessage.warning('至少添加一条用料明细后才能提交。');
      return;
    }
    if (quantityMismatch.value && !quantityReason.value.trim()) {
      ElMessage.warning({ message: quantityMismatchMessage(bom.value), duration: 8000, showClose: true });
      return;
    }
    if (canEdit.value) {
      await startMaterialSave('verify');
      return;
    }
    if (!etag.value) {
      ElMessage.error('当前页面缺少版本信息，请刷新后重试。');
      return;
    }
    const bomId = bom.value.id;
    verifying.value = true;
    try {
      applyVersioned(await verifyBom(bomId, quantityReason.value.trim(), etag.value));
      ElMessage.success('BOM 已提交。');
    } catch (error) {
      await reportBomWriteError(error, bomId, true);
    } finally {
      verifying.value = false;
    }
  }

  return { quantityMismatch, persistDraft, submitVerification };
}
