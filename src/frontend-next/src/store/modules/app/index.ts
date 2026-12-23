import { computed, ref } from 'vue';
import { useWindowSize } from '@vueuse/core';
import { defineStore } from 'pinia';
import { localStg } from '@/utils/storage';

/** 比这窄的屏幕默认收起菜单，把宽度留给表格 */
const COMPACT_WIDTH = 1280;
/** 比这窄的屏幕，一级菜单旁边的二级菜单默认点完就收回；1920 的显示器一直展开 */
const PANEL_DOCK_WIDTH = 1800;

export const useAppStore = defineStore('app', () => {
  const siderCollapse = ref(localStg.get('siderCollapse') ?? window.innerWidth < COMPACT_WIDTH);

  function toggleSiderCollapse() {
    siderCollapse.value = !siderCollapse.value;
    localStg.set('siderCollapse', siderCollapse.value);
  }

  const { width } = useWindowSize();
  /** 自己点过收起或展开就按自己选的，没点过按屏幕宽度 */
  const panelChoice = ref(localStg.get('panelCollapse'));
  const panelCollapse = computed(() => panelChoice.value ?? width.value < PANEL_DOCK_WIDTH);

  function togglePanelCollapse() {
    panelChoice.value = !panelCollapse.value;
    localStg.set('panelCollapse', panelChoice.value);
  }

  return { siderCollapse, toggleSiderCollapse, panelCollapse, togglePanelCollapse };
});
