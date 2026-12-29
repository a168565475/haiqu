<script setup lang="ts">
import { computed, ref } from 'vue';
import type { Clause } from '@/types/businessPurchasing';
import { splitAt } from '../../shared/emphasis';
import RichText from '../../shared/rich-text.vue';

/** 一条条款，和印出来一个样。要填的空由插槽放在原来的位置；纸外面右边放不印的 */
const props = defineProps<{ number: string; original?: string; variable?: string }>();
const clause = defineModel<Clause>({ required: true });
defineSlots<{ default?: (look: { look: string[] }) => unknown; aside?: () => unknown }>();

const parts = computed(() => splitAt(clause.value.body, props.variable ?? ''));
const look = computed(() => [parts.value.red ? 'is-red' : '', parts.value.big ? 'is-big' : ''].filter(Boolean));
const before = computed({
  get: () => parts.value.before,
  set: text => {
    clause.value.body = text + parts.value.token + parts.value.after;
  }
});
const after = computed({
  get: () => parts.value.after,
  set: text => {
    clause.value.body = parts.value.before + parts.value.token + text;
  }
});
/** 本来就只有一个空的（付款方式），后面不留空行；正在改的删空了也还在 */
const hadAfter = ref(Boolean(parts.value.after) || !parts.value.found);
const changed = computed(() => props.original !== undefined && props.original !== clause.value.body);
const restore = () => {
  clause.value.body = props.original!;
};
</script>

<template>
  <section class="clause" :aria-label="clause.title">
    <strong>{{ number }}、{{ clause.title }}：</strong>
    <RichText v-if="parts.before" v-model="before" :label="`${clause.title}的开头`" />
    <slot v-if="parts.found" :look="look" />
    <RichText
      v-if="hadAfter || parts.after"
      v-model="after"
      :label="`${clause.title}的内容`"
      :placeholder="parts.found ? '' : '空着就不印这一条'"
    />
    <aside v-if="changed || $slots.aside" class="clause-aside" aria-label="不印在合同上">
      <slot name="aside" />
      <p v-if="changed">
        这条改过
        <ElButton size="small" @click="restore">改回原样</ElButton>
      </p>
    </aside>
  </section>
</template>
