import { onMounted, ref, shallowRef, watch } from 'vue';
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
/** 页面这么久还没接，就是当时没有这个入口。要作废，不然他以后自己进这一页，窗口会凭空弹出来 */
export const EXPIRES_AFTER = 5_000;
let expiry: ReturnType<typeof setTimeout> | undefined;
export const guideRequested = () => requested.value;

export function requestGuide(request?: GuideRequest) {
  clearTimeout(expiry);
  requested.value = request;
  if (!request) return;
  expiry = setTimeout(() => {
    requested.value = undefined;
  }, EXPIRES_AFTER);
}

/** 本页有这项引导时自动开始；没有权限的引导不在 keys 里，页面照常打开 */
export function onGuideRequest(keys: () => string[], start: (key: string, keyword: string) => void) {
  // 页面在后台时，这里拿到的仍是它自己的地址
  const route = useRoute();
  const active = usePageActive();
  // 有的引导要用到页面里的窗口，等页面搭好再开始
  const ready = ref(false);
  onMounted(() => {
    ready.value = true;
  });

  watch(
    () => {
      const request = requested.value;
      return request && ready.value && active.value && request.path === route.path && keys().includes(request.key)
        ? request
        : undefined;
    },
    request => {
      if (!request) return;
      requestGuide();
      start(request.key, request.keyword);
    }
  );
}
