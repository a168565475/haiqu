<script setup lang="ts">
import { computed } from 'vue';
import { useBlanks } from '../blanks';
import type { Draft } from '../order-model';
import DateBlank from './date-blank.vue';

/** 交期旁边不印的日期：样品哪天确认好、大概哪天提醒 */
const form = defineModel<Draft>({ required: true });
const blank = useBlanks();
const today = computed(() => form.value.signed_on ?? new Date().toISOString().slice(0, 10));
const readyDate = computed(() => {
  const { delivery_ready_on: start, delivery_days: count } = form.value;
  if (!start || !count) return '';
  const date = new Date(`${start}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + count);
  return `${date.getUTCMonth() + 1}月${date.getUTCDate()}日交货`;
});
</script>

<template>
  <div v-if="form.delivery_kind === 'AFTER_READY' && form.delivery_days">
    哪天确认好的
    <span class="blank is-date">
      <DateBlank v-model="form.delivery_ready_on" :since="today" placeholder="确认了再填" label="哪天确认好的" />
    </span>
    <span v-if="readyDate" data-testid="ready-date">{{ readyDate }}</span>
  </div>
  <div v-else-if="form.delivery_kind === 'TEXT' && form.delivery_text">
    按哪天提醒
    <span v-bind="blank('delivery_rough')" class="blank is-date">
      <DateBlank v-model="form.delivery_on" :since="today" placeholder="大概哪天" label="按哪天提醒" />
    </span>
  </div>
</template>
