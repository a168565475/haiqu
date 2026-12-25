<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { ArrowDown, Guide } from '@element-plus/icons-vue';
import { formatDateTime, formatQuantity } from '@/utils/format';
import { useAuthStore } from '@/stores/auth';
import UnderlineTabs from '@/components/common/UnderlineTabs.vue';
import { onGuideRequest } from '@/components/guide/guide-request';
import PagePanel from '@/components/page/page-panel.vue';
import type { ConsumableMovement } from '@/types/consumables';
import EditorDialog from './modules/editor-dialog.vue';
import { useConsumables } from './use-consumables';

const PAGE_SIZE = 20;
const directionTabs = { ALL: '全部', IN: '入库', OUT: '出库' };

const auth = useAuthStore();
const canRegister = computed(() => auth.hasPermission('inventory.add_consumablemovement'));
const editor = ref<InstanceType<typeof EditorDialog>>();
onGuideRequest(
  () => (canRegister.value ? ['consumable-in', 'consumable-out'] : []),
  key => {
    // 重新打开会清掉已填的内容
    if (editor.value?.editorOpen) ElMessage.warning('登记窗口已经开着，先把这一笔处理好。');
    else editor.value?.openEditor(key === 'consumable-in', true);
  }
);

const {
  stock,
  stockPage,
  stockTotal,
  stockLoading,
  stockError,
  loadStock,
  changeStockPage,
  historyItem,
  historyDirection,
  history,
  historyPage,
  historyTotal,
  historyLoading,
  historyError,
  loadHistory,
  showHistory,
  changeHistoryDirection,
  changeHistoryPage,
  reloadAfterSave
} = useConsumables();

const historyTitle = computed(() =>
  historyItem.value ? `${historyItem.value.name} · ${historyItem.value.specification}` : '收发明细'
);
const historyNote = computed(() =>
  historyItem.value ? `现存 ${formatQuantity(historyItem.value.available_quantity, historyItem.value.unit)}` : ''
);

/** 从旧台账导入的记录只有原始日期，没有登记时刻 */
function movementTime(row: ConsumableMovement) {
  return row.source_reference ? (row.source_date ?? '—') : formatDateTime(row.created_at);
}

function changeDirectionTab(tab: keyof typeof directionTabs) {
  changeHistoryDirection(tab === 'ALL' ? '' : tab);
}

onMounted(loadStock);
</script>

