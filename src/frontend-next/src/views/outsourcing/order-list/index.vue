<script setup lang="ts">
import { computed, defineAsyncComponent, onDeactivated, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import { Plus, Refresh } from '@element-plus/icons-vue';
import {
  fetchUnifiedOutsourcingOptions,
  fetchUnifiedOutsourcingOrders,
  unifiedOutsourcingDetailPath
} from '@/api/unifiedOutsourcing';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { useListPage } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import { formatOutsourcingMoney } from '@/utils/outsourcingPrices';
import { unifiedProductAttribute } from '@/utils/unifiedOutsourcingDisplay';
import DocGuideEntry from '@/components/guide/doc-guide-entry.vue';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import TodoNotice from '@/components/list/todo-notice.vue';
import OutsourcingPrintDialog from '@/components/outsourcing/OutsourcingPrintDialog.vue';
import WarehouseOutsourcingActionDialog from '@/components/outsourcing/WarehouseOutsourcingActionDialog.vue';
import { useAuthStore } from '@/stores/auth';
import type { OutsourcingPrintKind } from '@/types/outsourcingPrint';
import type { UnorderedCraft } from '@/types/menuTodos';
import type { UnifiedOutsourcingOptions, UnifiedOutsourcingOrder } from '@/types/unifiedOutsourcing';
import { outsourcingStatusTag } from '../outsourcing-labels';
import ProgressCell from './modules/progress-cell.vue';
import { factoryName, offersWarehouseAction, productName, productNote } from './order-display';
import type { WarehouseAction } from './order-display';
import { craftNames, createGuides, createPage } from './create-docs';
import type { CreateCraft, CreateTask } from './create-docs';
import { outsourcingGuides } from './outsourcing-docs';

/** 点了引导才加载 */
const OutsourcingGuide = defineAsyncComponent(() => import('./outsourcing-guide.vue'));
const UnorderedDialog = defineAsyncComponent(() => import('./modules/unordered-dialog.vue'));

const newFilters = () => ({ search: '', source_group: '', status: '', craft_id: '', factory_id: '', waiting: false });

const progressColumns = [
  {
    field: 'dispatch_progress',
    label: '外发进度',
    hint: '车缝按应发裁片计算，外发部位所需的裁片按实际发出量计入。'
  },
  {
    field: 'receipt_progress',
    label: '入库进度',
    hint: '车缝按部位入库计算。丝印包括回仓和直送车缝，直送不增加仓库库存。'
  }
] as const;

const router = useRouter();
const auth = useAuthStore();
const allowed = (permission: string) => Boolean(auth.user?.is_superuser || auth.hasPermission(permission));

/** 仓库的「委外管理」与车间的「委外加工」是同一份单据：仓库只办理发料和入库，不建单、不打印、不看金额 */
const warehouse = useRoute().meta.outsourcingWorkspace === 'warehouse';
const pageTitle = warehouse ? '委外管理' : '委外加工';

/** 该开还没开的车缝、丝印外协单：还没有单，列表里看不到 */
const todos = useMenuTodoStore();
const crafts: UnorderedCraft[] = ['SEWING', 'SCREEN_PRINTING'];
const unordered = computed(() => (warehouse ? [] : crafts.filter(craft => todos.outsourcing[craft])));
const unorderedOpen = ref<UnorderedCraft>();
onDeactivated(() => {
  unorderedOpen.value = undefined;
});

const canCreatePrint = computed(() => !warehouse && allowed('outsourcing.manage_cutpieceprinting'));
const canViewOrders = computed(() =>
  warehouse
    ? allowed('outsourcing.confirm_dispatch_outsourcingorder') || allowed('outsourcing.confirm_return_outsourcingorder')
    : canCreatePrint.value || allowed('outsourcing.view_outsourcingorder')
);
const canCreateOriginal = computed(() => !warehouse && allowed('outsourcing.add_outsourcingorder'));
const canViewFactories = computed(() => !warehouse && allowed('outsourcing.view_outsourcingfactory'));

const options = ref<UnifiedOutsourcingOptions | null>(null);
const accessDenied = ref(false);

const list = useListPage<UnifiedOutsourcingOrder, ReturnType<typeof newFilters>>({
  filters: newFilters,
  ordering: '',
  fetch: async ({ filters, page, pageSize }) => {
    accessDenied.value = false;
    const result = await fetchUnifiedOutsourcingOrders({
      page,
      page_size: pageSize,
      search: filters.search || undefined,
      status: filters.status || undefined,
      craft_id: filters.craft_id || undefined,
      factory_id: filters.factory_id || undefined,
      source_group: filters.source_group || undefined,
      warehouse_stage: warehouse ? 'all' : undefined,
      waiting: (warehouse && filters.waiting) || undefined
    });
    const { total } = result.meta;
    return { data: result.data, meta: { total, total_pages: Math.max(1, Math.ceil(total / pageSize)) } };
  },
  errorMessage: cause => {
    accessDenied.value = isAxiosError(cause) && cause.response?.status === 403;
    return apiErrorMessage(cause, { fallback: '外发单列表加载失败，请稍后重试。' });
  }
});
const { rows, total, loading, error, draft, state, hasFilters, load } = list;
const cannotCreate = computed(() => !canViewOrders.value || accessDenied.value);

async function loadOptions() {
  try {
    options.value = await fetchUnifiedOutsourcingOptions(warehouse);
  } catch (cause) {
    ElMessage.error(apiErrorMessage(cause, { fallback: '委外筛选项加载失败。' }));
  }
}

function openTubeCreate(category?: 'cutting') {
  router.push(`/workshop/outsourcing/tube/new${category ? `?category=${category}` : ''}`);
}

const printRequest = ref<{ row: UnifiedOutsourcingOrder; kind: OutsourcingPrintKind; previewOnly: boolean } | null>(
  null
);

/** 丝印专权只能看本人经手的单，不能打印 */
const canPrintRow = (row: UnifiedOutsourcingOrder) =>
  !warehouse && row.detail_access !== 'CUT_PIECE_PRINTING' && row.record_type === 'TUBE';
const canPrintSpray = (row: UnifiedOutsourcingOrder) =>
  canPrintRow(row) && ['RAW_PIPE', 'PUBLIC_SEMI', 'TUBE_METAL'].includes(row.source_kind);

const printCommands = {
  'print-processing': { kind: 'processing', previewOnly: false },
  'print-spray': { kind: 'spray', previewOnly: false },
  'pdf-processing': { kind: 'processing', previewOnly: true },
  'pdf-spray': { kind: 'spray', previewOnly: true }
} as const satisfies Record<string, { kind: OutsourcingPrintKind; previewOnly: boolean }>;
type ActionKey = 'detail' | WarehouseAction | keyof typeof printCommands;

const warehouseRequest = ref<{ row: UnifiedOutsourcingOrder; action: WarehouseAction } | null>(null);
const warehouseDialog = ref<InstanceType<typeof WarehouseOutsourcingActionDialog>>();
const canCreate = computed<Record<CreateCraft, boolean>>(() => ({
  POWDER_COATING: canCreateOriginal.value,
  SEWING: canCreateOriginal.value,
  SCREEN_PRINTING: canCreatePrint.value
}));
const createCrafts: CreateCraft[] = ['POWDER_COATING', ...crafts];
const creating = computed(() => createCrafts.filter(craft => canCreate.value[craft]).map(craft => createGuides[craft]));
function startCreate(task: CreateTask, key: string) {
  const craft = createCrafts.find(item => createGuides[item].key === key)!;
  router.push(createPage(craft, task, true));
}
const guiding = ref(false);
function startGuide(row: UnifiedOutsourcingOrder, action: string) {
  guiding.value = true;
  warehouseRequest.value = { row, action: action as WarehouseAction };
}
function closeWarehouseDialog() {
  // 引导只管这一次打开的窗口
  guiding.value = false;
  warehouseRequest.value = null;
}

function warehouseActions(row: UnifiedOutsourcingOrder): Array<RowAction<ActionKey>> {
  const disabled = loading.value || Boolean(warehouseRequest.value);
  const actions: Array<RowAction<ActionKey>> = [];
  if (offersWarehouseAction(row, 'dispatch')) actions.push({ key: 'dispatch', label: '材料发出', disabled });
  if (offersWarehouseAction(row, 'return')) actions.push({ key: 'return', label: '外发入库', disabled });
  return [...actions, { key: 'detail', label: '查看' }];
}

function rowActions(row: UnifiedOutsourcingOrder): Array<RowAction<ActionKey>> {
  if (warehouse) return warehouseActions(row);
  const disabled = loading.value || Boolean(printRequest.value);
  const actions: Array<RowAction<ActionKey>> = [{ key: 'detail', label: '查看' }];
  if (!canPrintRow(row)) return actions;
  const spray = canPrintSpray(row);
  actions.push({ key: 'print-processing', label: '加工单打印', disabled, divided: true });
  if (spray) actions.push({ key: 'print-spray', label: '管材喷塑打印', disabled });
  actions.push({ key: 'pdf-processing', label: '下载加工单 PDF', disabled });
  if (spray) actions.push({ key: 'pdf-spray', label: '下载喷塑 PDF', disabled });
  return actions;
}

function runAction(key: ActionKey, row: UnifiedOutsourcingOrder) {
  if (!rowActions(row).some(action => action.key === key && !action.disabled)) return;
  if (key === 'detail') router.push(unifiedOutsourcingDetailPath(row, warehouse));
  else if (key === 'dispatch' || key === 'return') warehouseRequest.value = { row, action: key };
  else printRequest.value = { row, ...printCommands[key] };
}

watch(
  canViewOrders,
  visible => {
    if (!visible) return;
    load();
    loadOptions();
  },
  { immediate: true }
);
</script>

<template>
  <ElResult
    v-if="!canViewOrders || accessDenied"
    icon="warning"
    :title="warehouse ? '暂无委外管理操作权限' : '暂无委外加工查看权限'"
    sub-title="请联系管理员核对权限"
  />
  <ListPage v-else :title="pageTitle">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
      <DocGuideEntry v-if="warehouse" :guides="outsourcingGuides" @pick="startGuide" />
      <DocGuideEntry v-else :guides="creating" :disabled="cannotCreate" @pick="startCreate" />
      <ElButton v-if="canViewFactories" @click="router.push('/workshop/outsourcing/factories')">加工厂管理</ElButton>
      <template v-if="canCreateOriginal">
        <ElButton type="primary" :icon="Plus" :disabled="cannotCreate" @click="openTubeCreate()">
          新建管材外发单
        </ElButton>
        <ElButton type="primary" :icon="Plus" :disabled="cannotCreate" @click="openTubeCreate('cutting')">
          新建车缝外发单
        </ElButton>
      </template>
      <ElButton
        v-if="canCreatePrint"
        type="primary"
        :icon="Plus"
        @click="router.push({ name: 'cut-piece-printing-new' })"
      >
        新建丝印外发单
      </ElButton>
    </template>

    <template v-if="unordered.length" #notice>
      <TodoNotice
        v-for="craft in unordered"
        :key="craft"
        :text="`${todos.outsourcing[craft]} 张任务该开${craftNames[craft]}外协单，还没开`"
        @open="unorderedOpen = craft"
      />
    </template>

    <template #filters>
      <ListFilters label="筛选外发单" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.search"
          label="搜索外发单号、任务单、产品名称、品号或货号"
          placeholder="搜索单号、产品、货号等"
          @search="list.search"
        />
        <ElSelect v-model="draft.source_group" aria-label="材料来源" placeholder="材料来源：全部" clearable>
          <ElOption v-for="item in options?.source_groups" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
        <ElSelect v-model="draft.status" aria-label="状态" placeholder="状态：全部" clearable>
          <ElOption v-for="item in options?.statuses" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
        <ElSelect v-model="draft.craft_id" aria-label="加工工艺" placeholder="工艺：全部" clearable>
          <ElOption v-for="item in options?.crafts" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
        <ElSelect v-model="draft.factory_id" aria-label="加工厂" placeholder="加工厂：全部" clearable filterable>
          <ElOption v-for="item in options?.factories" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
        <ElCheckbox v-if="warehouse" v-model="draft.waiting" @change="list.search">只看要发料或入库的</ElCheckbox>
      </ListFilters>
      <p v-if="state.filters.factory_id" class="px-20px pb-14px text-12px text-secondary">
        历史单数量仅含所选加工厂；委外总单显示全单累计，状态仍为整单。
      </p>
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="外发单读取失败"
      class="is-two-line"
      row-key="row_key"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="外发单号 / 任务单" width="156" fixed="left">
        <template #default="{ row }">
          <CellLink :to="unifiedOutsourcingDetailPath(row, warehouse)" :text="row.order_number" />
          <span class="block truncate text-12px text-secondary" :title="row.production_task_number">
            {{ row.production_task_number || '—' }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="产品名称" min-width="130">
        <template #default="{ row }"><TitleCell :title="productName(row)" :note="productNote(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="订单颜色" width="84" show-overflow-tooltip>
        <template #default="{ row }">{{ unifiedProductAttribute(row, 'color_name') }}</template>
      </ElTableColumn>
      <ElTableColumn label="工艺 / 材料来源" width="110">
        <template #default="{ row }"><TitleCell :title="row.craft.name" :note="row.source_label" /></template>
      </ElTableColumn>
      <ElTableColumn label="加工厂" min-width="108" show-overflow-tooltip>
        <template #default="{ row }">
          <span :title="row.factory_names.join('、')">{{ factoryName(row) }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="!warehouse" label="计划金额（元）" width="112" align="right" class-name="planned-amount">
        <template #default="{ row }">
          {{ formatOutsourcingMoney(row.planned_amount, row.fees_deferred ? '暂缓' : '未录入') }}
        </template>
      </ElTableColumn>
      <ElTableColumn v-for="column in progressColumns" :key="column.field" :label="column.label" width="98">
        <template #header>
          <ElTooltip :content="column.hint" placement="top">
            <span>{{ column.label }}</span>
          </ElTooltip>
        </template>
        <template #default="{ row }"><ProgressCell :row="row" :field="column.field" :label="column.label" /></template>
      </ElTableColumn>
      <ElTableColumn label="预计回货日" width="94">
        <template #default="{ row }">{{ row.delivery_date || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="84">
        <template #default="{ row }"><StatusTag v-bind="outsourcingStatusTag(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="操作" :width="warehouse ? 150 : 124" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`${row.order_number} 选择操作`"
            :actions="rowActions(row)"
            @select="runAction($event, row)"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合条件的外发单' : '暂无外发单' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
        <span v-else>{{ warehouse ? '新建外发单后在这里办理发料和入库' : '可以从右上角新建外发单' }}</span>
      </template>
    </ListTable>

    <OutsourcingPrintDialog
      v-if="printRequest"
      :record="printRequest.row"
      :kind="printRequest.kind"
      :preview-only="printRequest.previewOnly"
      @close="printRequest = null"
    />
    <WarehouseOutsourcingActionDialog
      v-if="warehouseRequest"
      :key="`${warehouseRequest.row.row_key}:${warehouseRequest.action}`"
      ref="warehouseDialog"
      :record="warehouseRequest.row"
      :action="warehouseRequest.action"
      @closed="closeWarehouseDialog"
      @updated="load"
    />
    <OutsourcingGuide
      v-if="guiding && warehouseRequest && warehouseDialog"
      :key="`guide:${warehouseRequest.row.row_key}:${warehouseRequest.action}`"
      :dialog="warehouseDialog"
      :action="warehouseRequest.action"
      @pick="startGuide($event, warehouseRequest.action)"
      @close="guiding = false"
    />
    <UnorderedDialog v-if="unorderedOpen" :craft="unorderedOpen" @close="unorderedOpen = undefined" />
  </ListPage>
</template>
