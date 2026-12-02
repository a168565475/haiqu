<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { fetchTrainingManagement, launchTrainingPreview, type TrainingPreview } from '@/api/workshopTraining'
import { useAuthStore } from '@/stores/auth'
import { workbenchErrorMessage } from '@/utils/workbench'

const auth = useAuthStore()
const route = useRoute()
const preview = computed<TrainingPreview | undefined>(() => {
  const { workshop, device } = route.query
  if ((workshop === 'METAL' || workshop === 'SEWING' || workshop === 'ASSEMBLY') && (device === 'mobile' || device === 'desktop')) {
    return { workshop, device }
  }
})
const documentHtml = ref('')
const practiceUrl = ref('')
const error = ref('')
const retry = ref(0)
watch([() => auth.identityReady && auth.user?.is_superuser, preview, () => auth.identityRequestGeneration, retry], async ([canManage, requested], _, cleanup) => {
  documentHtml.value = practiceUrl.value = error.value = ''
  if (!canManage) return
  const request = new AbortController()
  cleanup(() => request.abort())
  try {
    if (requested) {
      const url = await launchTrainingPreview(requested, request.signal)
      if (!request.signal.aborted) practiceUrl.value = url
    } else {
      const html = await fetchTrainingManagement(request.signal)
      if (!request.signal.aborted) documentHtml.value = html
    }
  } catch (cause) {
    if (!request.signal.aborted) error.value = workbenchErrorMessage(cause, '加载车间练习数据')
  }
}, { immediate: true, flush: 'sync' })
</script>

<template>
  <section class="training-data" aria-label="车间练习数据">
    <div v-if="practiceUrl" class="practice-stage">
      <iframe :class="{ 'mobile-preview': preview?.device === 'mobile' }" title="车间引导试用"
        referrerpolicy="no-referrer" :src="practiceUrl" />
    </div>
    <iframe v-else-if="documentHtml" title="车间练习数据" sandbox="allow-same-origin allow-scripts allow-forms allow-top-navigation-by-user-activation"
      referrerpolicy="no-referrer" :srcdoc="documentHtml" />
    <p v-else-if="error" role="alert">{{ error }} <ElButton link type="primary" @click="retry++">重试</ElButton></p>
    <p v-else role="status">{{ auth.identityReady && !auth.user?.is_superuser ? '当前账号没有管理车间练习数据的权限。' : preview ? '正在准备练习用的车间作业页面…' : '正在加载车间练习数据…' }}</p>
  </section>
</template>

<style scoped>
.training-data, .training-data iframe { width: 100%; height: 100%; min-height: 380px; border: 0; }
.practice-stage { position: fixed; inset: 0; z-index: 3500; background: var(--el-bg-color-page); }
.practice-stage iframe { display: block; min-height: 0; background: var(--el-bg-color); }
.practice-stage iframe.mobile-preview { max-width: 390px; margin-inline: auto; }
</style>
