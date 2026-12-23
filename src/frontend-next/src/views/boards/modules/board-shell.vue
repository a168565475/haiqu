<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { FullScreen, SwitchButton } from '@element-plus/icons-vue';
import BrandLogo from '@/layouts/modules/global-menu/brand-logo.vue';
import { clockTime } from '../format';
import { boardVariables } from '../palette';
import BoardBackdrop from './board-backdrop.vue';
import '../board.scss';

/** 看板外框：背景铺满窗口，内容按 1920×1080 设计后等比缩放 */
const props = defineProps<{ title: string; status: { updatedAt?: Date; error: string } }>();
const root = ref<HTMLElement>();
const now = ref(new Date());
const scale = ref(1);
const fullscreen = ref(false);
const fullscreenError = ref('');
const previousTitle = document.title;
let clock: ReturnType<typeof setInterval> | undefined;

const shanghai = (options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', ...options });
const timeFormat = shanghai({ hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
const dateFormat = shanghai({ year: 'numeric', month: 'long', day: 'numeric' });
const weekdayFormat = shanghai({ weekday: 'long' });
const time = computed(() => timeFormat.format(now.value));
const date = computed(() => `${dateFormat.format(now.value)} ${weekdayFormat.format(now.value)}`);
/** 更新失败时仍显示上次的数据，必须写明是几点的 */
const statusText = computed(() => {
  const { updatedAt, error } = props.status;
  if (!updatedAt) return error ? '读取失败，稍后重试' : '正在读取';
  return error ? `更新失败，显示的是 ${clockTime(updatedAt)} 的数据` : `每分钟更新 · ${clockTime(updatedAt)}`;
});
const fullscreenLabel = computed(() => (fullscreen.value ? '退出全屏' : '进入全屏'));

function resize() {
  scale.value = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
}

function updateFullscreen() {
  fullscreen.value = document.fullscreenElement === root.value;
}

async function toggleFullscreen() {
  fullscreenError.value = '';
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else if (root.value?.requestFullscreen) await root.value.requestFullscreen();
    else fullscreenError.value = '浏览器暂不支持全屏，可使用 F11。';
  } catch {
    fullscreenError.value = '浏览器未允许全屏，请使用 F11 或重试。';
  }
}

onMounted(() => {
  document.title = props.title;
  resize();
  clock = setInterval(() => (now.value = new Date()), 1000);
  window.addEventListener('resize', resize);
  document.addEventListener('fullscreenchange', updateFullscreen);
});
onBeforeUnmount(() => {
  clearInterval(clock);
  window.removeEventListener('resize', resize);
  document.removeEventListener('fullscreenchange', updateFullscreen);
  document.title = previousTitle;
});
</script>

<template>
  <main ref="root" class="board-page" :style="boardVariables" :aria-label="title">
    <BoardBackdrop />
    <div class="board-canvas" :style="{ transform: `translate(-50%, -50%) scale(${scale})` }">
      <header class="board-header">
        <div class="board-brand">
          <BrandLogo />
          <time class="board-clock">
            <strong>{{ time }}</strong>
            <span>{{ date }}</span>
          </time>
        </div>
        <div class="board-title">
          <i class="board-title-line"></i>
          <h1>{{ title }}</h1>
          <i class="board-title-line is-right"></i>
        </div>
        <div class="board-actions">
          <span class="board-status" :class="{ 'is-failed': status.error }" :title="status.error" role="status">
            {{ statusText }}
          </span>
          <button type="button" :aria-label="fullscreenLabel" :title="fullscreenLabel" @click="toggleFullscreen">
            <FullScreen />
          </button>
          <RouterLink :to="{ name: 'home' }" aria-label="返回 ERP" title="返回 ERP"><SwitchButton /></RouterLink>
        </div>
        <span v-if="fullscreenError" class="board-fullscreen-error" role="alert">{{ fullscreenError }}</span>
      </header>
      <div class="board-content"><slot /></div>
    </div>
  </main>
</template>

<style scoped lang="scss">
.board-canvas {
  position: absolute;
  left: 50%;
  top: 50%;
  width: 1920px;
  height: 1080px;
  transform-origin: center;
}

.board-header {
  position: relative;
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  height: 82px;
  padding: 0 28px;

  &::after {
    position: absolute;
    inset: auto 0 0;
    height: 1px;
    content: '';
    background: linear-gradient(90deg, transparent, var(--board-line) 12% 88%, transparent);
  }
}

.board-brand {
  display: flex;
  align-items: center;
  gap: 22px;

  .brand-logo {
    --erp-logo-color: var(--board-cyan);
    --erp-color-text-primary: var(--board-text);
  }
}

.board-clock {
  display: grid;
  gap: 5px;
  padding-left: 22px;
  border-left: 1px solid var(--board-line);
  font-variant-numeric: tabular-nums;

  strong {
    font-size: 24px;
    font-weight: 500;
    line-height: 1;
    letter-spacing: 1px;
  }

  span {
    color: var(--board-muted);
    font-size: 13px;
    line-height: 1;
  }
}

.board-title {
  display: flex;
  align-items: center;
  gap: 26px;

  h1 {
    margin: 0;
    color: #f4f9ff;
    font-size: 36px;
    font-weight: 600;
    line-height: 1;
    letter-spacing: 5px;
    text-indent: 5px;
    text-shadow: 0 0 26px rgb(63 174 255 / 45%);
  }
}

/* 标题两侧的细线，光点从外侧流向标题 */
.board-title-line {
  position: relative;
  width: 190px;
  height: 2px;
  overflow: hidden;
  background: linear-gradient(90deg, transparent, rgb(117 230 255 / 38%));

  &::after {
    position: absolute;
    inset: 0 auto 0 0;
    width: 70px;
    content: '';
    background: linear-gradient(90deg, transparent, #d8f8ff);
    animation: title-light 4.5s ease-in infinite;
  }

  &.is-right {
    transform: scaleX(-1);
  }
}

.board-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;

  button,
  a {
    display: grid;
    place-items: center;
    width: 38px;
    height: 38px;
    padding: 0;
    color: var(--board-soft);
    cursor: pointer;
    background: rgb(16 34 58 / 60%);
    border: 1px solid var(--board-line);
    border-radius: 9px;
    transition:
      color 0.2s,
      border-color 0.2s,
      background-color 0.2s;

    &:hover {
      color: var(--board-cyan);
      background: rgb(39 80 122 / 60%);
      border-color: var(--board-cyan);
    }
  }

  svg {
    width: 19px;
    height: 19px;
  }
}

.board-status {
  padding: 7px 14px;
  color: var(--board-soft);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  border: 1px solid rgb(53 84 124 / 62%);
  border-radius: 30px;

  &.is-failed {
    color: var(--board-amber);
    background: rgb(76 53 30 / 32%);
    border-color: rgb(164 117 66 / 45%);
  }
}

.board-fullscreen-error {
  position: absolute;
  right: 28px;
  top: 76px;
  z-index: 5;
  padding: 6px 12px;
  color: var(--board-amber);
  background: var(--board-panel);
  border: 1px solid var(--board-line);
  border-radius: 6px;
}

.board-content {
  height: 998px;
  padding: 14px 24px 18px;
}

@keyframes title-light {
  0%,
  35% {
    transform: translateX(-80px);
  }

  85%,
  100% {
    transform: translateX(200px);
  }
}
</style>