<template>
  <section class="h-full min-h-0 flex-col gap-12px" aria-label="耗材管理">
    <header class="min-h-32px flex-y-center shrink-0 gap-12px">
      <h1 class="text-20px font-600 leading-28px">耗材管理</h1>
      <div v-if="canRegister" class="ml-auto flex gap-8px" data-testid="consumable-actions">
        <ElDropdown trigger="click" @command="editor?.openEditor($event === 'in', true)">
          <ElButton :icon="Guide">
            教我操作
            <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
          </ElButton>
          <template #dropdown>
            <ElDropdownMenu>
              <ElDropdownItem command="in">教我耗材入库</ElDropdownItem>
              <ElDropdownItem command="out">教我耗材出库</ElDropdownItem>
            </ElDropdownMenu>
          </template>
        </ElDropdown>
        <ElButton type="primary" @click="editor?.openEditor(true)">耗材入库</ElButton>
        <ElButton @click="editor?.openEditor(false)">耗材出库</ElButton>
      </div>
    </header>

    <div class="consumable-workspace">
      <PagePanel class="consumable-pane" title="耗材汇总" note="点一行查看收发明细" flush data-testid="stock-pane">
        <ElAlert v-if="stockError" :title="stockError" type="error" :closable="false">
          <ElButton link type="primary" @click="loadStock">重试</ElButton>
        </ElAlert>
        <div class="min-h-0 flex-1">
          <ElTable
            v-loading="stockLoading"
            class="stock-table"
            :data="stock"
            height="100%"
            row-key="id"
            highlight-current-row
            :current-row-key="historyItem?.id"
            empty-text="暂无耗材库存"
            @row-click="showHistory"
          >
            <ElTableColumn prop="name" label="耗材名称" min-width="120" show-overflow-tooltip />
            <ElTableColumn prop="specification" label="规格" min-width="100" show-overflow-tooltip />
            <ElTableColumn prop="unit" label="单位" width="64" />
            <ElTableColumn label="累计入库" min-width="86" align="right">
              <template #default="{ row }">{{ formatQuantity(row.total_in) }}</template>
            </ElTableColumn>
            <ElTableColumn label="累计出库" min-width="86" align="right">
              <template #default="{ row }">{{ formatQuantity(row.total_out) }}</template>
            </ElTableColumn>
            <ElTableColumn label="现存数量" min-width="86" align="right">
              <template #default="{ row }">
                <strong class="font-600">{{ formatQuantity(row.available_quantity) }}</strong>
              </template>
            </ElTableColumn>
            <ElTableColumn label="操作" width="100" fixed="right">
              <template #default="{ row }">
                <ElButton size="small" type="primary" plain @click.stop="showHistory(row)">查看明细</ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
        </div>
        <footer class="pane-footer">
          <span class="text-secondary">共 {{ stockTotal }} 条</span>
          <ElPagination
            :current-page="stockPage"
            :total="stockTotal"
            :page-size="PAGE_SIZE"
            :pager-count="5"
            layout="prev, pager, next"
            @update:current-page="changeStockPage"
          />
        </footer>
      </PagePanel>

      <PagePanel class="consumable-pane" :title="historyTitle" :note="historyNote" flush data-testid="history-pane">
        <template v-if="historyItem" #actions>
          <UnderlineTabs
            label="收发类型筛选"
            :items="directionTabs"
            :model-value="historyDirection || 'ALL'"
            @update:model-value="changeDirectionTab"
          />
        </template>
        <ElAlert v-if="historyError && historyItem" :title="historyError" type="error" :closable="false">
          <ElButton link type="primary" @click="loadHistory">重试</ElButton>
        </ElAlert>
        <div class="min-h-0 flex-1">
          <div v-if="!historyItem" class="h-full flex-col-center text-secondary">暂无耗材记录</div>
          <ElTable v-else v-loading="historyLoading" :data="history" height="100%" row-key="id">
            <ElTableColumn label="收发时间" width="144">
              <template #default="{ row }">
                <span :title="row.source_reference">{{ movementTime(row) }}</span>
              </template>
            </ElTableColumn>
            <ElTableColumn label="收发" width="64">
              <template #default="{ row }">{{ row.direction === 'IN' ? '入库' : '出库' }}</template>
            </ElTableColumn>
            <ElTableColumn :label="`数量（${historyItem.unit}）`" min-width="96" align="right">
              <template #default="{ row }">{{ formatQuantity(row.quantity) }}</template>
            </ElTableColumn>
            <ElTableColumn label="供应商" min-width="130" show-overflow-tooltip>
              <template #default="{ row }">{{ row.supplier_name || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="单价" min-width="76" align="right">
              <template #default="{ row }">{{ formatQuantity(row.unit_price) }}</template>
            </ElTableColumn>
            <ElTableColumn label="领用人" min-width="84" show-overflow-tooltip>
              <template #default="{ row }">{{ row.recipient_name || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="操作人" min-width="84" show-overflow-tooltip>
              <template #default="{ row }">{{ row.actor_name || '—' }}</template>
            </ElTableColumn>
            <template #empty>
              <div class="flex-col-center gap-8px">
                <span>{{ historyDirection ? '当前筛选下暂无记录' : '暂无收发记录' }}</span>
                <ElButton v-if="historyDirection" @click="changeHistoryDirection('')">查看全部</ElButton>
              </div>
            </template>
          </ElTable>
        </div>
        <footer v-if="historyItem" class="pane-footer">
          <span class="text-secondary">共 {{ historyTotal }} 条</span>
          <ElPagination
            :current-page="historyPage"
            :total="historyTotal"
            :page-size="PAGE_SIZE"
            :pager-count="5"
            layout="prev, pager, next"
            @update:current-page="changeHistoryPage"
          />
        </footer>
      </PagePanel>
    </div>

    <EditorDialog ref="editor" @saved="reloadAfterSave" />
  </section>
</template>

<style scoped lang="scss">
.consumable-workspace {
  display: grid;
  min-height: 0;
  flex: 1;
  gap: 12px;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr);
}

.consumable-pane {
  display: flex;
  min-height: 0;
  flex-direction: column;
  overflow: hidden;

  :deep(> div) {
    display: flex;
    min-height: 0;
    flex: 1;
    flex-direction: column;
  }
}

.stock-table :deep(.el-table__row) {
  cursor: pointer;
}

.pane-footer {
  display: flex;
  height: 48px;
  flex: none;
  align-items: center;
  justify-content: space-between;
  padding: 0 16px;
}
</style>
