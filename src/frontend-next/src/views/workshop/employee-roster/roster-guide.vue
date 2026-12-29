<script setup lang="ts">
import { computed, reactive, watch } from 'vue';
import { usePageActive } from '@/composables/usePageActive';
import { useStepGuide } from '@/hooks/use-step-guide';
import { leaveField, useGuideFinish } from '@/components/guide/guide-finish';
import { markGuideStart } from '@/components/guide/guide-running';
import StepGuide from '@/components/guide/step-guide.vue';
import { rosterFinished, rosterPhases, rosterSteps } from './roster-steps';
import type { EmployeeRoster } from './use-employee-roster';

/** “教我加人、设岗位”：在真实名单上带着做，点了才加载 */
const props = defineProps<{ roster: EmployeeRoster }>();
const emit = defineEmits<{ close: [] }>();

markGuideStart();
const pageActive = usePageActive();
const settled = reactive(new Set<string>());
const finished = computed(() => rosterFinished(props.roster, settled));
const running = computed(
  () => pageActive.value && !finished.value && !props.roster.loading.value && !props.roster.busy.value
);
const { current } = useStepGuide(
  () =>
    rosterSteps(props.roster, {
      line: 0,
      settled,
      settle: key => {
        settled.add(key);
        leaveField();
      },
      release: leaveField
    }),
  () => running.value
);
watch(
  () => props.roster.addForm.visible,
  () => settled.delete('add-names')
);
useGuideFinish(finished, { title: '名单弄好了', message: '接下来到「作业计划」点「员工派工」，给大家分活。' }, () =>
  emit('close')
);
</script>

<template>
  <StepGuide v-if="current" :step="current" :phases="rosterPhases" @close="emit('close')" />
</template>
