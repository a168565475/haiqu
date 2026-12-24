import { ref } from 'vue';

/**
 * 打开填写页时要不要带着引导，记在浏览器历史状态里，刷新后还在。
 * 不放进网址：网址一变页面会重建，填了一半的内容就没了。
 */
export const guideState = { guide: true };

const startsWithGuide = () => window.history.state?.guide === true;

/** 填写页的引导开关；关掉后只是不再显示，已填的内容不动 */
export function useGuideSwitch(allowed: () => boolean) {
  const guiding = ref(allowed() && startsWithGuide());

  function closeGuide() {
    guiding.value = false;
    if (startsWithGuide()) window.history.replaceState({ ...window.history.state, guide: false }, '');
  }

  return { guiding, closeGuide };
}
