
export interface MaterialColorSelection {
  product_color_id?: string | null
  color_card?: string
  color_code?: string
  color_name?: string
}

export interface MaterialSelectionInput extends MaterialColorSelection {
  catalog_version: string
  scope: MaterialScope
  processing_state: 'RAW' | 'PROCESSED'
  attributes: Record<string, string>
  unit_id?: string
  unit_name?: string
  completed_craft?: { id: string; craft_type: 'INTERNAL' | 'EXTERNAL'; code: string } | null
  semi_kind?: 'PIPE' | 'CUTTING' | 'HARDWARE' | null
  /** 只在读回没填完的行时带出，用来判断规格选全没有；提交时后端不看。 */
  template_key?: string
}
export interface MaterialSelectionSnapshot extends MaterialSelectionInput {
  selection_kind?: 'BOM_COMPONENT_REFERENCE'
  schema_version: 1
  catalog_id: string
  category_key: string
  template_key: string
  name: string
  unit_id: string
  unit_name: string
  processing_stage: string
  display_name: string
}

export type MaterialScope = 'BASE' | 'SPRAY'
export interface MaterialFieldDefinition {
  key: string
  label: string
  kind: 'text' | 'shape' | 'dimension' | 'unit'
}
export interface MaterialTemplateDefinition {
  key: string
  label: string
  supports_spray: boolean
  fields: MaterialFieldDefinition[]
}
export interface MaterialCategoryDefinition {
  key: string
  label: string
  templates: MaterialTemplateDefinition[]
}
export interface MaterialCatalogOptions {
  categories: MaterialCategoryDefinition[]
  spray_fields: MaterialFieldDefinition[]
  units: { id: string; unit_name: string }[]
  warehouses: { id: string; warehouse_number: string; warehouse_name: string; warehouse_type: string }[]
  places?: MaterialPlace[]
}
/** 原料能放的地方，如“包材仓 / 三楼”；id 是库区 */
export interface MaterialPlace { id: string; warehouse_id: string; label: string }
export interface PublicMaterialFieldDefinition extends MaterialFieldDefinition {
  source: string
  manage_url: string
}
export interface PublicMaterialOptionsQuery {
  category_key: string
  template_key: string
  scope: MaterialScope
}
export interface PublicMaterialOptions extends PublicMaterialOptionsQuery {
  values: MaterialAttributeValue[]
  units: { id: string; unit_name: string }[]
  fields: PublicMaterialFieldDefinition[]
}
export interface PublicTubeOptions {
  shapes: { id: string; shape_name: string }[]
  diameters: { id: string; diameter_value: string }[]
}
export interface MaterialCatalogSummary {
  via_archived_name?: boolean
  id: string
  category_key: string
  template_key: string
  name: string
  spray_enabled: boolean
  updated_at: string
  /** 放在哪，如“包材仓 / 三楼”；没设清楚时为空 */
  place?: string
}
export interface MaterialAttributeValue extends MaterialColorSelection {
  selectable?: boolean
  id: string
  scope: MaterialScope
  field_key: string
  value: string
  parent_id: string | null
}
export interface MaterialAllowedUnit {
  selectable?: boolean
  id: string
  scope: MaterialScope
  unit_id: string
  unit_name: string
}
export interface MaterialCatalog extends MaterialCatalogSummary {
  base_warehouse_id: string | null
  base_zone_id?: string | null
  semi_warehouse_id: string | null
  values: MaterialAttributeValue[]
  units: MaterialAllowedUnit[]
}
export interface VersionedMaterialCatalog { data: MaterialCatalog; etag: string }
export interface MaterialCatalogQuery { category?: string; q?: string; page?: number; page_size?: number }
export interface MaterialCatalogList {
  data: MaterialCatalogSummary[]
  meta: { page: number; page_size: number; total: number; total_pages: number }
}
export interface MaterialCatalogDraft {
  name: string
  spray_enabled: boolean
  base_warehouse_id: string | null
  base_zone_id?: string | null
  semi_warehouse_id: string | null
  values: Omit<MaterialAttributeValue, 'selectable'>[]
  units: { id: string; scope: MaterialScope; unit_name: string }[]
}
export interface MaterialCatalogInput extends Partial<Omit<MaterialCatalogDraft, 'name'>> {
  name: string
  category_key: string
  template_key: string
}
export interface MaterialAttributeInput extends MaterialColorSelection { scope: MaterialScope; field_key: string; value: string; parent_id?: string | null }
export type MaterialUnitSelection = { unit_id: string; unit_name?: never } | { unit_name: string; unit_id?: never }
export type MaterialUnitInput = MaterialUnitSelection & { scope: MaterialScope }
export interface MaterialCatalogPatch { spray_enabled?: boolean; base_warehouse_id?: string | null; semi_warehouse_id?: string | null }
