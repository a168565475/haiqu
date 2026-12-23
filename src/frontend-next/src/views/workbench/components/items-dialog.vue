<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import SectionState from './section-state.vue';

/** 待办清单窗口：加载、报错、空数据和分页；表格由页面放进默认插槽 */
defineProps<{
  title: string;
  width: number;
  loading: boolean;
  error: string;
  /** 本页没有数据时的说明；有数据传空 */
  emptyText: string;
  total: number;
  unit: string;
  pageSize: number;
}>();
const emit = defineEmits<{ retry: []; close: [] }>();
defineSlots<{ default: () => unknown }>();
const page = defineModel<number>('page', { required: true });
</script>

<template>
  <AppWindowDialog
    :model-value="true"
    :title="title"
    :width="width"
    :min-width="300"
    :minimizable="false"
    @update:model-value="value => value || emit('close')"
  >
    <SectionState v-if="error" :error="error" @retry="emit('retry')" />
    <SectionState v-else-if="loading" loading text="正在加载明细…" />
    <SectionState v-else-if="emptyText" :text="emptyText" />
    <slot v-else />
    <footer
      v-if="!error && !loading"
      class="mt-12px flex flex-wrap items-center justify-between gap-12px text-secondary"
    >
      <span>共 {{ total }} {{ unit }}</span>
      <ElPagination
        v-if="total > pageSize"
        v-model:current-page="page"
        :total="total"
        :page-size="pageSize"
        :pager-count="5"
        layout="prev, pager, next"
      />
    </footer>
  </AppWindowDialog>
</template>
