<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue';
import type { SelectInstance } from 'element-plus';
import { Guide, Plus } from '@element-plus/icons-vue';
import { useGuidedFields } from '@/hooks/use-guided-start';
import { onGuideRequest } from '@/components/guide/guide-request';
import PagePanel from '@/components/page/page-panel.vue';
import AttributeCell from './modules/attribute-cell.vue';
import { configurationError } from './transfer-errors';
import { CATEGORY_LABELS, catalogKey, displayedFields, fieldLabel, mergeFields } from './transfer-row';
import type { TransferRow } from './transfer-row';
import { localToday, useTransferForm } from './use-transfer-form';

/** 点了引导才加载 */
const TransferGuide = defineAsyncComponent(() => import('./transfer-guide.vue'));

const transfer = useTransferForm();
const guiding = ref(false);
const { canEdit, operatorName, direction, sectionFilter, form, rows, options, categories, loading } = transfer;
const { submitting, blocked, submitError, draftDisabled, canAddRow, catalogs, categoryLoading } = transfer;
onGuideRequest(
  () => (canEdit.value ? ['material-transfer'] : []),
  () => {
    guiding.value = true;
  }
);
const { zonesFor, unitsFor, loadCategory, chooseMaterial, chooseColor, attributeChanged } = transfer;
const { warehouseChanged, chooseSection, addRow, removeRow, copyRow, submit } = transfer;

const actionName = computed(() => (direction.value === 'IN' ? '入库' : '出库'));
const isTube = computed(() => sectionFilter.value === 'tube');
const fieldsByRow = computed(() => new Map(rows.value.map(row => [row.key, displayedFields(row, categories.value)])));
const tableFields = computed(() => mergeFields([...fieldsByRow.value.values()]));
const showsAttribute = (row: TransferRow, key: string) =>
  fieldsByRow.value.get(row.key)?.some(field => field.key === key) === true;
const rowLocked = (row: TransferRow) => draftDisabled.value || row.selectionLoading;

const isFutureDay = (date: Date) =>
  new Intl.DateTimeFormat('en-CA', { year: 'numeric', month: '2-digit', day: '2-digit' }).format(date) > localToday();

const firstMaterialSelect = ref<SelectInstance>();
const setMaterialSelect = (instance: unknown, index: number) => {
  if (index === 0) firstMaterialSelect.value = (instance as SelectInstance | null) ?? undefined;
};
useGuidedFields(
  [{ select: () => firstMaterialSelect.value, filled: () => Boolean(rows.value[0]?.catalogId) }],
  () => canEdit.value && !loading.value
);
</script>

