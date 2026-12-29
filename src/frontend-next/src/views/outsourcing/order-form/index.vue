<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue';
import { Guide } from '@element-plus/icons-vue';
import { useGuideSwitch } from '@/components/guide/guide-start';
import DetailHeader from '@/components/page/detail-header.vue';
import { provideTubeOrderForm } from './form-context';
import ChangeDialogs from './modules/change-dialogs.vue';
import ConfirmDialog from './modules/confirm-dialog.vue';
import MaterialTable from './modules/material-table.vue';
import PlanFooter from './modules/plan-footer.vue';
import PlanTable from './modules/plan-table.vue';
import PlanToolbar from './modules/plan-toolbar.vue';
import PowderTable from './modules/powder-table.vue';
import SourceFields from './modules/source-fields.vue';
import { useTubeOrderForm } from './use-tube-order-form';

/** 点了引导才加载 */
const PlanGuide = defineAsyncComponent(() => import('./plan-guide.vue'));

/** 新建委外总单：喷塑、车缝、裁片丝印共用 */
const page = useTubeOrderForm();
provideTubeOrderForm(page);
const {
  entry,
  orderName,
  identityBlocked,
  storageError,
  storageReason,
  canCreate,
  error,
  pending,
  initialize,
  setPlanWorkspace,
  sourceLoading,
  combined,
  powderPlan,
  fabricPlan,
  printPieces,
  hasPartProducts,
  planWarnings,
  editorGroups,
  showPowderProducts,
  activeMaterial,
  materialRows
} = page;

/** 合并成一行的必须等全部读完才能填；分行填写时先读到的先填 */
const planLoading = computed(() => sourceLoading.value && (!combined.value || powderPlan.value || fabricPlan.value));
const linesVisible = computed(() => {
  const readable = !powderPlan.value || showPowderProducts.value || editorGroups.value.some(group => group.loadError);
  return readable && (combined.value || activeMaterial.value === 'tube');
});
/** 管材的没有引导 */
const { guiding, closeGuide } = useGuideSwitch(() => entry.cutting);
const partHint = computed(() => hasPartProducts.value && !printPieces.value && !entry.sewingEntry);
</script>

<template>
  <section class="h-full flex-col gap-12px overflow-auto" :aria-label="`新建${orderName}`">
    <DetailHeader class="flex-none" :title="`新建${orderName}`">
      <template v-if="entry.cutting && !guiding" #actions>
        <ElButton :icon="Guide" @click="guiding = true">教我填</ElButton>
      </template>
    </DetailHeader>
    <ElAlert
      v-if="identityBlocked"
      class="flex-none"
      title="身份尚未核验或已变化，已暂停本页操作。请核验身份后重新打开本页。"
      type="warning"
      :closable="false"
      show-icon
    />
    <ElAlert v-if="storageError" class="flex-none" :title="storageReason" type="warning" :closable="false" show-icon />
    <ElAlert
      v-if="!canCreate"
      class="flex-none"
      title="当前账号没有新建外发单权限。"
      type="warning"
      :closable="false"
      show-icon
    />
    <ElAlert
      v-if="error"
      class="flex-none"
      :title="error"
      :type="pending ? 'warning' : 'error'"
      :closable="false"
      show-icon
    >
      <ElButton v-if="!pending && !storageError" link type="primary" @click="initialize">重新加载</ElButton>
    </ElAlert>

    <SourceFields />

    <section
      :ref="setPlanWorkspace"
      v-loading="planLoading"
      class="plan-panel border-1 border-line rounded-8px border-solid bg-surface"
      aria-label="委外计划明细"
    >
      <PlanToolbar />
      <p v-if="partHint" class="flex-none px-16px pb-8px text-secondary">按部位填写目标，后续可分次发出、分次回货。</p>
      <p v-for="reason in planWarnings" :key="reason" class="plan-warning">{{ reason }}</p>
      <PowderTable v-if="powderPlan" />
      <div v-if="powderPlan" class="flex-none px-16px py-8px">
        <ElButton link type="primary" @click="showPowderProducts = !showPowderProducts">
          {{ showPowderProducts ? '收起各款明细' : '查看或调整各款分配' }}
        </ElButton>
      </div>
      <PlanTable v-show="linesVisible" />
      <MaterialTable v-if="!combined && materialRows.length" v-show="activeMaterial === 'hardware'" />
    </section>

    <PlanFooter />
    <ChangeDialogs />
    <ConfirmDialog />
    <PlanGuide v-if="guiding" @close="closeGuide" />
  </section>
</template>

<style scoped lang="scss">
.plan-panel {
  display: flex;
  min-width: 0;
  min-height: 280px;
  flex: 1 1 280px;
  flex-direction: column;
  overflow: auto;
}

.plan-warning {
  flex: none;
  margin: 0 16px 8px;
  padding: 8px 12px;
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-warning);
  background: var(--erp-color-warning-soft);
}
</style>
