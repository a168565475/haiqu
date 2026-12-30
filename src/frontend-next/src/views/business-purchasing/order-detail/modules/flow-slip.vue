<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import type { OrderAction, OrderDetail } from '@/types/businessPurchasing';
import SlipCell from '../../shared/slip-cell.vue';
import SlipSheet from '../../shared/slip-sheet.vue';
import type { StepKey } from './flow';
import { flowSteps } from './flow';

/** 选供应商、出合同这两步：谁办的、哪天；合同每一版都能下载 */
const props = defineProps<{ order: OrderDetail; busy: string; only: StepKey }>();
const emit = defineEmits<{ download: [version: number, kind: 'pdf' | 'xlsx'] }>();
const can = (action: OrderAction) => props.order.allowed_actions.includes(action);
const step = computed(() => flowSteps(props.order).find(row => row.key === props.only));
</script>

<template>
  <SlipSheet v-if="step?.key === 'supplier'" label="供应商">
    <SlipCell label="供货单位" wide>{{ order.supplier_name || step.waiting }}</SlipCell>
    <SlipCell label="采购">{{ order.people.purchaser?.name || '—' }}</SlipCell>
    <SlipCell label="选定时间">{{ order.steps.supplier.on ? formatDateTime(order.steps.supplier.on) : '—' }}</SlipCell>
  </SlipSheet>
  <template v-else-if="step">
    <p v-if="!order.contracts.length">{{ step.waiting }}</p>
    <template v-else>
      <p v-if="order.contract_outdated" class="is-wrong">订单改过了，要重新生成合同</p>
      <table class="ledger">
        <thead>
          <tr>
            <th>版本</th>
            <th>谁出的</th>
            <th>时间</th>
            <th v-if="can('download')">下载</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="version in order.contracts" :key="version.version_number">
            <td>第 {{ version.version_number }} 版</td>
            <td>{{ version.created_by }}</td>
            <td>{{ formatDateTime(version.created_at) }}</td>
            <td v-if="can('download')">
              <ElButton
                size="small"
                :loading="busy === `pdf${version.version_number}`"
                @click="emit('download', version.version_number, 'pdf')"
              >
                PDF
              </ElButton>
              <ElButton
                size="small"
                :loading="busy === `xlsx${version.version_number}`"
                @click="emit('download', version.version_number, 'xlsx')"
              >
                Excel
              </ElButton>
            </td>
          </tr>
        </tbody>
      </table>
    </template>
  </template>
</template>

<style scoped lang="scss">
@use '../../shared/ledger';

.is-wrong {
  margin-bottom: 8px;
  color: var(--erp-color-danger);
}
</style>
