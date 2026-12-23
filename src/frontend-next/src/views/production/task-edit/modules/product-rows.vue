<script setup lang="ts">
import { productionTaskBusinessFileUrl } from '@/api/productionTasks';
import { formatAmount } from '@/utils/format';
import TitleCell from '@/components/list/title-cell.vue';
import ProductImage from '@/components/products/ProductImage.vue';
import type { EditableProduct } from '../edit-model';

/** 数量、单价直接在表格里改，其他资料在“编辑资料”窗口改 */
const props = defineProps<{
  taskId: string;
  products: EditableProduct[];
  editable: boolean;
  sourceLocked: boolean;
  imageUrl: (row: EditableProduct) => string;
  amount: (row: EditableProduct) => string;
  /** 有待上传主图时，原主图也作为附图显示 */
  hasPreview: (row: EditableProduct) => boolean;
}>();
const emit = defineEmits<{ edit: [row: EditableProduct]; remove: [row: EditableProduct] }>();

const asRow = (row: unknown) => row as EditableProduct;
const extraImages = (row: EditableProduct) => row.payload.retained_image_ids.slice(props.hasPreview(row) ? 0 : 1);
</script>

<template>
  <ElTable :data="products" row-key="id" default-expand-all>
    <ElTableColumn type="expand" width="36">
      <template #default="{ row }">
        <div class="flex gap-16px py-10px pl-52px pr-16px">
          <label class="min-w-0 flex-1">
            <span class="mb-4px block text-secondary">包装要求</span>
            <ElInput
              v-model="row.payload.packaging_method"
              type="textarea"
              :rows="2"
              maxlength="3000"
              :aria-label="`${row.productName}包装要求`"
              :disabled="sourceLocked || !editable"
            />
          </label>
          <label class="min-w-0 flex-1">
            <span class="mb-4px block text-secondary">生产要求</span>
            <ElInput
              v-model="row.payload.special_requirements"
              type="textarea"
              :rows="2"
              maxlength="3000"
              :aria-label="`${row.productName}生产要求`"
              :disabled="sourceLocked || !editable"
            />
          </label>
          <div v-if="extraImages(asRow(row)).length" class="flex flex-wrap content-start gap-8px" aria-label="产品附图">
            <ProductImage
              v-for="imageId in extraImages(asRow(row))"
              :key="imageId"
              :src="productionTaskBusinessFileUrl(taskId, imageId)"
              :name="`${row.productName}附图`"
            />
          </div>
        </div>
      </template>
    </ElTableColumn>
    <ElTableColumn label="图片" width="68">
      <template #default="{ row }"><ProductImage :src="imageUrl(asRow(row))" :name="row.productName" /></template>
    </ElTableColumn>
    <ElTableColumn label="产品" min-width="190">
      <template #default="{ row }">
        <TitleCell
          :title="row.productName"
          :note="[row.colorLabel, row.specification, row.payload.material].filter(Boolean).join('，')"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="本次生产量" width="168">
      <template #default="{ row }">
        <ElInput
          v-model="row.quantity"
          class="pt-6px"
          inputmode="numeric"
          :aria-label="`${row.productName}本次生产量`"
          :disabled="!editable"
        >
          <template #append>{{ row.unitName }}</template>
        </ElInput>
        <span
          v-if="row.sourceLocked && row.maxQuantity !== null && row.maxQuantity !== undefined"
          class="block pb-4px text-12px text-secondary"
        >
          上限 {{ row.maxQuantity }} {{ row.unitName }}
        </span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="人民币单价" width="132" align="right">
      <template #default="{ row }">
        <ElInput
          v-if="!row.sourceLocked && row.isCny"
          v-model="row.unitPriceCny"
          inputmode="decimal"
          :aria-label="`${row.productName}人民币单价`"
          :disabled="!editable"
        />
        <span v-else>{{ formatAmount(row.unitPriceCny, '¥') }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="人民币金额" width="128" align="right">
      <template #default="{ row }">{{ formatAmount(amount(asRow(row)), '¥') }}</template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="148">
      <template #default="{ row }">
        <span v-if="sourceLocked" class="text-secondary">随销售订单</span>
        <template v-else>
          <ElButton link type="primary" :disabled="!editable || !row.isCny" @click="emit('edit', asRow(row))">
            编辑资料
          </ElButton>
          <ElButton
            link
            type="danger"
            :disabled="!editable || Boolean(row.deletionReason)"
            @click="emit('remove', asRow(row))"
          >
            删除
          </ElButton>
          <p v-if="row.deletionReason" class="text-12px text-secondary">{{ row.deletionReason }}</p>
          <p v-if="!row.isCny" class="text-12px text-secondary">历史外币产品，单价不可修改</p>
        </template>
      </template>
    </ElTableColumn>
    <template #empty>暂无产品，请点“添加产品”。</template>
  </ElTable>
</template>
