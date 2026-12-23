<script setup lang="ts">
import { ref, shallowRef } from 'vue';

interface Field {
  key: string;
  label: string;
  value: string;
}

/** 整张表共用一个材料属性浮层，贴着当前悬停或聚焦的单元格显示 */
const visible = ref(false);
const anchor = shallowRef<HTMLElement>();
const fields = ref<Field[]>([]);

function show(next: Field[], cell: HTMLElement) {
  fields.value = next;
  anchor.value = cell;
  visible.value = true;
}

function hide() {
  visible.value = false;
}

defineExpose({ show, hide });
</script>

<template>
  <ElTooltip
    virtual-triggering
    :virtual-ref="anchor"
    :visible="visible"
    :show-after="80"
    :enterable="false"
    placement="top"
    effect="light"
    popper-class="material-attributes-popper"
  >
    <template #content>
      <dl class="min-w-180px flex-col gap-4px">
        <div v-for="field in fields" :key="field.key" class="flex gap-12px">
          <dt class="min-w-56px text-secondary">{{ field.label }}</dt>
          <dd class="font-500">{{ field.value }}</dd>
        </div>
        <p v-if="!fields.length" class="text-secondary">暂无物料属性</p>
      </dl>
    </template>
  </ElTooltip>
</template>
