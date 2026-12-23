import type { MaterialTransferLineRecord, MaterialTransferRecord } from '@/types/inventory';

const attributeLabels: Record<string, string> = {
  material: '材质',
  color: '颜色',
  shape: '截面形状',
  section_size: '规格',
  thickness: '厚度',
  length: '长度',
  fabric_spec: '面料规格',
  width: '门幅/宽度',
  gram_weight: '克重',
  finish: '涂层/后处理',
  surface_finish: '表面处理',
  specification: '规格描述',
  size: '尺寸',
  thread: '螺纹规格',
  flow_unit: '流转单位',
  model: '型号/图号',
  tube_size: '适配管材尺寸',
  layers: '层数',
  box_type: '箱子形状',
  bag_type: '袋型/封口方式',
  printing: '印刷版本',
  process: '加工做法/工艺版本'
};
const attributeOrder = Object.keys(attributeLabels);

export interface TransferLine {
  id: string;
  record: MaterialTransferRecord;
  line: MaterialTransferLineRecord;
}

export function transferLines(records: MaterialTransferRecord[]): TransferLine[] {
  return records.flatMap(record =>
    record.lines.map((line, index) => ({ id: `${record.id}:${line.line_key || index}`, record, line }))
  );
}

function sortPosition(key: string) {
  const index = attributeOrder.indexOf(key);
  return index < 0 ? attributeOrder.length : index;
}

/** 只列出记录里真正保存过的属性；目录后来改名或停用不影响历史记录 */
export function attributeColumns(rows: TransferLine[]): Array<{ key: string; label: string }> {
  const keys = new Set<string>();
  rows.forEach(({ line }) => {
    const snapshot = line.material_selection_snapshot;
    Object.keys(snapshot?.attributes || {}).forEach(key => keys.add(key));
    if (snapshot?.color_name) keys.add('color');
  });
  return [...keys]
    .sort((left, right) => sortPosition(left) - sortPosition(right))
    .map(key => ({ key, label: attributeLabels[key] || key }));
}

export function attributeValue(line: MaterialTransferLineRecord, key: string): string {
  const snapshot = line.material_selection_snapshot;
  const saved = snapshot?.attributes?.[key];
  return (key === 'color' ? snapshot?.color_name || saved : saved) || '—';
}

export function hasColorIdentity({ line }: TransferLine): boolean {
  const snapshot = line.material_selection_snapshot;
  return snapshot?.category_key === 'FABRIC' || Boolean(snapshot?.color_card || snapshot?.color_code);
}

export function isTube({ line }: TransferLine): boolean {
  return line.material_selection_snapshot?.category_key === 'TUBE' || Boolean(line.raw_bar_length_m);
}
