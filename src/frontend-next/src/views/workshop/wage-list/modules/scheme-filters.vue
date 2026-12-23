<script setup lang="ts">
import ListFilters from '@/components/list/list-filters.vue';
import ListSearch from '@/components/list/list-search.vue';
import { wageStatusOptions } from '../scheme-display';
import type { SchemeFilters } from '../scheme-query';

/** 条件全部排在一行；下拉和日期选完立即查询 */
defineProps<{ workshops: Array<{ id: string; name: string }>; workshopsLoading: boolean }>();
const filters = defineModel<SchemeFilters>({ required: true });
const emit = defineEmits<{ search: []; reset: [] }>();
</script>

<template>
  <ListFilters label="工价方案筛选" @search="emit('search')" @reset="emit('reset')">
    <ListSearch
      v-model="filters.search"
      class="w-224px!"
      label="搜索方案号、订单号或产品"
      placeholder="搜索方案号、订单号或产品"
      @search="emit('search')"
    />
    <ElSelect
      v-model="filters.workshop_id"
      class="w-144px!"
      data-testid="wage-workshop-filter"
      aria-label="车间筛选"
      placeholder="车间：全部"
      :loading="workshopsLoading"
      clearable
      @change="emit('search')"
    >
      <ElOption v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
    </ElSelect>
    <ElSelect
      v-model="filters.status"
      class="w-144px!"
      data-testid="wage-status-filter"
      aria-label="审批状态筛选"
      placeholder="审批状态：全部"
      clearable
      @change="emit('search')"
    >
      <ElOption v-for="item in wageStatusOptions" :key="item.value" v-bind="item" />
    </ElSelect>
    <ElSelect
      v-model="filters.scheme_type"
      class="w-144px!"
      data-testid="wage-type-filter"
      aria-label="类型筛选"
      placeholder="类型：全部"
      clearable
      @change="emit('search')"
    >
      <ElOption label="新增" value="NEW" />
      <ElOption label="变更" value="CHANGE" />
    </ElSelect>
    <div class="w-240px">
      <ElDatePicker
        v-model="filters.updated"
        class="w-full!"
        type="daterange"
        value-format="YYYY-MM-DD"
        range-separator="至"
        start-placeholder="更新日期起"
        end-placeholder="更新日期止"
        aria-label="更新日期筛选"
        clearable
        @change="emit('search')"
      />
    </div>
  </ListFilters>
</template>
