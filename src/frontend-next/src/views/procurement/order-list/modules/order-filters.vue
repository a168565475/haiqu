<script setup lang="ts">
import { computed } from 'vue';
import FilterField from '@/components/list/filter-field.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListSearch from '@/components/list/list-search.vue';
import type { PurchaseOrderChoice, PurchaseOrderFilterOptions } from '@/types/purchaseOrder';
import { returnStatusOptions } from '../order-display';
import type { OrderFilters } from '../order-query';

defineProps<{ options: PurchaseOrderFilterOptions; statusOptions: PurchaseOrderChoice[] }>();
const emit = defineEmits<{ search: []; reset: [] }>();
const filters = defineModel<OrderFilters>({ required: true });

const moreCount = computed(
  () => [filters.value.production_task_id, filters.value.created_after].filter(Boolean).length
);
</script>

<template>
  <ListFilters label="采购订单筛选" :more-count="moreCount" @search="emit('search')" @reset="emit('reset')">
    <ListSearch
      v-model="filters.q"
      label="搜索采购订单"
      placeholder="搜索采购单、来源单等"
      title="支持采购单、生产单、销售单、打样单、客户、供应商或物料名称"
      @search="emit('search')"
    />
    <ElSelect
      v-model="filters.supplier_id"
      filterable
      clearable
      placeholder="供应商：全部"
      aria-label="供应商筛选"
      @change="emit('search')"
    >
      <ElOption
        v-for="item in options.suppliers"
        :key="item.id"
        :label="`${item.supplier_number} · ${item.supplier_name}`"
        :value="item.id"
      />
    </ElSelect>
    <ElSelect
      v-model="filters.status"
      clearable
      placeholder="采购状态：全部"
      aria-label="采购状态筛选"
      @change="emit('search')"
    >
      <ElOption v-for="item in statusOptions" :key="item.value" :label="item.label" :value="item.value" />
    </ElSelect>
    <ElSelect
      v-model="filters.return_status"
      clearable
      placeholder="退货状态：全部"
      aria-label="退货状态筛选"
      @change="emit('search')"
    >
      <ElOption v-for="item in returnStatusOptions" :key="item.value" :label="item.label" :value="item.value" />
    </ElSelect>
    <template #more>
      <FilterField label="生产订单">
        <ElSelect
          v-model="filters.production_task_id"
          filterable
          clearable
          placeholder="全部生产订单"
          aria-label="生产订单筛选"
          @change="emit('search')"
        >
          <ElOption
            v-for="item in options.production_tasks"
            :key="item.id"
            :label="`${item.task_number} · ${item.order_number}`"
            :value="item.id"
          />
        </ElSelect>
      </FilterField>
      <FilterField label="创建日期起">
        <ElDatePicker
          v-model="filters.created_after"
          class="w-full!"
          type="date"
          value-format="YYYY-MM-DD"
          placeholder="创建日期起"
          aria-label="创建日期起"
          clearable
          @change="emit('search')"
        />
      </FilterField>
    </template>
    <template #moreFooter="{ close }"><ElButton @click="close">收起</ElButton></template>
  </ListFilters>
</template>
