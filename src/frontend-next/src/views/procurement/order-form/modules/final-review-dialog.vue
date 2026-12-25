<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { useOrderFormContext } from '../form-context';

/** 确认采购前的核对：按供应商合计 */
const { finalReview, lines, totalAmount, saving, closeFinalReview, submitFinalReview } = useOrderFormContext();
const rows = computed(() => finalReview.value?.suppliers ?? []);
</script>

<template>
  <AppWindowDialog
    v-if="finalReview"
    :model-value="true"
    title="确认采购"
    :width="560"
    :min-width="290"
    :minimizable="false"
    :show-close="!saving"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    @update:model-value="value => value || closeFinalReview()"
  >
    <div class="mb-12px flex flex-wrap items-center justify-between gap-8px">
      <strong class="text-15px font-600">
        共 {{ lines.length }} 项，合计
        <span data-testid="review-total">¥ {{ totalAmount }}</span>
      </strong>
      <span class="text-secondary">确认后生成各供应商的采购表草稿</span>
    </div>
    <ElTable :data="rows" row-key="id" max-height="460">
      <ElTableColumn prop="name" label="供应商" min-width="220" show-overflow-tooltip />
      <ElTableColumn label="明细" width="90" align="right">
        <template #default="{ row }">{{ row.count }} 项</template>
      </ElTableColumn>
      <ElTableColumn label="金额" width="150" align="right">
        <template #default="{ row }">¥ {{ row.amount }}</template>
      </ElTableColumn>
    </ElTable>
    <p v-if="finalReview.error" class="mt-12px text-danger" role="alert">{{ finalReview.error }}</p>
    <template #footer>
      <div class="w-full flex justify-end gap-8px">
        <ElButton :disabled="saving" @click="closeFinalReview">返回修改</ElButton>
        <ElButton type="primary" :loading="saving" @click="submitFinalReview">确认采购</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
