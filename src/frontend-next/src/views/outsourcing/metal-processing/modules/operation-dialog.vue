<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { P4Source } from '@/types/metalProcessingP4';
import type { DialogMode } from '../use-source-operation';
import QuantityStrip from './quantity-strip.vue';

const props = defineProps<{
  mode: DialogMode | null;
  context: P4Source | null;
  contextLoading: boolean;
  saving: boolean;
  /** 上次提交结果不明：只能重试，不能改内容或关闭 */
  uncertain: boolean;
  submitDisabled: boolean;
  error: string;
}>();
const emit = defineEmits<{ submit: []; close: [] }>();
const completion = defineModel<{ pieces: string; date: string }>('completion', { required: true });
const closing = defineModel<{ remark: string }>('closing', { required: true });

const isCompletion = computed(() => props.mode === 'source-completion');
const locked = computed(() => props.saving || props.uncertain);
const facts = computed(() => {
  const { context } = props;
  if (!context) return [];
  return isCompletion.value
    ? [
        { label: '已领支数', value: context.issued_pieces },
        { label: '累计合格完成', value: context.completed_pieces },
        { label: '本次最多可登记', value: `${context.remaining_completion_pieces ?? '—'} 支` }
      ]
    : [
        { label: '已领', value: context.issued_pieces },
        { label: '已完成', value: context.completed_pieces },
        { label: '已交接', value: context.dispatched_pieces },
        { label: '待外发占用', value: context.reserved_pieces },
        { label: '当前可外发', value: context.available_pieces }
      ];
});
</script>

<template>
  <AppWindowDialog
    :model-value="mode !== null"
    :title="isCompletion ? '登记加工完成' : '来源结清'"
    :width="680"
    destroy-on-close
    :close-on-click-modal="false"
    :show-close="!locked"
    :close-on-press-escape="!locked"
    @update:model-value="$event || emit('close')"
  >
    <div
      v-loading="contextLoading"
      class="min-h-200px flex-col gap-16px"
      :data-testid="isCompletion ? 'source-completion-dialog' : 'source-close-dialog'"
    >
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <template v-if="context">
        <p>
          <strong class="font-600">{{ context.part_name }}</strong>
          <span class="ml-12px text-secondary">
            领料单 {{ context.issue_number }}，原料 {{ context.bar_count ?? '—' }} 根 / {{ context.meters ?? '—' }} 米
          </span>
        </p>
        <QuantityStrip
          :items="facts"
          :data-testid="isCompletion ? 'source-completion-summary' : 'source-close-summary'"
        />
        <ElForm label-position="top" :disabled="locked || contextLoading" @submit.prevent>
          <template v-if="isCompletion">
            <div class="flex gap-16px">
              <ElFormItem label="本次合格完成（支）" required>
                <ElInput
                  v-model="completion.pieces"
                  class="w-168px!"
                  data-testid="source-completion-pieces"
                  inputmode="numeric"
                  placeholder="填写正整数"
                />
              </ElFormItem>
              <ElFormItem label="完成日期" required>
                <ElDatePicker
                  v-model="completion.date"
                  class="w-168px!"
                  data-testid="source-completion-date"
                  type="date"
                  value-format="YYYY-MM-DD"
                />
              </ElFormItem>
            </div>
            <p class="text-secondary">
              只登记实际合格完成支数，累计不能超过已领 {{ context.issued_pieces ?? '—' }}
              支。本次不入半成品仓，也不产生报工计薪或报废记录。
            </p>
          </template>
          <template v-else>
            <p class="mb-12px" data-testid="source-close-difference">
              未完成 {{ context.unfinished_pieces ?? '—' }} 支，完成未交接
              {{ context.unallocated_pieces ?? '—' }} 支。差额保留，不计为报废。
            </p>
            <ElFormItem label="结清备注" required>
              <ElInput
                v-model="closing.remark"
                data-testid="source-close-remark"
                type="textarea"
                :rows="3"
                maxlength="1000"
                show-word-limit
                placeholder="说明该来源停止加工及交接的原因，实际数量和差额保留"
              />
            </ElFormItem>
            <p class="text-secondary">
              仅结清当前金工来源，之后停止登记和继续外发；已交接的外发单继续回货。原实际数量与库存不变。
            </p>
          </template>
        </ElForm>
      </template>
      <p v-else-if="!contextLoading" class="py-40px text-center text-secondary">来源加载失败，请关闭弹窗后重试</p>
    </div>
    <template #footer>
      <ElButton :disabled="locked" @click="emit('close')">取消</ElButton>
      <ElButton
        data-testid="p4-dialog-submit"
        type="primary"
        :loading="saving"
        :disabled="submitDisabled"
        @click="emit('submit')"
      >
        {{ isCompletion ? '确认登记' : '确认结清' }}
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
