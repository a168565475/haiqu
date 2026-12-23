<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { fetchProductionTask } from '@/api/productionTasks';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import DetailHeader from '@/components/page/detail-header.vue';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import ProductionTaskScheduleDialog from '@/components/productionScheduling/ProductionTaskScheduleDialog.vue';
import type { ProductionTask } from '@/types/productionTask';
import { localAmountTotal, quantityWithUnits } from '../productionTaskDisplay';
import { deliveryMethodLabels, plainText, priorityLabels } from '../task-labels';
import { taskStatusTone } from '../task-list/task-status';
import PmcDialog from './modules/pmc-dialog.vue';
import ProductTable from './modules/product-table.vue';
import ProgressSteps from './modules/progress-steps.vue';
import { useTaskActions } from './use-task-actions';

const route = useRoute();
const router = useRouter();

const task = ref<ProductionTask | null>(null);
const etag = ref('');
const loading = ref(true);
const loadError = ref('');
const scheduleVisible = ref(false);
const pmcDialog = ref<InstanceType<typeof PmcDialog>>();

const {
  actionLoading,
  pmcApproval,
  apply,
  canEdit,
  canSubmit,
  canConfirm,
  canSchedule,
  awaitingScheduleBoms,
  canFinish,
  canStart,
  canCancel,
  canPause,
  canResume,
  submitTask,
  startTask,
  finishTask,
  cancelTask,
  changeHoldState
} = useTaskActions(task, etag);

const followerNames = (value: ProductionTask) => value.followers.map(item => item.display_name).join('、');

const headline = computed(() => {
  if (!task.value) return [];
  return [
    { label: '交期', value: task.value.delivery_date || '—' },
    { label: '数量', value: quantityWithUnits(task.value.products) },
    { label: '金额', value: `¥ ${localAmountTotal(task.value.products)}` },
    { label: '业务员', value: task.value.salesperson.display_name },
    { label: '跟单员', value: followerNames(task.value) || '待选择' }
  ];
});

const planFacts = computed(() => {
  const current = task.value;
  if (!current) return [];
  const boms = current.current_boms || [];
  const confirmation = current.pmc_confirmation;
  return [
    { label: '计划开工', value: current.planned_start_date },
    { label: '计划完工', value: current.planned_end_date },
    { label: '优先级', value: priorityLabels[current.production_priority || 'NORMAL'] },
    { label: '生产批号', value: current.production_batch_number || current.source_delivery_batch_number },
    {
      label: '当前 BOM',
      value:
        boms.map(item => `${item.bom_number} V${item.version_number} ${item.status_display}`).join('\n') || '尚未建立'
    },
    ...(pmcApproval.value || confirmation
      ? [
          {
            label: 'PMC 确认',
            value: confirmation ? `已通过 ${formatDateTime(confirmation.confirmed_at)}` : '尚未确认'
          }
        ]
      : [])
  ];
});

const orderFacts = computed(() => {
  const current = task.value;
  if (!current) return [];
  return [
    { label: '来源订单', value: current.source_sales_order_number || '手动创建（未关联销售订单）' },
    { label: '下单日期', value: current.order_date },
    { label: '交货方式', value: deliveryMethodLabels[current.delivery_method || 'SINGLE'] },
    { label: '含税', value: current.includes_tax ? `含税 ${current.tax_rate ?? ''}%` : '不含税' },
    { label: '订单误差', value: `${Number(current.order_tolerance_percent || 0)}%` },
    { label: '返单', value: current.is_repeat_order ? '是' : '否' }
  ];
});

const requirementFacts = computed(() => {
  const current = task.value;
  if (!current) return [];
  return [
    { label: '生产说明', value: plainText(current.special_requirements_html) },
    { label: '产前样', value: current.preproduction_sample_required ? '需要产前确认样' : '不需要产前确认样' },
    { label: '其他要求', value: current.status_reason }
  ];
});

async function loadTask() {
  loading.value = true;
  loadError.value = '';
  try {
    apply(await fetchProductionTask(String(route.params.taskId || '')));
  } catch (cause) {
    loadError.value = apiErrorMessage(cause);
  } finally {
    loading.value = false;
  }
}

function openPmcDialog(mode: 'CONFIRM' | 'RETURN') {
  if (canConfirm.value) pmcDialog.value?.open(mode);
}

