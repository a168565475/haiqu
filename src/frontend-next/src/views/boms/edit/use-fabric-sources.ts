import { computed } from 'vue';
import type { BomLineInput } from '@/types/bom';
import { isPipeCuttingLine } from './cutting-lines';
import type { BomDocument } from './use-bom-document';

/** 来源面料的资料。旧面料的选料快照可能为 {}，没有属性时使用已保存的面料字段 */
function sourceValues(source: BomLineInput | undefined) {
  if (!source) return { material: '', width: '', color: '', specification: '', fabricSpec: '' };
  const attributes = (source.material_selection ?? source.material_selection_snapshot)?.attributes;
  return {
    material: attributes?.material || source.material || '',
    width: attributes?.width || source.fabric_width || '',
    color: attributes?.color || source.fabric_color_name || source.fabric_color_code || '',
    specification: source.specification || '',
    fabricSpec: attributes?.fabric_spec || ''
  };
}

function replaceAttributes(attributes: Record<string, string>, inherited: ReturnType<typeof sourceValues>) {
  for (const key of ['fabric_spec', 'size', 'model', 'process']) Reflect.deleteProperty(attributes, key);
  const { material, width, color, specification, fabricSpec } = inherited;
  for (const [key, value] of Object.entries({ material, width, color, specification: fabricSpec || specification })) {
    if (value) attributes[key] = value;
    else Reflect.deleteProperty(attributes, key);
  }
}

/** 裁剪明细可引用的本单面料和辅料 */
export function useFabricSources({ sections }: BomDocument) {
  const fabricSourceLines = computed(() =>
    sections.value
      .flatMap(section =>
        section.lines.filter(line => {
          if (section.title === '面料类') return line.unit === '米';
          const snapshot = line.material_selection_snapshot;
          return (
            section.title === '辅料类' &&
            line.material_catalog_id &&
            snapshot?.category_key === 'AUXILIARY' &&
            snapshot.template_key === 'COTTON' &&
            snapshot.processing_state === 'RAW' &&
            ['米', 'm'].includes(snapshot.unit_name.trim().toLowerCase())
          );
        })
      )
      .filter(
        line =>
          (line.id || line.client_key) &&
          (line.id ||
            line.part_name.trim() ||
            line.source_inventory_material_id ||
            line.source_fabric_material_id ||
            line.source_fabric_specification_id)
      )
  );
  const componentSourceOptions = computed(() =>
    sections.value
      .filter(section => section.title === '面料类')
      .flatMap(section => section.lines)
      .filter(
        line =>
          !line.component_kind &&
          (line.id || line.client_key) &&
          line.part_name.trim() &&
          (!line.material_catalog_id ||
            (line.material_selection || line.material_selection_snapshot)?.processing_state === 'RAW')
      )
  );
  // 旧单的辅料关联仍用于回显，不进入新选项
  const componentSourceLines = computed(() => [
    ...componentSourceOptions.value,
    ...sections.value.filter(section => section.title === '辅料类').flatMap(section => section.lines)
  ]);

  /** 已保存的面料按编号找，本页新增的面料按临时标识找 */
  function fabricSourceOf(line: BomLineInput) {
    return fabricSourceLines.value.find(source =>
      line.fabric_source_line_id
        ? source.id === line.fabric_source_line_id
        : Boolean(line.fabric_source_client_key && !source.id && source.client_key === line.fabric_source_client_key)
    );
  }

  /** 旧口径裁片的材质、门幅、颜色和规格跟随来源面料 */
  function syncCuttingSourceAttributes(line: BomLineInput) {
    // 部位的归属面布和裁片来源均只保存关联，不覆盖自身规格。
    if (line.component_kind || isPipeCuttingLine(line)) return;
    const inherited = sourceValues(fabricSourceOf(line));
    line.material = inherited.material;
    line.fabric_width = inherited.width;
    line.cutting_color = inherited.color;
    line.specification = inherited.specification;
    const attributes = line.material_selection?.attributes;
    if (attributes) replaceAttributes(attributes, inherited);
  }

  return {
    fabricSourceLines,
    componentSourceOptions,
    componentSourceLines,
    fabricSourceOf,
    syncCuttingSourceAttributes
  };
}

export type FabricSources = ReturnType<typeof useFabricSources>;
