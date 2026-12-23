<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FactList from '@/components/page/fact-list.vue';
import type { ProductSummary } from '../create-model';
import ReviewLines from './review-lines.vue';

/** 建单前的最后核对：资料、产品和金额，在这里选存草稿还是直接提交 */
const visible = defineModel<boolean>({ required: true });
defineProps<{
  facts: Array<{ label: string; value: string }>;
  rows: ProductSummary[];
  hint: string;
  quantity: string;
  amount: string;
  submitting: boolean;
  /** 保存失败的原因，改好或重试前一直显示 */
  error: string;
  /** 需要 PMC 确认；关闭该流程时直接建单 */
  pmcApproval: boolean;
  /** 导入的单据只能先存草稿 */
  draftOnly: boolean;
}>();
const emit = defineEmits<{ save: [submitToPmc: boolean] }>();
</script>

<template>
  <AppWindowDialog
    :model-value="visible"
    title="核对生产任务单"
    :width="960"
    :min-width="290"
    :minimizable="false"
    :show-close="!submitting"
    :close-on-click-modal="false"
    :close-on-press-escape="!submitting"
    @update:model-value="value => value || (visible = false)"
  >
    <FactList class="review-facts" :facts="facts" :label-width="80" />
    <ReviewLines class="mt-16px" :rows="rows" />
    <p class="mt-12px text-secondary">{{ hint }}</p>
    <ElAlert v-if="error" class="mt-12px" type="error" show-icon :closable="false" :title="error" />
    <template #footer>
      <div class="w-full flex flex-wrap items-center gap-8px">
        <span class="mr-auto">
          <span class="mr-8px text-secondary">本次生产</span>
          {{ quantity }}
          <span class="ml-24px mr-8px text-secondary">本次金额</span>
          <strong class="font-600">¥ {{ amount }}</strong>
        </span>
        <ElButton :disabled="submitting" @click="visible = false">返回修改</ElButton>
        <ElButton v-if="!pmcApproval" type="primary" :loading="submitting" @click="emit('save', false)">
          创建任务单
        </ElButton>
        <template v-else>
          <ElButton :type="draftOnly ? 'primary' : undefined" :loading="submitting" @click="emit('save', false)">
            保存草稿
          </ElButton>
          <ElButton v-if="!draftOnly" type="primary" :loading="submitting" @click="emit('save', true)">
            保存并提交 PMC
          </ElButton>
        </template>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.review-facts {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 8px 24px;
}
</style>
