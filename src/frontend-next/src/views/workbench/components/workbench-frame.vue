<script setup lang="ts">
import { longDate } from './workbench-text';

/** 工作台外框：标题和日期在上，左侧先放待办再放统计，右侧放跟进和消息 */
defineProps<{ title: string; note?: string; date?: string; loading: boolean; error: string }>();
const emit = defineEmits<{ retry: [] }>();
defineSlots<{ heading?: () => unknown; default: () => unknown; rail?: () => unknown }>();
</script>

<template>
  <section class="workbench-frame h-full overflow-auto" :aria-label="title" :aria-busy="loading && !error">
    <header class="mb-12px flex flex-wrap items-center gap-12px">
      <h1 class="text-20px font-600 leading-28px">{{ title }}</h1>
      <span v-if="note" class="text-secondary">{{ note }}</span>
      <slot name="heading" />
      <time v-if="date" class="ml-auto text-secondary" :datetime="date">{{ longDate(date) }}</time>
    </header>
    <div v-if="error" class="frame-state" role="alert">
      <p>{{ error }}</p>
      <ElButton type="primary" @click="emit('retry')">重新加载</ElButton>
    </div>
    <p v-else-if="loading" class="frame-state text-secondary" role="status">正在加载{{ title }}…</p>
    <div v-else class="frame-body" :class="{ 'has-rail': $slots.rail }">
      <div class="frame-main"><slot /></div>
      <aside v-if="$slots.rail" class="frame-rail"><slot name="rail" /></aside>
    </div>
  </section>
</template>

<style scoped lang="scss">
.workbench-frame {
  container: workbench / inline-size;
}

.frame-state {
  display: flex;
  min-height: 240px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 24px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
  text-align: center;
}

.frame-body,
.frame-main,
.frame-rail {
  display: grid;
  min-width: 0;
  align-content: start;
  gap: 12px;
  grid-template-columns: minmax(0, 1fr);
}

.frame-body.has-rail {
  grid-template-columns: minmax(0, 1fr) 296px;
}

@container (min-width: 1500px) {
  .frame-body.has-rail {
    grid-template-columns: minmax(0, 1fr) 340px;
  }
}

@container (max-width: 960px) {
  .frame-body.has-rail {
    grid-template-columns: minmax(0, 1fr);
  }

  .frame-rail {
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  }
}
</style>
