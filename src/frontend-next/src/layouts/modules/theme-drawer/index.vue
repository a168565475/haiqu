<script setup lang="ts">
import { computed } from 'vue';
import { themeOptions, useThemeStore } from '@/store/modules/theme';
import { colorPresets, darkSiderColor, defaultThemeSettings, siderSwatches, themeSwatches } from '@/theme/settings';
import ColorSwatches from './color-swatches.vue';
import LayoutPicker from './layout-picker.vue';
import SettingItem from './setting-item.vue';

/** SoybeanAdmin 的「主题配置」，去掉了 ERP 没有的页脚、水印、多语言和全局搜索 */
const visible = defineModel<boolean>({ required: true });
const theme = useThemeStore();

const leftMenu = computed(() => theme.layoutMode.startsWith('vertical'));
const wideSider = computed(() => theme.layoutMode === 'vertical' || theme.layoutMode === 'horizontal-mix');

const canColorSider = computed(() => theme.layoutMode !== 'horizontal' && !theme.darkMode);

const isActive = (preset: (typeof colorPresets)[number]) =>
  theme.themeColor.toLowerCase() === preset.themeColor && theme.siderColor.toLowerCase() === preset.siderColor;

function applyPreset({ themeColor, siderColor }: (typeof colorPresets)[number]) {
  theme.themeColor = themeColor;
  theme.siderColor = siderColor;
}
</script>

<template>
  <ElDrawer v-model="visible" title="主题配置" :size="340" append-to-body header-class="mb-0!">
    <ElDivider class="mt-8px!">主题模式</ElDivider>
    <ElSegmented v-model="theme.themeScheme" :options="themeOptions" block aria-label="主题模式" />
    <div class="mt-12px flex-col gap-8px">
      <SettingItem v-if="canColorSider" label="深色侧边栏">
        <ElSwitch
          :model-value="Boolean(theme.siderColor)"
          @update:model-value="theme.siderColor = $event ? darkSiderColor : ''"
        />
      </SettingItem>
      <SettingItem label="灰色模式"><ElSwitch v-model="theme.grayscale" /></SettingItem>
      <SettingItem label="色弱模式"><ElSwitch v-model="theme.colourWeakness" /></SettingItem>
      <SettingItem label="边缘光"><ElSwitch v-model="theme.edgeGlow" /></SettingItem>
    </div>

    <ElDivider>布局模式</ElDivider>
    <LayoutPicker v-model="theme.layoutMode" />

    <ElDivider>配色方案</ElDivider>
    <div class="grid grid-cols-2 gap-12px">
      <button
        v-for="preset in colorPresets"
        :key="preset.label"
        type="button"
        class="preset"
        :class="{ 'is-active': isActive(preset) }"
        :aria-pressed="isActive(preset)"
        @click="applyPreset(preset)"
      >
        <span class="preset__colors" aria-hidden="true">
          <i :style="{ background: preset.siderColor || 'var(--erp-color-surface)' }"></i>
          <i :style="{ background: preset.themeColor }"></i>
        </span>
        {{ preset.label }}
      </button>
    </div>
    <p v-if="!canColorSider" class="mt-8px text-12px text-secondary">深色主题和「顶部菜单」布局不用侧边栏颜色。</p>

    <ElDivider>主题颜色</ElDivider>
    <ColorSwatches v-model="theme.themeColor" label="主题颜色" :colors="themeSwatches" />
    <SettingItem class="mt-12px" label="自选颜色">
      <ElColorPicker
        :model-value="theme.themeColor"
        color-format="hex"
        @change="theme.themeColor = $event ?? defaultThemeSettings.themeColor"
      />
    </SettingItem>

    <template v-if="canColorSider">
      <ElDivider>侧边栏颜色</ElDivider>
      <ColorSwatches v-model="theme.siderColor" label="侧边栏颜色" :colors="['', ...siderSwatches]" />
      <SettingItem class="mt-12px" label="自选颜色">
        <ElColorPicker
          :model-value="theme.siderColor || '#ffffff'"
          color-format="hex"
          @change="theme.siderColor = $event ?? ''"
        />
      </SettingItem>
    </template>

    <ElDivider>页面功能</ElDivider>
    <div class="flex-col gap-8px">
      <SettingItem label="头部高度">
        <ElInputNumber v-model="theme.headerHeight" class="w-112px!" :min="48" :max="72" size="small" />
      </SettingItem>
      <template v-if="leftMenu">
        <SettingItem label="显示面包屑"><ElSwitch v-model="theme.breadcrumbVisible" /></SettingItem>
        <SettingItem v-if="theme.breadcrumbVisible" label="显示面包屑图标">
          <ElSwitch v-model="theme.breadcrumbIcon" />
        </SettingItem>
      </template>
      <SettingItem label="显示标签栏"><ElSwitch v-model="theme.tabVisible" /></SettingItem>
      <template v-if="theme.tabVisible">
        <SettingItem label="标签栏高度">
          <ElInputNumber v-model="theme.tabHeight" class="w-112px!" :min="36" :max="56" size="small" />
        </SettingItem>
        <SettingItem label="标签栏风格">
          <ElSelect v-model="theme.tabMode" class="w-112px!" size="small">
            <ElOption label="谷歌风格" value="chrome" />
            <ElOption label="按钮风格" value="button" />
          </ElSelect>
        </SettingItem>
      </template>
      <SettingItem v-if="wideSider" label="侧边栏宽度">
        <ElInputNumber v-model="theme.siderWidth" class="w-112px!" :min="180" :max="280" :step="10" size="small" />
      </SettingItem>
    </div>

    <template #footer>
      <ElButton type="danger" plain @click="theme.reset()">重置配置</ElButton>
    </template>
  </ElDrawer>
</template>

<style scoped lang="scss">
.preset {
  display: grid;
  gap: 6px;
  justify-items: center;
  color: var(--erp-color-text-secondary);
  background: transparent;
  font-size: 13px;

  &__colors {
    display: grid;
    width: 100%;
    height: 40px;
    padding: 5px;
    border: 2px solid var(--erp-color-border);
    border-radius: var(--erp-radius-surface);
    grid-template-columns: 1fr 2fr;
    gap: 5px;

    i {
      border-radius: 3px;
      box-shadow: inset 0 0 0 1px var(--erp-color-border);
    }
  }

  &:hover .preset__colors {
    border-color: var(--erp-color-brand-light-5);
  }

  &.is-active {
    color: var(--erp-color-selected-text);

    .preset__colors {
      border-color: var(--erp-color-brand);
    }
  }
}
</style>
