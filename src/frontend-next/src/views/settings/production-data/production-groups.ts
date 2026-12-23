import type { MaterialScope, PublicMaterialFieldDefinition, PublicMaterialFields } from '@/types/materialCatalog';
import type { ProductionDataResource } from '@/types/productionData';

export interface CategoryDefinition {
  key: string;
  label: string;
  title: string;
  resource: ProductionDataResource;
  permissionModel: string;
  countKey: string;
}

export interface MaintenanceGroup {
  key: string;
  label: string;
  categories: CategoryDefinition[];
  /** 品名维护对应的原料分区 */
  catalogCategory?: string;
}

export type MaintenanceItem = { key: string; label: string } & (
  | { kind: 'existing'; category: CategoryDefinition }
  | { kind: 'public'; categoryKey: string; templateKey: string; scope: MaterialScope; fieldKey: string }
  | { kind: 'catalog' }
  | { kind: 'formula' }
);

type Row = [string, string, string, ProductionDataResource, string];

/** 接口的数量字段名就是资源名换成下划线 */
const define = (rows: Row[]): CategoryDefinition[] =>
  rows.map(([key, label, title, resource, permissionModel]) => ({
    key,
    label,
    title,
    resource,
    permissionModel,
    countKey: resource.replaceAll('-', '_')
  }));

const productionCategories = define([
  ['category', '类别维护', '产品类别', 'product-categories', 'productcategory'],
  ['unit', '单位维护', '生产单位', 'production-units', 'productionunit'],
  ['color', '普通颜色', '普通颜色', 'product-colors', 'productcolor'],
  ['tube-coating-color', '喷塑颜色', '喷塑颜色', 'tube-coating-colors', 'tubecoatingcolor'],
  ['item', '货号维护', '产品货号', 'product-items', 'productitem']
]);
const fabricCategories = define([
  ['fabric-material', '材质维护', '面料材质', 'fabric-materials', 'fabricmaterial'],
  ['fabric-specification', '规格维护', '面料规格', 'fabric-specifications', 'fabricspecification'],
  ['fabric-width', '门幅维护', '面料门幅', 'fabric-widths', 'fabricwidth']
]);
const accessoryCategories = define([
  ['accessory-specification', '规格维护', '辅料规格', 'accessory-specifications', 'accessoryspecification'],
  ['accessory-color', '颜色维护', '辅料颜色', 'accessory-colors', 'accessorycolor'],
  ['accessory-material', '材质维护', '辅料材质', 'accessory-materials', 'accessorymaterial']
]);
const tubeCategories = define([
  ['tube-thickness', '厚度维护', '管材厚度', 'tube-thicknesses', 'tubethickness'],
  ['tube-diameter', '规格', '管材规格', 'tube-diameters', 'tubediameter'],
  ['tube-material', '材质维护', '管材材质', 'tube-materials', 'tubematerial'],
  ['tube-shape', '形状维护', '管材形状', 'tube-shapes', 'tubeshape']
]);

export const allCategories = [...productionCategories, ...fabricCategories, ...accessoryCategories, ...tubeCategories];

export const maintenanceGroups: MaintenanceGroup[] = [
  { key: 'production', label: '通用维护', categories: productionCategories },
  { key: 'fabric', label: '面料维护', categories: fabricCategories, catalogCategory: 'FABRIC' },
  { key: 'tube', label: '管材维护', categories: tubeCategories, catalogCategory: 'TUBE' },
  { key: 'accessory', label: '辅料维护', categories: accessoryCategories, catalogCategory: 'AUXILIARY' },
  { key: 'hardware', label: '五金维护', categories: [], catalogCategory: 'HARDWARE' },
  { key: 'plastic', label: '塑料维护', categories: [], catalogCategory: 'PLASTIC' },
  { key: 'packaging', label: '包材维护', categories: [], catalogCategory: 'PACKAGING' },
  { key: 'fabric-semi', label: '裁片维护', categories: [], catalogCategory: 'FABRIC_SEMI' }
];

