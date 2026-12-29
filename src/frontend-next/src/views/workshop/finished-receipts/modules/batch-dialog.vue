<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FactList from '@/components/page/fact-list.vue';
import type { FinishedRecord } from '@/types/finishedReceipts';
import { canRemove } from '../../receipt-removal/use-receipt-removal';
import { quantity } from '../finished-display';

/** 一次交了几个颜色：逐张列出原单，点单号看那一张的详情 */
const props = defineProps<{ target?: FinishedRecord; removing: string }>();
const emit = defineEmits<{ show: [id: string]; remove: [row: FinishedRecord] }>();
const visible = defineModel<boolean>({ required: true });

const facts = computed(() =>
  props.target
    ? [
        { label: '生产任务单号', value: props.target.task_number_snapshot },
        { label: '产品', value: props.target.product_name_snapshot },
        { label: '本次数量', value: quantity(props.target) },
        { label: '日期', value: props.target.receipt_date }
      ]
    : []
);
const removable = computed(() => Boolean(props.target?.batch_items?.some(canRemove)));
/** 待入库的还没有分配库位，不显示库位各列 */
const confirmed = computed(() => props.target?.status === 'CONFIRMED');
</script>

<template>
  <AppWindowDialog v-model="visible" title="成品入库 · 来源详情" :width="1080" :height="460" destroy-on-close>
    <div v-if="target" class="flex-col gap-16px">
      <FactList class="grid-cols-2 grid! gap-x-24px!" :facts="facts" :label-width="92" />
      <section aria-label="分款明细">
        <h3 class="mb-8px font-600">分款明细</h3>
        <ElTable :data="target.batch_items" row-key="id" data-testid="finished-batches">
          <ElTableColumn label="入库单号" min-width="150">
            <template #default="{ row }">
              <ElButton link type="primary" @click="emit('show', row.id)">{{ row.receipt_number }}</ElButton>
            </template>
          </ElTableColumn>
          <ElTableColumn label="品名" prop="product_name_snapshot" min-width="140" show-overflow-tooltip />
          <ElTableColumn label="颜色" min-width="96" show-overflow-tooltip>
            <template #default="{ row }">{{ row.actual_color || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="本次入库" min-width="100" align="right">
            <template #default="{ row }">{{ quantity(row) }}</template>
          </ElTableColumn>
          <template v-if="confirmed">
            <ElTableColumn label="仓库" min-width="110" show-overflow-tooltip>
              <template #default="{ row }">{{ row.warehouse_name || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="库区" min-width="80" show-overflow-tooltip>
              <template #default="{ row }">{{ row.zone_name || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="库位" min-width="90" show-overflow-tooltip>
              <template #default="{ row }">{{ row.location_number || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="每箱数量" min-width="84" align="right">
              <template #default="{ row }">{{ formatQuantity(row.quantity_per_box) }}</template>
            </ElTableColumn>
          </template>
          <ElTableColumn label="备注" min-width="130" show-overflow-tooltip>
            <template #default="{ row }">{{ row.remark || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn v-if="removable" label="操作" width="72" fixed="right">
            <template #default="{ row }">
              <ElButton
                v-if="canRemove(row)"
                link
                type="danger"
                data-testid="remove-receipt"
                :disabled="Boolean(removing)"
                @click="emit('remove', row)"
              >
                删除
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </section>
    </div>
    <template #footer><ElButton @click="visible = false">关闭</ElButton></template>
  </AppWindowDialog>
</template>
