import { onBeforeUnmount, onMounted, ref } from 'vue';
import type { Ref } from 'vue';

/** 车间现场大屏：把工作台单独全屏显示 */
export function useFullscreen(root: Readonly<Ref<HTMLElement | null>>) {
  const fullscreen = ref(false);
  const fullscreenError = ref('');

  function sync() {
    fullscreen.value = root.value !== null && document.fullscreenElement === root.value;
  }

  async function toggleFullscreen() {
    fullscreenError.value = '';
    try {
      if (fullscreen.value) await document.exitFullscreen();
      else if (root.value?.requestFullscreen) await root.value.requestFullscreen();
      else fullscreenError.value = '浏览器暂不支持全屏，请使用 F11。';
    } catch {
      fullscreenError.value = '浏览器未允许全屏，请重试或使用 F11。';
    }
  }

  onMounted(() => document.addEventListener('fullscreenchange', sync));
  onBeforeUnmount(async () => {
    document.removeEventListener('fullscreenchange', sync);
    if (!fullscreen.value) return;
    try {
      await document.exitFullscreen();
    } catch {
      // 页面已经离开，退不出全屏时由浏览器自己的 Esc 处理
    }
  });

  return { fullscreen, fullscreenError, toggleFullscreen };
}
