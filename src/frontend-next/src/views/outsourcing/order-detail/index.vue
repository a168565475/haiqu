<script setup lang="ts">
import DetailHeader from '@/components/page/detail-header.vue';
import PagePanel from '@/components/page/page-panel.vue';
import OutsourcingPrintDialog from '@/components/outsourcing/OutsourcingPrintDialog.vue';
import SewingGroupPlanDetail from '@/components/outsourcing/SewingGroupPlanDetail.vue';
import TubeOutsourcingPlanDetail from '@/components/outsourcing/TubeOutsourcingPlanDetail.vue';
import { provideOrderDetail } from './detail-context';
import BatchFacts from './modules/batch-facts.vue';
import BatchLines from './modules/batch-lines.vue';
import BatchMaterials from './modules/batch-materials.vue';
import CancelDialog from './modules/cancel-dialog.vue';
import OrderContent from './modules/order-content.vue';
import { useOrderDetail } from './use-order-detail';

/** 委外单详情：喷塑、车缝、裁片丝印共用；跟单打开丝印单时带 printTracking，只读 */
const props = defineProps<{ printTracking?: boolean }>();
const page = useOrderDetail(props.printTracking);
provideOrderDetail(page);
const {
  warehouse,
  entryAction,
  detail,
  loading,
  saving,
  readError,
  readStatus,
  storageError,
  storageReason,
  pending,
  identityBlocked,
  printPreview,
  showDetails,
  canOpenList,
  canPrintSpray,
  locked,
  pageTitle,
  status,
  headerFacts,
  loadDetail,
  openCancel,
  recoverPending,
  back
} = page;
</script>

<template>
  <section class="h-full flex-col gap-12px overflow-auto" :aria-label="pageTitle">
    <DetailHeader class="flex-none" :title="pageTitle" :status="status" :facts="headerFacts">
      <template #actions>
        <ElButton v-if="canPrintSpray" aria-label="打印喷塑计划" @click="printPreview = true">打印喷塑计划</ElButton>
        <ElButton :disabled="saving" @click="back">{{ canOpenList ? '返回列表' : '返回排产' }}</ElButton>
      </template>
    </DetailHeader>
    <ElAlert
      v-if="pending"
      class="flex-none"
      title="取消结果尚未确认，请核对原请求结果，避免重复取消。"
      type="warning"
      :closable="false"
      show-icon
    >
      <ElButton type="primary" :loading="saving" :disabled="storageError" @click="recoverPending(true)">
        核对本次提交
      </ElButton>
    </ElAlert>
    <ElAlert
      v-if="identityBlocked"
      class="flex-none"
      title="身份尚未核验或已变化，已暂停本页操作。请核验身份后重新打开本页。"
      type="warning"
      :closable="false"
      show-icon
    />
    <ElAlert v-if="storageError" class="flex-none" :title="storageReason" type="warning" :closable="false" show-icon />

    <OrderContent v-if="showDetails && detail">
      <SewingGroupPlanDetail
        v-if="detail.is_plan && detail.sewing_group_id"
        :order="detail"
        :warehouse="warehouse"
        :read-only="printTracking"
        :blocked="locked"
        :entry-action="entryAction"
        @updated="detail = $event"
        @refresh="loadDetail"
        @cancel="openCancel"
      />
      <TubeOutsourcingPlanDetail
        v-else-if="detail.is_plan"
        :order="detail"
        :warehouse="warehouse"
        :read-only="printTracking"
        :blocked="locked"
        :entry-action="entryAction"
        @updated="detail = $event"
        @refresh="loadDetail"
        @cancel="openCancel"
      />
      <template v-else>
        <BatchFacts />
        <BatchLines />
        <BatchMaterials />
        <PagePanel class="flex-none" title="原单备注">
          <p class="whitespace-pre-wrap break-words">{{ detail.remark || '—' }}</p>
        </PagePanel>
      </template>
    </OrderContent>
    <div v-else class="flex-1 border-1 border-line rounded-8px border-solid bg-surface p-16px">
      <ElSkeleton v-if="loading" :rows="9" animated />
      <ElEmpty v-else :description="readError || '此外发单暂无可查看的详情'">
        <ElButton v-if="![401, 403, 404].includes(readStatus || 0) && !pending && !storageError" @click="loadDetail">
          重新加载
        </ElButton>
      </ElEmpty>
    </div>

    <OutsourcingPrintDialog
      v-if="printPreview && canPrintSpray && detail"
      :record="{ id: detail.id, record_type: 'TUBE' }"
      kind="spray"
      preview-only
      @close="printPreview = false"
    />
    <CancelDialog />
  </section>
</template>
