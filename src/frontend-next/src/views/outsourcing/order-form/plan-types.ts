import type { ComponentSourceField } from '@/utils/componentSourceColumns';
import type { PlanEntry, groupFabricPlanRows } from '@/utils/fabricPlanGroups';
import type { TubeFactory, TubeMaterialRow, TubeProduct, TubeSourceContext } from '@/types/tubeOutsourcing';

export type { PlanEntry };

/** 产品名称和颜色分两列显示；note 是名称下的小字，label 是下拉、提示里用的完整说法 */
export interface PlanProduct extends TubeProduct {
  label: string;
  note: string;
}

export interface ProductSourceError {
  message: string;
  retryable: boolean;
}

export interface ProductDraft {
  context: TubeSourceContext;
  rows: PlanEntry[];
}

export interface EditorGroup {
  id: string;
  product?: PlanProduct;
  label: string;
  context: TubeSourceContext | null;
  rows: PlanEntry[];
  factories: TubeFactory[];
  loadError?: ProductSourceError;
}

export type FabricLine = ReturnType<typeof groupFabricPlanRows>[number];

export interface PlanLine {
  row: PlanEntry;
  fabric?: FabricLine;
}

export interface LineGroup extends EditorGroup {
  lines: PlanLine[];
}

/** 旧请求随单带出的材料，只供回看 */
export interface MaterialEntry extends TubeMaterialRow {
  quantity: string;
  factoryId: string;
  zoneId: string;
}

export interface PlanColumn {
  key: string;
  label: string;
  width: number;
  num?: boolean;
  sourceField?: ComponentSourceField;
  legacyOnly?: boolean;
}

export type ChangeKind = 'task' | 'product';
