<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { Plus, Refresh } from '@element-plus/icons-vue';
import {
  createOutsourcingFactory,
  disableOutsourcingFactory,
  fetchOutsourcingFactories,
  fetchOutsourcingFactory,
  fetchOutsourcingFactoryOptions,
  updateOutsourcingFactory
} from '@/api/outsourcing';
import { useListPage } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime, formatQuantity } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import FactoryFormDialog from '@/components/outsourcing/FactoryFormDialog.vue';
import { useAuthStore } from '@/stores/auth';
import type { OutsourcingCraftOption, OutsourcingFactory, OutsourcingFactoryInput } from '@/types/outsourcing';

const newFilters = () => ({ search: '', craft_id: '', processing_type: '' });

const router = useRouter();
const auth = useAuthStore();
const allowed = (permission: string) => Boolean(auth.user?.is_superuser || auth.hasPermission(permission));
const canCreate = computed(() => allowed('outsourcing.add_outsourcingfactory'));
const canChange = computed(() => allowed('outsourcing.change_outsourcingfactory'));
const canDisable = computed(() => allowed('outsourcing.disable_outsourcingfactory'));

const list = useListPage<OutsourcingFactory, ReturnType<typeof newFilters>>({
  filters: newFilters,
  ordering: '',
  fetch: async ({ filters, page, pageSize }) => {
    const result = await fetchOutsourcingFactories({
      page,
      page_size: pageSize,
      search: filters.search || undefined,
      craft_id: filters.craft_id || undefined,
      processing_type: filters.processing_type || undefined
    });
    const { total } = result.meta;
    return { data: result.data, meta: { total, total_pages: Math.max(1, Math.ceil(total / pageSize)) } };
  },
  errorMessage: cause => apiErrorMessage(cause, { fallback: '加工厂列表加载失败，请稍后重试。' })
});
const { rows, total, loading, error, draft, state, hasFilters, load } = list;

const crafts = ref<OutsourcingCraftOption[]>([]);
const processingTypes = ref<string[]>([]);

async function loadOptions() {
  try {
    const result = await fetchOutsourcingFactoryOptions();
    crafts.value = result.crafts;
    processingTypes.value = result.processing_types;
  } catch (cause) {
    ElMessage.error(apiErrorMessage(cause, { fallback: '加工厂筛选项加载失败。' }));
  }
}

const detailPath = (id: string) => `/workshop/outsourcing/factories/${id}`;

const dialogVisible = ref(false);
const dialogMode = ref<'create' | 'edit'>('create');
const editingFactory = ref<OutsourcingFactory | null>(null);
const editingEtag = ref('');
const saving = ref(false);

function openCreate() {
  dialogMode.value = 'create';
  editingFactory.value = null;
  editingEtag.value = '';
  dialogVisible.value = true;
}

async function openEdit(row: OutsourcingFactory) {
  try {
    const result = await fetchOutsourcingFactory(row.id);
    editingFactory.value = result.data;
    editingEtag.value = result.etag;
    dialogMode.value = 'edit';
    dialogVisible.value = true;
  } catch (cause) {
    ElMessage.error(apiErrorMessage(cause, { fallback: '加工厂详情加载失败。' }));
  }
}

async function save(payload: OutsourcingFactoryInput) {
  saving.value = true;
  try {
    if (dialogMode.value === 'create') {
      await createOutsourcingFactory(payload);
      ElMessage.success('加工厂已新增。');
    } else if (editingFactory.value) {
      await updateOutsourcingFactory(editingFactory.value.id, payload, editingEtag.value);
      ElMessage.success('加工厂已更新。');
    }
    dialogVisible.value = false;
    await Promise.all([load(), loadOptions()]);
  } catch (cause) {
    ElMessage.error(apiErrorMessage(cause, { fallback: '加工厂保存失败，请检查后重试。' }));
  } finally {
    saving.value = false;
  }
}

const disableDialogVisible = ref(false);
const disablingFactory = ref<OutsourcingFactory | null>(null);
const disabling = ref(false);

function openDisable(row: OutsourcingFactory) {
  disablingFactory.value = row;
  disableDialogVisible.value = true;
}

async function confirmDisable() {
  const row = disablingFactory.value;
  if (!row) return;
  disabling.value = true;
  try {
    const detail = await fetchOutsourcingFactory(row.id);
    await disableOutsourcingFactory(row.id, detail.etag);
    ElMessage.success('加工厂已停用。');
    disableDialogVisible.value = false;
    disablingFactory.value = null;
    await load();
  } catch (cause) {
    ElMessage.error(apiErrorMessage(cause, { fallback: '停用加工厂失败。' }));
  } finally {
    disabling.value = false;
  }
}

