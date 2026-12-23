<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { createClientUuid } from '@/utils/clientUuid';
import { formatDateTime } from '@/utils/format';
import DetailHeader from '@/components/page/detail-header.vue';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import { groupStatusTag } from '../order-list/group-display';
import { groupProductRows, purchaseGroupBatchCount } from '../purchaseGroupDisplay';
import BatchTable from './modules/batch-table.vue';
import CompletionDialog from './modules/completion-dialog.vue';
import ProgressTable from './modules/progress-table.vue';
import { useGroupDetail } from './use-group-detail';
import { useUnfinishedDraft } from './use-unfinished-draft';

const router = useRouter();
const {
  packaging,
  canView,
  canAdd,
  canComplete,
  canDelete,
  group,
  groupEtag,
  loading,
  errorMessage,
  load,
  returnToList,
  completionVisible,
  completionLoading,
  completionSubmitting,
  completionRemark,
  completionError,
  completionSuccess,
  completionBlockedReason,
  completionRemarkTooLong,
  completing,
  openCompletion,
  closeCompletion,
  submitCompletion,
  deleting,
  deletionError,
  deletionBlockedReason,
  removeGroup
} = useGroupDetail();
const { unfinishedSession, refreshUnfinishedSession } = useUnfinishedDraft(group, packaging);

const returnLabel = computed(() => (packaging.value ? '返回包材采购' : '返回采购需求列表'));
const products = computed(() => (group.value ? groupProductRows(group.value) : []));
const batchCount = computed(() => (group.value ? purchaseGroupBatchCount(group.value) : 0));
/** 没有材料或来源对不上时不能开新批次 */
const addDisabled = computed(
  () => !group.value?.progress.line_count || group.value.progress.status === 'UNKNOWN' || deleting.value
);

const headline = computed(() => {
  const current = group.value;
  if (!current) return [];
  const { progress } = current;
  return [
    { label: '生产任务单', value: current.production_task_number_snapshot || '—' },
    { label: '销售订单', value: current.sales_order_number_snapshot || '—' },
    { label: '客户', value: current.customer_name_snapshot || '—' },
    { label: '订单交期', value: current.order_delivery_date || '—' },
    { label: '采购批次', value: `${batchCount.value} 批` },
    { label: '材料达标', value: `${progress.satisfied_line_count}/${progress.line_count} 项` }
  ];
});
const completionFacts = computed(() => [
  { label: '完成人', value: group.value?.manual_completed_by_name },
  { label: '完成时间', value: formatDateTime(group.value?.manual_completed_at) },
  { label: '备注', value: group.value?.manual_completion_remark }
]);

function startBatch(groupId: string, sessionId?: string) {
  if (packaging.value) {
    router.push({ name: 'packaging-purchase-batch', query: { group_ids: [groupId] } });
    return;
  }
  const query = sessionId ? { batch_session_id: sessionId } : undefined;
  router.push({ name: 'purchase-batch-create', params: { groupId }, query });
}

function openCombinedGroup(id: string) {
  router.push({ name: packaging.value ? 'packaging-purchase-detail' : 'purchase-group-detail', params: { id } });
}
</script>

