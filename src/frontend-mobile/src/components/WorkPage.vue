<script setup lang="ts">
import { useRouter } from 'vue-router'
import { NavBar as VanNavBar, Icon as VanIcon } from 'vant'
import 'vant/es/nav-bar/style'
import WorkbenchBackButton from '@/components/WorkbenchBackButton.vue'

defineProps<{
  title: string
  subtitle?: string
  backTo?: string
  backAction?: () => void
  home?: boolean
  section?: string
}>()
const router = useRouter()
</script>

<template>
  <div class="work-page" :class="{ 'has-footer': $slots.footer }">
    <header class="work-header" :class="{ 'is-home': home }">
      <van-nav-bar :border="false" :left-arrow="false">
        <template #left>
          <WorkbenchBackButton v-if="home && !backAction" :to="backTo || '/'" />
          <button
            v-else
            type="button"
            class="back-button"
            aria-label="返回"
            @click="backAction ? backAction() : router?.push(backTo || '/')"
          >
            <van-icon name="arrow-left" size="22" />
          </button>
        </template>
        <template #title>
          <div class="work-title">
            <div class="work-heading">
              <h1>{{ title }}</h1>
              <p v-if="subtitle">{{ subtitle }}</p>
            </div>
          </div>
        </template>
        <template #right>
          <slot name="header-action" />
        </template>
      </van-nav-bar>
    </header>
    <main class="work-content"><slot /></main>
    <footer v-if="$slots.footer" class="work-footer"><slot name="footer" /></footer>
  </div>
</template>

<style scoped>
.work-header {
  --van-nav-bar-height: 64px;
}
.work-header :deep(.van-nav-bar__title) {
  margin-left: 52px;
  margin-right: 64px;
}
.work-header.is-home :deep(.van-nav-bar__title) {
  margin-left: 92px;
}
</style>
