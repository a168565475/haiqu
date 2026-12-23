<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { fetchSuppliers } from '@/api/suppliers';
import { useListPage } from '@/hooks/use-list-page';
import { formatDateTime } from '@/utils/format';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import SupplierCreateDrawer from '@/components/procurement/SupplierCreateDrawer.vue';
import { useAuthStore } from '@/stores/auth';
import type { Supplier } from '@/types/supplier';
import { listErrorMessage } from '../list-error';
import { buildSupplierQuery, checkedSuppliers, newSupplierFilters } from './supplier-query';
import type { SupplierFilters } from './supplier-query';
import { useSupplierSummary } from './use-supplier-summary';

const router = useRouter();
const route = useRoute();
const auth = useAuthStore();
const can = (permission: string) => auth.user?.is_superuser === true || auth.hasPermission(permission);
const canView = computed(() => can('procurement.view_supplier'));
const canAdd = computed(() => can('procurement.add_supplier'));
const canChange = computed(() => can('procurement.change_supplier'));

const list = useListPage<Supplier, SupplierFilters>({
  filters: newSupplierFilters,
  ordering: '-supplier_number',
  fetch: async state => checkedSuppliers(await fetchSuppliers(buildSupplierQuery(state)), state.pageSize),
  errorMessage: error => listErrorMessage(error, '供应商列表加载失败，请稍后重试。')
});
const { rows: suppliers, total, loading, error: listError, draft, state, hasFilters, search } = list;
const { options, optionsLoading, optionsError, statsLoading, statsError, summaryCards, loadOptions, loadStats } =
  useSupplierSummary();
const summaryError = computed(() => [optionsError.value, statsError.value].filter(Boolean).join(' '));

const reloadAll = () => Promise.all([list.load(), loadOptions(), loadStats()]);

const createVisible = ref(false);
const editSupplierId = ref('');

function openCreate(): void {
  if (!canView.value || !canAdd.value || createVisible.value) return;
  editSupplierId.value = '';
  createVisible.value = true;
}

function openEdit(row: Supplier): void {
  if (!canView.value || !canChange.value || !row.id || createVisible.value) return;
  editSupplierId.value = row.id;
  createVisible.value = true;
}

// 新建和编辑的旧链接都进到列表里的抽屉。分开监听两个参数，翻页改地址栏时不会再次弹出
watch(
  [() => route.query.create, () => route.query.edit],
  ([create, edit]) => {
    if (typeof edit === 'string' && edit.trim() && canView.value && canChange.value) {
      editSupplierId.value = edit;
      createVisible.value = true;
    } else if (create === '1') openCreate();
  },
  { immediate: true }
);

onMounted(() => {
  if (canView.value) reloadAll();
});
</script>

<template>
  <section v-if="!canView" class="h-full flex-col-center gap-12px">
    <h1 class="text-20px font-600">无权查看供应商</h1>
    <p class="text-secondary">请联系管理员开通“供应商查看”权限后重试。</p>
    <ElButton @click="router.push({ name: 'home' })">返回首页</ElButton>
  </section>

  <ListPage v-else title="供应商管理">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading || optionsLoading || statsLoading" @click="reloadAll">刷新</ElButton>
      <ElButton v-if="canAdd" type="primary" :icon="Plus" @click="openCreate">新建供应商</ElButton>
    </template>

    <template #notice>
      <dl class="flex shrink-0 flex-wrap gap-x-32px gap-y-4px" aria-label="供应商统计" :aria-busy="statsLoading">
        <div v-for="item in summaryCards" :key="item.label" class="flex gap-8px">
          <dt class="text-secondary">{{ item.label }}</dt>
          <dd class="font-600">{{ item.value }}</dd>
        </div>
      </dl>
      <ElAlert v-if="summaryError" class="shrink-0" type="error" :title="summaryError" :closable="false" show-icon />
    </template>

    <template #filters>
      <ListFilters label="供应商查询" @search="search" @reset="list.reset">
        <ListSearch v-model="draft.q" label="搜索供应商" placeholder="搜索编号、名称或电话" @search="search" />
        <ElSelect
          v-model="draft.supplier_type"
          clearable
          :loading="optionsLoading"
          aria-label="供应商类型"
          placeholder="类型：全部"
        >
          <ElOption v-for="item in options.supplier_types" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
        <ElSelect
          v-model="draft.category"
          clearable
          :loading="optionsLoading"
          aria-label="供应商类别"
          placeholder="类别：全部"
        >
          <ElOption
            v-for="item in options.supplier_categories"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
        <ElSelect
          v-model="draft.payment_cycle"
          clearable
          :loading="optionsLoading"
          aria-label="付款周期"
          placeholder="付款周期：全部"
        >
          <ElOption v-for="item in options.payment_cycles" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
        <ElSelect v-model="draft.is_disabled" clearable aria-label="供应商状态" placeholder="状态：全部">
          <ElOption label="正常" value="false" />
          <ElOption label="禁用" value="true" />
        </ElSelect>
      </ListFilters>
    </template>

    <ListTable
      :rows="suppliers"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="listError"
      error-title="供应商列表加载失败"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="供应商编号" min-width="112" fixed="left">
        <template #default="{ row }">
          <ElButton v-if="canChange" class="px-0!" link type="primary" @click="openEdit(row as Supplier)">
            {{ row.supplier_number }}
          </ElButton>
          <template v-else>{{ row.supplier_number }}</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="供应商名称" min-width="200" show-overflow-tooltip>
        <template #default="{ row }">
          <strong class="font-600">{{ row.supplier_name || '—' }}</strong>
        </template>
      </ElTableColumn>
      <ElTableColumn label="供应商类型" min-width="104" show-overflow-tooltip>
        <template #default="{ row }">{{ row.supplier_type_display || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="供应商类别" min-width="130" show-overflow-tooltip>
        <template #default="{ row }">{{ row.supplier_category_labels?.join('、') || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="付款周期" min-width="92">
        <template #default="{ row }">{{ row.payment_cycle_display || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="联系电话" min-width="136" show-overflow-tooltip>
        <template #default="{ row }">{{ row.phone || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="84">
        <template #default="{ row }">
          <StatusTag :label="row.is_disabled ? '禁用' : '正常'" :tone="row.is_disabled ? 'neutral' : 'done'" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="提交人" min-width="96" show-overflow-tooltip>
        <template #default="{ row }">{{ row.submitted_by_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="更新时间" width="130">
        <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="canChange" label="操作" width="76" align="center" fixed="right">
        <template #default="{ row }">
          <ElButton size="small" type="primary" plain @click="openEdit(row as Supplier)">编辑</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '暂无符合条件的供应商' : '暂无供应商' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
        <ElButton v-else-if="canAdd" type="primary" @click="openCreate">新建供应商</ElButton>
      </template>
    </ListTable>

    <SupplierCreateDrawer
      v-if="canAdd || canChange"
      v-model:visible="createVisible"
      :supplier-id="editSupplierId"
      @created="reloadAll"
    />
  </ListPage>
</template>