<template>
  <section class="h-full flex-col" data-testid="material-transfers-page">
    <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
      <header class="flex-y-center shrink-0 gap-12px">
        <h1 class="text-20px font-600 leading-28px">材料收发</h1>
        <ElButton v-if="canEdit && !guiding" :icon="Guide" :disabled="draftDisabled" @click="guiding = true">
          教我收发材料
        </ElButton>
      </header>
      <ElAlert
        v-if="!canEdit"
        class="shrink-0"
        title="当前账号没有材料收发权限，请联系管理员开通材料收发权限。"
        type="warning"
        :closable="false"
        show-icon
      />
      <ElAlert
        v-if="blocked"
        class="shrink-0"
        title="本次请求结果尚未确认，页面已锁定。请联系管理员核对单号后再继续。"
        type="error"
        :closable="false"
        show-icon
      />
      <ElAlert
        v-if="submitError && !blocked"
        class="shrink-0"
        :title="submitError"
        type="error"
        :closable="false"
        show-icon
      />

      <PagePanel class="shrink-0" title="基本信息" note="采购之外的盘点、调整和其他材料收发">
        <div class="flex flex-wrap gap-x-24px gap-y-12px">
          <div class="flex-y-center gap-8px">
            <span>收发方向</span>
            <ElSelect
              v-model="direction"
              class="w-104px!"
              aria-label="收发方向"
              :disabled="draftDisabled"
              data-testid="transfer-direction-filter"
            >
              <ElOption value="IN" label="入库" />
              <ElOption value="OUT" label="出库" />
            </ElSelect>
          </div>
          <div class="flex-y-center gap-8px" role="group" aria-label="分区">
            <span>材料分区</span>
            <ElSelect
              :model-value="sectionFilter"
              class="w-128px!"
              data-testid="transfer-section-filter"
              :disabled="draftDisabled"
              @change="chooseSection"
            >
              <ElOption v-for="(label, key) in CATEGORY_LABELS" :key="key" :value="key" :label="label" />
            </ElSelect>
          </div>
          <div class="flex-y-center gap-8px">
            <span>收发日期</span>
            <ElDatePicker
              v-model="form.transferDate"
              class="w-140px!"
              aria-label="收发日期"
              type="date"
              value-format="YYYY-MM-DD"
              :disabled="draftDisabled"
              :disabled-date="isFutureDay"
            />
          </div>
          <div class="flex-y-center gap-8px">
            <span>备注</span>
            <ElInput
              v-model="form.remark"
              class="w-280px!"
              aria-label="备注"
              :disabled="draftDisabled"
              maxlength="3000"
              placeholder="备注（必填）"
            />
          </div>
          <div class="flex-y-center gap-8px" role="group" aria-label="操作人">
            <span class="text-secondary">操作人</span>
            <span>{{ operatorName }}</span>
          </div>
        </div>
      </PagePanel>

      <PagePanel class="shrink-0" title="收发明细" :note="`共 ${rows.length} 行`" flush>
        <template #actions>
          <ElButton :icon="Plus" :disabled="!canAddRow" data-testid="add-transfer-row" @click="addRow">
            添加一行
          </ElButton>
        </template>
        <ElTable v-loading="loading" class="transfer-table" :data="rows" row-key="key">
          <ElTableColumn type="index" label="序号" width="56" fixed="left" />
          <ElTableColumn label="品名" min-width="180" fixed="left">
            <template #default="{ row, $index }">
              <ElSelect
                :ref="instance => setMaterialSelect(instance, $index)"
                v-model="row.catalogId"
                :aria-label="`第 ${$index + 1} 行品名`"
                :disabled="draftDisabled"
                filterable
                clearable
                placeholder="选择品名"
                :loading="categoryLoading[catalogKey(row)] || row.selectionLoading"
                @visible-change="$event && loadCategory(row.category)"
                @change="chooseMaterial(row, $event)"
              >
                <ElOption
                  v-for="item in catalogs[catalogKey(row)] ?? []"
                  :key="item.id"
                  :value="item.id"
                  :label="item.name"
                />
              </ElSelect>
              <small v-if="configurationError(row, categories)" class="mt-2px block text-12px text-warning">
                {{ configurationError(row, categories) }}
              </small>
            </template>
          </ElTableColumn>
          <ElTableColumn
            v-for="field in tableFields"
            :key="field.key"
            :label="fieldLabel(field)"
            :min-width="field.key === 'color' ? 136 : 116"
          >
            <template #default="{ row, $index }">
              <AttributeCell
                v-model:row="rows[$index]"
                :field="field"
                :shown="showsAttribute(row, field.key)"
                :disabled="rowLocked(row)"
                @choose-color="chooseColor(row, $event)"
                @change="attributeChanged(row, field.key)"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="单位" width="88">
            <template #default="{ row }">
              <ElSelect
                v-if="unitsFor(row).length"
                v-model="row.unitId"
                :disabled="rowLocked(row)"
                filterable
                clearable
                placeholder="单位"
              >
                <ElOption v-for="unit in unitsFor(row)" :key="unit.id" :value="unit.id" :label="unit.unit_name" />
              </ElSelect>
              <span v-else>—</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="仓库" min-width="132">
            <template #default="{ row }">
              <ElSelect
                v-model="row.warehouseId"
                :disabled="rowLocked(row) || !row.catalog || Boolean(row.catalog.base_warehouse_id)"
                placeholder="选择仓库"
                @change="warehouseChanged(row)"
              >
                <ElOption
                  v-for="warehouse in options.warehouses"
                  :key="warehouse.id"
                  :value="warehouse.id"
                  :label="warehouse.warehouse_name"
                />
              </ElSelect>
            </template>
          </ElTableColumn>
          <ElTableColumn label="库区" min-width="120">
            <template #default="{ row }">
              <ElSelect v-model="row.zoneId" :disabled="rowLocked(row) || !row.warehouseId" placeholder="选择库区">
                <ElOption v-for="zone in zonesFor(row)" :key="zone.id" :value="zone.id" :label="zone.zone_name" />
              </ElSelect>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="`${actionName}数量`" width="104">
            <template #default="{ row, $index }">
              <ElInput
                v-model="row.quantity"
                :disabled="rowLocked(row)"
                inputmode="decimal"
                :aria-label="`第 ${$index + 1} 行数量`"
                :placeholder="isTube ? '根数' : '数量'"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn v-if="isTube" label="单根长度（米）" width="124">
            <template #default="{ row, $index }">
              <ElInput
                v-model="row.rawLength"
                :disabled="rowLocked(row)"
                inputmode="decimal"
                :aria-label="`第 ${$index + 1} 行单根长度（米）`"
                placeholder="米 / 根"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="104" fixed="right">
            <template #default="{ row }">
              <ElButton
                link
                type="primary"
                aria-label="复制行"
                :disabled="rowLocked(row) || !canAddRow"
                @click="copyRow(row)"
              >
                复制
              </ElButton>
              <ElButton
                link
                type="danger"
                aria-label="删除行"
                :disabled="draftDisabled || rows.length <= 1"
                @click="removeRow(row)"
              >
                删除
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>
    </div>

    <footer class="flex shrink-0 justify-end border-t-1 border-line border-solid bg-surface px-16px py-8px">
      <ElButton
        type="primary"
        :loading="submitting"
        :disabled="draftDisabled"
        data-testid="save-transfer"
        @click="submit"
      >
        保存{{ actionName }}
      </ElButton>
    </footer>
    <TransferGuide v-if="guiding" :form="transfer" @close="guiding = false" />
  </section>
</template>

<style scoped lang="scss">
/* 列会随窗口变宽，输入框不跟着拉长 */
.transfer-table :deep(:is(.el-select, .el-input)) {
  max-width: 200px;
}
</style>
