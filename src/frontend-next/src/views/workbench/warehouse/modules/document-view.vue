<script setup lang="ts">
import SectionState from '../../components/section-state.vue';
import type { Documents } from '../use-documents';
import ActivityRecords from './activity-records.vue';
import DocumentCards from './document-cards.vue';
import DocumentDetail from './document-detail.vue';
import DocumentTable from './document-table.vue';

/** 仓库单据内容：电脑端放在窗口里，企业微信里直接铺在页面上（mobile） */
const props = defineProps<{ documents: Documents; today?: string; mobile?: boolean }>();
const {
  trail,
  current,
  view,
  labels,
  taskList,
  rows,
  records,
  detail,
  meta,
  error,
  loading,
  open,
  back,
  retry,
  openRow
} = props.documents;

function totalUnit() {
  if (view.value.type === 'activity') return '笔记录';
  return taskList.value ? '个任务' : '张单据';
}
</script>

<template>
  <div class="warehouse-dialog">
    <ElButton v-if="trail.length > 1" class="back mb-8px" link type="primary" @click="back">‹ 返回上一级</ElButton>
    <SectionState v-if="error" :error="error" @retry="retry" />
    <SectionState v-else-if="loading" loading text="正在加载单据…" />
    <DocumentDetail
      v-else-if="detail && labels && view.type === 'detail'"
      :detail="detail"
      :queue="view.queue"
      :today="today"
      :mobile="mobile"
      @related="open({ type: 'detail', ...$event })"
    />
    <template v-else-if="view.type === 'items'">
      <SectionState v-if="!rows.length" :text="`当前没有待处理的${taskList ? '生产任务' : '单据'}。`" />
      <DocumentCards v-else-if="mobile" :rows="rows" :task-list="taskList" @open="openRow" />
      <DocumentTable v-else :rows="rows" :queue="view.queue" :task-list="taskList" @open="openRow" />
    </template>
    <ActivityRecords v-else-if="records" :records="records" />
    <footer
      v-if="meta && !loading && !error"
      class="mt-12px flex flex-wrap items-center justify-between gap-12px text-secondary"
    >
      <span>共 {{ meta.total }} {{ totalUnit() }}</span>
      <ElPagination
        v-if="meta.total_pages > 1"
        v-model:current-page="current.page"
        :total="meta.total"
        :page-size="meta.page_size"
        :pager-count="5"
        layout="prev, pager, next"
      />
    </footer>
  </div>
</template>
