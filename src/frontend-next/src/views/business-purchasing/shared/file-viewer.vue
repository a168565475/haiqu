<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from 'vue';
import type { BizFile } from '@/types/businessPurchasing';
import ProtectedImage from '@/components/common/ProtectedImage.vue';
import FilePicker from './file-picker.vue';

/** 看盖章合同：一次一张大图，点一下放大，下面挑第几张；能传的时候，加、删也在下面 */
const props = defineProps<{ label: string; empty: string; readonly?: boolean; pasting?: boolean; limit?: number }>();
const files = defineModel<BizFile[]>({ required: true });
const current = ref('');
const zoomed = ref(false);
const picker = useTemplateRef<InstanceType<typeof FilePicker>>('picker');
const shown = computed(() => files.value.find(file => file.id === current.value) ?? files.value[0]);
watch(
  () => shown.value?.id,
  () => {
    zoomed.value = false;
  }
);
const strip = computed(() => !props.readonly || files.value.length > 1);
</script>

<template>
  <div class="viewer">
    <button
      v-if="shown"
      type="button"
      class="stage"
      :class="{ 'is-zoomed': zoomed }"
      :aria-label="zoomed ? '缩小' : '放大'"
      @click="zoomed = !zoomed"
    >
      <ProtectedImage :src="shown.url" :alt="shown.name" />
    </button>
    <button v-else-if="!readonly" type="button" class="stage is-empty" @click="picker?.choose()">{{ empty }}</button>
    <p v-else class="stage is-empty">{{ empty }}</p>
    <FilePicker
      v-if="strip"
      v-show="files.length || !readonly"
      ref="picker"
      v-model="files"
      :current="shown?.id ?? ''"
      :label="label"
      :readonly="readonly"
      :pasting="pasting"
      :limit="limit"
      @update:current="current = $event"
      @added="current = $event.id"
    />
  </div>
</template>

<style scoped lang="scss">
.viewer {
  display: grid;
  min-width: 0;
  align-content: start;
  gap: 8px;
}

.stage {
  display: block;
  width: 100%;
  // 弹窗最高占八成，减掉标题、按钮和下面那排小图
  height: max(300px, calc(80vh - 192px));
  padding: 0;
  overflow: auto;
  border: 1px solid var(--erp-color-border);
  background: var(--erp-color-page);
  cursor: zoom-in;

  :deep(img) {
    display: block;
    width: 100%;
  }

  &.is-zoomed {
    cursor: zoom-out;

    :deep(img) {
      width: 200%;
      max-width: none;
    }
  }
}

.is-empty {
  display: grid;
  place-items: center;
  color: var(--erp-color-text-secondary);
  cursor: default;
}

button.is-empty {
  border-style: dashed;
  border-color: var(--erp-color-border-strong);
  cursor: pointer;
}
</style>
