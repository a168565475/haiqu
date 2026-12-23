<script setup lang="ts">
import { computed } from 'vue';
import {
  componentDemand,
  componentKey,
  componentMaterialValue,
  setComponentParent,
  setComponentUnit
} from '@/utils/bomComposition';
import type { BomLineInput } from '@/types/bom';
import BomCuttingCatalogSelect from '../../../BomCuttingCatalogSelect.vue';
import BomMaterialName from '../../../BomMaterialName.vue';
import { fabricSourceLabel, selectedSourceLabel } from '../../../bomEditorHelpers';
import { injectBomEditor } from '../../use-bom-editor';
import ImageColumn from './image-column.vue';
import InputColumn from './input-column.vue';
import LineColumn from './line-column.vue';

const editor = injectBomEditor();
const { bom, activeSection, selectedLineIndex, canEdit, componentSourceLines, componentSourceOptions } = editor;
const { aiCreatedByLine, pendingCatalogIds, canReviewCatalog, cuttingQuantities, legacyPipeCuttingValues } = editor;
const { editorReferenceOptions, editorReferenceOptionsLoading, requestComponentType, catalogRefreshKey } = editor;
const { canAddCatalogName, canEditCatalogAttributes, updateCatalogDraftVersions } = editor;

const lines = computed(() => activeSection.value?.lines ?? []);
const componentUnits = computed(() => editorReferenceOptions.value?.component_units || []);
const componentParts = computed(() => lines.value.filter(line => line.component_kind === 'SEWN_PART'));
/** 旧口径（片/套 × 套/成品）的列只在还有旧明细时出现 */
const hasLegacyCutting = computed(() => lines.value.some(line => !line.component_kind));
const isPart = (line: BomLineInput) => line.component_kind === 'SEWN_PART';
const isPending = (line: BomLineInput) => canReviewCatalog.value && pendingCatalogIds.value.has(line.id || '');
const aiCreated = (line: BomLineInput) => aiCreatedByLine.value.get(line.id || '');
const orderDemand = (line: BomLineInput) =>
  line.component_kind
    ? componentDemand(line, lines.value, String(bom.value?.order_quantity || '0'))
    : cuttingQuantities(line).orderPieces || '—';

/** 旧裁片的用量问题在品名上提示 */
function legacyError(line: BomLineInput) {
  const quantities = cuttingQuantities(line);
  return quantities.mode === 'legacy' ? '' : quantities.error || '';
}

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
  <LineColumn label="类型" :width="100" fixed="left">
    <template #default="{ row }">
      <ElSelect
        :model-value="row.component_kind || ''"
        :disabled="!canEdit"
        placeholder="待设置"
        aria-label="类型"
        @change="requestComponentType(row, $event)"
      >
        <ElOption label="部位" value="SEWN_PART" />
        <ElOption label="裁片" value="CUT_PIECE" />
      </ElSelect>
    </template>
  </LineColumn>
  <LineColumn label="品名" :min-width="170" fixed="left">
    <template #default="{ row, index }">
      <div class="flex-y-center gap-6px">
        <BomCuttingCatalogSelect
          v-if="row.component_kind"
          class="max-w-200px min-w-0 flex-1"
          :line="row"
          :refresh-key="catalogRefreshKey"
          :disabled="!canEdit"
          :can-add-catalog-name="canAddCatalogName"
          :can-edit-catalog-attributes="canEditCatalogAttributes"
          lazy
          @focusin="selectedLineIndex = index"
          @catalog-attribute-added="updateCatalogDraftVersions"
        />
        <ElTooltip v-else-if="legacyError(row)" placement="top-start" effect="light" :show-after="100">
          <template #content>
            <span role="alert">{{ legacyError(row) }}</span>
          </template>
          <span class="legacy-name has-error" tabindex="0">{{ row.part_name || '—' }}</span>
        </ElTooltip>
        <span v-else class="legacy-name">{{ row.part_name || '—' }}</span>
        <BomMaterialName :pending="isPending(row)" :ai-created="aiCreated(row)" />
      </div>
    </template>
  </LineColumn>
  <LineColumn label="所属部位" :min-width="124">
    <template #default="{ row }">
      <ElSelect
        v-if="row.component_kind === 'CUT_PIECE'"
        :model-value="row.parent_part_id || row.parent_part_client_key || ''"
        :disabled="!canEdit"
        placeholder="选择部位"
        aria-label="所属部位"
        @change="setComponentParent(row, $event, lines)"
      >
        <ElOption
          v-for="part in componentParts"
          :key="componentKey(part)"
          :value="componentKey(part)"
          :label="part.part_name || '未选择品名的部位'"
        />
      </ElSelect>
      <template v-else>—</template>
    </template>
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
      />
    </template>
  </LineColumn>
  <LineColumn label="单件用量" :width="92">
    <template #default="{ row }">
      <ElInput
        v-if="isPart(row)"
        v-model="row.parts_per_product"
        :disabled="!canEdit"
        inputmode="numeric"
        aria-label="每产品部位数量"
        title="每件成品所需的部位数量"
      />
      <ElInput
        v-else-if="row.component_kind"
        v-model="row.pieces_per_part"
        :disabled="!canEdit"
        inputmode="numeric"
        aria-label="每部位用量"
        title="每个所属部位所需的裁片用量，按所选单位计数"
      />
      <template v-else>—</template>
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
  <InputColumn label="备注" field="notes" :min-width="140" :maxlength="500" />
  <ImageColumn />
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
