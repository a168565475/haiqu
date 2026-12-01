<script setup lang="ts">
import { ref, watch } from 'vue'
import { Icon as VanIcon } from 'vant'
import { useAuthStore } from '@/stores/auth'
import { workshopTrainingAvailable } from '@/api/workshopTraining'

defineProps<{ menu?: boolean }>()
const auth = useAuthStore()
const available = ref(false)
watch([() => auth.user?.id, () => auth.generation], async ([userId], _, cleanup) => {
  available.value = false
  if (!userId || window.__HQ_TRAINING__) return
  const request = new AbortController()
  cleanup(() => request.abort())
  try {
    const allowed = await workshopTrainingAvailable(request.signal)
    if (!request.signal.aborted) available.value = allowed
  } catch (error) {
    if (!request.signal.aborted) console.warn('未能读取新手引导入口', error)
  }
}, { immediate: true })
</script>

<template>
  <a v-if="available" href="/api/workshop-training/open/?device=mobile">
    <VanIcon v-if="menu" name="guide-o" size="22" aria-hidden="true" /><span>新手引导</span>
    <VanIcon v-if="menu" name="arrow" size="16" aria-hidden="true" />
  </a>
</template>