<template>
  <div v-if="!canView" class="h-full flex-col-center gap-12px">
    <h1 class="text-15px font-600">当前账号无权查看采购需求。</h1>
    <ElButton @click="returnToList">{{ returnLabel }}</ElButton>
  </div>
  <PageState v-else :loading="loading" :error="errorMessage" error-title="采购需求加载失败" @retry="load">
    <section v-if="group" class="h-full flex-col gap-12px overflow-auto" data-testid="purchase-group-detail">
      <DetailHeader :title="`采购需求 ${group.group_number}`" :status="groupStatusTag(group)" :facts="headline">
        <template #actions>
          <ElButton @click="returnToList">{{ returnLabel }}</ElButton>
          <ElButton :disabled="completionLoading || completionSubmitting || deleting" @click="load">刷新进度</ElButton>
          <ElTooltip v-if="canDelete" :content="deletionBlockedReason" :disabled="!deletionBlockedReason">
            <span>
              <ElButton
                data-testid="purchase-group-delete"
                type="danger"
                plain
                :loading="deleting"
                :disabled="Boolean(deletionBlockedReason) || completing()"
                @click="removeGroup"
              >
                删除采购需求
              </ElButton>
            </span>
          </ElTooltip>
          <ElTooltip
            v-if="group.completion && canComplete"
            :content="completionBlockedReason"
            :disabled="!completionBlockedReason"
          >
            <span>
              <ElButton
                data-testid="purchase-group-complete"
                :loading="completionLoading"
                :disabled="Boolean(completionBlockedReason) || completionSubmitting || deleting"
                @click="openCompletion"
              >
                完成采购
              </ElButton>
            </span>
          </ElTooltip>
          <ElButton
            v-if="group.combined_into_group_id"
            data-testid="open-combined-group"
            type="primary"
            @click="openCombinedGroup(group.combined_into_group_id)"
          >
            打开合并采购需求
          </ElButton>
          <template v-else-if="canAdd">
            <ElButton
              v-if="unfinishedSession"
              :disabled="addDisabled"
              @click="startBatch(group.id, createClientUuid())"
            >
              另开新批次
            </ElButton>
            <ElButton
              data-testid="purchase-group-add-batch"
              type="primary"
              :disabled="addDisabled"
              @click="startBatch(group.id, refreshUnfinishedSession())"
            >
              {{ unfinishedSession ? '继续填写采购批次' : '新增采购批次' }}
            </ElButton>
          </template>
        </template>
      </DetailHeader>

      <ElAlert
        v-if="completionError && !completionVisible"
        class="shrink-0"
        :title="completionError"
        type="error"
        :closable="false"
      />
      <ElAlert v-if="completionSuccess" class="shrink-0" :title="completionSuccess" type="success" :closable="false" />
      <ElAlert
        v-if="deletionError"
        class="shrink-0"
        data-testid="purchase-group-delete-error"
        :title="deletionError"
        type="error"
        :closable="false"
      />
      <ElAlert
        v-if="group.progress.status === 'UNKNOWN'"
        class="shrink-0"
        title="历史来源或数量存在缺口，进度待核对，暂不能追加批次。"
        type="warning"
        :closable="false"
      />

      <PagePanel title="产品" flush>
        <ElTable :data="products" data-testid="product-table" empty-text="来源待核对">
          <ElTableColumn prop="name" label="产品" min-width="180" />
          <ElTableColumn prop="specification" label="规格" min-width="160" />
          <ElTableColumn prop="color" label="颜色" min-width="180" />
          <ElTableColumn prop="material" label="材质" min-width="140" />
          <ElTableColumn prop="quantity" label="订单量" min-width="120" align="right" />
        </ElTable>
      </PagePanel>

      <PagePanel title="材料采购进度" :note="`${group.progress.line_count} 项`" flush>
        <ProgressTable :progress="group.progress" />
      </PagePanel>

      <PagePanel title="采购批次" :note="`${batchCount} 批`" flush>
        <BatchTable
          :batches="group.batches"
          :packaging="packaging"
          :can-add="canAdd"
          @resume="startBatch(group.id, $event)"
        />
      </PagePanel>

      <PagePanel v-if="group.manual_completed_at" title="完成记录">
        <FactList :facts="completionFacts" />
      </PagePanel>
    </section>

    <CompletionDialog
      v-model:remark="completionRemark"
      :visible="completionVisible"
      :group-number="group?.group_number"
      :error="completionError || completionBlockedReason"
      :submitting="completionSubmitting"
      :submittable="canComplete && !completionBlockedReason && Boolean(groupEtag)"
      :remark-too-long="completionRemarkTooLong"
      @close="closeCompletion"
      @submit="submitCompletion"
    />
    <template #actions>
      <ElButton @click="returnToList">{{ returnLabel }}</ElButton>
    </template>
  </PageState>
</template>
