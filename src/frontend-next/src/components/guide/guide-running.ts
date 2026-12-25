import { ref } from 'vue';

/** 开始过几次一步步的引导。浮在页面上的东西据此让开，别盖住要填的地方 */
export const guideStarts = ref(0);

export function markGuideStart() {
  guideStarts.value += 1;
}
