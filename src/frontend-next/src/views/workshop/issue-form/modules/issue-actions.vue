<script setup lang="ts">
import { computed } from 'vue';
import type { MaterialRequirement } from '@/types/materialIssue';

/** 底部操作栏：左侧是本次已填的项数，右侧是保存、提交或出库预览 */
const props = defineProps<{
  rows: MaterialRequirement[];
  rawLabel: string;
  /** 本页没有半成品分区时不传 */
  semiLabel?: string;
  editing: boolean;
  direct: boolean;
  saving: boolean;
  canSave: boolean;
  canSubmit: boolean;
}>();
const emit = defineEmits<{ back: []; save: [submit: boolean] }>();

const count = (type: MaterialRequirement['line_type']) => props.rows.filter(row => row.line_type === type).length;
const summary = computed(() => {
  const raw = `${props.rawLabel} ${count('RAW')} 项`;
  return props.semiLabel ? `${raw} · ${props.semiLabel} ${count('SEMI')} 项` : raw;
});
</script>

<template>
  <footer
    class="form-action-footer flex shrink-0 items-center gap-8px border-t-1 border-line border-solid bg-surface px-16px py-8px"
  >
    <strong class="font-600">{{ summary }}</strong>
    <span class="mr-auto min-w-0 truncate text-secondary">
      不同单位的物料{{ semiLabel ? ` / ${semiLabel}` : '' }}，按各自计量单位领料
    </span>
    <ElButton :disabled="saving" @click="emit('back')">{{ editing ? '返回详情' : '返回' }}</ElButton>
    <ElButton v-if="direct" type="primary" :loading="saving" @click="emit('save', true)">出库预览</ElButton>
    <template v-else>
      <ElButton v-if="canSave" :loading="saving" @click="emit('save', false)">保存草稿</ElButton>
      <ElButton
        v-if="canSubmit"
        type="primary"
        data-testid="submit-issue"
        :loading="saving"
        @click="emit('save', true)"
      >
        {{ editing ? '重新提交审核' : '提交仓库审核' }}
      </ElButton>
    </template>
  </footer>
</template>