type Can = (permission: string) => boolean;

export const canViewCategory = (can: Can, category: CategoryDefinition) =>
  can(`reference_data.view_${category.permissionModel}`);

/** 单位和颜色只在「通用维护」维护；裁片沿用面料的材质、规格、门幅 */
const commonSources = ['production-units', 'product-colors', 'tube-coating-colors'];
const fabricSources = ['fabric-materials', 'fabric-specifications', 'fabric-widths'];
const publicSources = ['material-attribute-values', 'tube-shape-dimensions'];

function maintainedElsewhere(groupKey: string, source: string) {
  if (groupKey !== 'production' && commonSources.includes(source)) return true;
  return groupKey === 'fabric-semi' && fabricSources.includes(source);
}

interface FieldPlace {
  categoryKey: string;
  templateKey: string;
  prefix: string;
  scope: MaterialScope;
  field: PublicMaterialFieldDefinition;
}

/** 某个原料分区里，后端登记的全部属性 */
function publicFields(group: MaintenanceGroup, definitions: PublicMaterialFields): FieldPlace[] {
  const catalog = definitions.categories.find(item => item.key === group.catalogCategory);
  const templates = catalog?.templates ?? [];
  return templates.flatMap(template => {
    const place = {
      categoryKey: catalog!.key,
      templateKey: template.key,
      prefix: templates.length > 1 ? `${template.label} · ` : ''
    };
    const base = template.fields.map(field => ({ ...place, scope: 'BASE' as const, field }));
    if (!template.supports_spray) return base;
    return [...base, ...definitions.spray_fields.map(field => ({ ...place, scope: 'SPRAY' as const, field }))];
  });
}

function publicItem({ categoryKey, templateKey, prefix, scope, field }: FieldPlace): MaintenanceItem {
  const label =
    field.source === 'tube-shape-dimensions'
      ? '形状规格对应'
      : `${prefix}${scope === 'SPRAY' ? '半成品' : ''}${field.label}`;
  return {
    key: `public:${templateKey}:${scope}:${field.key}`,
    label,
    kind: 'public',
    categoryKey,
    templateKey,
    scope,
    fieldKey: field.key
  };
}

function relatedLabel({ scope, field }: FieldPlace) {
  if (field.source === 'production-units') return '单位维护';
  return scope === 'SPRAY' ? `半成品${field.label}` : field.label;
}

/** 一个分组下当前账号能看到的设置项；同一资料只出现一次 */
export function groupItems(group: MaintenanceGroup, definitions: PublicMaterialFields, can: Can): MaintenanceItem[] {
  const canViewCatalog = can('material_catalog.view_materialcatalog');
  const items: MaintenanceItem[] = [];
  const sources = new Set<string>(group.categories.map(category => category.resource));
  if (group.catalogCategory && canViewCatalog) {
    items.push({ key: 'catalog-names', label: '品名维护', kind: 'catalog' });
  }
  group.categories
    .filter(category => canViewCategory(can, category))
    .forEach(category => {
      items.push({ key: category.key, label: category.label, kind: 'existing', category });
    });
  publicFields(group, definitions)
    .filter(place => !maintainedElsewhere(group.key, place.field.source))
    .forEach(place => {
      const { source } = place.field;
      if (publicSources.includes(source)) {
        if (canViewCatalog) items.push(publicItem(place));
        return;
      }
      if (sources.has(source)) return;
      sources.add(source);
      const category = allCategories.find(item => item.resource === source);
      if (category && canViewCategory(can, category)) {
        items.push({ key: category.key, label: relatedLabel(place), kind: 'existing', category });
      }
    });
  if (group.key === 'tube' && can('reference_data.view_tubeshape')) {
    items.push({ key: 'tube-formula', label: '计算公式', kind: 'formula' });
  }
  return items;
}
