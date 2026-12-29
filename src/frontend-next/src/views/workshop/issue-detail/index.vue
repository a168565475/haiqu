<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref } from 'vue';
import { Guide } from '@element-plus/icons-vue';
import { formatDateTime } from '@/utils/format';
import { isRawIssuePipe, issueLineQuantityText } from '@/utils/materialIssueQuantities';
import DetailHeader from '@/components/page/detail-header.vue';
import { useGuideSwitch } from '@/components/guide/guide-start';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import { statusTag } from '../issue-list/issue-row';
import MaterialIssueConfirmation from '../material-issues/MaterialIssueConfirmation.vue';
import { isSewingIssue, isTaskIssue, stockDeductions, usesRoots } from './issue-lines';
import { semiNote } from './issue-texts';
import DeductionsTable from './modules/deductions-table.vue';
import IssueFacts from './modules/issue-facts.vue';
import RawLinesTable from './modules/raw-lines-table.vue';
import ReturnDialog from './modules/return-dialog.vue';
import SemiLinesTable from './modules/semi-lines-table.vue';
import { useIssueDetail } from './use-issue-detail';

/** 点了引导才加载 */
const ReviewGuide = defineAsyncComponent(() => import('./review-guide.vue'));

const issueDetail = useIssueDetail();
const {
  issue,
  loading,
  loadError,
  acting,
  returnVisible,
  returnReason,
  confirmVisible,
  previewError,
  previewReady,
  canReview,
  canEdit,
  canOpenMetalProcessing,
  conflictLine,
  confirmationRows,
  backText,
  load,
  openConfirmation,
  confirmIssue,
  submitReturn,
  back,
  edit,
  openRoot,
  openMetalProcessing
} = issueDetail;
const FixGuide = defineAsyncComponent(() => import('./fix-guide.vue'));
const { guiding, closeGuide } = useGuideSwitch(() => true);
/** 车间来改自己的领料单，不是仓库来发料 */
const fixing = ref(guiding.value && window.history.state?.purpose === 'fix');

const rawLines = computed(() => issue.value?.lines.filter(line => line.line_type === 'RAW') || []);
const semiLines = computed(() => issue.value?.lines.filter(line => line.line_type === 'SEMI') || []);
const isIssued = computed(() => issue.value?.status === 'ISSUED');
const isReturned = computed(() => issue.value?.status === 'RETURNED');
const taskIssue = computed(() => Boolean(issue.value && isTaskIssue(issue.value)));
const pipeInRoots = computed(() => Boolean(issue.value && usesRoots(issue.value)));
const deductions = computed(() => (issue.value && isIssued.value ? stockDeductions(issue.value) : []));

const headline = computed(() => {
  const current = issue.value;
  if (!current) return [];
  const actual = isIssued.value && !current.is_warehouse_direct;
  return [
    { label: '生产任务单号', value: current.production_task?.task_number || '—' },
    { label: '领料车间', value: current.workshop?.name || '—' },
    { label: '领料人', value: current.recipient?.name || '—' },
    {
      label: isIssued.value ? '实际领料时间' : '领料时间',
      value: formatDateTime(actual ? current.issued_at : current.issue_at)
    },
    { label: '材料项', value: `${current.line_count} 项` },
    ...(current.is_warehouse_direct ? [{ label: '发起来源', value: '仓库发起' }] : [])
  ];
});

const rawTitle = computed(() => {
  if (issue.value?.issue_scope === 'TASK_PACKAGING') return '整单包材领料明细';
  return issue.value && isSewingIssue(issue.value) ? '辅料领料明细' : '原材料领料明细';
});
const semiTitle = computed(() => {
  if (issue.value?.assembly_products) return '各款用量';
  if (issue.value && isSewingIssue(issue.value)) return '裁片领料明细';
  return taskIssue.value ? '半成品领料明细' : '外发回库半成品领料';
});

const returnEvent = computed(() => issue.value?.audit_events?.filter(item => item.action === 'RETURNED').at(-1));

/** 待审核时第一条库存不够的明细，说明还差在哪里 */
const conflict = computed(() => {
  const line = conflictLine.value;
  if (!line || issue.value?.status !== 'PENDING_REVIEW') return null;
  const packaging = line.section_code === 'PACKAGING';
  const amount = (value: string | null) => issueLineQuantityText(value, line, pipeInRoots.value, true);
  return {
    title: `无法出库：${line.material_name}${packaging ? '超过包材可领上限' : '可用库存不足'}。`,
    text: `本次申请 ${amount(line.requested_quantity)}，${
      packaging ? '按整单剩余需求和库存' : '扣除其他占用后'
    }可领 ${amount(line.max_issue_quantity)}。整张领料单尚未扣库存。`
  };
});

/** 引导里说明为什么发不了 */
const shortage = computed(() => {
  if (issue.value?.stock_quantities_unavailable) return '这张单的库存对不上，要先核对库存。';
  return conflict.value ? `${conflict.value.title}${conflict.value.text}` : '';
});

onMounted(load);
</script>

