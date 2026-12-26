<script setup lang="ts">
/** 一套的料用右括号括在一起，尖角指向整套的价格。放在合并好的格子里，高度跟着格子走 */
</script>

<template>
  <span class="set-brace" aria-hidden="true">
    <i />
    <i />
  </span>
</template>

<style scoped lang="scss">
$line: 1.5px solid var(--erp-color-border-strong);
$arm: 6px;
$bend: 7px;

.set-brace {
  position: absolute;
  top: 9px;
  bottom: 9px;
  left: 0;
  display: flex;
  width: $arm * 2;
  flex-direction: column;
  pointer-events: none;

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
