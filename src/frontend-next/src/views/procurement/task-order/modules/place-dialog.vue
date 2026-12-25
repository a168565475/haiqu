<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { PlaceReview } from '../use-place-order';

/** 下单前的核对：每家几行、多少钱 */
defineProps<{ review: PlaceReview; saving: boolean }>();
const emit = defineEmits<{ close: []; place: [publish: boolean] }>();
</script>

<template>
  <AppWindowDialog
    :model-value="true"
    :title="`下单给 ${review.suppliers.length} 家供应商`"
    :width="560"
    :min-width="290"
    :minimizable="false"
    :show-close="!saving && !review.uncertain"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving && !review.uncertain"
    @update:model-value="value => value || emit('close')"
  >
    <ElTable
      :data="review.suppliers"
      row-key="id"
      max-height="380"
      show-summary
      :summary-method="() => ['合计', `${review.lineCount} 项`, `¥${review.total}`]"
      data-testid="place-suppliers"
    >
      <ElTableColumn prop="name" label="供应商" min-width="200" show-overflow-tooltip />
      <ElTableColumn label="物料" width="90" align="right">
        <template #default="{ row }">{{ row.count }} 项</template>
      </ElTableColumn>
      <ElTableColumn label="金额" width="150" align="right">
        <template #default="{ row }">¥{{ row.amount }}</template>
      </ElTableColumn>
    </ElTable>
    <p v-if="review.rest.length" class="place-rest" data-testid="place-rest">
      还有 {{ review.rest.length }} 项没填全，留着下次再下：{{ review.rest.join('、') }}
    </p>
    <p class="mt-12px text-12px text-secondary">确认后，每家供应商各生成一张供应商采购表，可以直接导出发给对方。</p>
    <p v-if="review.error" class="mt-12px text-danger" role="alert">{{ review.error }}</p>
    <template #footer>
      <div class="w-full flex flex-wrap justify-end gap-8px">
        <template v-if="review.uncertain">
          <ElButton type="primary" :loading="saving" @click="emit('place', review.input.publish)">再试一次</ElButton>
        </template>
        <template v-else>
          <ElButton :disabled="saving" @click="emit('close')">取消</ElButton>
          <ElButton class="ml-0!" :disabled="saving" @click="emit('place', false)">先看采购表再下单</ElButton>
          <ElButton class="ml-0!" type="primary" :loading="saving" @click="emit('place', true)">确认下单</ElButton>
        </template>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.place-rest {
  margin-top: 12px;
  padding: 8px 10px;
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-warning);
  background: var(--erp-color-warning-soft);
}
</style>
