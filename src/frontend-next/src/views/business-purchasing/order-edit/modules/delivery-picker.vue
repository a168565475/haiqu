<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type { DeliveryKind } from '@/types/businessPurchasing';

/** 交期的四种写法：左边是哪一种，右边点一下就填好。打字时左边跟着认出来的走 */
const props = defineProps<{
  kind: DeliveryKind;
  on: string | null;
  days: number | null;
  since: string;
  hasDeposit: boolean;
}>();
const emit = defineEmits<{ pick: [text: string] }>();

const KINDS: { value: DeliveryKind; label: string }[] = [
  { value: 'DATE', label: '定好哪天' },
  { value: 'AFTER_READY', label: '样品确认后几天' },
  { value: 'TEXT', label: '大概时间' },
  { value: 'BATCHES', label: '分几批交' }
];
const shown = ref<DeliveryKind>('DATE');
watch(
  () => props.kind,
  kind => (shown.value = kind),
  { immediate: true }
);

const typedDays = ref('');
const useTyped = () => {
  const days = Number(typedDays.value);
  if (Number.isInteger(days) && days > 0 && days < 1000) emit('pick', `${days}天`);
};

/** 从签约下个月起列五个月 */
const months = computed(() => {
  const start = new Date(`${props.since}T00:00:00Z`);
  return [1, 2, 3, 4, 5].map(offset => {
    const date = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + offset, 1));
    return `${date.getUTCFullYear()}年${date.getUTCMonth() + 1}月`;
  });
});
const PARTS = ['上旬', '中旬', '底前', '左右'];
</script>

<template>
  <div class="delivery-picker">
    <div class="delivery-kinds" role="tablist" aria-label="交期的写法">
      <button
        v-for="row in KINDS"
        :key="row.value"
        type="button"
        role="tab"
        :aria-selected="shown === row.value"
        @click="shown = row.value"
      >
        {{ row.label }}
      </button>
    </div>
    <div class="delivery-choices" role="tabpanel">
      <ElDatePickerPanel
        v-if="shown === 'DATE'"
        :model-value="(kind === 'DATE' && on) || ''"
        value-format="YYYY-MM-DD"
        :border="false"
        @update:model-value="$event && emit('pick', String($event))"
      />
      <template v-else-if="shown === 'AFTER_READY'">
        <p>{{ hasDeposit ? '定金付清、' : '' }}唛头和样品都确认好，从那天起</p>
        <div class="delivery-grid is-days">
          <ElButton
            v-for="count in [25, 30, 35, 40, 45, 60]"
            :key="count"
            :type="kind === 'AFTER_READY' && days === count ? 'primary' : ''"
            @click="emit('pick', `${count}天`)"
          >
            {{ count }}天内
          </ElButton>
        </div>
        <div class="flex-y-center gap-8px">
          <ElInput
            v-model="typedDays"
            class="w-72px!"
            inputmode="numeric"
            placeholder="别的"
            aria-label="几天"
            @keydown.enter.prevent="useTyped"
          />
          天内
          <ElButton :disabled="!typedDays" @click="useTyped">填上</ElButton>
        </div>
      </template>
      <template v-else-if="shown === 'TEXT'">
        <div v-for="month in months" :key="month" class="delivery-month">
          <span>{{ month }}</span>
          <ElButton v-for="part in PARTS" :key="part" size="small" @click="emit('pick', `${month}${part}完货`)">
            {{ part }}
          </ElButton>
        </div>
        <p>别的说法直接打字，写什么印什么。</p>
      </template>
      <template v-else>
        <div class="delivery-grid is-batches">
          <ElButton v-for="count in 9" :key="count" @click="emit('pick', `分${count + 1}批`)">
            {{ count + 1 }}批
          </ElButton>
        </div>
        <p>选好以后，每批的日期和数量填在上面的产品表里。</p>
      </template>
    </div>
  </div>
</template>