<template>
  <PageState :loading="loading" :error="issue ? '' : loadError" error-title="领料单加载失败" @retry="load">
    <section
      v-if="issue"
      class="issue-page h-full flex-col gap-12px"
      aria-label="领料单详情"
      data-testid="material-issue-detail"
    >
      <DetailHeader
        class="shrink-0"
        :title="`领料单 ${issue.issue_number}`"
        :status="statusTag(issue)"
        :facts="headline"
      >
        <template #actions>
          <ElButton @click="back">{{ backText }}</ElButton>
          <ElButton v-if="issue.assembly_root_id" @click="openRoot">查看整单领料记录</ElButton>
          <ElButton
            v-if="canOpenMetalProcessing"
            data-testid="issue-metal-processing-entry"
            @click="openMetalProcessing"
          >
            金工完成登记
          </ElButton>
          <ElButton
            v-if="canEdit && (isReturned || issue.status === 'DRAFT')"
            type="primary"
            data-testid="edit-issue"
            @click="edit(fixing && guiding)"
          >
            修改领料单
          </ElButton>
          <template v-if="canReview && issue.status === 'PENDING_REVIEW'">
            <ElButton v-if="!guiding" :icon="Guide" @click="guiding = true">教我发料</ElButton>
            <ElButton :disabled="acting" data-testid="return-issue" @click="returnVisible = true">退回修改</ElButton>
            <ElButton
              type="primary"
              data-testid="approve-issue"
              :loading="acting"
              :disabled="Boolean(conflictLine) || issue.stock_quantities_unavailable"
              @click="openConfirmation"
            >
              审核通过并出库
            </ElButton>
          </template>
        </template>
      </DetailHeader>

      <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto">
        <ElAlert v-if="loadError" class="shrink-0" :title="loadError" type="error" show-icon :closable="false">
          <ElButton link type="primary" @click="load">重新加载</ElButton>
        </ElAlert>
        <ElAlert
          v-if="issue.stock_quantities_unavailable"
          class="shrink-0"
          title="该单保存的库存标识与当前规则不一致，已显示原申请明细。请核对库存后再出库。"
          type="warning"
          show-icon
          :closable="false"
        />
        <ElAlert
          v-if="isReturned"
          class="return-banner shrink-0"
          :title="`退回原因：${returnEvent?.reason || '请修改后重新提交。'}`"
          type="error"
          show-icon
          :closable="false"
        >
          退回人 {{ returnEvent?.actor.name || '—' }} · 退回时间 {{ formatDateTime(returnEvent?.created_at) }}
        </ElAlert>
        <ElAlert
          v-else-if="conflict"
          class="error-banner shrink-0"
          :title="conflict.title"
          type="error"
          show-icon
          :closable="false"
        >
          {{ conflict.text }}
          <ElButton link type="primary" @click="load">刷新库存</ElButton>
        </ElAlert>

        <PagePanel title="领料资料"><IssueFacts :issue="issue" /></PagePanel>

        <PagePanel v-if="issue.assembly_tubes" class="detail-table" title="装配管材领料" flush>
          <ElTable :data="issue.assembly_tubes" row-key="stock_item_id">
            <ElTableColumn prop="name" label="管件" min-width="140" />
            <ElTableColumn prop="specification" label="规格" min-width="200" />
            <ElTableColumn prop="color" label="喷塑色" min-width="110" />
            <ElTableColumn prop="requested_quantity" label="本批申请（支）" width="128" align="right" />
            <ElTableColumn v-if="isIssued" prop="issued_quantity" label="实际出库（支）" width="128" align="right" />
            <ElTableColumn v-if="isIssued" prop="returned_quantity" label="已退（支）" width="104" align="right" />
          </ElTable>
        </PagePanel>

        <PagePanel
          v-if="!issue.assembly_products && (!taskIssue || rawLines.length)"
          class="detail-table"
          :title="rawTitle"
          :note="`${rawLines.length} 项`"
          flush
        >
          <RawLinesTable :issue="issue" :lines="rawLines" />
        </PagePanel>

        <PagePanel
          v-if="semiLines.length"
          class="detail-table"
          :title="semiTitle"
          :note="`${semiLines.length} 项`"
          flush
        >
          <SemiLinesTable :issue="issue" :lines="semiLines" />
          <p class="px-16px py-8px text-secondary">{{ semiNote(issue) }}</p>
        </PagePanel>

        <PagePanel
          v-if="deductions.length"
          class="detail-table"
          title="实际扣库明细"
          flush
          data-testid="public-stock-deductions"
        >
          <DeductionsTable :rows="deductions" :show-pipe-length="pipeInRoots && rawLines.some(isRawIssuePipe)" />
        </PagePanel>

        <PagePanel v-if="isIssued || isReturned" title="审核记录">
          <ol class="flex-col gap-10px">
            <li v-for="event in issue.audit_events" :key="event.id" class="flex gap-12px">
              <time class="w-116px shrink-0 text-secondary">{{ formatDateTime(event.created_at) }}</time>
              <strong class="font-500">{{ event.action_display }}</strong>
              <span class="text-secondary">{{ event.actor.name }}</span>
            </li>
          </ol>
        </PagePanel>
      </div>

      <MaterialIssueConfirmation
        v-model="confirmVisible"
        :rows="confirmationRows"
        :assembly-tubes="issue.assembly_tubes"
        :pipe-in-roots="pipeInRoots"
        :task-issue="taskIssue"
        :acting="acting"
        :preview-error="previewError"
        :preview-ready="previewReady"
        @refresh="openConfirmation"
        @confirm="confirmIssue"
      />
      <ReturnDialog
        v-model="returnVisible"
        v-model:reason="returnReason"
        :task-number="issue.production_task?.task_number"
        :issue-number="issue.issue_number"
        :acting="acting"
        @submit="submitReturn"
      />
      <FixGuide
        v-if="guiding && fixing"
        :issue="issue"
        :can-edit="canEdit"
        :reason="returnEvent?.reason"
        :loading="loading"
        @close="closeGuide"
      />
      <ReviewGuide v-else-if="guiding" :detail="issueDetail" :shortage="shortage" @close="closeGuide" />
    </section>
    <template #actions>
      <ElButton @click="back">{{ backText }}</ElButton>
    </template>
  </PageState>
</template>

<style lang="scss">
@use '../issue-form/issue-dialog';
</style>
