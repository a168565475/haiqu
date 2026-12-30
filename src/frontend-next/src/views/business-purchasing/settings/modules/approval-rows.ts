import type { ApprovalField } from '@/types/businessPurchasing';

export interface FieldRow {
  key: string;
  field: ApprovalField;
  /** 在哪张表格里；不在表格里是空的 */
  table: string;
}

/** 表格里的格子摊开来一行一个，键是“表格/格子” */
export const fieldRows = (fields: ApprovalField[]): FieldRow[] =>
  fields.flatMap(field =>
    field.children
      ? field.children.map(child => ({ key: `${field.key}/${child.key}`, field: child, table: field.name }))
      : [{ key: field.key, field, table: '' }]
  );
