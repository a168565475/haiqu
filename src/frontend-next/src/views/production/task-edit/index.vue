<script setup lang="ts">
import { onMounted } from 'vue';
import { formatAmount } from '@/utils/format';
import DetailHeader from '@/components/page/detail-header.vue';
import FormActions from '@/components/page/form-actions.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import InquiryWangEditor from '@/components/InquiryWangEditor.vue';
import { taskStatusTone } from '../task-list/task-status';
import ChangePanel from './modules/change-panel.vue';
import ProductDialog from './modules/product-dialog.vue';
import ProductRows from './modules/product-rows.vue';
import TaskFields from './modules/task-fields.vue';
import { useTaskEdit } from './use-task-edit';

const {
  task,
  options,
  loading,
  saving,
  loadError,
  bomSyncMode,
  form,
  products,
  isTerminal,
  canSave,
  sourceLocked,
  canEditField,
  followerOptions,
  salespersonOptions,
  productAmountCny,
  totalAmountCny,
  quantitySummary,
  changes,
  dirty,
  returnsToDraft,
  statusEffect,
  save,
  load,
  back,
  productFiles,
  productPreviews,
  editorVisible,
  editingId,
  editorItem,
  editorDetails,
  editorDetailFiles,
  editingProduct,
  imageUrl,
  editProduct,
  confirmProduct,
  removeProduct,
  chooseDetailImage
} = useTaskEdit();

onMounted(load);
</script>

<template>
  <PageState :loading="loading" :error="loadError" error-title="生产任务单加载失败" @retry="load">
    <section v-if="task" class="h-full flex-col" aria-label="编辑生产任务单">
      <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
        <DetailHeader
          :title="`编辑生产任务单 ${task.task_number}`"
          :status="{ label: task.status_display, tone: taskStatusTone[task.status] }"
          :facts="[
            { label: '金额', value: formatAmount(totalAmountCny, '¥') },
            { label: '数量', value: quantitySummary || '—' }
          ]"
        >
          <template #actions><ElButton @click="back">返回详情</ElButton></template>
        </DetailHeader>
        <ElAlert v-if="isTerminal" type="info" show-icon :closable="false" title="已完成或已取消的任务不能编辑。" />
        <ElAlert
          v-else-if="returnsToDraft"
          type="warning"
          show-icon
          :closable="false"
          title="修改待确认或已接单的任务后会回到草稿，需重新提交 PMC 确认。"
        />

        <div class="edit-columns">
          <div class="min-w-0 flex-col gap-12px">
            <PagePanel title="任务资料">
              <TaskFields
                v-model="form"
                :followers="followerOptions"
                :salespeople="salespersonOptions"
                :source-order="task.source_sales_order_number || '手动创建（未关联销售订单）'"
                :source-locked="sourceLocked"
                :can-edit="canEditField"
              />
            </PagePanel>
            <PagePanel
              title="生产产品"
              :note="sourceLocked ? '产品和价格随销售订单，只能调整本次生产量' : `${products.length} 项`"
              flush
            >
              <template v-if="!sourceLocked" #actions>
                <ElButton :disabled="!canEditField('products')" @click="editProduct()">添加产品</ElButton>
              </template>
              <ProductRows
                :task-id="task.id"
                :products="products"
                :editable="canEditField('products')"
                :source-locked="sourceLocked"
                :image-url="imageUrl"
                :amount="productAmountCny"
                :has-preview="row => Boolean(productPreviews[row.id])"
                @edit="editProduct"
                @remove="removeProduct"
              />
            </PagePanel>
            <PagePanel title="生产要求">
              <InquiryWangEditor
                v-model="form.special_requirements_html"
                upload-url=""
                upload-etag=""
                :toolbar-keys="['bold', 'italic', 'bulletedList']"
                :show-upload-notice="false"
                :maxlength="4000"
                :inert="!canEditField('special_requirements_html')"
                placeholder="填写生产要求、质量要求和注意事项"
              />
            </PagePanel>
          </div>
          <ChangePanel
            v-model="bomSyncMode"
            class="change-panel"
            :changes="changes"
            :status-effect="statusEffect"
            :show-bom-sync="canEditField('products')"
          />
        </div>
      </div>

      <FormActions
        submit-text="保存修改"
        :submitting="saving"
        :disabled="!canSave || !dirty"
        @cancel="back"
        @submit="save"
      >
        <span class="mr-auto text-secondary" aria-live="polite">{{ dirty ? '有未保存的修改' : '尚未修改' }}</span>
      </FormActions>

      <ProductDialog
        v-model="editorVisible"
        v-model:details="editorDetails"
        :item="editorItem"
        :options="options"
        :editing="Boolean(editingId)"
        :image-url="editingProduct ? imageUrl(editingProduct) : ''"
        :pending-image="productFiles[editingId]?.[0] ?? null"
        :detail-files="editorDetailFiles"
        :saved-product="task.products.find(product => product.id === editingId)"
        @confirm="confirmProduct"
        @choose-image="chooseDetailImage"
      />
    </section>
    <template #actions><ElButton @click="back">返回详情</ElButton></template>
  </PageState>
</template>

<style scoped lang="scss">
.edit-columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 12px;
  align-items: start;
}

.change-panel {
  position: sticky;
  top: 0;
}
</style>