onMounted(async () => {
  await loadTask();
  // 从待办提醒进来时直接打开确认窗口
  await nextTick();
  if (route.query?.pmc === 'confirm') openPmcDialog('CONFIRM');
});
</script>

<template>
  <PageState :loading="loading" :error="loadError" error-title="生产任务单加载失败" @retry="loadTask">
    <section v-if="task" class="h-full flex-col gap-12px overflow-auto" aria-label="生产任务单详情">
      <DetailHeader
        :title="`生产任务单 ${task.task_number}`"
        :status="{ label: task.status_display, tone: taskStatusTone[task.status] }"
        :facts="headline"
      >
        <template #actions>
          <ElButton @click="router.push({ name: 'production-tasks' })">返回</ElButton>
          <ElButton v-if="canCancel" type="danger" plain :loading="actionLoading" @click="cancelTask">
            取消任务
          </ElButton>
          <ElButton v-if="canPause" :loading="actionLoading" @click="changeHoldState('pause')">暂停任务</ElButton>
          <ElButton v-if="canEdit" @click="router.push({ name: 'production-task-edit', params: { taskId: task.id } })">
            编辑
          </ElButton>
          <ElButton v-if="canResume" type="primary" :loading="actionLoading" @click="changeHoldState('resume')">
            恢复任务
          </ElButton>
          <ElButton v-if="canSubmit" type="primary" :loading="actionLoading" @click="submitTask">
            {{ pmcApproval ? '提交 PMC 确认' : '提交待检验' }}
          </ElButton>
          <template v-if="canConfirm">
            <ElButton @click="openPmcDialog('RETURN')">退回修改</ElButton>
            <ElButton type="primary" @click="openPmcDialog('CONFIRM')">PMC 确认通过</ElButton>
          </template>
          <ElButton v-if="canSchedule" type="primary" @click="scheduleVisible = true">计划排产</ElButton>
          <ElTooltip v-else-if="awaitingScheduleBoms" content="整张任务单的产品 BOM 全部确认后可以排产">
            <span><ElButton disabled>计划排产</ElButton></span>
          </ElTooltip>
          <ElButton v-if="canStart" type="primary" :loading="actionLoading" @click="startTask">开始生产</ElButton>
          <ElButton v-if="canFinish" type="primary" :loading="actionLoading" @click="finishTask">完成生产</ElButton>
        </template>
      </DetailHeader>

      <div class="border-1 border-line rounded-8px border-solid bg-surface px-16px py-12px">
        <ProgressSteps :status="task.status" :pmc-approval="pmcApproval" />
      </div>

      <PagePanel title="生产产品" :note="`${task.products.length} 项`" flush>
        <ProductTable
          :task="task"
          :empty-text="canEdit ? '暂无产品明细，可点页面顶部“编辑”补充。' : '暂无产品明细。'"
        />
      </PagePanel>

      <div class="task-facts">
        <PagePanel title="生产安排"><FactList :facts="planFacts" /></PagePanel>
        <PagePanel title="订单资料"><FactList :facts="orderFacts" /></PagePanel>
        <PagePanel title="生产要求"><FactList :facts="requirementFacts" /></PagePanel>
        <PagePanel title="操作记录">
          <ol v-if="task.audit_timeline?.length" class="flex-col gap-10px">
            <li v-for="event in task.audit_timeline" :key="event.id" class="flex gap-12px">
              <time class="w-116px shrink-0 text-secondary">{{ formatDateTime(event.occurred_at) }}</time>
              <div class="min-w-0 break-words">
                <strong class="font-500">{{ event.action_display }}</strong>
                <span class="ml-8px text-secondary">{{ event.actor_name || '系统' }}</span>
                <p v-if="event.reason" class="whitespace-pre-wrap text-secondary">{{ event.reason }}</p>
              </div>
            </li>
          </ol>
          <p v-else class="text-secondary">暂无操作记录</p>
        </PagePanel>
      </div>
    </section>

    <template v-if="task">
      <PmcDialog ref="pmcDialog" :task="task" :etag="etag" @decided="apply" />
      <ProductionTaskScheduleDialog v-model="scheduleVisible" :task="task" @saved="loadTask" />
    </template>
    <template #actions>
      <ElButton @click="router.push({ name: 'production-tasks' })">返回列表</ElButton>
    </template>
  </PageState>
</template>

<style scoped lang="scss">
.task-facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 12px;
  align-items: start;
}
</style>
