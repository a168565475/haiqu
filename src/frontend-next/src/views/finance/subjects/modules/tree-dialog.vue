<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { FinanceSubject } from '@/types/financeSubjects';
import type { SubjectAction } from '../subject-labels';
import type { SubjectTree } from '../use-subject-tree';
import SubjectTable from './subject-table.vue';

/** 上级分类维护：从费用类型逐层往下看 */
const props = defineProps<{ tree: SubjectTree; busy: boolean; canChange: boolean; canDelete: boolean }>();
const emit = defineEmits<{ action: [action: SubjectAction, row: FinanceSubject] }>();
const {
  treeOpen,
  treeRows,
  treePage,
  treePageSize,
  treeTotal,
  treeLoading,
  treeError,
  branch,
  loadTree,
  navigateTree,
  changeTreePage,
  changeTreePageSize
} = props.tree;
</script>

<template>
  <AppWindowDialog v-model="treeOpen" title="上级科目维护" :width="1080" :min-width="280" :minimizable="false">
    <div class="tree-body">
      <nav class="flex flex-wrap items-center gap-8px" aria-label="科目树路径">
        <ElButton link type="primary" @click="navigateTree(0)">全部费用类型</ElButton>
        <template v-for="(node, index) in branch" :key="node.id">
          <span class="text-secondary">/</span>
          <ElButton link type="primary" @click="navigateTree(index + 1)">{{ node.name }}</ElButton>
        </template>
        <span class="text-secondary">按层展开，只显示当前上级的直接子项</span>
        <ElButton class="ml-auto" :loading="treeLoading" @click="loadTree">刷新分类</ElButton>
      </nav>
      <SubjectTable
        :rows="treeRows"
        :total="treeTotal"
        :page="treePage"
        :page-size="treePageSize"
        :loading="treeLoading"
        :error="treeError"
        :busy="busy"
        :can-change="canChange"
        :can-delete="canDelete"
        tree
        @action="(action, row) => emit('action', action, row)"
        @retry="loadTree"
        @update:page="changeTreePage"
        @update:page-size="changeTreePageSize"
      >
        <template #empty>暂无科目</template>
      </SubjectTable>
    </div>
    <template #footer><ElButton @click="treeOpen = false">关闭</ElButton></template>
  </AppWindowDialog>
</template>

<style scoped>
.tree-body {
  display: flex;
  height: 520px;
  max-height: calc(100vh - 220px);
  flex-direction: column;
  gap: 12px;
}
</style>