type ActionKey = 'detail' | 'edit' | 'disable';

function rowActions(row: OutsourcingFactory): Array<RowAction<ActionKey>> {
  const actions: Array<RowAction<ActionKey>> = [{ key: 'detail', label: '查看' }];
  if (canChange.value) actions.push({ key: 'edit', label: '编辑' });
  if (canDisable.value && row.status === 'ACTIVE') {
    actions.push({ key: 'disable', label: '停用', danger: true, divided: true });
  }
  return actions;
}

function runAction(key: ActionKey, row: OutsourcingFactory) {
  if (key === 'detail') router.push(detailPath(row.id));
  else if (key === 'edit') openEdit(row);
  else openDisable(row);
}

onMounted(() => {
  load();
  loadOptions();
});
</script>

<template>
  <ListPage title="加工厂管理">
    <template #actions>
      <ElButton @click="router.push('/workshop/outsourcing')">返回委外加工</ElButton>
      <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
      <ElButton v-if="canCreate" type="primary" :icon="Plus" @click="openCreate">新增加工厂</ElButton>
    </template>

    <template #filters>
      <ListFilters class="factory-filters" label="筛选加工厂" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.search"
          label="搜索加工厂名称、联系人或电话"
          placeholder="搜索名称、联系人、电话"
          @search="list.search"
        />
        <ElSelect
          v-model="draft.craft_id"
          aria-label="外协工序"
          placeholder="外协工序：全部"
          clearable
          @change="list.search"
        >
          <ElOption v-for="craft in crafts" :key="craft.id" :label="craft.name" :value="craft.id" />
        </ElSelect>
        <ElSelect
          v-model="draft.processing_type"
          aria-label="加工类型"
          placeholder="加工类型：全部"
          clearable
          @change="list.search"
        >
          <ElOption v-for="item in processingTypes" :key="item" :label="item" :value="item" />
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
      error-title="加工厂列表加载失败"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="加工厂名称" min-width="150" fixed="left">
        <template #default="{ row }"><CellLink :to="detailPath(row.id)" :text="row.name" /></template>
      </ElTableColumn>
      <ElTableColumn label="外协工序" width="124" show-overflow-tooltip>
        <template #default="{ row }">
          {{ row.crafts.map((craft: OutsourcingCraftOption) => craft.name).join('、') || '—' }}
        </template>
      </ElTableColumn>
      <ElTableColumn prop="processing_type" label="加工类型" width="84" show-overflow-tooltip />
      <ElTableColumn label="预产量" width="72" align="right">
        <template #default="{ row }">{{ formatQuantity(row.estimated_output) }}</template>
      </ElTableColumn>
      <ElTableColumn prop="contact_name" label="联系人" width="76" show-overflow-tooltip />
      <ElTableColumn prop="contact_phone" label="联系电话" width="112" show-overflow-tooltip />
      <ElTableColumn prop="address" label="地址" min-width="132" show-overflow-tooltip />
      <ElTableColumn label="备注" min-width="100" show-overflow-tooltip>
        <template #default="{ row }">{{ row.remark || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn prop="payment_cycle_display" label="付款周期" width="84" />
      <ElTableColumn label="更新时间" width="130">
        <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="124" fixed="right">
        <template #default="{ row }">
          <RowActions label="选择加工厂操作" :actions="rowActions(row)" @select="runAction($event, row)" />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合条件的加工厂' : '暂无加工厂资料' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
        <ElButton v-else-if="canCreate" type="primary" @click="openCreate">新增加工厂</ElButton>
      </template>
    </ListTable>

    <FactoryFormDialog
      v-model="dialogVisible"
      :mode="dialogMode"
      :factory="editingFactory"
      :crafts="crafts"
      :saving="saving"
      @submit="save"
    />
    <AppWindowDialog
      v-model="disableDialogVisible"
      title="停用加工厂"
      :width="480"
      :height="236"
      destroy-on-close
      :close-on-click-modal="!disabling"
      :close-on-press-escape="!disabling"
      :show-close="!disabling"
    >
      <p>停用“{{ disablingFactory?.name }}”后将不能用于新的外发分配，历史单据不会受影响。</p>
      <template #footer>
        <ElButton :disabled="disabling" @click="disableDialogVisible = false">取消</ElButton>
        <ElButton type="primary" :loading="disabling" @click="confirmDisable">确认停用</ElButton>
      </template>
    </AppWindowDialog>
  </ListPage>
</template>

<style scoped lang="scss">
.factory-filters {
  :deep(> .el-select) {
    width: 152px;
  }
}
</style>
