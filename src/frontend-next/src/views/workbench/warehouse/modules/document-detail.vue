<script setup lang="ts">
import { computed } from 'vue';
import type { WarehouseDetail, WarehouseQueue, WarehouseReference } from '@/types/warehouseWorkbench';
import { deadline, kindLabel, quantity, queueLabels, rowIdentity } from '@/views/workbench/WarehouseWorkbenchDisplay';

/** 一张单据：基本信息、应收应发明细、仓库收发记录 */
const props = defineProps<{ detail: WarehouseDetail; queue: WarehouseQueue; today?: string; mobile?: boolean }>();
const emit = defineEmits<{ related: [reference: WarehouseReference] }>();

const labels = computed(() => queueLabels[props.queue]);
const external = computed(() => props.queue === 'dispatch' || props.queue === 'returns');
const facts = computed(() => {
  const { row } = props.detail;
  return [
    { label: labels.value.number, value: row.number || '—' },
    { label: labels.value.party, value: row.party || '—' },
    { label: labels.value.date, value: row.date ?? '未设置' },
    { label: '当前状态', value: row.status }
  ];
});
const note = computed(() => {
  const { row } = props.detail;
  if (!external.value) return kindLabel(row);
  const due = props.today && deadline(props.queue, row.date, props.today);
  const basis = props.queue === 'returns' ? '按应回仓的加工品核对' : '按应发物料核对';
  return [kindLabel(row), due, basis].filter(Boolean).join(' · ');
});
const relatedText = computed(() =>
  props.detail.related?.queue === 'dispatch'
    ? { rest: '材料待发', link: '查看同单发出明细 ›' }
    : { rest: '加工品待收回', link: '查看同单回货明细 ›' }
);

function lineNote(line: WarehouseDetail['lines'][number]) {
  if (props.queue === 'returns') return line.basis_label ?? '';
  if (props.queue !== 'purchase') return '';
  return [line.party, line.date && `预计到货 ${line.date}`].filter(Boolean).join(' · ');
}
</script>

<template>
  <header class="flex flex-wrap items-baseline gap-x-12px gap-y-2px">
    <strong class="text-16px font-600">{{ rowIdentity(detail.row) }}</strong>
    <span v-if="detail.row.product">{{ detail.row.product }}</span>
  </header>
  <dl class="facts mt-12px">
    <div v-for="fact in facts" :key="fact.label">
      <dt class="text-12px text-secondary">{{ fact.label }}</dt>
      <dd class="break-words font-500">{{ fact.value }}</dd>
    </div>
  </dl>
  <p v-if="note" class="my-12px text-secondary">{{ note }}</p>

  <ElTable v-if="detail.lines.length" :data="detail.lines">
    <ElTableColumn :label="queue === 'returns' ? '应收加工品' : '物品明细'" :min-width="mobile ? 104 : 240">
      <template #default="{ row }">
        {{ row.name }}
        <small v-if="lineNote(row)" class="block text-12px text-secondary">{{ lineNote(row) }}</small>
      </template>
    </ElTableColumn>
    <ElTableColumn :label="labels.required" :min-width="mobile ? 74 : 120" align="right">
      <template #default="{ row }">{{ quantity(row.required, row.unit) }}</template>
    </ElTableColumn>
    <ElTableColumn :label="labels.done" :min-width="mobile ? 74 : 120" align="right">
      <template #default="{ row }">{{ quantity(row.done, row.unit) }}</template>
    </ElTableColumn>
    <ElTableColumn :label="labels.remaining" :min-width="mobile ? 74 : 120" align="right">
      <template #default="{ row }">
        <b class="font-600">{{ quantity(row.remaining, row.unit) }}</b>
      </template>
    </ElTableColumn>
  </ElTable>
  <p v-else class="text-secondary">这张单据暂无可查看的物品明细。</p>

  <p v-if="detail.related" class="related mt-12px">
    这张外发单还有{{ relatedText.rest }}。
    <ElButton link type="primary" @click="emit('related', detail.related)">{{ relatedText.link }}</ElButton>
  </p>

  <template v-if="external || detail.movements.length">
    <h4 class="mb-4px mt-16px font-600">本单仓库收发记录</h4>
    <p v-if="!detail.movements.length" class="text-secondary">暂无收发记录。</p>
    <div v-for="(record, index) in detail.movements" :key="index" class="movement">
      <time class="text-secondary">{{ record.date ?? '—' }}</time>
      <b class="font-500">{{ record.action }}</b>
      <span class="min-w-0">
        {{ record.description }}
        <small v-if="record.number" class="block text-12px text-secondary">{{ record.number }}</small>
      </span>
    </div>
  </template>
</template>

<style scoped>
.facts {
  display: grid;
  gap: 12px 24px;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
}

.movement {
  display: grid;
  gap: 12px;
  padding: 8px 0;
  border-top: 1px solid var(--erp-color-border);
  grid-template-columns: 84px 64px minmax(0, 1fr);
}
</style>
