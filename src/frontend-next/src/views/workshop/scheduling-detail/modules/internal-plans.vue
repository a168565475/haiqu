<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { formatDate } from '@/utils/format';
import { formatScheduleMoney, formatScheduleQuantity, scheduleAmountReason } from '@/utils/scheduleExecution';
import StatusTag from '@/components/list/status-tag.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { PlanCategory } from '@/types/productionScheduling';
import type { ScheduleInternalPlan, ScheduleProductExecution } from '@/types/scheduleExecution';
import WageSchemeDetailDialog from '@/views/workshop/wage-schemes/WageSchemeDetailDialog.vue';
import { planCategories, progressText, statusTone, wageLabel } from '../execution-text';

/** 本产品每道厂内工艺的计划、报工进度和工价 */
const props = defineProps<{
  scheduleId: string;
  productionTaskId: string;
  productLineId: string;
  summary: ScheduleProductExecution;
  /** 作废的排产不再出现在作业计划里，不能跳过去 */
  active: boolean;
}>();

const router = useRouter();
const wageVisible = ref(false);
const wageSchemeId = ref<string | null>(null);

const recordLinks = computed(() => {
  const line = { product_line_id: props.productLineId };
  return [
    { label: '成品入库', to: { name: 'finished-goods-inbound-records', query: line } },
    {
      label: '成品出库',
      to: {
        name: 'finished-goods-outbounds',
        query: {
          production_task_id: props.productionTaskId,
          ...line,
          schedule_product_id: props.summary.schedule_product_id
        }
      }
    },
    { label: '半成品入库', to: { name: 'semi-receipt-records', query: line } },
    { label: '半成品出库', to: { name: 'semi-outbound-records', query: line } }
  ];
});

const notes = computed(() => {
  const { summary } = props;
  if (!summary.internal_plans.length) return [];
  const lines = ['裁剪沿用车缝回货日期；报工进度按工序次数统计，已报工金额按历史报工金额累计，两者分别统计。'];
  if (summary.estimated_wage === null) {
    lines.push(`预计金额：${scheduleAmountReason(summary.estimated_amount_status)}`);
  }
  if (summary.reported_amount === null) {
    lines.push(`已报工金额：${scheduleAmountReason(summary.reported_amount_status)}`);
  }
  return lines;
});

const categoryLabel = (category: PlanCategory) => planCategories[category]?.label || '作业计划';

const milestoneHint = (row: ScheduleInternalPlan) =>
  row.category === 'CUTTING' ? '裁剪沿用车缝回货日期' : row.milestone;

const amountHint = (amount: string | null, status: string) => (amount === null ? scheduleAmountReason(status) : '');

const progressHint = (row: ScheduleInternalPlan) => [row.plan_status_display, row.reason].filter(Boolean).join('；');

function wageHint(row: ScheduleInternalPlan) {
  if (!row.can_view_wage) return '没有工价查看权限';
  return row.scheme_id ? `查看${row.craft_name}工价` : '尚无可查看的工价方案';
}

function openPlan(row: ScheduleInternalPlan) {
  router.push({
    path: planCategories[row.category].path,
    query: { schedule_id: props.scheduleId, schedule_product_id: props.summary.schedule_product_id }
  });
}

function openWage(row: ScheduleInternalPlan) {
  wageSchemeId.value = row.scheme_id;
  wageVisible.value = true;
}

function openReports(row: ScheduleInternalPlan) {
  router.push({
    name: 'work-report-days',
    query: {
      schedule_product_id: props.summary.schedule_product_id,
      workshop_id: row.workshop_id,
      craft_id: row.craft_id
    }
  });
}
</script>

<template>
  <PagePanel title="作业计划" :note="`共 ${summary.internal_plans.length} 项工艺`" flush data-testid="internal-plans">
    <template #actions>
      <ElButton v-for="link in recordLinks" :key="link.label" link type="primary" @click="router.push(link.to)">
        {{ link.label }}
      </ElButton>
    </template>
    <ElTable :data="summary.internal_plans" row-key="craft_id" class="internal-plans">
      <ElTableColumn label="作业计划" min-width="84">
        <template #default="{ row }">{{ categoryLabel(row.category) }}</template>
      </ElTableColumn>
      <ElTableColumn label="厂内工艺" min-width="120">
        <template #default="{ row }">
          <span class="block">{{ row.craft_name || '—' }}</span>
          <span v-if="row.workshop_name" class="block text-12px text-secondary">{{ row.workshop_name }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="排产数量" min-width="88" align="right">
        <template #default="{ row }">{{ formatScheduleQuantity(row.planned_quantity, row.unit_name) }}</template>
      </ElTableColumn>
      <ElTableColumn label="计划节点" min-width="80">
        <template #default="{ row }">
          <span :title="milestoneHint(row)">{{ row.milestone.replace(/日期$/, '') || '—' }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="计划日期" min-width="92">
        <template #default="{ row }">{{ formatDate(row.plan_date) }}</template>
      </ElTableColumn>
      <ElTableColumn label="报工进度" min-width="112">
        <template #default="{ row }">
          <div :title="progressHint(row)">
            <span>{{ progressText(row) }}</span>
            <ElProgress
              v-if="row.progress_percent !== null"
              :percentage="Math.max(0, Math.min(100, row.progress_percent))"
              :status="row.plan_status === 'COMPLETED' ? 'success' : undefined"
              :stroke-width="6"
              :show-text="false"
              :aria-label="`${row.craft_name}报工进度`"
            />
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="报工总价（预计）" min-width="124" align="right">
        <template #default="{ row }">
          <span data-field="estimated_wage" :title="amountHint(row.estimated_wage, row.estimated_amount_status)">
            {{ formatScheduleMoney(row.estimated_wage) }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="已报工金额" min-width="104" align="right">
        <template #default="{ row }">
          <span data-field="reported_amount" :title="amountHint(row.reported_amount, row.reported_amount_status)">
            {{ formatScheduleMoney(row.reported_amount) }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="工价状态" min-width="104">
        <template #default="{ row }">
          <StatusTag :label="wageLabel(row.wage_status)" :tone="statusTone(row.wage_status)" :title="row.reason" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="136" fixed="right" align="center">
        <template #default="{ row }">
          <span :title="active ? `查看${row.craft_name}所属计划` : '本排产已作废，作业计划列表不再显示该排产'">
            <ElButton link type="primary" :disabled="!active" @click="openPlan(row)">计划</ElButton>
          </span>
          <span class="ml-8px" :title="wageHint(row)">
            <ElButton link type="primary" :disabled="!row.can_view_wage || !row.scheme_id" @click="openWage(row)">
              工价
            </ElButton>
          </span>
          <span class="ml-8px" :title="row.can_view_reports ? `查看${row.craft_name}报工记录` : '没有报工记录查看权限'">
            <ElButton
              link
              type="primary"
              :disabled="!row.can_view_reports || !row.workshop_id"
              @click="openReports(row)"
            >
              报工
            </ElButton>
          </span>
        </template>
      </ElTableColumn>
      <template #empty>本产品未选择作业计划工艺。</template>
    </ElTable>
    <div v-if="notes.length" class="px-16px py-8px text-12px text-secondary leading-20px" data-notes>
      <p v-for="note in notes" :key="note">{{ note }}</p>
    </div>
    <WageSchemeDetailDialog v-model="wageVisible" :scheme-id="wageSchemeId" />
  </PagePanel>
</template>

<style scoped lang="scss">
@use './table';

.internal-plans {
  @include table.compact;
}
</style>
