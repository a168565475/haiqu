<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Plus, Upload } from '@element-plus/icons-vue';
import { deleteCustomer, exportCustomers, fetchCustomer, fetchCustomers } from '@/api/customers';
import { useListPage } from '@/hooks/use-list-page';
import type { ListState } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import { downloadBlob, exportFilename } from '@/utils/download';
import { formatDate } from '@/utils/format';
import CustomerCountryCell from '@/components/customers/CustomerCountryCell.vue';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { CustomerActivityStatus, CustomerListItem, CustomerListQuery, CustomerOrdering } from '@/types/customer';
import CustomerCreateDialog from '../CustomerCreateDialog.vue';
import CustomerEditDialog from '../CustomerEditDialog.vue';
import { formatCustomerGradeCell, getFollowUpStatus, getRiskStatus } from '../customerListPresentation';
import { activityTag, countryName, gradeOptionLabel, recentOrderTitle, salesAmount, toStatusTone } from './columns';
import { useCustomerOptions } from './use-customer-options';

const newFilters = () => ({ q: '', activity_status: '', customer_grade: '', country_code: '' });
type Filters = ReturnType<typeof newFilters>;

const router = useRouter();
const auth = useAuthStore();
const errorMessage = (error: unknown) =>
  apiErrorMessage(error, { forbidden: '当前账号没有查看客户列表的权限。', fallback: '请求失败，请稍后重试。' });

function buildQuery({ filters, page, pageSize, ordering }: ListState<Filters, CustomerOrdering>): CustomerListQuery {
  return {
    page,
    page_size: pageSize,
    ordering,
    q: filters.q || undefined,
    activity_status: (filters.activity_status || undefined) as CustomerActivityStatus | undefined,
    customer_grade: filters.customer_grade || undefined,
    country_code: filters.country_code || undefined
  };
}

const list = useListPage<CustomerListItem, Filters, CustomerOrdering>({
  filters: newFilters,
  ordering: '-updated_at',
  fetch: state => fetchCustomers(buildQuery(state)),
  errorMessage
});
const { rows, total, loading, error, draft, state, hasFilters } = list;
const { options, loading: optionsLoading, load: loadOptions } = useCustomerOptions(errorMessage);

const nameOrder = state.ordering.endsWith('account_name')
  ? ({ prop: 'account_name', order: state.ordering.startsWith('-') ? 'descending' : 'ascending' } as const)
  : undefined;

function handleSort({ order }: { order: 'ascending' | 'descending' | null }) {
  const ordering = { ascending: 'account_name', descending: '-account_name' } as const;
  list.changeOrdering(order ? ordering[order] : undefined);
}

/** ElTableColumn 的 row 没有类型，在模板里传给业务函数前标明 */
const asCustomer = (row: unknown) => row as CustomerListItem;

const createVisible = ref(false);
const editVisible = ref(false);
const editingId = ref('');

const detailRoute = (customerId: string) => ({ name: 'customer-detail', params: { customerId } });

function openDetail(customerId: string) {
  router.push(detailRoute(customerId));
}

function handleCreated(customerId: string, continueCreating: boolean) {
  list.load();
  if (!continueCreating) openDetail(customerId);
}

async function remove(row: CustomerListItem) {
  try {
    const current = await fetchCustomer(row.id);
    await ElMessageBox.confirm(
      `确定永久删除客户「${current.data.account_name}」吗？其联系人、询盘、报价、样品、任务及关联业务数据会一并删除，且无法恢复。`,
      '永久删除客户',
      { type: 'error', confirmButtonText: '确认永久删除', cancelButtonText: '取消' }
    );
    const result = await deleteCustomer(row.id, current.etag || '');
    ElMessage.success(`客户已永久删除，同时删除 ${result.deleted_count} 条关联数据。`);
    await list.load();
  } catch (cause) {
    if (cause !== 'cancel' && cause !== 'close') ElMessage.error(errorMessage(cause));
  }
}

type ActionKey = 'detail' | 'edit' | 'delete';

function rowActions(row: CustomerListItem): Array<RowAction<ActionKey>> {
  const allowed = (permission: string) => auth.hasPermission(permission) && auth.canFor(permission, row);
  const actions: Array<RowAction<ActionKey>> = [{ key: 'detail', label: '详情' }];
  if (allowed('customers.change_customeraccount')) actions.push({ key: 'edit', label: '编辑' });
  if (allowed('customers.delete_customeraccount')) {
    actions.push({ key: 'delete', label: '永久删除', danger: true, divided: true });
  }
  return actions;
}

function runAction(key: ActionKey, row: CustomerListItem) {
  if (key === 'detail') openDetail(row.id);
  else if (key === 'delete') remove(row);
  else {
    editingId.value = row.id;
    editVisible.value = true;
  }
}

const exporting = ref(false);

