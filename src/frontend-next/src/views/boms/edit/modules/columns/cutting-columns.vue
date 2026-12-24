<script setup lang="ts">
import { computed } from 'vue';
import { componentDemand, componentKey, componentMaterialValue, setComponentUnit } from '@/utils/bomComposition';
import type { BomLineInput } from '@/types/bom';
import { fabricSourceLabel, selectedSourceLabel } from '../../../bomEditorHelpers';
import { injectBomEditor } from '../../use-bom-editor';
import CellError from './cell-error.vue';
import ComponentName from './component-name.vue';
import LineColumn from './line-column.vue';

const editor = injectBomEditor();
const { bom, activeSection, canEdit, componentSourceLines, componentSourceOptions, lineErrors, touchLine } = editor;
const { aiCreatedByLine, pendingCatalogIds, canReviewCatalog, cuttingQuantities, legacyPipeCuttingValues } = editor;
const { editorReferenceOptions, editorReferenceOptionsLoading } = editor;

const lines = computed(() => activeSection.value?.lines ?? []);
const componentUnits = computed(() => editorReferenceOptions.value?.component_units || []);
/** 旧口径（片/套 × 套/成品）的列只在还有旧明细时出现 */
const hasLegacyCutting = computed(() => lines.value.some(line => !line.component_kind));
const isPart = (line: BomLineInput) => line.component_kind === 'SEWN_PART';
/** 有“待核”“AI 新建”标记时加宽，平时保持窄 */
const nameWidth = computed(() => {
  const marked = (line: BomLineInput) =>
    aiCreatedByLine.value.has(line.id || '') ||
    (canReviewCatalog.value && !line.material_catalog_archived && pendingCatalogIds.value.has(line.id || ''));
  return lines.value.some(marked) ? 330 : 268;
});
const orderDemand = (line: BomLineInput) =>
  line.component_kind
    ? componentDemand(line, lines.value, String(bom.value?.order_quantity || '0'))
    : cuttingQuantities(line).orderPieces || '—';

function selectSource(line: BomLineInput, key: string) {
  const source = componentSourceOptions.value.find(item => componentKey(item) === key);
  line.fabric_source_line_id = source?.id || null;
  line.fabric_source_client_key = source && !source.id ? source.client_key || null : null;
}

function sourceDetails(line: BomLineInput) {
  const fields = [
    ['原料规格', 'specification'],
    ['材质', 'material'],
    ['颜色', 'color'],
    ['色号', 'color_code'],
    ['门幅', 'width']
  ] as const;
  return fields
    .map(([label, field]) => `${label}：${componentMaterialValue(line, componentSourceLines.value, field)}`)
    .join('；');
}

function legacySourceSummary(line: BomLineInput) {
  const value = (field: 'material' | 'color' | 'width') =>
    componentMaterialValue(line, componentSourceLines.value, field);
  return `${value('material')} / ${value('color')} / 门幅 ${value('width')}`;
}
</script>

