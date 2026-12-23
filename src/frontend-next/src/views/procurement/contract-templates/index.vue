<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ArrowLeft, Plus, Refresh } from '@element-plus/icons-vue';
import { useListPage } from '@/hooks/use-list-page';
import { formatDateTime } from '@/utils/format';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import PurchaseContractTemplateCreateDrawer from '@/components/procurement/PurchaseContractTemplateCreateDrawer.vue';
import PurchaseContractTemplateHistoryDrawer from '@/components/procurement/PurchaseContractTemplateHistoryDrawer.vue';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseContractTemplate } from '@/types/purchaseOrder';
import { categoryLabel, fetchTemplates, newTemplateFilters, templateErrorMessage } from './template-query';
import type { TemplateFilters } from './template-query';
import { useTemplateStats } from './use-template-stats';

const router = useRouter();
const auth = useAuthStore();
const moduleCan = (action: string) =>
  auth.moduleCan(`procurement.${action}_purchasecontracttemplate`, 'procurement.view_purchaseorder');
const canCreate = computed(() => moduleCan('add'));
const canEdit = computed(() => moduleCan('change'));
const canManage = computed(() => Boolean(auth.user?.is_superuser || moduleCan('view')));

const list = useListPage<PurchaseContractTemplate, TemplateFilters>({
  filters: newTemplateFilters,
  ordering: '',
  fetch: fetchTemplates,
  errorMessage: templateErrorMessage
});
const { rows, total, loading, error: loadError, draft, state, hasFilters, load, search } = list;
const { stats, statsLoading, statsError, loadStats } = useTemplateStats();

const reloadAll = () => Promise.all([load(), loadStats()]);

const createVisible = ref(false);
const historyVisible = ref(false);
const historyTemplate = ref<PurchaseContractTemplate | null>(null);
const editingId = ref('');
const drawerOpen = computed(() => createVisible.value || historyVisible.value);

function openCreate(): void {
  if (!canManage.value || drawerOpen.value) return;
  editingId.value = '';
  createVisible.value = true;
}

function openHistory(row: PurchaseContractTemplate): void {
  if (!canManage.value || drawerOpen.value || !row.id) return;
  historyTemplate.value = row;
  historyVisible.value = true;
}

function openEdit(row: PurchaseContractTemplate): void {
  if (!canManage.value || drawerOpen.value || !row.id) return;
  editingId.value = row.id;
  createVisible.value = true;
}

/** 直接打开本页时没有可返回的页面，回到采购需求 */
function back(): void {
  const previous = router.options.history.state.back;
  if (typeof previous === 'string' && previous.startsWith('/') && previous !== router.currentRoute.value.fullPath) {
    router.back();
  } else router.push({ name: 'purchase-orders' });
}

/** ElTableColumn 的 row 没有类型，在模板里传给业务函数前标明 */
const asTemplate = (row: unknown) => row as PurchaseContractTemplate;

onMounted(() => {
  if (canManage.value) reloadAll();
});
</script>

<template>
  <section v-if="!canManage" class="h-full flex-col-center gap-12px">
    <h1 class="text-20px font-600">无权查看采购合同模板</h1>
    <p class="text-secondary">请联系管理员开通采购查看权限后重试。</p>
    <ElButton @click="back">返回</ElButton>
  </section>

  <ListPage v-else title="采购合同模板">
    <template #actions>
      <ElButton :icon="ArrowLeft" @click="back">返回</ElButton>
      <ElButton :icon="Refresh" :loading="loading || statsLoading" @click="reloadAll">刷新</ElButton>
      <ElButton v-if="canCreate" type="primary" :icon="Plus" :disabled="drawerOpen" @click="openCreate">
        新建模板
      </ElButton>
    </template>

    <template #notice>
      <div class="flex shrink-0 flex-wrap gap-x-32px gap-y-4px">
        <dl class="flex gap-x-32px" aria-label="模板统计" :aria-busy="statsLoading">
          <div v-for="item in stats" :key="item.label" class="flex gap-8px">
            <dt class="text-secondary">{{ item.label }}</dt>
            <dd class="font-600">{{ item.value ?? '—' }}</dd>
          </div>
        </dl>
        <p class="ml-auto text-secondary">
          保存当前模板不增加版本号；保存新版本会新增版本。已生成采购表保留原模板内容。
        </p>
      </div>
      <ElAlert v-if="statsError" class="shrink-0" type="error" :title="statsError" :closable="false" show-icon />
    </template>

    <template #filters>
      <ListFilters label="模板查询" @search="search" @reset="list.reset">
        <ListSearch v-model="draft.q" label="搜索模板名称" placeholder="搜索模板名称" @search="search" />
        <ElSelect v-model="draft.status" clearable aria-label="模板状态" placeholder="状态：全部">
          <ElOption label="启用" value="ACTIVE" />
          <ElOption label="停用" value="INACTIVE" />
        </ElSelect>
      </ListFilters>
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="loadError"
      error-title="采购模板加载失败"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="模板名称" min-width="220" fixed="left" show-overflow-tooltip>
        <template #default="{ row }">
          <strong class="font-600">{{ row.template_name || '—' }}</strong>
        </template>
      </ElTableColumn>
      <ElTableColumn label="适用类别" min-width="160" show-overflow-tooltip>
        <template #default="{ row }">{{ categoryLabel(asTemplate(row)) }}</template>
      </ElTableColumn>
      <ElTableColumn label="当前版本" min-width="140" show-overflow-tooltip>
        <template #default="{ row }">{{ row.current_version?.version_name || '未命名版本' }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="84">
        <template #default="{ row }">
          <StatusTag
            :label="row.status_display || (row.status === 'ACTIVE' ? '启用' : '停用')"
            :tone="row.status === 'ACTIVE' ? 'done' : 'neutral'"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="版本数" width="84" align="right">
        <template #default="{ row }">{{ row.versions?.length ?? 0 }} 个</template>
      </ElTableColumn>
      <ElTableColumn label="修改人" min-width="100" show-overflow-tooltip>
        <template #default="{ row }">{{ row.updated_by_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="更新时间" width="148">
        <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="180" align="center" fixed="right">
        <template #default="{ row }">
          <div class="flex-x-center gap-8px">
            <ElButton size="small" type="primary" plain :disabled="drawerOpen" @click="openHistory(asTemplate(row))">
              版本记录
            </ElButton>
            <ElButton
              v-if="canEdit"
              size="small"
              type="primary"
              plain
              :disabled="drawerOpen"
              @click="openEdit(asTemplate(row))"
            >
              编辑模板
            </ElButton>
          </div>
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '暂无符合条件的采购模板' : '暂无采购模板' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <PurchaseContractTemplateHistoryDrawer v-model:visible="historyVisible" :template-id="historyTemplate?.id || ''" />
    <PurchaseContractTemplateCreateDrawer
      v-model:visible="createVisible"
      :template-id="editingId"
      @created="reloadAll"
    />
  </ListPage>
</template>
