<script setup lang="ts">
import { computed, ref } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import type { ImportBatchDetail, ImportGroup } from '@/types/outreach';

/** 导入预览里的公司：系统判断是新公司还是重复，疑似重复的由人决定 */
const props = defineProps<{ batch: ImportBatchDetail }>();
const emit = defineEmits<{ decide: [group: ImportGroup, decision: string] }>();

const matchKinds: Record<ImportGroup['match_kind'], { label: string; tone: StatusTone }> = {
  NEW: { label: '新公司', tone: 'done' },
  DOMAIN: { label: '已有（域名相同）', tone: 'neutral' },
  SUSPECT: { label: '疑似重复', tone: 'waiting' },
  TAKEN: { label: '已有，归其他人负责', tone: 'neutral' }
};
const matchKind = (group: ImportGroup) => matchKinds[group.match_kind];

const groupFilter = ref('ALL');
const counts = computed(() => props.batch.analysis.counts);
const filterOptions = computed(() => [
  { value: 'ALL', label: '全部' },
  { value: 'SUSPECT', label: `疑似重复 ${counts.value.suspect ?? 0}` },
  { value: 'NEW', label: `新公司 ${counts.value.new ?? 0}` },
  { value: 'DOMAIN', label: '已有' }
]);
const groups = computed(() =>
  props.batch.analysis.groups.filter(group => groupFilter.value === 'ALL' || group.match_kind === groupFilter.value)
);

const summary = computed(() => {
  const value = counts.value;
  return [
    `已有 ${value.existing ?? 0}`,
    value.undecided ? `疑似重复未选 ${value.undecided}` : '',
    value.skipped ? `跳过 ${value.skipped}` : '',
    `新联系人 ${value.contacts_new ?? 0}`,
    `已有联系人 ${value.contacts_existing ?? 0}`,
    value.problem_rows ? `问题行 ${value.problem_rows}` : ''
  ].filter(Boolean);
});

const choices = (group: ImportGroup) =>
  group.match_kind === 'SUSPECT'
    ? [
        { value: 'MERGE', label: '并入已有' },
        { value: 'NEW', label: '当新公司' },
        { value: 'SKIP', label: '跳过' }
      ]
    : [
        { value: 'IMPORT', label: '导入' },
        { value: 'SKIP', label: '跳过' }
      ];

function currentChoice(group: ImportGroup) {
  if (group.match_kind === 'SUSPECT') return group.decision;
  return group.decision === 'SKIP' ? 'SKIP' : 'IMPORT';
}

/** “导入”是默认处理，后端用空值表示 */
const choose = (group: ImportGroup, value: unknown) => emit('decide', group, value === 'IMPORT' ? '' : String(value));
</script>

<template>
  <section>
    <header class="mb-8px flex flex-wrap items-center gap-x-16px gap-y-8px">
      <h3 class="text-15px font-600">公司</h3>
      <ElRadioGroup v-model="groupFilter" size="small" aria-label="按判断结果筛选">
        <ElRadioButton v-for="item in filterOptions" :key="item.value" :value="item.value">
          {{ item.label }}
        </ElRadioButton>
      </ElRadioGroup>
      <span class="text-secondary" data-testid="import-summary">{{ summary.join(' · ') }}</span>
    </header>
    <ElTable :data="groups" row-key="index" max-height="320" empty-text="没有可导入的公司">
      <ElTableColumn label="公司" prop="company_name" min-width="180" show-overflow-tooltip />
      <ElTableColumn label="域名" min-width="140" show-overflow-tooltip>
        <template #default="{ row }">{{ row.domain || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="国家" width="64">
        <template #default="{ row }">{{ row.country_code || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="行数" width="60" align="right">
        <template #default="{ row }">{{ row.row_indexes.length }}</template>
      </ElTableColumn>
      <ElTableColumn label="联系人 新/已有" width="120" align="right">
        <template #default="{ row }">{{ row.contacts_new }} / {{ row.contacts_existing }}</template>
      </ElTableColumn>
      <ElTableColumn label="判断" min-width="210" show-overflow-tooltip>
        <template #default="{ row }">
          <StatusTag v-bind="matchKind(row)" />
          <span v-if="row.match_company_name" class="ml-6px text-secondary">{{ row.match_company_name }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="处理" width="252" fixed="right">
        <template #default="{ row }">
          <ElRadioGroup :model-value="currentChoice(row)" size="small" @change="choose(row, $event)">
            <ElRadioButton v-for="item in choices(row)" :key="item.value" :value="item.value">
              {{ item.label }}
            </ElRadioButton>
          </ElRadioGroup>
        </template>
      </ElTableColumn>
    </ElTable>
  </section>
</template>
