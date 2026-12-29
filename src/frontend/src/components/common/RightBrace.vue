<script setup lang="ts">
/** 右括号括住左边几行，尖角指向它们共用的内容：整套的价、相同的规格、同一家供应商。放在合并好的格子里，高度跟着格子走。
 * reverse：反过来画在格子右边，由这一格分到右边几行 */
defineProps<{ reverse?: boolean }>();
</script>

<template>
  <span class="right-brace" :class="{ 'is-reverse': reverse }" aria-hidden="true">
    <i />
    <i />
  </span>
</template>

<style scoped lang="scss">
$line: 1.5px solid var(--erp-color-border-strong);
$arm: 6px;
$bend: 7px;

.right-brace {
  position: absolute;
  top: 9px;
  bottom: 9px;
  left: 0;
  display: flex;
  width: $arm * 2;
  flex-direction: column;
  pointer-events: none;

  &.is-reverse {
    right: 0;
    left: auto;
    transform: scaleX(-1);
  }

  // 上下两半各由两段圆弧拼成：靠外的一段拐向材料，靠中间的一段拐向价格
  i {
    position: relative;
    flex: 1;

    &::before,
    &::after {
      position: absolute;
      width: $arm;
      content: '';
    }

    &:first-child::before {
      top: 0;
      bottom: $bend;
      left: 0;
      border-top: $line;
      border-right: $line;
      border-top-right-radius: $bend;
    }

    &:first-child::after {
      bottom: 0;
      left: calc($arm - 1.5px);
      height: $bend;
      border-bottom: $line;
      border-left: $line;
      border-bottom-left-radius: $bend;
    }

    &:last-child::before {
      top: $bend;
      bottom: 0;
      left: 0;
      border-right: $line;
      border-bottom: $line;
      border-bottom-right-radius: $bend;
    }

    &:last-child::after {
      top: 0;
      left: calc($arm - 1.5px);
      height: $bend;
      border-top: $line;
      border-left: $line;
      border-top-left-radius: $bend;
    }
  }
}
</style>
