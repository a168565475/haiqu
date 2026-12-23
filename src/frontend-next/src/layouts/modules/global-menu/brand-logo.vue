<script setup lang="ts">
import headerLogo from '@/assets/navigation/hitree-header-logo.png';

/** 标识是一张横排图：mark 只取左边的图形。图片只当轮廓用，颜色跟着配色走 */
defineProps<{ mark?: boolean }>();
</script>

<template>
  <span
    class="brand-logo"
    :class="{ 'is-mark': mark }"
    :style="{ '--logo-shape': `url(${headerLogo})` }"
    role="img"
    aria-label="HiTree"
  ></span>
</template>

<style scoped>
.brand-logo {
  display: block;
  flex: none;
  width: 138px;
  height: 46px;

  /* 图形占左边三成，其余是文字 */
  background: linear-gradient(90deg, var(--erp-logo-color) 32%, var(--erp-color-text-primary) 32%);
  mask: var(--logo-shape) center / contain no-repeat;
}

.is-mark {
  width: 36px;
  height: 36px;
  background: var(--erp-logo-color);
  mask-position: -8px -4px;
  mask-size: 132px 44px;
}
</style>
