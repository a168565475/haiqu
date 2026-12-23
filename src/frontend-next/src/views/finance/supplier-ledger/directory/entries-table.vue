<script setup lang="ts">
import { PAGE_SIZES } from '@/hooks/use-list-page';
import type { DirectoryEntriesResponse, DirectoryEntry } from '@/types/financeLedgerDirectory';
import { money } from './directory-amounts';
import SheetFrame from './sheet-frame.vue';

/** 旧账逐笔：原表一行对应这里一行，列名和内容照原表 */
defineProps<{ entries: DirectoryEntriesResponse; page: number; pageSize: number }>();
const emit = defineEmits<{ 'update:page': [page: number]; 'update:pageSize': [size: number] }>();

const headings = [
  '原表行',
  '生产任务单号',
  '收货日期',
  '原单号',
  '品名',
  '规格',
  '颜色',
  '直／弯',
  '长',
  '宽／直径',
  '长度',
  '数量',
  '计量',
  '单价',
  '货款',
  '计入余额货款',
  '开票日期',
  '发票号码',
  '开票金额',
  '实际付款日期',
  '实付金额',
  '手续费',
  '行末余额',
  '备注',
  '原行处理情况',
  '核对说明'
];
const itemFields: Array<keyof DirectoryEntry> = ['document_number', 'item', 'specification', 'color', 'shape'];
const sizeFields: Array<'length' | 'width' | 'stock_length'> = ['length', 'width', 'stock_length'];
const noteFields: Array<'note' | 'handling' | 'review_note'> = ['note', 'handling', 'review_note'];

const pricingNotes = ({ order_pricing: pricing }: DirectoryEntry) =>
  [
    { label: '生产单', value: pricing?.production },
    { label: '单用量', value: pricing?.usage },
    { label: '平方', value: pricing?.area }
  ].filter(item => item.value);
const quantityLabel = (line: DirectoryEntry) =>
  line.quantity !== null && line.quantity_label !== '数量' ? line.quantity_label : '';
const otherPaymentDate = (line: DirectoryEntry) =>
  line.source_payment_date !== line.payment_date ? line.source_payment_date : '';
</script>

<template>
  <SheetFrame label="可滚动的逐笔明细">
    <table aria-label="往来单位逐笔明细">
      <thead>
        <tr>
          <th v-for="heading in headings" :key="heading" scope="col">{{ heading }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="line in entries.data" :key="line.source_row">
          <th scope="row">{{ line.source_row }}</th>
          <td>{{ line.task_number || '—' }}</td>
          <td>{{ line.business_date || line.source_business_date || '—' }}</td>
          <td v-for="field in itemFields" :key="field">{{ line[field] || '—' }}</td>
          <td v-for="field in sizeFields" :key="field">{{ line[field] ?? '—' }}</td>
          <td>
            {{ line.quantity ?? '—' }}
            <small v-if="quantityLabel(line)">{{ quantityLabel(line) }}</small>
          </td>
          <td>
            {{ line.measure ?? line.measure_text ?? '—' }}
            <small v-if="line.measure !== null || line.measure_text">{{ line.measure_label }}</small>
          </td>
          <td class="is-money">{{ line.unit_price ?? '—' }}</td>
          <td class="is-money">{{ money(line.goods) }}</td>
          <td class="is-money">
            {{ money(line.balance_goods) }}
            <small v-if="line.balance_basis">原表 {{ line.balance_basis }} 列</small>
            <small v-for="item in pricingNotes(line)" :key="item.label">{{ item.label }} {{ item.value }}</small>
          </td>
          <td>{{ line.invoice_date || '—' }}</td>
          <td>{{ line.invoice_number || '—' }}</td>
          <td class="is-money">{{ money(line.invoiced) }}</td>
          <td>
            {{ line.payment_date || '—' }}
            <small v-if="otherPaymentDate(line)">原表 {{ otherPaymentDate(line) }}</small>
          </td>
          <td class="is-money">{{ money(line.paid) }}</td>
          <td class="is-money">{{ money(line.fee) }}</td>
          <td class="is-money">{{ money(line.balance) }}</td>
          <td v-for="field in noteFields" :key="field" class="is-note">{{ line[field] || '—' }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="!entries.data.length" class="py-40px text-center text-secondary">本次筛选没有原表明细</p>
  </SheetFrame>
  <footer class="h-56px flex-y-center shrink-0 justify-between px-20px">
    <span class="text-secondary">共 {{ entries.meta.total }} 行</span>
    <ElPagination
      :current-page="page"
      :page-size="pageSize"
      :total="entries.meta.total"
      :page-sizes="PAGE_SIZES"
      :pager-count="5"
      layout="sizes, prev, pager, next"
      @update:current-page="emit('update:page', $event)"
      @update:page-size="emit('update:pageSize', $event)"
    />
  </footer>
</template>
