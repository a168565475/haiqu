<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { usePageActive } from '@/composables/usePageActive';
import { useStepGuide } from '@/hooks/use-step-guide';
import type { PlanCategory } from '@/types/productionScheduling';
import { leaveField, useGuideFinish } from '../guide/guide-finish';
import PageGuide from '../guide/page-guide.vue';
import { followFocusedRow } from '../guide/table-rows';
import { issuePhases, issueSteps, issueTables, openedColors } from './issue-steps';
import type { MaterialPicker } from './issue-steps';
import type { IssueForm } from './use-issue-form';

/** “教我领料”：在真实的填写页上一步步带着做，点了才加载 */
const props = defineProps<{ issue: IssueForm; materials: MaterialPicker | null }>();
const emit = defineEmits<{ close: [] }>();
const pageActive = usePageActive();
const picking = ref(false);
const line = ref(0);
const settled = ref(new Set<string>());
const planCategory = computed(() => (props.issue.planCategory.value || undefined) as PlanCategory | undefined);

const running = computed(() => {
  const { loading, loadError, contextError, saving, overageReview } = props.issue;
  if (!pageActive.value || [loading, loadError, contextError, picking].some(item => item.value)) return false;
  // 提交时要核对超领，这一步仍要说明
  return !saving.value || Boolean(overageReview.value);
});

function settle(key: string) {
  settled.value = new Set([...settled.value, key]);
}

const { current, focused } = useStepGuide(
  () =>
    issueSteps({
      issue: props.issue,
      picker: props.materials,
      state: { line: line.value, settled: settled.value },
      actions: {
        release: leaveField,
        settle: key => {
          settle(key);
          leaveField();
        },
        closeColors: (key, area) => {
          settle(key);
          leaveField();
          // 浮层点外面才收起
          if (openedColors(area)) document.querySelector<HTMLElement>(`${area} .color-count-trigger`)?.click();
        },
        takeDirect: rows => {
          rows.forEach(row => {
            row.source_kind = 'CUTTING_DIRECT';
          });
        },
        changeTask: () => {
          picking.value = true;
        }
      }
    }),
  () => running.value
);
followFocusedRow(focused, issueTables, line);
// 每次重新打开选料窗口，都从头问一遍要领哪几样
watch(
  () => props.materials?.visible,
  visible => {
    if (visible) settled.value = new Set([...settled.value].filter(key => key.startsWith('sets:')));
  }
);
useGuideFinish(
  props.issue.submitted,
  { title: '领料单交上去了', message: '等仓库审核发料。在「车间领料」里能看到进度。' },
  () => emit('close')
);
</script>

<template>
  <PageGuide
    v-model:picking="picking"
    :step="current"
    :phases="issuePhases"
    topic="issue"
    :category="planCategory"
    @close="emit('close')"
  />
</template>
