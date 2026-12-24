import { fetchPurchaseReceiptRecords } from '@/api/inventory';
import { fetchOutsourcingQualityReceipts } from '@/api/outsourcingQuality';
import { DOC_LIMIT, joinNote, singleDoc } from '@/components/guide/doc-guide';
import type { DocGuide } from '@/components/guide/doc-guide';
import { formatInboundProductField } from '@/views/procurement/purchaseOrderDetailDisplay';

/** 采购来货的品质检验 */
export const qualityGuide: DocGuide<string> = {
  key: 'quality',
  title: '教我检验供应商的货',
  question: '检验哪一批货？点一下就开始。',
  placeholder: '打单号、品名或供应商',
  empty: '现在没有等着检验的货。',
  note: '这里列的是收了货、还没检验的。',
  async load(q) {
    const { data } = await fetchPurchaseReceiptRecords({
      quality: 'PENDING',
      q: q || undefined,
      page: 1,
      page_size: DOC_LIMIT
    });
    return data.map(row =>
      singleDoc(
        {
          key: row.id,
          title: row.production_task_number || row.inbound_number,
          note: joinNote([
            row.material_section_display,
            formatInboundProductField(row.product_summary ?? [], 'product_name'),
            row.supplier_names.join('、'),
            `${row.line_count} 样`,
            row.inbound_date
          ])
        },
        row.id
      )
    );
  }
};

/** 加工厂送回来的货的品质检验 */
export const outsourcingQualityGuide: DocGuide<string> = {
  key: 'outsourcing-quality',
  title: '教我检验加工厂的货',
  question: '检验加工厂送回来的哪一批？点一下就开始。',
  placeholder: '打任务单号或加工厂',
  empty: '现在没有加工厂的货等着检验。',
  note: '这里列的是收回来、还没检验的。',
  async load(q) {
    const { data } = await fetchOutsourcingQualityReceipts({ quality: 'PENDING', q, page: 1, page_size: DOC_LIMIT });
    return data
      .filter(row => row.can_confirm)
      .map(row =>
        singleDoc(
          {
            key: row.id,
            title: row.production_task_number || row.receipt_number,
            note: joinNote([row.craft_name, row.factory_names.join('、'), row.receipt_number, row.receipt_date])
          },
          row.id
        )
      );
  }
};
