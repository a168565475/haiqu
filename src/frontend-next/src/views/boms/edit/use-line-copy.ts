import { ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchMaterialCatalog, materialCatalogError } from '@/api/materialCatalog';
import { isPartChild } from '@/utils/bomComposition';
import type { BomLineInput, BomSectionInput } from '@/types/bom';
import { copiedComponent, copiedMaterial, copiedTube } from './line-draft';
import type { BomDocument } from './use-bom-document';
import type { HardwareRows } from './use-hardware-rows';
import type { TubeRows } from './use-tube-rows';

/** 「复制」：复制到下一行。原料资料可能在本单保存后改过，新行要用最新版本才能保存 */
export function useLineCopy(document: BomDocument, tubes: TubeRows, hardware: HardwareRows) {
  const { sections, canEdit, selectedLineIndex } = document;
  const copying = ref(false);

  async function latestVersions(lines: BomLineInput[]) {
    const ids = [...new Set(lines.map(line => line.material_catalog_id).filter((id): id is string => Boolean(id)))];
    const catalogs = await Promise.all(ids.map(id => fetchMaterialCatalog(id)));
    return new Map(catalogs.map(({ data }) => [data.id, data.updated_at]));
  }

  /** 部位连同它的裁片一起复制，放在这一组的后面 */
  function copiedGroup(section: BomSectionInput, line: BomLineInput, versions: Map<string, string>) {
    const version = (item: BomLineInput) => versions.get(item.material_catalog_id || '');
    const copy = copiedComponent(line, version(line));
    if (line.component_kind !== 'SEWN_PART') return [copy];
    const pieces = section.lines.filter(piece => isPartChild(piece, line));
    return [
      copy,
      ...pieces.map(piece => ({
        ...copiedComponent(piece, version(piece)),
        parent_part_id: null,
        parent_part_client_key: copy.client_key
      }))
    ];
  }

  function blockedReason(section: BomSectionInput, line: BomLineInput) {
    if (section.title === '裁剪明细') {
      return line.component_kind ? '' : '旧口径的裁片不能直接复制，请用“添加材料”新增。';
    }
    return line.material_catalog_id && !line.material_catalog_archived
      ? ''
      : '这一行的品名还没选好或已停用，请先重新选品名再复制。';
  }

  async function insertCopies(section: BomSectionInput, line: BomLineInput) {
    const group = section.lines.filter(item => item === line || isPartChild(item, line));
    const active = group.filter(item => !item.material_catalog_archived);
    const [versions] = await Promise.all([latestVersions(active), tubes.settleTube(line)]);
    // 等待期间这一行可能已被删除
    if (!section.lines.includes(line)) return;
    const version = versions.get(line.material_catalog_id || '') ?? '';
    let copies: BomLineInput[];
    if (section.title === '裁剪明细') copies = copiedGroup(section, line, versions);
    else copies = [section.section_type === 'PROFILE' ? copiedTube(line, version) : copiedMaterial(line, version)];
    const index = Math.max(...group.map(item => section.lines.indexOf(item))) + 1;
    section.lines.splice(index, 0, ...copies);
    selectedLineIndex.value = index;
    if (copies.some(copy => !copy.part_name)) ElMessage.warning('原来的品名没有关联资料，请在新行里重新选品名。');
    const inserted = section.lines[index]!;
    if (section.section_type === 'PROFILE') await tubes.calculateTube(inserted);
    if (section.title === '五金件') await hardware.calculateHardware(inserted);
  }

  async function copyToNextLine(line: BomLineInput) {
    const section = sections.value.find(item => item.lines.includes(line));
    if (copying.value || !canEdit.value || !section) return;
    const reason = blockedReason(section, line);
    if (reason) {
      ElMessage.warning(reason);
      return;
    }
    copying.value = true;
    try {
      await insertCopies(section, line);
    } catch (error) {
      ElMessage.error(materialCatalogError(error));
    } finally {
      copying.value = false;
    }
  }

  return { copyToNextLine };
}
