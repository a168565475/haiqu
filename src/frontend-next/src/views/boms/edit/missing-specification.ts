import type { BomLineInput } from '@/types/bom';

/** 各类材料必须选到哪几项才算具体的一种材料，与后端 catalog_selection.required_fields 同口径 */
const required: Record<string, Record<string, string>> = {
  TUBE: { material: '材质', shape: '形状', section_size: '规格', thickness: '厚度' },
  FABRIC: { material: '材质', fabric_spec: '规格', width: '门幅', color: '颜色' }
};
/** 这些模板只要选了其中一项就算有规格 */
const anyOf: Record<string, string[]> = {
  HARDWARE: ['specification', 'size', 'thread'],
  PLASTIC: ['specification', 'model', 'size', 'tube_size'],
  CARTON: ['size', 'model'],
  BAG: ['size', 'model'],
  PACKAGING_GENERAL: ['specification', 'model'],
  TAPE: ['specification', 'width'],
  COTTON: ['specification', 'thickness', 'width'],
  AUXILIARY_GENERAL: ['specification']
};
const isActual = (value?: string) => !['', '/', '-', '—'].includes((value ?? '').trim());

function missingFields(template: string, attributes: Record<string, string>, sectionTitle: string) {
  const fixed = required[template];
  if (fixed) {
    return Object.entries(fixed)
      .filter(([key]) => !isActual(attributes[key]))
      .map(([, label]) => label);
  }
  if (!anyOf[template] || anyOf[template].some(key => isActual(attributes[key]))) return [];
  // 用通用模板建的面料没有规格一项，选了材质和颜色就行
  const plainFabric = template === 'AUXILIARY_GENERAL' && sectionTitle === '面料类';
  return plainFabric && isActual(attributes.material) && isActual(attributes.color) ? [] : ['规格'];
}

const sameAttributes = (left: Record<string, string>, right: Record<string, string>) =>
  JSON.stringify(Object.entries(left).sort()) === JSON.stringify(Object.entries(right).sort());

/** 品名选了、规格没选全的行，保存会被后端拒绝。返回还缺哪几项，例如“规格、厚度” */
export function useMissingSpecification() {
  // 本页打开过的品名用的是哪种模板；已保存的行自带
  const templates = new Map<string, string>();

  function missingSpecification(sectionTitle: string, line: BomLineInput) {
    const selection = line.material_selection;
    const catalogId = line.material_catalog_id;
    if (!selection || !catalogId || line.component_kind) return '';
    const snapshot =
      line.material_selection_snapshot?.catalog_id === catalogId ? line.material_selection_snapshot : undefined;
    // 旧单已确认过的规格没有改动，不再要求补
    if (snapshot && sameAttributes(snapshot.attributes, selection.attributes)) return '';
    const template = templates.get(catalogId) || selection.template_key || snapshot?.template_key || '';
    return missingFields(template, selection.attributes, sectionTitle).join('、');
  }

  return {
    missingSpecification,
    rememberTemplate: (catalog: { id: string; template_key: string }) => {
      templates.set(catalog.id, catalog.template_key);
    }
  };
}

export type MissingSpecification = ReturnType<typeof useMissingSpecification>;
