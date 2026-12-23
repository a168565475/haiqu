<script setup lang="ts">
import { computed } from 'vue';
import type { ScheduleDay } from '@/types/attendance';
import { dayLabels, monthOffset } from './schedule-days';

/** 单击选中某天，双击直接切换工作和休息 */
const props = defineProps<{ month: string; days: ScheduleDay[] }>();
const selectedDate = defineModel<string>({ required: true });
const emit = defineEmits<{ toggle: [day: ScheduleDay] }>();

const weekdays = ['一', '二', '三', '四', '五', '六', '日'];
const blanks = computed(() => monthOffset(props.month));
const workCount = computed(() => props.days.filter(day => day.kind === 'WORK').length);
const restCount = computed(() => props.days.filter(day => day.kind === 'REST').length);
</script>

<template>
  <section>
    <p class="mb-8px flex flex-wrap justify-between gap-8px">
      <strong class="font-600">工作 {{ workCount }} 天，休息 {{ restCount }} 天</strong>
      <span class="text-secondary">单击选中，双击切换工作和休息</span>
    </p>
    <div class="calendar">
      <span v-for="name in weekdays" :key="name" class="text-center text-secondary">{{ name }}</span>
      <span v-for="index in blanks" :key="`blank-${index}`"></span>
      <button
        v-for="day in days"
        :key="day.date"
        type="button"
        :class="`is-${day.kind.toLowerCase()}`"
        :aria-pressed="selectedDate === day.date"
        :aria-label="`${day.date} ${dayLabels[day.kind]}`"
        @click="selectedDate = day.date"
        @dblclick="emit('toggle', day)"
      >
        <span class="block font-600">{{ Number(day.date.slice(-2)) }}</span>
        <small class="block text-12px">{{ dayLabels[day.kind] }}</small>
      </button>
    </div>
  </section>
</template>

<style scoped lang="scss">
.calendar {
  display: grid;
  gap: 4px;
  grid-template-columns: repeat(7, minmax(0, 1fr));
}

button {
  height: 46px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-surface);
  line-height: 18px;

  &.is-work {
    border-color: var(--erp-color-success-border);
    background: var(--erp-color-success-soft);
  }

  &.is-rest {
    color: var(--erp-color-text-secondary);
    background: var(--erp-color-subtle);
  }

  &[aria-pressed='true'] {
    border-color: var(--erp-color-brand);
    box-shadow: 0 0 0 1px var(--erp-color-brand);
  }
}
</style>
