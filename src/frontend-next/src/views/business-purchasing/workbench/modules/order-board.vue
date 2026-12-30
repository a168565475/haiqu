<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { formatQuantity } from '@/utils/format';
import type { WorkbenchOrder, WorkbenchStep, WorkbenchStepKey } from '@/types/businessPurchasing';
import { shortDay } from '@/views/workbench/components/workbench-text';
import { STEPS, boardGroups, daysLeft, stepCounts } from '../order-board';
import StepMark from './step-mark.vue';

/** 一张订单一行，七步排成一条线；表头是每一步卡着几张，点了只看这些 */
const props = defineProps<{ orders: WorkbenchOrder[]; today: string }>();
const router = useRouter();
const chosen = ref<WorkbenchStepKey>();
const counts = computed(() => stepCounts(props.orders));
const groups = computed(() => boardGroups(props.orders, props.today, chosen.value));
const choose = (key: WorkbenchStepKey) => {
  chosen.value = chosen.value === key ? undefined : key;
};
const link = (row: WorkbenchOrder) => ({ name: 'biz-order-detail', params: { orderId: row.id } });
const STATES = { done: '办完了', now: '该办了', part: '办了一部分', todo: '还没轮到', none: '没有记录' };
const spoken = (label: string, step: WorkbenchStep) => `${label}：${step.note || STATES[step.state]}`;
</script>

<template>
  <div class="order-board" tabindex="0" role="region" aria-label="订单进度">
    <table>
      <colgroup>
        <col class="is-no" />
        <col class="is-supplier" />
        <col />
        <col class="is-quantity" />
        <col class="is-delivery" />
        <col v-for="step in STEPS" :key="step.key" class="is-step" />
      </colgroup>
      <thead>
        <tr>
          <th scope="col">订单编号</th>
          <th scope="col">供应商</th>
          <th scope="col">品名</th>
          <th scope="col" class="text-right">数量</th>
          <th scope="col" class="is-delivery">交期</th>
          <th v-for="step in STEPS" :key="step.key" scope="col" class="step-head">
            <button
              type="button"
              :aria-pressed="chosen === step.key"
              :disabled="!counts[step.key] && chosen !== step.key"
              @click="choose(step.key)"
            >
              {{ step.label }}
              <b>{{ counts[step.key] }}</b>
            </button>
          </th>
        </tr>
      </thead>
      <tbody v-for="group in groups" :key="group.key" :class="`is-${group.key}`">
        <tr class="group">
          <th :colspan="5 + STEPS.length" scope="rowgroup">{{ group.title }} {{ group.rows.length }} 张</th>
        </tr>
        <tr v-for="row in group.rows" :key="row.id" class="order" @click="router.push(link(row))">
          <td>
            <RouterLink :to="link(row)" @click.stop>{{ row.order_no || '没填订单号' }}</RouterLink>
          </td>
          <td :title="row.supplier_name">{{ row.supplier_name }}</td>
          <td :title="row.product_name">{{ row.product_name }}</td>
          <td class="text-right">{{ row.quantity ? formatQuantity(row.quantity) : '' }}</td>
          <td class="is-delivery">
            <template v-if="row.delivery_on">
              {{ shortDay(row.delivery_on) }}
              <span v-if="row.steps.ship.state !== 'done'" class="left">{{ daysLeft(row.left) }}</span>
            </template>
            <span v-if="row.batch" class="batch">第 {{ row.batch }} 批，共 {{ row.batch_count }} 批</span>
          </td>
          <td
            v-for="step in STEPS"
            :key="step.key"
            class="step"
            :class="{ 'is-reached': row.steps[step.key].state === 'done' }"
            :aria-label="spoken(step.label, row.steps[step.key])"
          >
            <StepMark :step="row.steps[step.key]" />
          </td>
        </tr>
      </tbody>
    </table>
    <p v-if="!groups.length" class="p-32px text-center text-secondary">没有没办完的订单</p>
  </div>
</template>

<style scoped lang="scss">
.order-board {
  overflow: auto;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}

table {
  width: 100%;
  min-width: 1040px;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
}

col {
  &.is-no {
    width: 112px;
  }

  &.is-supplier {
    width: 72px;
  }

  &.is-quantity {
    width: 72px;
  }

  &.is-delivery {
    width: 140px;
  }

  &.is-step {
    width: 78px;
  }
}

th,
td {
  overflow: hidden;
  padding: 0 8px;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;

  &:first-child {
    padding-left: 16px;
  }

  &.is-delivery {
    padding-left: 20px;
  }
}

.text-right {
  text-align: right;
}

thead th {
  position: sticky;
  z-index: 2;
  top: 0;
  height: 60px;
  border-bottom: 1px solid var(--erp-color-border);
  background: var(--erp-color-surface);
  font-weight: 600;
}

.step-head {
  padding: 0;

  button {
    display: grid;
    width: 100%;
    height: 59px;
    place-content: center;
    background: transparent;
    color: inherit;
    cursor: pointer;
    font-weight: 500;
    line-height: 20px;
    text-align: center;

    &:hover:not(:disabled) {
      background: var(--erp-color-hover);
    }

    &:focus-visible {
      outline-offset: -2px;
    }

    &:disabled {
      cursor: default;

      b {
        color: var(--erp-color-text-muted);
        font-weight: 400;
      }
    }

    &[aria-pressed='true'] {
      background: var(--erp-color-selected);
      color: var(--erp-color-selected-text);
    }
  }

  b {
    font-size: 20px;
    font-weight: 600;
    line-height: 26px;
  }
}

.group th {
  height: 36px;
  padding-top: 8px;
  color: var(--erp-color-text-secondary);
  font-size: 13px;
  font-weight: 600;
}

.order {
  cursor: pointer;

  td {
    height: 54px;
    border-bottom: 1px solid var(--erp-color-border);
  }

  &:hover td {
    background: var(--erp-color-hover);
  }

  a {
    color: var(--erp-color-selected-text);
    font-weight: 500;
  }
}

.left {
  margin-left: 6px;
  color: var(--erp-color-text-secondary);
}

.batch {
  display: block;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 16px;
}

.is-late :is(.group th, .left) {
  color: var(--erp-color-danger);
}

// 七步连成一条线，办完的那一步把线带到下一步
.step {
  position: relative;
  overflow: visible;
  padding: 0;

  & + .step::before {
    position: absolute;
    top: 50%;
    right: calc(50% + 12px);
    width: calc(100% - 24px);
    height: 2px;
    margin-top: -1px;
    background: var(--erp-color-border);
    content: '';
  }

  &.is-reached + .step::before {
    background: var(--erp-color-brand);
  }
}

// 说明写在记号下面，记号仍然压在线上
.step :deep(small) {
  position: absolute;
  top: 100%;
  margin-top: -2px;
}
</style>
