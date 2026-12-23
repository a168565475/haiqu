<script setup lang="ts">
/** 登录页左侧的行军床图纸：上面是侧视图，下面是端视图。管材用粗线叠细线画出两条边 */
const sideLegs = [140, 320, 500].flatMap(x => [`M${x - 66} 152 L${x + 66} 286`, `M${x + 66} 152 L${x - 66} 286`]);
const endLegs = ['M250 414 L390 520', 'M390 414 L250 520'];
const tubes = [...sideLegs, ...endLegs];
const joints = [
  [140, 219],
  [320, 219],
  [500, 219],
  [320, 467]
];
</script>

<template>
  <svg class="drawing" viewBox="0 0 640 580" fill="none" aria-hidden="true">
    <g class="drawing__tubes">
      <path v-for="tube in tubes" :key="tube" :d="tube" />
      <path d="M54 146 H586" />
    </g>
    <g class="drawing__tubes is-inner">
      <path v-for="tube in tubes" :key="tube" :d="tube" />
      <path d="M54 146 H586" />
    </g>

    <g class="drawing__lines">
      <!-- 布面 -->
      <path d="M62 151 V170 H578 V151" />
      <path d="M62 164 H578" stroke-dasharray="5 4" />
      <path d="M242 410 C270 436 370 436 398 410" />
      <circle cx="242" cy="408" r="7" />
      <circle cx="398" cy="408" r="7" />
      <!-- 转轴 -->
      <template v-for="[x, y] in joints" :key="`${x}-${y}`">
        <circle :cx="x" :cy="y" r="8" class="drawing__joint" />
        <circle :cx="x" :cy="y" r="2.5" />
      </template>
      <!-- 地面 -->
      <path d="M40 292 H600 M214 526 H426" />
    </g>

    <g class="drawing__sizes">
      <path d="M54 134 V84 M586 134 V84 M54 94 H586" />
      <path d="M598 146 H630 M606 292 H630 M620 146 V292" />
      <path d="M235 398 V354 M405 398 V354 M235 364 H405" />
      <path d="M49 99 L59 89 M581 99 L591 89 M615 151 L625 141 M615 297 L625 287 M230 369 L240 359 M400 369 L410 359" />
      <text x="320" y="86">210 cm</text>
      <text x="320" y="356">72 cm</text>
      <text transform="translate(612 219) rotate(-90)">45 cm</text>
    </g>
  </svg>
</template>

<style scoped lang="scss">
.drawing {
  --drawing-paper: var(--erp-color-brand-pressed);

  display: block;
  width: 100%;
  height: 100%;
  stroke: var(--erp-color-text-inverse);

  &__tubes {
    stroke-width: 11;
    stroke-linecap: round;

    &.is-inner {
      stroke: var(--drawing-paper);
      stroke-width: 8;
    }
  }

  &__lines {
    stroke-width: 1.5;
  }

  &__joint {
    fill: var(--drawing-paper);
  }

  &__sizes {
    opacity: 0.6;
    stroke-width: 1;

    text {
      fill: var(--erp-color-text-inverse);
      stroke: none;
      font-size: 14px;
      text-anchor: middle;
    }
  }
}
</style>
