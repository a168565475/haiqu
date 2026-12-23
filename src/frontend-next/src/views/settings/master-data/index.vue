<script setup lang="ts">
import { ElMessage } from 'element-plus';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import CategoryNav from '../shared/category-nav.vue';
import MasterTable from './modules/master-table.vue';
import RecordDialog from './modules/record-dialog.vue';
import { useMasterEditor } from './use-master-editor';
import { useMasterList } from './use-master-list';
import { useMasterStatus } from './use-master-status';

const list = useMasterList();
const {
  canViewPage,
  canViewSelected,
  canAddSelected,
  canChangeSelected,
  isExchangeRate,
  selectedKey,
  selectedCategory,
  categoryItems,
  summary,
  records,
  visibleRecords,
  loading,
  loadError,
  permissionDenied,
  keyword,
  statusFilter,
  sourceFilter,
  continentFilter,
  continentOptions,
  loadRecords,
  resetFilters,
  selectCategory,
  exportRecords
} = list;
const editor = useMasterEditor(list);
const { dialogVisible, saving, openCreate, openEdit } = editor;
const { pendingActions, changeStatus, archiveRecord } = useMasterStatus(list);

function canClose() {
  if (saving.value || pendingActions.value) {
    ElMessage.warning('基础资料操作进行中，请稍候再关闭。');
    return false;
  }
  if (dialogVisible.value) {
    ElMessage.warning('请先保存或取消当前基础资料编辑。');
    return false;
  }
  return true;
}
defineExpose({ canClose });
</script>

<template>
  <section class="h-full min-h-0" data-testid="master-data-center">
    <div v-if="!canViewPage" class="flex-col-center gap-8px p-48px">
      <h1 class="text-16px font-600">无配置权限</h1>
      <p class="text-secondary">当前账号没有九类基础资料的查看权限，请联系管理员授权。</p>
    </div>
    <div v-else class="h-full min-h-0 flex gap-12px">
      <CategoryNav title="资料分类" :items="categoryItems" :selected="selectedKey" @select="selectCategory" />
      <div class="min-w-0 flex-1">
        <ListPage :title="`基础资料中心 · ${selectedCategory.title}（共 ${visibleRecords.length} 项）`">
          <template #filters>
            <ListFilters label="基础资料筛选" @search="loadRecords" @reset="resetFilters">
              <ListSearch v-model="keyword" label="关键词" placeholder="输入名称或编码" @search="loadRecords" />
              <ElSelect v-model="statusFilter" aria-label="状态" placeholder="状态：全部" clearable>
                <ElOption label="启用" value="ACTIVE" />
                <ElOption label="停用" value="INACTIVE" />
              </ElSelect>
              <ElSelect v-model="sourceFilter" aria-label="标准来源" placeholder="来源：全部" clearable>
                <ElOption v-for="source in summary.standard_sources" :key="source" :label="source" :value="source" />
              </ElSelect>
              <ElSelect
                v-if="selectedKey === 'country'"
                v-model="continentFilter"
                aria-label="洲别"
                placeholder="洲别：全部"
                clearable
              >
                <ElOption
                  v-for="continent in continentOptions"
                  :key="continent"
                  :label="continent"
                  :value="continent"
                />
              </ElSelect>
            </ListFilters>
          </template>
          <template #actions>
            <ElButton :disabled="!canViewSelected" @click="exportRecords">导出数据</ElButton>
            <ElButton v-if="canAddSelected" class="ml-0!" type="primary" @click="openCreate">新增资料</ElButton>
          </template>
          <template #notice>
            <ElAlert
              v-if="isExchangeRate && !summary.base_currency && records.length"
              type="warning"
              :closable="false"
              show-icon
              title="公司本位币未配置；生产任务仍按已维护的兑人民币汇率换算，汇率不会自动更新。"
            />
          </template>
          <div v-loading="loading" class="min-h-0 flex-1 px-20px pb-16px">
            <div v-if="permissionDenied" class="flex-col-center gap-8px py-48px">
              <h2 class="text-15px font-600">无查看权限</h2>
              <p class="text-secondary">当前账号不能查看此类基础资料。</p>
            </div>
            <div v-else-if="loadError" class="flex-col-center gap-12px py-48px" role="alert">
              <h2 class="text-15px font-600">资料加载失败</h2>
              <p class="text-secondary">{{ loadError }}</p>
              <ElButton type="primary" @click="loadRecords">重新加载</ElButton>
            </div>
            <div v-else-if="!loading && !records.length" class="flex-col-center gap-8px py-48px">
              <h2 class="text-15px font-600">{{ isExchangeRate ? '暂无汇率历史' : '暂无基础资料' }}</h2>
              <p class="text-secondary">
                {{
                  isExchangeRate && !summary.base_currency
                    ? '可人工维护外币兑人民币汇率，供生产任务折算使用。公司本位币尚未配置，不影响生产任务的人民币换算。'
                    : '当前筛选条件下没有记录，可调整筛选或新增资料。'
                }}
              </p>
            </div>
            <MasterTable
              v-else
              :rows="visibleRecords"
              :category-key="selectedKey"
              :can-change="canChangeSelected"
              @edit="openEdit"
              @status="changeStatus"
              @archive="archiveRecord"
            />
          </div>
        </ListPage>
      </div>
    </div>
    <RecordDialog :editor="editor" />
  </section>
</template>
