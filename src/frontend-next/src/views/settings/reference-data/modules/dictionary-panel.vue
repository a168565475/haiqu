<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { formatDateTime } from '@/utils/format';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { DictionaryType } from '@/types/referenceData';
import { useAuthStore } from '@/stores/auth';
import CategoryNav from '../../shared/category-nav.vue';
import { permissions, relatedPages } from '../reference-text';
import type { ReferenceData } from '../use-reference-data';

const { data } = defineProps<{ data: ReferenceData; title: string; showRelated: boolean }>();
const emit = defineEmits<{
  editType: [row: DictionaryType];
  manageItems: [row: DictionaryType];
  createItem: [];
  sort: [];
  publish: [];
  openParameters: [];
}>();
const { can, canPublish, summary, selectedCategoryKey, selectedCategory, categoryItems } = data;
const { keyword, statusFilter, visibleDictionaryTypes, resetFilters, exportConfiguration } = data;

const auth = useAuthStore();
const router = useRouter();
const links = computed(() =>
  relatedPages.filter(page => (page.manage ? auth.managementCan(page.manage) : !page.any || page.any.some(can)))
);
const actions = computed(() => [
  ...(can(permissions.viewItem) ? [{ key: 'items' as const, label: '管理字典项' }] : []),
  ...(can(permissions.changeType) ? [{ key: 'edit' as const, label: '编辑' }] : [])
]);

function handleAction(key: 'items' | 'edit', row: DictionaryType) {
  if (key === 'items') emit('manageItems', row);
  else emit('editType', row);
}
</script>

<template>
  <div class="h-full min-h-0 flex gap-12px">
    <CategoryNav
      title="配置分类"
      :items="categoryItems"
      :selected="selectedCategoryKey"
      @select="selectedCategoryKey = $event"
    />
    <div class="min-w-0 flex-1">
      <ListPage :title="`${title} · ${selectedCategory.label}（共 ${visibleDictionaryTypes.length} 类）`">
        <template #filters>
          <ListFilters label="字典筛选" @reset="resetFilters">
            <ListSearch v-model="keyword" label="搜索字典" placeholder="搜索字典编码、中英文名称" />
            <ElSelect v-model="statusFilter" aria-label="状态" :empty-values="[null, undefined]" placeholder="全部状态">
              <ElOption label="全部状态" value="" />
              <ElOption label="启用" value="ACTIVE" />
              <ElOption label="停用" value="INACTIVE" />
            </ElSelect>
            <span class="text-secondary">当前版本 v{{ summary.config_version ?? 0 }}</span>
          </ListFilters>
        </template>
        <template #actions>
          <ElButton @click="exportConfiguration">导出配置</ElButton>
          <ElButton v-if="can(permissions.changeType)" class="ml-0!" @click="emit('sort')">批量排序</ElButton>
          <ElButton v-if="can(permissions.addItem)" class="ml-0!" @click="emit('createItem')">新增字典项</ElButton>
          <ElButton v-if="canPublish" class="ml-0!" type="primary" @click="emit('publish')">发布配置</ElButton>
        </template>
        <template v-if="showRelated" #notice>
          <p class="flex flex-wrap gap-x-16px text-secondary">
            <span>其他设置</span>
            <a
              v-for="link in links"
              :key="link.path"
              class="text-primary"
              :href="link.path"
              @click.prevent="router.push(link.path)"
            >
              {{ link.label }}
            </a>
            <a
              v-if="can(permissions.viewParameter)"
              class="text-primary"
              href="#"
              data-testid="open-parameters"
              @click.prevent="emit('openParameters')"
            >
              业务参数
            </a>
          </p>
        </template>
        <ElEmpty v-if="!visibleDictionaryTypes.length" description="当前分类暂无符合条件的字典配置" />
        <div v-else class="min-h-0 flex-1 px-20px pb-16px">
          <ElTable :data="visibleDictionaryTypes" row-key="id" height="100%" class="dictionary-table">
            <ElTableColumn prop="chinese_name" label="中文名称" min-width="130" show-overflow-tooltip />
            <ElTableColumn prop="english_name" label="英文名称" min-width="150" show-overflow-tooltip />
            <ElTableColumn prop="code" label="字典编码" min-width="180" show-overflow-tooltip />
            <ElTableColumn label="状态" width="80">
              <template #default="{ row }">
                <StatusTag
                  :tone="row.status === 'ACTIVE' ? 'done' : 'neutral'"
                  :label="row.status === 'ACTIVE' ? '启用' : '停用'"
                />
              </template>
            </ElTableColumn>
            <ElTableColumn prop="reference_count" label="引用数" width="80" align="right" />
            <ElTableColumn label="更新时间" width="150">
              <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
            </ElTableColumn>
            <ElTableColumn v-if="actions.length" label="操作" width="170" fixed="right">
              <template #default="{ row }">
                <RowActions :label="`${row.chinese_name}操作`" :actions="actions" @select="handleAction($event, row)" />
              </template>
            </ElTableColumn>
          </ElTable>
        </div>
      </ListPage>
    </div>
  </div>
</template>
