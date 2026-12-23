<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { fetchTrainingManagement, launchTrainingPreview } from '@/api/workshopTraining';
import type { TrainingPreview } from '@/api/workshopTraining';
import { workbenchErrorMessage } from '@/utils/workbench';
import { useAuthStore } from '@/stores/auth';

const workshops = ['METAL', 'SEWING', 'ASSEMBLY'];
const devices = ['mobile', 'desktop'];

const auth = useAuthStore();
const route = useRoute();
/** 网址上车间和设备都有效时打开练习站点，否则显示管理页 */
const preview = computed<TrainingPreview | undefined>(() => {
  const { workshop, device } = route.query;
  if (!workshops.includes(String(workshop)) || !devices.includes(String(device))) return undefined;
  return { workshop, device } as TrainingPreview;
});
const documentHtml = ref('');
const practiceUrl = ref('');
const error = ref('');
const retry = ref(0);

const statusText = computed(() => {
  if (auth.identityReady && !auth.user?.is_superuser) return '当前账号没有管理车间练习数据的权限。';
  return preview.value ? '正在准备练习用的车间作业页面…' : '正在加载车间练习数据…';
});

async function load(requested: TrainingPreview | undefined, signal: AbortSignal) {
  if (requested) {
    const url = await launchTrainingPreview(requested, signal);
    if (!signal.aborted) practiceUrl.value = url;
    return;
  }
  const html = await fetchTrainingManagement(signal);
  if (!signal.aborted) documentHtml.value = html;
}

// 同步执行：账号退出或失去权限时，练习数据立即从页面上清掉
watch(
  [() => auth.identityReady && auth.user?.is_superuser, preview, () => auth.identityRequestGeneration, retry],
  async ([canManage, requested], _, cleanup) => {
    documentHtml.value = '';
    practiceUrl.value = '';
    error.value = '';
    if (!canManage) return;
    const request = new AbortController();
    cleanup(() => request.abort());
    try {
      await load(requested, request.signal);
    } catch (cause) {
      if (!request.signal.aborted) error.value = workbenchErrorMessage(cause, '加载车间练习数据');
    }
  },
  { immediate: true, flush: 'sync' }
);
</script>

<template>
  <section class="training-data" aria-label="车间练习数据">
    <div v-if="practiceUrl" class="practice-stage">
      <iframe
        :class="{ 'mobile-preview': preview?.device === 'mobile' }"
        title="车间引导试用"
        referrerpolicy="no-referrer"
        :src="practiceUrl"
      />
    </div>
    <iframe
      v-else-if="documentHtml"
      title="车间练习数据"
      sandbox="allow-same-origin allow-scripts allow-forms allow-top-navigation-by-user-activation"
      referrerpolicy="no-referrer"
      :srcdoc="documentHtml"
    />
    <div v-else-if="error" class="flex-col-center gap-12px p-32px" role="alert">
      <p>{{ error }}</p>
      <ElButton type="primary" @click="retry += 1">重试</ElButton>
    </div>
    <p v-else class="p-32px text-center text-secondary" role="status">{{ statusText }}</p>
  </section>
</template>

<style scoped lang="scss">
.training-data,
.training-data iframe {
  width: 100%;
  height: 100%;
  min-height: 380px;
  border: 0;
}

.practice-stage {
  position: fixed;
  z-index: 3500;
  inset: 0;
  background: var(--erp-color-page);

  iframe {
    display: block;
    min-height: 0;
    background: var(--erp-color-surface);
  }

  iframe.mobile-preview {
    max-width: 390px;
    margin-inline: auto;
  }
}
</style>
