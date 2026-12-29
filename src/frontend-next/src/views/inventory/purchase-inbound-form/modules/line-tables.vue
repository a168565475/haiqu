<script setup lang="ts">
import { computed, shallowRef } from 'vue';
import { focusTableInputBelow } from '@/utils/tableInputFocus';
import { useInboundFormContext } from '../form-context';
import { materialCells, materialColumns, rowSpans, singleSpans } from '../merged-lines';
import { receivingColumns } from '../receiving-columns';
import { weightConversion } from '../receiving-line';
import type { ReceivingRow } from '../receiving-line';
import LineRow from './line-row.vue';
import SourcePicker from './source-picker.vue';

/**
 * 收货明细，按材料类别分组。各类材料的属性列不同，还要跨组按回车往下填，所以用原生 table。
 */
const {
  isDirect,
  isSample,
  mode,
  locked,
  loading,
  loadError,
  selectedOrder,
  materialTables,
  allRowsByRoots,
  pick,
  selection,
  setSelected,
  sharedSizes
} = useInboundFormContext();
const { panelOpen, picked } = pick;

/** 和采购单一样，上下一样的内容合成一格；打样单和采购单收货不合并 */
const tables = computed(() =>
  materialTables.value.map(table => {
    if (!isDirect) return { ...table, spans: table.rows.map(() => singleSpans) };
    const own = table.rows.map(item => item.row);
    const cells = own.map(row => materialCells(row.line));
    const columns = materialColumns(cells);
    const spans = rowSpans({
      category: table.key,
      columns,
      lines: own.map(row => row.line),
      suppliers: sharedSizes('supplierId', own),
      places: sharedSizes('zoneId', own)
    });
    return {
      ...table,
      columns,
      spans,
      rows: table.rows.map((item, index) => ({ ...item, attributes: cells[index]! }))
    };
  })
);
const groups = computed(() =>
  tables.value.map(table => {
    const columns = receivingColumns({
      mode: mode.value,
      attributes: table.columns,
      allRowsByRoots: allRowsByRoots.value
    });
    const checks = selection(table.rows.map(item => item.row));
    return { ...table, checks, headers: columns, width: columns.reduce((total, column) => total + column.width, 0) };
  })
);
const stickyColumns = ['number', 'material'];
const severalGroups = computed(() => groups.value.length > 1);
const emptyText = computed(() => {
  if (loadError.value) return loadError.value;
  if (isDirect) return picked.value.length ? '暂无可入库材料。' : '请选择材料';
  return selectedOrder.value ? '该采购单暂无待收货明细。' : '正在读取采购明细…';
});

const focused = shallowRef<{ row: ReceivingRow; input: HTMLElement }>();
const conversion = computed(() => (focused.value ? weightConversion(focused.value.row, mode.value) : ''));

function moveDown(event: KeyboardEvent) {
  if (!(event.target instanceof HTMLInputElement)) return;
  const inRemark = event.target.closest('.remark-cell');
  focusTableInputBelow(event, inRemark ? '.remark-cell input' : '.quantity-input input');
}
</script>

<template>
  <div class="line-frame">
    <SourcePicker v-if="isDirect && panelOpen" />
    <div
      v-loading="loading"
      class="line-tables"
      :inert="(isDirect && panelOpen) || undefined"
      @keydown.down.enter="moveDown"
    >
      <section
        v-for="group in groups"
        :key="group.key"
        class="receipt-material-group"
        :data-material-category="group.key"
      >
        <h3 v-if="severalGroups || !['ALL', 'TUBE', 'OTHER'].includes(group.key)">{{ group.label }}</h3>
        <table
          class="receiving-table has-select"
          :aria-label="group.label || '采购明细'"
          :style="{ minWidth: `${group.width}px` }"
        >
          <colgroup>
            <col v-for="column in group.headers" :key="column.key" :style="{ width: `${column.width}px` }" />
          </colgroup>
          <thead>
            <tr>
              <template v-for="column in group.headers" :key="column.key">
                <th v-if="column.key === 'select'" class="select-cell">
                  <ElCheckbox
                    :model-value="group.checks.all"
                    :aria-label="severalGroups ? `全选${group.label}` : '全选物料'"
                    :indeterminate="group.checks.some"
                    :disabled="locked || isSample || group.checks.none"
                    @update:model-value="
                      setSelected(
                        group.rows.map(item => item.row),
                        $event === true
                      )
                    "
                  />
                </th>
                <th
                  v-else
                  scope="col"
                  :class="{ num: column.num, [`${column.key}-cell`]: stickyColumns.includes(column.key) }"
                >
                  {{ column.label }}
                </th>
              </template>
            </tr>
          </thead>
          <tbody>
            <LineRow
              v-for="({ row, number, attributes }, index) in group.rows"
              :key="row.line.id"
              :row="row"
              :number="number"
              :attributes="attributes"
              :attribute-labels="group.columns"
              :spans="group.spans[index]!"
              :siblings="group.rows.map(item => item.row)"
              :focused="focused?.row === row"
              :converting="Boolean(conversion)"
              @focus-quantity="focused = { row, input: $event }"
              @blur-quantity="focused = undefined"
            />
            <tr v-if="!group.rows.length">
              <td :colspan="group.headers.length" class="table-empty">{{ emptyText }}</td>
            </tr>
          </tbody>
        </table>
      </section>
      <ElTooltip
        v-if="focused && conversion"
        :key="focused.row.line.id"
        virtual-triggering
        :virtual-ref="focused.input"
        placement="bottom"
        :fallback-placements="[]"
        :enterable="false"
        :visible="true"
        :content="conversion"
      />
    </div>
  </div>
</template>

<style scoped lang="scss">
@use '../../receipt-tables';

// 选材料的面板只盖住表格，不挡住上面的单号和日期
.line-frame {
  position: relative;
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  isolation: isolate;
}

.line-tables {
  @include receipt-tables.scroll-area;

  min-height: 0;
  max-height: none;
  flex: 1;
}

.receiving-table {
  @include receipt-tables.grid;
}
</style>
