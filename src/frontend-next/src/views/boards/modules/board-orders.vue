<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { Search } from '@element-plus/icons-vue';
import type { BoardOrder } from '../types';
import { useStepScroll } from '../use-step-scroll';
import ProcessTrack from './process-track.vue';

/** 工单执行进度。narrow 放在三分之一宽的格子，把工单和产品合成一列；wide 占整屏，资料分列写全 */
const props = withDefaults(
  defineProps<{ rows: BoardOrder[]; layout?: 'narrow' | 'normal' | 'wide'; empty?: string }>(),
  { layout: 'normal', empty: '暂无未完成的工单' }
);

interface OrderColumn {
  key: 'order' | 'processes' | keyof BoardOrder;
  label: string;
  width: string;
}

const layouts: Record<typeof props.layout, OrderColumn[]> = {
  narrow: [
    { key: 'order', label: '工单 / 产品', width: '31%' },
    { key: 'planned', label: '计划数', width: '17%' },
    { key: 'processes', label: '工序进度', width: '52%' }
  ],
  normal: [
    { key: 'number', label: '工单编号', width: '14%' },
    { key: 'product', label: '产品', width: '14%' },
    { key: 'specification', label: '规格', width: '15%' },
    { key: 'planned', label: '计划数', width: '11%' },
    { key: 'priority', label: '优先级', width: '8%' },
    { key: 'processes', label: '工序进度', width: '38%' }
  ],
  wide: [
    { key: 'number', label: '工单编号', width: '10%' },
    { key: 'productCode', label: '产品编号', width: '9%' },
    { key: 'product', label: '产品', width: '9%' },
    { key: 'specification', label: '规格', width: '12%' },
    { key: 'planned', label: '计划数', width: '8%' },
    { key: 'priority', label: '优先级', width: '6%' },
    { key: 'processes', label: '工序进度', width: '46%' }
  ]
};

const query = ref('');
const filtered = computed(() => {
  const term = query.value.trim().toLocaleLowerCase();
  return props.rows.filter(row =>
    `${row.number} ${row.productCode} ${row.product} ${row.specification}`.toLocaleLowerCase().includes(term)
  );
});
const viewport = ref<HTMLElement>();
const bodies = ref<HTMLElement[]>();
const { looping, pauseEvents, reset } = useStepScroll(
  viewport,
  computed(() => bodies.value?.[0]),
  { interval: 4000, headerHeight: 34 }
);
watch(filtered, reset, { flush: 'post' });

const priorityClass = (priority: string) => ({ 'is-urgent': priority === '紧急', 'is-first': priority === '高' });
</script>

<template>
  <div class="board-orders" :class="`is-${layout}`">
    <label class="order-search">
      <span class="sr-only">搜索工单编号、产品、编号或规格</span>
      <Search aria-hidden="true" />
      <input v-model="query" type="search" placeholder="工单编号 / 产品 / 编号 / 规格" autocomplete="off" />
    </label>
    <div
      ref="viewport"
      class="board-scroll"
      tabindex="0"
      aria-label="工单工序进度，可滚动；停留时暂停轮播"
      v-on="pauseEvents"
    >
      <table class="board-table">
        <colgroup>
          <col v-for="column in layouts[layout]" :key="column.key" :style="{ width: column.width }" />
        </colgroup>
        <thead>
          <tr>
            <th
              v-for="column in layouts[layout]"
              :key="column.key"
              scope="col"
              :class="{ 'is-center': column.key === 'processes' }"
            >
              {{ column.label }}
            </th>
          </tr>
        </thead>
        <tbody
          v-for="copy in looping ? 2 : 1"
          :key="copy"
          ref="bodies"
          :aria-hidden="copy === 2 || undefined"
          :inert="copy === 2"
        >
          <tr v-for="order in filtered" :key="order.id">
            <td v-for="column in layouts[layout]" :key="column.key">
              <template v-if="column.key === 'processes'">
                <ProcessTrack v-if="order.processes.length" :processes="order.processes" :wide="layout === 'wide'" />
                <span v-else class="order-unplanned">{{ order.status }}</span>
              </template>
              <span v-else-if="column.key === 'priority'" class="priority" :class="priorityClass(order.priority)">
                {{ order.priority }}
              </span>
              <template v-else-if="column.key === 'order'">
                <span class="order-id">
                  {{ order.number }}
                  <span class="priority" :class="priorityClass(order.priority)">{{ order.priority }}</span>
                </span>
                <span class="order-product" :title="`${order.product} ${order.productCode}`">{{ order.product }}</span>
                <span class="order-note" :title="order.specification">{{ order.specification }}</span>
              </template>
              <template v-else-if="column.key === 'product'">
                <span class="board-tone-strong" :title="order.product">{{ order.product }}</span>
                <span v-if="layout === 'normal'" class="order-note">{{ order.productCode }}</span>
              </template>
              <span v-else :class="`order-${column.key}`" :title="String(order[column.key])">
                {{ order[column.key] }}
              </span>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-if="!filtered.length" class="board-empty" role="status">
        {{ rows.length ? '暂无匹配工单' : empty }}
      </p>
    </div>
  </div>
</template>

<style scoped lang="scss">
.board-orders {
  height: 100%;
}

/* 搜索框放在标题栏右侧，不占表格高度 */
.order-search {
  position: absolute;
  right: 18px;
  top: -39px;
  display: flex;
  align-items: center;
  width: 280px;

  svg {
    position: absolute;
    left: 11px;
    width: 15px;
    height: 15px;
    color: var(--board-muted);
  }

  input {
    width: 100%;
    height: 32px;
    padding: 0 12px 0 34px;
    color: var(--board-text);
    font-size: 14px;
    background: rgb(7 15 32 / 60%);
    border: 1px solid rgb(53 84 124 / 80%);
    border-radius: 8px;
    outline: none;
    transition:
      border-color 0.2s,
      box-shadow 0.2s;

    &::placeholder {
      color: var(--board-muted);
    }

    &:focus {
      border-color: var(--board-cyan);
      box-shadow: 0 0 0 3px rgb(55 157 221 / 18%);
    }
  }
}

.is-narrow .order-search {
  width: 250px;
}

.board-orders .board-table td {
  height: 70px;
}

.board-orders.is-wide .board-table {
  font-size: 17px;

  td {
    height: 109px;
  }
}

.order-id {
  display: flex;
  align-items: center;
  gap: 7px;
}

.order-product {
  display: block;
  margin-top: 3px;
  overflow: hidden;
  color: var(--board-text);
  text-overflow: ellipsis;
}

.order-note {
  display: block;
  margin-top: 2px;
  overflow: hidden;
  color: var(--board-muted);
  font-size: 13px;
  text-overflow: ellipsis;
}

.order-unplanned {
  display: block;
  color: var(--board-muted);
  text-align: center;
}

.priority {
  padding: 2px 8px;
  color: var(--board-soft);
  font-size: 13px;
  border: 1px solid rgb(83 112 150 / 60%);
  border-radius: 5px;

  &.is-first {
    color: var(--board-amber);
    background: rgb(76 53 30 / 40%);
    border-color: rgb(164 117 66 / 60%);
  }

  &.is-urgent {
    color: var(--board-coral);
    background: rgb(90 32 42 / 45%);
    border-color: rgb(190 86 92 / 65%);
  }
}

.is-narrow .order-planned {
  white-space: normal;
}

.is-narrow .priority {
  padding: 1px 5px;
  font-size: 12px;
}
</style>