<template>
  <LineColumn label="部位 / 裁片" :width="nameWidth" fixed="left">
    <template #default="{ row, index }"><ComponentName :line="row" :index="index" /></template>
  </LineColumn>
  <LineColumn label="原料资料" :min-width="220">
    <template #default="{ row }">
      <div v-if="row.component_kind" class="component-source" :title="sourceDetails(row)">
        <ElSelect
          :model-value="row.fabric_source_line_id || row.fabric_source_client_key || ''"
          :disabled="!canEdit"
          filterable
          :clearable="isPart(row)"
          value-on-clear=""
          :placeholder="isPart(row) ? '选择归属面布' : '选择本 BOM 的面料'"
          :aria-label="isPart(row) ? '归属面布' : '来源原料'"
          :class="{ 'is-invalid': lineErrors(row).component_source }"
          @change="selectSource(row, $event)"
        >
          <template #label="{ value, label }">{{ selectedSourceLabel(componentSourceLines, value, label) }}</template>
          <ElOption
            v-for="source in componentSourceOptions"
            :key="componentKey(source)"
            :value="componentKey(source)"
            :label="fabricSourceLabel(source)"
          />
        </ElSelect>
      </div>
      <ElTooltip v-else :content="sourceDetails(row)" placement="top" effect="light">
        <span class="block truncate" tabindex="0">{{ legacySourceSummary(row) }}</span>
      </ElTooltip>
      <CellError :text="lineErrors(row).component_source" />
    </template>
  </LineColumn>
  <LineColumn label="尺寸 / 规格" :min-width="132">
    <template #default="{ row }">
      <ElInput
        v-model="row.specification"
        :disabled="!canEdit"
        maxlength="500"
        :placeholder="isPart(row) ? '填写部位规格' : '必填，不能填 /'"
        :aria-label="isPart(row) ? '部位规格' : row.component_kind ? '裁片尺寸或规格' : '裁剪规格'"
        :aria-required="!isPart(row)"
        :class="{ 'is-invalid': lineErrors(row).specification }"
        @blur="touchLine(row, 'specification')"
      />
      <CellError :text="lineErrors(row).specification" />
    </template>
  </LineColumn>
  <LineColumn label="单件用量" :width="92" align="right">
    <template #default="{ row }">
      <ElInput
        v-if="isPart(row)"
        v-model="row.parts_per_product"
        :disabled="!canEdit"
        inputmode="numeric"
        aria-label="每产品部位数量"
        :class="{ 'is-invalid': lineErrors(row).component_count }"
        title="每件成品所需的部位数量"
        @blur="touchLine(row, 'component_count')"
      />
      <ElInput
        v-else-if="row.component_kind"
        v-model="row.pieces_per_part"
        :disabled="!canEdit"
        inputmode="numeric"
        aria-label="每部位用量"
        :class="{ 'is-invalid': lineErrors(row).component_count }"
        title="每个所属部位所需的裁片用量，按所选单位计数"
        @blur="touchLine(row, 'component_count')"
      />
      <template v-else>—</template>
      <CellError :text="lineErrors(row).component_count" />
    </template>
  </LineColumn>
  <template v-if="hasLegacyCutting">
    <LineColumn label="裁片量（片/套）" :width="124">
      <template #default="{ row }">
        <template v-if="row.component_kind">—</template>
        <template v-else-if="legacyPipeCuttingValues(row)">{{ legacyPipeCuttingValues(row)?.pieces }}</template>
        <ElInput
          v-else
          v-model="row.cutting_pieces_per_set"
          inputmode="numeric"
          :disabled="!canEdit"
          placeholder="待填写"
          aria-label="裁片量（片/套）"
        />
      </template>
    </LineColumn>
    <LineColumn label="每成品套数（套/成品）" :width="164">
      <template #default="{ row }">
        <template v-if="row.component_kind">—</template>
        <template v-else-if="legacyPipeCuttingValues(row)">{{ legacyPipeCuttingValues(row)?.sets }}</template>
        <ElInput
          v-else
          v-model="row.cutting_sets_per_product"
          inputmode="numeric"
          :disabled="!canEdit"
          placeholder="待填写"
          aria-label="每成品套数（套/成品）"
        />
      </template>
    </LineColumn>
    <LineColumn label="订单裁剪套数" :width="112" align="right">
      <template #default="{ row }">{{ row.component_kind ? '—' : cuttingQuantities(row).orderSets || '—' }}</template>
    </LineColumn>
  </template>
  <LineColumn label="订单需求" :width="96" align="right">
    <template #default="{ row }">{{ orderDemand(row) }}</template>
  </LineColumn>
  <LineColumn label="单位" :width="92">
    <template #default="{ row }">
      <ElSelect
        v-if="row.component_kind"
        :model-value="row.unit"
        :disabled="!canEdit"
        :loading="editorReferenceOptionsLoading"
        placeholder="选择单位"
        :aria-label="isPart(row) ? '部位单位' : '裁片单位'"
        @change="setComponentUnit(row, $event)"
      >
        <ElOption v-for="unit in componentUnits" :key="unit.id" :label="unit.unit_name" :value="unit.unit_name" />
      </ElSelect>
      <ElInput
        v-else-if="cuttingQuantities(row).mode === 'legacy'"
        v-model="row.unit"
        :disabled="!canEdit"
        aria-label="单位"
        maxlength="50"
        placeholder="填写单位"
      />
      <template v-else>套</template>
    </template>
  </LineColumn>
</template>

<style scoped lang="scss">
.legacy-name {
  min-width: 0;
  overflow: hidden;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;

  &.has-error {
    text-decoration: underline wavy var(--erp-color-warning);
    text-underline-offset: 3px;
  }
}
</style>
