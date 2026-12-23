<script setup lang="ts">
/** 整屏背景：三团缓慢漂移的极光、淡网格和少量光点。只动位移和透明度，大屏可以整天开着 */
const particles = Array.from({ length: 14 }, (_, index) => ({
  left: `${(index * 37 + 9) % 100}%`,
  top: `${(index * 53 + 14) % 96}%`,
  animationDelay: `${-index * 2.3}s`,
  animationDuration: `${20 + (index % 5) * 4}s`
}));
</script>

<template>
  <div class="board-backdrop" aria-hidden="true">
    <i class="aurora is-blue"></i>
    <i class="aurora is-cyan"></i>
    <i class="aurora is-violet"></i>
    <div class="grid-lines"></div>
    <i v-for="(particle, index) in particles" :key="index" class="particle" :style="particle"></i>
  </div>
</template>

<style scoped lang="scss">
.board-backdrop {
  position: absolute;
  inset: 0;
  overflow: hidden;
  pointer-events: none;
}

.aurora {
  position: absolute;
  animation: aurora-drift 26s ease-in-out infinite alternate;

  &.is-blue {
    left: -22%;
    top: -52%;
    width: 85%;
    height: 105%;
    background: radial-gradient(closest-side, rgb(24 92 220 / 42%), transparent);
  }

  &.is-cyan {
    right: -24%;
    top: 26%;
    width: 72%;
    height: 78%;
    background: radial-gradient(closest-side, rgb(0 122 168 / 26%), transparent);
    animation-duration: 34s;
    animation-delay: -9s;
  }

  &.is-violet {
    right: -4%;
    top: -46%;
    width: 52%;
    height: 82%;
    background: radial-gradient(closest-side, rgb(112 58 226 / 30%), transparent);
    animation-duration: 40s;
    animation-delay: -17s;
  }
}

.grid-lines {
  position: absolute;
  inset: 0;
  opacity: 0.16;
  background-image:
    linear-gradient(rgb(76 119 174 / 34%) 1px, transparent 1px),
    linear-gradient(90deg, rgb(76 119 174 / 34%) 1px, transparent 1px);
  background-size: 64px 64px;
  mask-image: linear-gradient(#000, transparent 85%);
}

.particle {
  position: absolute;
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: radial-gradient(circle, #c9f3ff, rgb(90 185 255 / 40%));
  opacity: 0.2;
  animation: particle-drift 24s ease-in-out infinite;
}

@keyframes aurora-drift {
  to {
    transform: translate3d(7%, 9%, 0);
  }
}

@keyframes particle-drift {
  50% {
    opacity: 0.75;
    transform: translate3d(34px, -70px, 0);
  }
}
</style>