async function exportList() {
  exporting.value = true;
  try {
    downloadBlob(await exportCustomers(buildQuery(state)), exportFilename('客户列表'));
    ElMessage.success('客户列表已导出。');
  } catch (cause) {
    ElMessage.error(errorMessage(cause));
  } finally {
    exporting.value = false;
  }
}

onMounted(() => {
  list.load();
  loadOptions();
});
</script>

<template>
  <ListPage title="客户列表">
    <template #actions>
      <ElButton :icon="Upload" :loading="exporting" @click="exportList">导出</ElButton>
      <ElButton type="primary" :icon="Plus" @click="createVisible = true">新建客户</ElButton>
    </template>

    <template #filters>
      <ListFilters label="筛选客户" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.q"
          label="搜索客户名称、编号、英文名或简称"
          placeholder="搜索名称、编号等"
          @search="list.search"
        />
        <ElSelect
          v-model="draft.activity_status"
          aria-label="客户状态"
          placeholder="客户状态：全部"
          clearable
          :loading="optionsLoading"
        >
          <ElOption
            v-for="item in options?.activity_statuses"
            :key="item.item_code"
            :label="item.display_name"
            :value="item.item_code"
          />
        </ElSelect>
        <ElSelect
          v-model="draft.customer_grade"
          aria-label="客户等级"
          placeholder="等级：全部"
          clearable
          :loading="optionsLoading"
        >
          <ElOption
            v-for="item in options?.customer_grades"
            :key="item.id"
            :label="gradeOptionLabel(item)"
            :value="item.item_code"
          />
        </ElSelect>
        <ElSelect
          v-model="draft.country_code"
          aria-label="国家或地区"
          placeholder="国家：全部"
          clearable
          filterable
          :loading="optionsLoading"
        >
          <ElOption
            v-for="item in options?.country_options"
            :key="item.item_code"
            :label="`${item.display_name}（${item.item_code}）`"
            :value="item.item_code"
          />
        </ElSelect>
      </ListFilters>
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="客户列表加载失败"
      :default-sort="nameOrder"
      @sort-change="handleSort"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn prop="account_name" label="客户名称" min-width="176" sortable="custom" fixed="left">
        <template #default="{ row }"><CellLink :to="detailRoute(row.id)" :text="row.account_name" /></template>
      </ElTableColumn>
      <ElTableColumn label="国家/地区" width="98">
        <template #default="{ row }">
          <CustomerCountryCell
            :country-code="row.primary_country_code"
            :country-name="countryName(row.primary_country_code)"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="等级" width="56">
        <template #default="{ row }">{{ formatCustomerGradeCell(row.customer_grade?.item_code) }}</template>
      </ElTableColumn>
      <ElTableColumn label="客户状态" width="92">
        <template #default="{ row }"><StatusTag v-bind="activityTag(row.activity)" /></template>
      </ElTableColumn>
      <ElTableColumn label="负责人" width="84" show-overflow-tooltip>
        <template #default="{ row }">{{ row.primary_owner?.display_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="近12个月销售额" width="120" align="right">
        <template #default="{ row }">
          <span :title="salesAmount(asCustomer(row)).title">{{ salesAmount(asCustomer(row)).text }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="最近订单" width="94">
        <template #default="{ row }">
          <span :title="recentOrderTitle(asCustomer(row))">{{ formatDate(row.recent_order?.order_date) }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="最近联系" width="94">
        <template #default="{ row }">{{ formatDate(row.last_contact_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="下次跟进" width="94">
        <template #default="{ row }">
          {{ row.next_follow_up_at ? formatDate(row.next_follow_up_at) : '未安排' }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="跟进状态" width="84">
        <template #default="{ row }">
          <StatusTag
            :label="getFollowUpStatus(row.next_follow_up_at).label"
            :tone="toStatusTone(getFollowUpStatus(row.next_follow_up_at).tone)"
            :title="getFollowUpStatus(row.next_follow_up_at).title"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="风险" width="80">
        <template #default="{ row }">
          <StatusTag
            v-if="getRiskStatus(row.activity)"
            :label="getRiskStatus(row.activity)!.label"
            tone="danger"
            :title="getRiskStatus(row.activity)!.title"
          />
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="124" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`选择 ${row.account_name} 的操作`"
            :actions="rowActions(asCustomer(row))"
            @select="runAction($event, asCustomer(row))"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合当前条件的客户' : '暂无客户数据' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
        <ElButton v-else type="primary" @click="createVisible = true">新建客户</ElButton>
      </template>
    </ListTable>

    <CustomerCreateDialog v-model="createVisible" @created="handleCreated" @open-existing="openDetail" />
    <CustomerEditDialog v-model="editVisible" :customer-id="editingId" @saved="list.load" @cancelled="list.load" />
  </ListPage>
</template>
