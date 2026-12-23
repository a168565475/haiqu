<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { canOpenSystemSetting, systemSettings } from '@/config/systemSettings';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { useAuthStore } from '@/stores/auth';
import { settingGroups, settingIcons } from './setting-groups';
import { useSettingWindow } from './use-setting-window';

const auth = useAuthStore();
const router = useRouter();
const {
  activeEntry,
  visible,
  checking,
  loading,
  loadError,
  currentView,
  pageProps,
  activeAllowed,
  loadSelectedPage,
  openSetting,
  beforeClose,
  closed,
  bindPage
} = useSettingWindow();

const groups = computed(() =>
  settingGroups
    .map(({ label, keys }) => ({
      label,
      entries: keys.flatMap(key => systemSettings.filter(entry => entry.key === key && canOpenSystemSetting(auth, key)))
    }))
    .filter(group => group.entries.length)
);
const canManageTraining = computed(() => auth.identityReady && auth.user?.is_superuser);
</script>

<template>
  <section class="flex-col gap-12px" aria-label="系统配置" data-testid="system-settings-hub">
    <h1 class="text-20px font-600 leading-28px">系统配置</h1>
    <p v-if="!groups.length" class="p-32px text-center text-secondary">当前账号没有可用的配置入口。</p>
    <PagePanel v-for="group in groups" :key="group.label" :title="group.label">
      <div class="setting-grid">
        <button
          v-for="entry in group.entries"
          :key="entry.key"
          type="button"
          class="setting-card"
          :disabled="checking"
          :data-settings-key="entry.key"
          @click="openSetting(entry)"
        >
          <span class="setting-icon" aria-hidden="true">
            <ElIcon :size="20"><component :is="settingIcons[entry.key]" /></ElIcon>
          </span>
          <span class="min-w-0">
            <strong class="block text-14px font-600 leading-22px">{{ entry.name }}</strong>
            <span class="block text-12px text-secondary leading-18px">{{ entry.description }}</span>
          </span>
        </button>
      </div>
    </PagePanel>
    <PagePanel v-if="canManageTraining" title="练习环境" note="给车间人员练手用，不影响正式数据">
      <a
        class="text-primary"
        href="/settings/workshop-training"
        @click.prevent="router.push({ name: 'workshop-training-data' })"
      >
        车间练习数据
      </a>
    </PagePanel>

    <AppWindowDialog
      v-model="visible"
      :title="activeEntry?.name || '系统配置'"
      :width="1120"
      :height="740"
      fullscreen
      edge-to-edge
      destroy-on-close
      :close-on-click-modal="false"
      :before-close="beforeClose"
      class="system-settings-window"
      @closed="closed"
    >
      <div class="min-h-0 min-w-0 flex-1 overflow-auto">
        <p v-if="!activeAllowed" class="p-32px text-center text-secondary">当前账号已无权访问此配置，请关闭窗口。</p>
        <div v-else-if="loadError" class="flex-col-center gap-12px p-32px" role="alert">
          <p>配置页面加载失败，请重试。</p>
          <ElButton @click="loadSelectedPage">重新加载</ElButton>
        </div>
        <p v-else-if="loading" class="p-32px text-center text-secondary" role="status">正在加载配置…</p>
        <component
          :is="currentView"
          v-else-if="currentView"
          :ref="bindPage"
          :key="activeEntry?.key"
          v-bind="pageProps"
        />
      </div>
    </AppWindowDialog>
  </section>
</template>

<style scoped lang="scss">
.setting-grid {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
}

.setting-card {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  color: var(--erp-color-text-primary);
  background: var(--erp-color-surface);
  text-align: left;
  cursor: pointer;

  &:hover:not(:disabled) {
    border-color: var(--erp-color-brand);
    background: var(--erp-color-hover);
  }

  &:disabled {
    cursor: progress;
  }
}

.setting-icon {
  display: flex;
  width: 40px;
  height: 40px;
  flex: none;
  align-items: center;
  justify-content: center;
  border-radius: var(--erp-radius-surface);
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

:global(.app-window-dialog.system-settings-window) {
  background: var(--erp-color-page);
}

:global(.app-window-dialog.system-settings-window.is-maximized) {
  border: 0;
  border-radius: 0;
}

:global(.system-settings-window > .app-window-dialog__body) {
  display: flex;
  overflow: hidden;
  padding: 16px;
}
</style>
