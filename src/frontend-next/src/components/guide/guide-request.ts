import { shallowRef, watch } from 'vue';
import { useRoute } from 'vue-router';
import { usePageActive } from '@/composables/usePageActive';

/** 智能体带路时要接上的引导：打开哪一页、办哪件事、选单窗口里先填什么 */
export interface GuideRequest {
  path: string;
  key: string;
  keyword: string;
}

/**
 * 只放在内存里，用过就清掉。
 * 不放进网址：网址一变页面会重建；也不放进浏览器历史：刷新、后退时会又弹一次，已经开着这一页时又弹不出来。
 */
const requested = shallowRef<GuideRequest>();
export const guideRequested = () => requested.value;

export function requestGuide(request?: GuideRequest) {
  requested.value = request;
}

/** 本页有这项引导时自动开始；没有权限的引导不在 keys 里，页面照常打开 */
export function onGuideRequest(keys: () => string[], start: (key: string, keyword: string) => void) {
  // 页面在后台时，这里拿到的仍是它自己的地址
  const route = useRoute();
  const active = usePageActive();

  watch(
    () => {
      const request = requested.value;
      return request && active.value && request.path === route.path && keys().includes(request.key)
        ? request
        : undefined;
    },
    request => {
      if (!request) return;
      requested.value = undefined;
      start(request.key, request.keyword);
    },
    { immediate: true }
  );
}
