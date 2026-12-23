<script setup lang="ts">
import { computed, onMounted } from 'vue';
import FilterField from '@/components/list/filter-field.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListSearch from '@/components/list/list-search.vue';
import type { ProductionTaskAdvancedFilterOptions } from '@/types/productionTask';
import { clearMoreFilters, moreFilterCount } from '../task-query';
import type { TaskFilters } from '../task-query';
import { statusOptions } from '../task-status';
import { useAdvancedOptions, useSalespeople } from '../use-task-options';

const props = defineProps<{ pmcApproval: boolean }>();
const emit = defineEmits<{ search: []; reset: [] }>();
const filters = defineModel<TaskFilters>({ required: true });

const salespeople = useSalespeople();
const advanced = useAdvancedOptions();
const statuses = computed(() => statusOptions(props.pmcApproval));

function productLabel(product: ProductionTaskAdvancedFilterOptions['products'][number]) {
  return [product.product_name, product.item_number, product.specification, product.product_code]
    .filter(Boolean)
    .join(' · ');
}

const productGroups = computed(() => [
  { label: '产品管理', source: 'catalog', items: advanced.options.value?.product_catalogs ?? [] },
  { label: '历史产品', source: 'legacy', items: advanced.options.value?.products ?? [] }
]);

function applyMore(close: () => void) {
  close();
  emit('search');
}

onMounted(salespeople.load);
</script>

<template>
  <ListFilters
    label="生产任务单筛选"
    :more-count="moreFilterCount(filters)"
    @search="emit('search')"
    @reset="emit('reset')"
    @open-more="advanced.load"
  >
    <ListSearch
      v-model="filters.search"
      label="搜索生产任务单"
      placeholder="任务 / 订单 / 客户 / 产品"
      @search="emit('search')"
    />
    <ElSelect
      v-model="filters.status"
      aria-label="状态筛选"
      placeholder="状态：全部"
      clearable
      @change="emit('search')"
    >
      <ElOption v-for="item in statuses" :key="item.value" :label="`状态：${item.label}`" :value="item.value" />
    </ElSelect>
    <ElSelect
      v-model="filters.salesperson_id"
      aria-label="业务员筛选"
      placeholder="业务员：全部"
      clearable
      :loading="salespeople.loading.value"
      :disabled="!salespeople.options.value"
      @change="emit('search')"
    >
      <ElOption
        v-for="item in salespeople.options.value?.salespeople"
        :key="item.id"
        :label="item.display_name"
        :value="item.id"
      />
    </ElSelect>
    <ElSelect v-model="filters.due_soon" aria-label="交期筛选" @change="emit('search')">
      <ElOption label="交期：全部" :value="false" />
      <ElOption label="交期：近 30 天" :value="true" />
    </ElSelect>
    <ElButton
      v-if="salespeople.error.value"
      type="danger"
      link
      :title="salespeople.error.value"
      @click="salespeople.load"
    >
      业务员选项加载失败，重试
    </ElButton>

    <template #more>
      <ElAlert
        v-if="advanced.error.value"
        class="col-span-2"
        type="warning"
        :closable="false"
        :title="`更多筛选选项加载失败：${advanced.error.value}`"
      >
        <ElButton size="small" @click="advanced.load">重试更多筛选选项</ElButton>
      </ElAlert>
      <FilterField label="合同编号">
        <ElInput v-model="filters.contract_number" clearable placeholder="输入合同编号" />
      </FilterField>
      <FilterField label="产品">
        <ElSelect
          v-model="filters.product"
          filterable
          clearable
          placeholder="全部产品"
          :loading="advanced.loading.value"
          :disabled="!advanced.options.value"
        >
          <ElOptionGroup v-for="group in productGroups" :key="group.source" :label="group.label">
            <ElOption
              v-for="item in group.items"
              :key="item.id"
              :label="productLabel(item)"
              :value="`${group.source}:${item.id}`"
            />
          </ElOptionGroup>
        </ElSelect>
      </FilterField>
      <FilterField label="业务员">
        <ElSelect
          v-model="filters.salesperson_id"
          filterable
          clearable
          placeholder="全部业务员"
          :disabled="!salespeople.options.value"
        >
          <ElOption
            v-for="item in salespeople.options.value?.salespeople"
            :key="item.id"
            :label="item.display_name"
            :value="item.id"
          />
        </ElSelect>
      </FilterField>
      <FilterField label="跟单员">
        <ElSelect
          v-model="filters.follower_id"
          filterable
          clearable
          placeholder="全部跟单员"
          :loading="advanced.loading.value"
          :disabled="!advanced.options.value"
        >
          <ElOption
            v-for="item in advanced.options.value?.employees"
            :key="item.id"
            :label="item.display_name"
            :value="item.id"
          />
        </ElSelect>
      </FilterField>
      <FilterField label="订单来源">
        <ElSelect v-model="filters.order_source" clearable placeholder="全部来源" :disabled="!advanced.options.value">
          <ElOption
            v-for="item in advanced.options.value?.order_sources"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
      </FilterField>
      <FilterField label="交货方式">
        <ElSelect
          v-model="filters.delivery_method"
          clearable
          placeholder="全部方式"
          :disabled="!advanced.options.value"
        >
          <ElOption
            v-for="item in advanced.options.value?.delivery_methods"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
      </FilterField>
      <FilterField label="交期范围">
        <ElDatePicker
          :model-value="filters.delivery"
          class="w-full!"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          @update:model-value="filters.delivery = $event ?? []"
        />
      </FilterField>
      <FilterField label="数量校验">
        <ElCheckbox v-model="filters.quantity_pending">仅看数量待确认</ElCheckbox>
      </FilterField>
    </template>
    <template #moreFooter="{ close }">
      <ElButton @click="clearMoreFilters(filters)">重置</ElButton>
      <ElButton type="primary" @click="applyMore(close)">查询</ElButton>
    </template>
  </ListFilters>
</template>
