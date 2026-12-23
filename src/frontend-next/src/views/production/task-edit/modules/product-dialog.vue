<script setup lang="ts">
import { ref } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import InquiryProductDialog from '@/components/inquiries/InquiryProductDialog.vue';
import type { InquiryItem } from '@/types/inquiry';
import type { ProductionTaskOptions, ProductionTaskProduct, ProductionTaskProductInput } from '@/types/productionTask';
import type { ProductConfirmation } from '../use-product-editor';

const visible = defineModel<boolean>({ required: true });
const details = defineModel<ProductionTaskProductInput['details']>('details', { required: true });
defineProps<{
  item: InquiryItem;
  options: ProductionTaskOptions | null;
  editing: boolean;
  imageUrl: string;
  pendingImage: File | null;
  detailFiles: Record<string, File | null>;
  savedProduct?: ProductionTaskProduct;
}>();
const emit = defineEmits<{ confirm: [value: ProductConfirmation]; chooseImage: [key: string, event: Event] }>();
const editor = ref<InstanceType<typeof InquiryProductDialog>>();
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="editing ? '编辑生产产品' : '添加生产产品'"
    :width="1180"
    :height="780"
    :min-width="320"
    :close-on-click-modal="false"
    destroy-on-close
  >
    <InquiryProductDialog
      ref="editor"
      v-model="visible"
      embedded
      hide-embedded-footer
      hide-summary
      business-title="本次生产内容"
      scene="sales-order"
      :item="item"
      :categories="options?.categories || []"
      :units="options?.units || []"
      :colors="options?.colors || []"
      :currencies="[{ code: 'CNY' }]"
      quotation-currency="CNY"
      can-upload
      :close-on-confirm="false"
      :image-url="imageUrl"
      :pending-image="pendingImage"
      @confirm="emit('confirm', $event)"
    >
      <template #before-actions>
        <section class="mt-16px">
          <h3 class="mb-8px text-15px font-600">生产明细</h3>
          <ElTable :data="details" row-key="client_key" empty-text="暂无生产明细">
            <ElTableColumn prop="detail_type" label="类型" width="130" />
            <ElTableColumn prop="category_label" label="类别项" width="140" />
            <ElTableColumn label="需要" width="64">
              <template #default="{ row }">
                <ElCheckbox v-model="row.is_selected" :aria-label="`${row.category_label}是否需要`" />
              </template>
            </ElTableColumn>
            <ElTableColumn label="描述" min-width="240">
              <template #default="{ row }">
                <ElInput v-model="row.description" maxlength="2000" :aria-label="`${row.category_label}描述`" />
              </template>
            </ElTableColumn>
            <ElTableColumn label="明细图片" width="270">
              <template #default="{ row }">
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  :aria-label="`${row.category_label}明细图片`"
                  @change="emit('chooseImage', row.client_key, $event)"
                />
                <span v-if="detailFiles[row.client_key]" class="block text-12px text-secondary">
                  {{ detailFiles[row.client_key]?.name }}
                </span>
                <span
                  v-else-if="savedProduct?.details.find(detail => detail.id === row.client_key)?.image_name"
                  class="block text-12px text-secondary"
                >
                  已有图片，选择新图后替换
                </span>
              </template>
            </ElTableColumn>
          </ElTable>
        </section>
      </template>
    </InquiryProductDialog>
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" @click="editor?.confirm()">{{ editing ? '保存产品资料' : '添加产品' }}</ElButton>
    </template>
  </AppWindowDialog>
</template>
