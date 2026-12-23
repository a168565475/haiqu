<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import FactList from '@/components/page/fact-list.vue';
import type { LeadCompanyDetail } from '@/types/outreach';
import { gradeSourceLabel, yesNo } from '../lead-display';

/** 官网核验结果：读了哪些页面、为什么是这个等级 */
const props = defineProps<{ company: LeadCompanyDetail }>();

const facts = computed(() => {
  const { company } = props;
  const result = company.verify_result;
  const rows = [
    { label: '核验状态', value: company.verify_status_label || '未核验' },
    { label: '核验时间', value: formatDateTime(company.verified_at) },
    { label: '分级理由', value: company.grade_reason }
  ];
  if (!result?.suggested_grade) return rows;
  rows.push(
    { label: '系统建议', value: `${result.suggested_grade}（${gradeSourceLabel[result.method || ''] || '—'}）` },
    { label: '卖户外家具', value: yesNo[result.sells_outdoor_furniture || ''] || '—' }
  );
  if (result.scale_signals?.length) rows.push({ label: '规模', value: result.scale_signals.join('；') });
  return rows;
});
</script>

<template>
  <section>
    <h3 class="mb-8px text-15px font-600">官网核验</h3>
    <p v-if="!company.verify_status && !company.grade_reason" class="text-secondary">未核验</p>
    <template v-else>
      <p v-if="company.verify_error" class="mb-8px text-warning">{{ company.verify_error }}</p>
      <FactList :facts="facts" :label-width="80" />
      <div v-if="company.verify_result?.pages?.length" class="mt-8px flex gap-12px">
        <span class="w-80px shrink-0 text-secondary">读取页面</span>
        <ul class="min-w-0 flex-1">
          <li v-for="item in company.verify_result.pages" :key="item.ref" class="flex gap-8px">
            <span class="shrink-0 text-secondary">{{ item.ref }}</span>
            <a class="ellipsis-text text-primary" :href="item.url" target="_blank" rel="noopener noreferrer">
              {{ item.title || item.url }}
            </a>
          </li>
        </ul>
      </div>
    </template>
  </section>
</template>
