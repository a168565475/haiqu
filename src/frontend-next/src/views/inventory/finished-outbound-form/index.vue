<script setup lang="ts">
import { defineAsyncComponent, nextTick, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Guide } from '@element-plus/icons-vue';
import { useGuideSwitch } from '@/components/guide/guide-start';
import FormActions from '@/components/page/form-actions.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import BatchTable from './modules/batch-table.vue';
import ShipmentFields from './modules/shipment-fields.vue';
import { useOutboundForm } from './use-outbound-form';

/** 点了引导才加载 */
const OutboundGuide = defineAsyncComponent(() => import('./outbound-guide.vue'));

const router = useRouter();
const { guiding, closeGuide } = useGuideSwitch(() => true);
const batchTable = ref<InstanceType<typeof BatchTable>>();

const state = useOutboundForm(async () => {
  await nextTick();
  batchTable.value?.focusFirst();
});
const {
  rows,
  loading,
  submitting,
  submitted,
  locked,
  errorMessage,
  submitError,
  selectedRows,
  hasError,
  load,
  submit
} = state;

const backToStock = () => router.push({ name: 'finished-goods-inventory', query: { tab: 'stock' } });
onMounted(load);
</script>

<template>
  <PageState :loading="loading" :error="errorMessage" error-title="可出库批次加载失败" @retry="load">
    <template #actions><ElButton @click="backToStock">返回成品汇总</ElButton></template>
    <section class="h-full flex-col" aria-label="新建成品出库" data-testid="finished-outbound-form">
      <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
        <header class="flex-y-center shrink-0 gap-12px">
          <h1 class="text-20px font-600 leading-28px">新建成品出库</h1>
          <ElButton v-if="!guiding" :icon="Guide" @click="guiding = true">教我填</ElButton>
          <ElButton class="ml-auto" @click="backToStock">返回成品汇总</ElButton>
        </header>
        <PagePanel class="shrink-0" title="出库明细" :note="`已选择 ${selectedRows.length} 条，没填数量的不出库`" flush>
          <BatchTable ref="batchTable" :rows="rows" :loading="loading" :locked="locked" />
        </PagePanel>
        <PagePanel class="shrink-0" title="出货信息">
          <ShipmentFields :state="state" />
        </PagePanel>
      </div>
      <ElAlert
        v-if="submitError"
        class="shrink-0"
        :title="submitError"
        type="error"
        show-icon
        @close="submitError = ''"
      />
      <FormActions
        class="shrink-0"
        submit-text="生成出货单"
        :submitting="submitting"
        :disabled="loading || submitted || hasError || !selectedRows.length"
        @submit="submit"
        @cancel="router.back()"
      >
        <span class="mr-auto text-secondary">提交后生成出货单，并扣减对应入库批次的库存。</span>
      </FormActions>
      <OutboundGuide v-if="guiding" :form="state" @close="closeGuide" />
    </section>
  </PageState>
</template>
