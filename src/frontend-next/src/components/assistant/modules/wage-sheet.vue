<script setup lang="ts">
import { computed, ref } from 'vue';
import { fetchWageScheme } from '@/api/workshopReporting';
import { compactDecimal } from '@/utils/compactDecimal';
import { plainPrice } from '@/utils/wage-total';
import { formatWageMoney } from '@/utils/wageMoney';
import type { AssistantProposalItem } from '@/types/assistant';
import type { WageScheme, WageSchemeLine } from '@/types/workshopReporting';

/** 一份工价的明细：工序、计件方式、单价，由页面直接取，不经过对话 */
const props = defineProps<{ record: AssistantProposalItem['record'] }>();
const scheme = ref<WageScheme | null>(null);

/** 返回他看到的是哪一版 */
async function load() {
  scheme.value = (await fetchWageScheme(props.record.id)).data;
  return String(scheme.value.revision);
}
defineExpose({ load });

const lines = computed(() => scheme.value?.lines.filter(line => line.status === 'ACTIVE') ?? []);
const usesParts = computed(() =>
  ['METAL', 'CUTTING', 'SEWING'].includes(scheme.value?.scope_craft.plan_category ?? '')
);
const lineNote = (line: WageSchemeLine) =>
  [
    usesParts.value && (line.display_label || line.display_name),
    line.counting_mode_display,
    line.production_description,
    line.previous_price && `以前 ${plainPrice(line.previous_price)}`,
    line.note
  ]
    .filter(Boolean)
    .join(' · ');
const times = (line: WageSchemeLine) =>
  (line.times_per_product ?? 1) > 1 ? `${plainPrice(line.unit_price)} × ${line.times_per_product} 次，` : '';
const totals = computed(() => [
  { label: usesParts.value ? '各工序单件合计' : '做一件合计', value: scheme.value?.declared_total },
  { label: '整单合计', value: scheme.value?.estimated_total }
]);
</script>

<template>
  <div v-if="scheme" class="flex-col gap-10px">
    <p v-if="scheme.remark" class="break-words">备注：{{ scheme.remark }}</p>
    <ul aria-label="工价明细">
      <li v-for="line in lines" :key="line.id" class="line">
        <div class="min-w-0 flex-1">
          <strong class="block break-words font-500">{{ line.operation_name }}</strong>
          <span class="block break-words text-13px text-secondary">{{ lineNote(line) }}</span>
        </div>
        <div class="shrink-0 text-right">
          <strong class="block font-600">{{ formatWageMoney(line.declared_price) }}</strong>
          <span class="block text-13px text-secondary">
            {{ `${times(line)}共 ${compactDecimal(line.required_quantity)}` }}
          </span>
        </div>
      </li>
    </ul>
    <dl class="font-600">
      <div v-for="row in totals" :key="row.label" class="flex justify-between">
        <dt>{{ row.label }}</dt>
        <dd>{{ formatWageMoney(row.value) }}</dd>
      </div>
    </dl>
  </div>
</template>

<style scoped lang="scss">
.line {
  display: flex;
  gap: 12px;
  padding: 8px 0;
  border-top: 1px solid var(--erp-color-border);
}
</style>
