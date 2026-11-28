<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { resolveMobileRedirect } from '@/utils/wecom'

const auth = useAuthStore()
const router = useRouter()
function expire() { auth.expire() }
function requireRole() {
  auth.expire()
  void router.replace({ path: '/auth/waiting-role', query: { next: resolveMobileRedirect(router.currentRoute.value.fullPath) } })
}
function invalidate() {
  auth.clear()
  void router.replace({ path: '/login', query: { reason: 'identity' } })
}
onMounted(() => {
  window.addEventListener('focus', expire)
  document.addEventListener('visibilitychange', expire)
  window.addEventListener('mobile-session-invalid', invalidate)
  window.addEventListener('mobile-role-required', requireRole)
})
onUnmounted(() => {
  window.removeEventListener('focus', expire)
  document.removeEventListener('visibilitychange', expire)
  window.removeEventListener('mobile-session-invalid', invalidate)
  window.removeEventListener('mobile-role-required', requireRole)
})
</script>

<template>
  <van-config-provider theme="light">
    <router-view v-slot="{ Component, route }">
      <a v-if="route.path === '/'" href="/m/attendance/punch" class="home-punch-entry">
        <span>上下班打卡</span><span aria-hidden="true">›</span>
      </a>
      <component :is="Component" :key="`${auth.generation}:${route.path}`" />
    </router-view>
  </van-config-provider>
</template>

<style scoped>
.home-punch-entry { display: flex; align-items: center; justify-content: space-between; min-height: 46px; max-width: 640px; margin: 0 auto; padding: 0 20px; background: var(--mobile-surface); border-bottom: 1px solid var(--mobile-border); color: var(--mobile-text); font-weight: 600; text-decoration: none; }
.home-punch-entry span:last-child { color: var(--mobile-muted); font-size: 22px; }
</style>
