/** 工价方案里的一道工序 */
export interface OperationSchemeRow {
  id: string;
  name: string;
  unit_price: string | null;
  times_per_product: number | null;
}

export interface OperationScheme {
  craft: string;
  name: string;
  /** 读取时的版本，保存时带回去；别人改过就存不进去 */
  version: string;
  rows: OperationSchemeRow[];
}

export interface OperationSchemeInput {
  craft: string;
  name: string;
  version: string;
  rows: Array<{ id?: string; name: string; unit_price: string | null; times_per_product: number | null }>;
}

export type OperationPrice = Omit<OperationSchemeRow, 'name'>;
