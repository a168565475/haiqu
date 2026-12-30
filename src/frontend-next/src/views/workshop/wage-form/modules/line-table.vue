<script setup lang="ts">
import { Delete } from '@element-plus/icons-vue';
import { focusTableInputBelow } from '@/utils/tableInputFocus';
import WageLineColorCell from '@/components/workshop/WageLineColorCell.vue';
import type { WageSchemeLine } from '@/types/workshopReporting';
import { injectWageForm } from '../use-wage-form';
import { orderText, quantityText } from '../wage-line';
import type { FormLine } from '../wage-line';
import PartVariants from './part-variants.vue';

/** 工价明细，全部在表格里直接填；向下键跳到下一行同一列。
    输入框要带 key：列加减时表格会拿旁边列的输入框来用，名称和标记会对不上 */
const {
  form,
  isMetalWorkshop,
  usesParts,
  picksParts,
  usesBomName,
  lineParts,
  operationOptions,
  operationName,
  priceChanged,
  requiredQuantity,
  bomChanged,
  operationChanged,
  productsOf,
  taskProducts,
  removeLine
} = injectWageForm();

const colorLine = (line: FormLine) => ({ source_products: productsOf(line) }) as unknown as WageSchemeLine;
/** 没选部位时算不出数量，和 BOM 缺资料是两回事 */
const needsPart = (line: FormLine) => usesBomName.value && !line.bom_line_id;

/** 引用的历史部位在当前 BOM 里对应不上时，把原名称显示出来 */
function bomPlaceholder(line: FormLine) {
  if (!line.bom_line_id && line.display_name) return `未匹配：${line.display_name}，请选择`;
  if (isMetalWorkshop.value) return '选择部件、材质和规格';
  return picksParts.value && !lineParts.value.length ? '先在上面选部位' : '选择部位';
}
</script>

<template>
  <ElTable
    :data="form.lines"
    class="wage-lines"
    height="100%"
    scrollbar-always-on
    data-testid="wage-lines"
    @keydown.down="focusTableInputBelow"
  >
    <ElTableColumn :label="usesParts ? '部位' : '名称 / 部位'" min-width="212" fixed="left">
      <template #default="{ row }">
        <ElSelect
          v-if="usesBomName"
          v-model="row.bom_line_id"
          filterable
          aria-label="名称 / 部位"
          :data-testid="isMetalWorkshop ? 'metal-bom-display-select' : 'bom-display-select'"
          :placeholder="bomPlaceholder(row)"
          :title="row.display_name"
          @change="bomChanged(row)"
        >
          <ElOption
            v-for="item in lineParts"
            :key="item.id"
            class="part-option"
            :label="item.variants ? item.label : item.display_label || item.label"
            :value="item.id"
          >
            <PartVariants
              v-if="item.variants"
              :label="item.label"
              :variants="item.variants"
              :all-count="lineParts.length > 3 ? taskProducts.length : 0"
            />
          </ElOption>
        </ElSelect>
        <ElInput v-else v-model="row.display_name" aria-label="名称 / 部位" maxlength="200" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="申报工序" min-width="132">
      <template #default="{ row }">
        <ElSelect
          v-model="row.operation_id"
          data-testid="wage-operation-select"
          aria-label="申报工序"
          filterable
          @change="operationChanged(row)"
        >
          <ElOption v-for="item in operationOptions(row.craft_id)" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
      </template>
    </ElTableColumn>
    <ElTableColumn label="颜色" width="104">
      <template #default="{ row }"><WageLineColorCell :line="colorLine(row)" /></template>
    </ElTableColumn>
    <ElTableColumn label="订单数量" width="92" align="right">
      <template #default="{ row }">
        <span data-testid="order-quantity">{{ orderText(productsOf(row)) }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn v-if="usesParts" label="计数方式" width="76">
      <template #default><span data-testid="counting-mode">按套</span></template>
    </ElTableColumn>
    <ElTableColumn label="应做数量" width="88" align="right">
      <template #default="{ row }">
        <span data-testid="required-quantity">
          {{ needsPart(row) ? '先选部位' : quantityText(requiredQuantity(row)) }}
        </span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="制作工序描述" min-width="144">
      <template #default="{ row }">
        <ElInput
          key="description"
          v-model="row.production_description"
          data-testid="wage-production-description-input"
          aria-label="制作工序描述"
          maxlength="500"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="单价" width="92">
      <template #default="{ row }">
        <ElInput
          key="price"
          v-model="row.price"
          data-testid="wage-unit-price"
          :data-operation="operationName(row.operation_id)"
          aria-label="单价"
          inputmode="decimal"
          @update:model-value="priceChanged(row)"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="每件做几次" width="92">
      <template #default="{ row }">
        <ElInput
          key="times"
          v-model="row.times"
          data-testid="wage-times"
          aria-label="每件做几次"
          inputmode="numeric"
          @update:model-value="priceChanged(row)"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="每件总价" width="84" align="right">
      <template #default="{ row }">
        <strong class="font-500" data-testid="wage-line-total">{{ row.declared_price || '—' }}</strong>
      </template>
    </ElTableColumn>
    <ElTableColumn label="以往工价" width="92">
      <template #default="{ row }">
        <ElInput key="previous_price" v-model="row.previous_price" aria-label="以往工价" inputmode="decimal" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="修改工价" width="92">
      <template #default="{ row }">
        <ElInput key="revised_price" v-model="row.revised_price" aria-label="修改工价" inputmode="decimal" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="状态" width="88">
      <template #default="{ row }">
        <ElSelect v-model="row.status" data-testid="wage-line-status" aria-label="状态">
          <ElOption label="正常" value="ACTIVE" />
          <ElOption label="作废" value="VOID" />
        </ElSelect>
      </template>
    </ElTableColumn>
    <ElTableColumn label="备注" min-width="128">
      <template #default="{ row }">
        <ElInput key="note" v-model="row.note" data-testid="wage-line-note-input" aria-label="备注" maxlength="500" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="60" align="center" fixed="right">
      <template #default="{ $index }">
        <ElButton
          link
          type="danger"
          :icon="Delete"
          aria-label="删除明细"
          title="删除明细"
          @click="removeLine($index)"
        />
      </template>
    </ElTableColumn>
    <template #empty>暂无工价明细，可点“添加明细”</template>
  </ElTable>
</template>

<!-- 下拉浮层挂在页面最外面，样式不能加 scoped -->
<style lang="scss">
.el-select-dropdown__item.part-option {
  height: auto;
  min-width: 240px;
  max-width: 420px;
}
</style>

<style scoped lang="scss">
.wage-lines {
  :deep(.cell) {
    padding: 0 6px;
  }

  :deep(th:first-child .cell),
  :deep(td:first-child .cell) {
    padding-left: 16px;
  }

  // 宽屏时列会变宽，输入框不跟着拉长
  :deep(.el-select),
  :deep(.el-input) {
    width: 100%;
    max-width: 200px;
  }
}
</style>
