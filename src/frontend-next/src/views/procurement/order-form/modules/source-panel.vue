<script setup lang="ts">
import { useTemplateRef } from 'vue';
import type { SelectInstance } from 'element-plus';
import { useGuidedFields } from '@/hooks/use-guided-start';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { useOrderFormContext } from '../form-context';

/** 第一步：选打样单 */
const { selectedSampleId, selectedSample, availableSamples, optionsLoading, loadError, selectSample, refreshOptions } =
  useOrderFormContext();

const sourceSelect = useTemplateRef<SelectInstance>('sourceSelect');
useGuidedFields(
  [{ select: () => sourceSelect.value, filled: () => Boolean(selectedSampleId.value) }],
  () => !optionsLoading.value && !loadError.value
);
</script>

<template>
  <PagePanel title="打样单" class="flex-none">
    <div class="flex flex-wrap gap-8px">
      <ElSelect
        ref="sourceSelect"
        :model-value="selectedSampleId"
        class="source-select"
        filterable
        clearable
        :loading="optionsLoading"
        placeholder="搜索打样单号"
        no-data-text="没有要采购的打样单"
        data-testid="sample-select"
        popper-class="order-form-source-popper"
        aria-label="选择打样单"
        @change="selectSample($event || '')"
      >
        <template #header>
          <div class="source-row text-12px text-secondary">
            <span>打样单号</span>
            <span>客户</span>
            <span>要买的料</span>
            <span>交期</span>
          </div>
        </template>
        <ElOption
          v-for="sample in availableSamples"
          :key="sample.id"
          :label="[sample.source_number, sample.customer_name].filter(Boolean).join(' · ')"
          :value="sample.id"
        >
          <div class="source-row">
            <strong class="truncate font-500">{{ sample.source_number }}</strong>
            <span class="truncate" :title="sample.customer_name">{{ sample.customer_name || '—' }}</span>
            <span>{{ sample.demand_count || 0 }} 项</span>
            <span>{{ sample.delivery_date || '—' }}</span>
          </div>
        </ElOption>
      </ElSelect>
      <ElButton @click="refreshOptions">刷新</ElButton>
    </div>
    <FactList
      v-if="selectedSample"
      class="source-facts"
      data-testid="selected-sample-summary"
      :label-width="56"
      :facts="[
        { label: '客户', value: selectedSample.customer_name },
        { label: '交期', value: selectedSample.delivery_date },
        { label: '要买的料', value: `${selectedSample.demand_count ?? 0} 项` }
      ]"
    />
  </PagePanel>
</template>

<style scoped lang="scss">
.source-select {
  width: 480px;
}

.source-facts {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  margin-top: 12px;
}

.source-row {
  display: grid;
  grid-template-columns: 160px minmax(0, 1fr) 72px 92px;
  align-items: center;
  gap: 12px;
}

:global(.order-form-source-popper) {
  width: min(640px, calc(100vw - 48px));

  // 表头和下面各行左右对齐
  .el-select-dropdown__header {
    padding: 8px 20px;
  }

  .el-select-dropdown__item {
    padding: 0 20px;
  }
}
</style>
