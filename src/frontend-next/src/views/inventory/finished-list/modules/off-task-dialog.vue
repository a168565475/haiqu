<script setup lang="ts">
import { ElMessageBox } from 'element-plus';
import { Plus } from '@element-plus/icons-vue';
import { matchesPinyinSearch } from '@/utils/pinyinSearch';
import { focusTableInputBelow } from '@/utils/tableInputFocus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { OffTaskProduct } from '@/types/offTaskReceipts';
import { useOffTaskForm } from '../use-off-task-form';
import type { OffTaskRow } from '../use-off-task-form';
import PlaceSelect from './place-select.vue';

/** 不在生产任务单里的成品入库：一行一个产品，确认后直接进库存 */
const emit = defineEmits<{ submitted: [] }>();
const form = useOffTaskForm();
const { visible, loading, saving, error, date, rows, options, places, usedRows, dirty, isWrong } = form;
defineExpose({ open: form.open });

type Suggest<T> = (items: T[]) => void;
type ProductChoice = OffTaskProduct & { value: string };
const suggestProducts = (text: string, show: Suggest<ProductChoice>) =>
  show(
    options.value.products
      .filter(
        item =>
          matchesPinyinSearch(item.name, item.pinyin, text) ||
          matchesPinyinSearch(item.product_code, item.item_number, text)
      )
      .map(item => ({ ...item, value: item.name }))
  );
const suggestColors = (row: OffTaskRow) => (text: string, show: Suggest<{ value: string }>) =>
  show((row.product?.colors ?? []).filter(value => value.includes(text.trim())).map(value => ({ value })));
const productNote = (item: OffTaskProduct) =>
  [item.specification, item.product_code, item.item_number].filter(Boolean).join(' · ');
const isFuture = (day: Date) => day.getTime() > Date.now();

async function close(done: () => void) {
  if (saving.value) return;
  if (dirty.value) {
    try {
      await ElMessageBox.confirm('填的内容还没入库，关掉就没有了。', '要关掉吗？', {
        type: 'warning',
        confirmButtonText: '关掉',
        cancelButtonText: '继续填'
      });
    } catch {
      return;
    }
  }
  done();
}
async function submit() {
  if (await form.submit()) emit('submitted');
}
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    title="成品入库 · 不在任务单里"
    width="92vw"
    :height="600"
    destroy-on-close
    :close-on-click-modal="false"
    :before-close="close"
  >
    <div v-loading="loading" class="flex-col gap-12px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon>
        <ElButton v-if="!places.length" link type="primary" @click="form.load">重新读取</ElButton>
      </ElAlert>
      <div class="flex-y-center gap-8px">
        <span class="text-secondary">入库日期</span>
        <ElDatePicker
          v-model="date"
          class="w-140px!"
          type="date"
          value-format="YYYY-MM-DD"
          aria-label="入库日期"
          :clearable="false"
          :disabled="saving"
          :disabled-date="isFuture"
        />
      </div>
      <div class="off-task-table" @keydown.down.enter="focusTableInputBelow">
        <ElTable :data="rows" row-key="key">
          <ElTableColumn type="index" label="序" width="48" align="center" />
          <ElTableColumn label="原单号" min-width="128">
            <template #default="{ row, $index }">
              <ElInput
                v-model="row.orderNumber"
                maxlength="50"
                :class="{ 'is-wrong': isWrong(row, 'orderNumber') }"
                :disabled="saving"
                :aria-label="`第 ${$index + 1} 行原单号`"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="产品" min-width="180">
            <template #default="{ row, $index }">
              <ElAutocomplete
                v-model="row.name"
                class="w-full"
                maxlength="200"
                placeholder="选产品，没有就直接填"
                :fetch-suggestions="suggestProducts"
                :debounce="0"
                :class="{ 'is-wrong': isWrong(row, 'name') }"
                :disabled="saving"
                :aria-label="`第 ${$index + 1} 行产品`"
                fit-input-width
                popper-class="off-task-products"
                @select="form.chooseProduct(row, $event as ProductChoice)"
              >
                <template #default="{ item }">
                  <div class="ellipsis-text">{{ item.name }}</div>
                  <div class="ellipsis-text text-12px text-secondary" :title="productNote(item as ProductChoice)">
                    {{ productNote(item as ProductChoice) || '—' }}
                  </div>
                </template>
              </ElAutocomplete>
            </template>
          </ElTableColumn>
          <ElTableColumn label="规格" min-width="136">
            <template #default="{ row, $index }">
              <ElInput
                v-model="row.specification"
                maxlength="300"
                :disabled="saving"
                :aria-label="`第 ${$index + 1} 行规格`"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="颜色" min-width="108">
            <template #default="{ row, $index }">
              <ElAutocomplete
                v-model="row.color"
                class="w-full"
                maxlength="200"
                :fetch-suggestions="suggestColors(row)"
                :debounce="0"
                :disabled="saving"
                :aria-label="`第 ${$index + 1} 行颜色`"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="单位" width="90">
            <template #default="{ row, $index }">
              <ElSelect
                v-model="row.unitId"
                filterable
                placeholder=""
                :class="{ 'is-wrong': isWrong(row, 'unitId') }"
                :disabled="saving"
                :aria-label="`第 ${$index + 1} 行单位`"
              >
                <ElOption v-for="unit in options.units" :key="unit.id" :label="unit.unit_name" :value="unit.id" />
              </ElSelect>
            </template>
          </ElTableColumn>
          <ElTableColumn label="入库数量" width="106" align="right">
            <template #default="{ row, $index }">
              <ElInput
                v-model="row.quantity"
                class="is-number"
                inputmode="numeric"
                :class="{ 'is-wrong': isWrong(row, 'quantity') }"
                :disabled="saving"
                :aria-label="`第 ${$index + 1} 行入库数量`"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="每箱数量" width="106" align="right">
            <template #default="{ row, $index }">
              <ElInput
                v-model="row.perBox"
                class="is-number"
                inputmode="numeric"
                placeholder="选填"
                :class="{ 'is-wrong': isWrong(row, 'perBox') }"
                :disabled="saving"
                :aria-label="`第 ${$index + 1} 行每箱数量`"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="库位" min-width="122">
            <template #default="{ row, $index }">
              <PlaceSelect
                v-model="row.locationId"
                :places="places"
                :class="{ 'is-wrong': isWrong(row, 'locationId') }"
                :disabled="saving"
                :aria-label="`第 ${$index + 1} 行库位`"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="66" fixed="right">
            <template #default="{ row }">
              <ElButton link type="danger" :disabled="saving" @click="form.removeRow(row)">删除</ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </div>
      <div><ElButton :icon="Plus" :disabled="saving" @click="form.addRow">加一行</ElButton></div>
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="close(() => (visible = false))">取消</ElButton>
      <ElButton
        type="primary"
        data-testid="submit-off-task"
        :loading="saving"
        :disabled="loading || !places.length || !usedRows.length"
        @click="submit"
      >
        确认入库
      </ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.off-task-table {
  .is-number :deep(input) {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }

  .is-wrong :deep(.el-input__wrapper),
  .is-wrong :deep(.el-select__wrapper),
  .is-wrong.el-input :deep(.el-input__wrapper) {
    box-shadow: 0 0 0 1px var(--erp-color-danger) inset;
  }
}
</style>

<style lang="scss">
.off-task-products li {
  padding-block: 4px;
  line-height: 20px;
}
</style>
