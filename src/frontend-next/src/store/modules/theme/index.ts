import { computed, reactive, toRefs, watch } from 'vue';
import { usePreferredColorScheme } from '@vueuse/core';
import { defineStore } from 'pinia';
import { localStg } from '@/utils/storage';
import type { ThemeScheme } from '@/utils/storage';
import { isHexColor, siderColorVars, themeColorVars } from '@/theme/color';
import { defaultThemeSettings, erpLogoColor } from '@/theme/settings';
import type { ThemeSettings } from '@/theme/settings';

export const themeOptions: Array<{ value: ThemeScheme; label: string }> = [
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
  { value: 'auto', label: '跟随系统' }
];

export const useThemeStore = defineStore('app-theme', () => {
  const osTheme = usePreferredColorScheme();
  const settings = reactive<ThemeSettings>({ ...defaultThemeSettings, ...localStg.get('themeSettings') });
  if (!isHexColor(settings.themeColor)) settings.themeColor = defaultThemeSettings.themeColor;
  if (!isHexColor(settings.siderColor)) settings.siderColor = '';
  // 「ERP 配色」最初用的蓝色，已经选过的浏览器换成现在的
  if (settings.themeColor === '#2a6cb8') settings.themeColor = defaultThemeSettings.themeColor;

  const darkMode = computed(() =>
    settings.themeScheme === 'auto' ? osTheme.value === 'dark' : settings.themeScheme === 'dark'
  );

  const isDefaultColor = computed(() => settings.themeColor.toLowerCase() === defaultThemeSettings.themeColor);

  /** 深色主题下侧边栏跟随深色，不用单独的底色 */
  const siderVars = computed(() => {
    if (!settings.siderColor || darkMode.value) return undefined;
    return siderColorVars(settings.siderColor, settings.themeColor, isDefaultColor.value ? erpLogoColor : undefined);
  });

  function setThemeScheme(scheme: ThemeScheme) {
    settings.themeScheme = scheme;
  }

  function reset() {
    Object.assign(settings, defaultThemeSettings);
  }

  watch(settings, value => localStg.set('themeSettings', { ...value }));

  const root = document.documentElement;
  watch(darkMode, dark => root.classList.toggle('dark', dark), { immediate: true });
  watch(
    [() => settings.themeColor, darkMode],
    ([color, dark]) => {
      // 默认色直接用 tokens.css 里的值
      Object.entries(themeColorVars(color, dark)).forEach(([name, value]) => {
        if (isDefaultColor.value) root.style.removeProperty(name);
        else root.style.setProperty(name, value);
      });
    },
    { immediate: true }
  );
  watch(
    () => settings.edgeGlow,
    glow => root.classList.toggle('no-edge-glow', !glow),
    { immediate: true }
  );
  watch(
    [() => settings.grayscale, () => settings.colourWeakness],
    ([grayscale, weakness]) => {
      root.style.filter = [grayscale && 'grayscale(100%)', weakness && 'invert(80%)'].filter(Boolean).join(' ');
    },
    { immediate: true }
  );

  return { ...toRefs(settings), darkMode, siderVars, setThemeScheme, reset };
});
