<script setup lang="ts">
import { computed, ref } from 'vue';
import type { CheckboxValueType } from 'element-plus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ListSearch from '@/components/list/list-search.vue';
import { returnSections } from '@/types/materialReturn';
import type { ReturnSource } from '@/types/materialReturn';
import SourceColumns from '../../material-return-list/modules/source-columns.vue';
import { canSelect, zoneLabel } from '../return-line';

const props = defineProps<{ sources: ReturnSource[] }>();
const emit = defineEmits<{ confirm: [checked: Set<string>] }>();

const visible = ref(false);
const section = ref<keyof typeof returnSections>('PROFILE');
const keyword = ref('');
const checked = ref(new Set<string>());

function matches(row: ReturnSource) {
  return [
    row.material_name,
    row.material_number,
    row.part_name,
    row.specification,
    row.color,
    row.issue_number,
    ...(row.source_issue_numbers ?? []),
    row.zone_name,
    row.workshop_name,
    row.product_name
  ]
    .join(' ')
    .includes(keyword.value.trim());
}

/** 已退清的不列出；未审核领料即使不能登记也列出，让人看到原因 */
const candidates = computed(() =>
  props.sources.filter(
    row => row.section_code === section.value && (row.source_kind === 'REGISTER' || canSelect(row)) && matches(row)
  )
);
const selectableRows = computed(() => candidates.value.filter(canSelect));
const allChecked = computed(
  () => selectableRows.value.length > 0 && selectableRows.value.every(row => checked.value.has(row.source_id))
);

function select(source: ReturnSource, value: boolean) {
  if (!canSelect(source)) return;
  if (value) checked.value.add(source.source_id);
  else checked.value.delete(source.source_id);
}
function toggle(row: ReturnSource) {
  select(row, !checked.value.has(row.source_id));
}
function selectAll(value: CheckboxValueType) {
  selectableRows.value.forEach(row => select(row, Boolean(value)));
}
const rowClass = ({ row }: { row: ReturnSource }) => (checked.value.has(row.source_id) ? 'is-picked' : '');

function open(selectedIds: string[]) {
  checked.value = new Set(selectedIds);
  keyword.value = '';
  const first = props.sources.find(canSelect) ?? props.sources.find(row => row.source_kind === 'REGISTER');
  section.value = first?.section_code ?? 'PROFILE';
  visible.value = true;
}
function completeSelection() {
  emit('confirm', new Set(checked.value));
  visible.value = false;
}

defineExpose({ open, visible, checked, completeSelection });
</script>

<template>
  <AppWindowDialog v-model="visible" title="添加退料材料" width="90vw" :height="620">
    <div class="flex-col gap-12px">
      <div class="flex-y-center flex-wrap gap-12px">
        <label for="return-section">材料分区</label>
        <ElSelect id="return-section" v-model="section" class="w-144px!" aria-label="材料分区">
          <ElOption v-for="(label, code) in returnSections" :key="code" :value="code" :label="label" />
        </ElSelect>
        <ListSearch v-model="keyword" class="w-280px!" label="搜索可退材料" placeholder="规格、领料车间或原领料单号" />
      </div>
      <ElTable
        class="source-table"
        :data="candidates"
        row-key="source_id"
        max-height="440"
        empty-text="当前分区没有符合条件的可退材料"
        :row-class-name="rowClass"
        @row-click="toggle"
      >
        <ElTableColumn width="48" align="center" fixed="left">
          <template #header>
            <ElCheckbox
              :model-value="allChecked"
              :disabled="!selectableRows.length"
              aria-label="全选当前分区材料"
              @change="selectAll"
              @click.stop
            />
          </template>
          <template #default="{ row }">
            <ElCheckbox
              :model-value="checked.has(row.source_id)"
              :disabled="!canSelect(row)"
              :aria-label="`选择${row.material_name}`"
              @change="select(row, Boolean($event))"
              @click.stop
            />
          </template>
        </ElTableColumn>
        <SourceColumns :rows="candidates" quantities>
          <template #receiving-zone="{ row }">
            <span v-if="!canSelect(row)" class="text-secondary">{{ row.limit_reason || '无可用收货库区' }}</span>
            <span v-else-if="row.receiving_zones?.length === 1">{{ zoneLabel(row.receiving_zones[0]!) }}</span>
            <span v-else>加入后选择库区</span>
          </template>
        </SourceColumns>
      </ElTable>
    </div>
    <template #footer>
      <div class="w-full flex-y-center gap-8px">
        <span class="mr-auto text-secondary">已选 {{ checked.size }} 项</span>
        <ElButton @click="visible = false">取消</ElButton>
        <ElButton type="primary" @click="completeSelection">加入本次退料</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.source-table {
  :deep(.el-table__row) {
    cursor: pointer;
  }

  :deep(.is-picked > td.el-table__cell) {
    background: var(--erp-color-selected);
  }
}
</style>
