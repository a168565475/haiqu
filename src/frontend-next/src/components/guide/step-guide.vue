<script setup lang="ts">
import { onBeforeUnmount, onMounted, useTemplateRef, watch } from 'vue';
import { Close } from '@element-plus/icons-vue';
import type { GuideStep } from '@/hooks/use-step-guide';
import { placeBubble } from './place-bubble';
import { openedDropdown, reveal, targetFrame, visibleBox } from './target-box';
import type { TargetFrame } from './target-box';

/** 亮框和气泡。不遮屏、不拦点击；每帧只量当前目标，位置变了才更新 */
const props = defineProps<{ step: GuideStep; phases: string[] }>();
const emit = defineEmits<{ close: [] }>();

const RING_GAP = 4;
const MOVE_TIME = 220;
/** 隔这么久重新找一次目标：点开浮层后，要填的地方会换成浮层 */
const LOOKUP_TIME = 150;
const RECHECK_TIME = 500;

const ring = useTemplateRef<HTMLElement>('ring');
const bubble = useTemplateRef<HTMLElement>('bubble');

let frame = 0;
let nextLookup = 0;
let target: Element | null = null;
let trigger: Element | null = null;
let around: TargetFrame = { parents: [] };
let lastPlace = '';
let movingUntil = 0;
/** 换步后还没把目标滚到眼前；目标可能要等列表加载完才出来 */
let needsReveal = false;
/** 平滑滚动会被打字打断，过一会儿还没露全就直接滚到位 */
let recheckAt = 0;

function showTarget(behavior: ScrollBehavior) {
  if (!target) return;
  const field = props.step.reveal?.();
  if (field) reveal(field, targetFrame(field), behavior);
  else reveal(target, around, behavior);
}

function findTarget() {
  const found = props.step.target?.() ?? null;
  if (found && found === target) return;
  if (found && target) movingUntil = performance.now() + MOVE_TIME;
  target = found;
  trigger = target?.querySelector('[aria-expanded][aria-controls]') ?? null;
  around = target ? targetFrame(target) : { parents: [] };
  if (!target || !needsReveal) return;
  needsReveal = false;
  showTarget('smooth');
  recheckAt = performance.now() + RECHECK_TIME;
}

function follow() {
  frame = requestAnimationFrame(follow);
  const now = performance.now();
  if (!ring.value || !bubble.value) return;
  // 弹窗刚打开或表格刚重画时目标可能还没出来，下一帧再找
  if (!target?.isConnected || now >= nextLookup) {
    nextLookup = now + LOOKUP_TIME;
    findTarget();
  }
  if (recheckAt && now >= recheckAt) {
    recheckAt = 0;
    showTarget('auto');
  }
  const box = target && visibleBox(target, around);
  const size = { width: bubble.value.offsetWidth, height: bubble.value.offsetHeight };
  const view = { width: window.innerWidth, height: window.innerHeight };
  const spot = placeBubble(box, size, { view, avoid: openedDropdown(trigger) });

  const place = [box?.x, box?.y, box?.width, box?.height, spot.x, spot.y].map(value => Math.round(value ?? -1)).join();
  const moving = now < movingUntil;
  ring.value.classList.toggle('is-moving', moving);
  bubble.value.classList.toggle('is-moving', moving);
  if (place === lastPlace) return;
  lastPlace = place;

  ring.value.hidden = !box;
  if (box) {
    ring.value.style.transform = `translate(${box.x - RING_GAP}px, ${box.y - RING_GAP}px)`;
    ring.value.style.width = `${box.width + RING_GAP * 2}px`;
    ring.value.style.height = `${box.height + RING_GAP * 2}px`;
  }
  bubble.value.style.transform = `translate(${spot.x}px, ${spot.y}px)`;
}

/** 换到新目标时滑过去；目标没露全就先滚出来 */
function moveToStep() {
  needsReveal = true;
  target = null;
  findTarget();
  if (lastPlace) movingUntil = performance.now() + MOVE_TIME;
}

watch(() => props.step.key, moveToStep, { flush: 'post' });
onMounted(() => {
  moveToStep();
  frame = requestAnimationFrame(follow);
});
onBeforeUnmount(() => cancelAnimationFrame(frame));
</script>

<template>
  <Teleport to="body">
    <div ref="ring" class="guide-ring" aria-hidden="true" hidden />
    <!-- 点气泡不能抢走输入框的光标，否则还没点到按钮就先换了一步 -->
    <section ref="bubble" class="guide-bubble" aria-label="操作引导" data-testid="step-guide" @mousedown.prevent>
      <header class="flex-y-center gap-8px text-12px leading-20px">
        <span>第 {{ step.phase + 1 }} 步，共 {{ phases.length }} 步 · {{ phases[step.phase] }}</span>
        <button type="button" class="guide-close" aria-label="关闭引导" title="关闭引导" @click="emit('close')">
          <ElIcon :size="16"><Close /></ElIcon>
        </button>
      </header>
      <div aria-live="polite">
        <p class="text-16px font-600 leading-24px">{{ step.text }}</p>
        <ul v-if="step.list?.length" class="guide-list" data-testid="guide-list">
          <li v-for="item in step.list" :key="item">{{ item }}</li>
        </ul>
        <p v-if="step.tip" class="mt-4px text-14px leading-22px">{{ step.tip }}</p>
      </div>
      <button v-if="step.action" type="button" class="guide-action" @click="step.action.run()">
        {{ step.action.label }}
      </button>
    </section>
  </Teleport>
</template>

<style scoped lang="scss">
.guide-ring,
.guide-bubble {
  position: fixed;
  z-index: var(--erp-layer-guide);
  top: 0;
  left: 0;
  will-change: transform;

  &.is-moving {
    transition:
      transform 0.2s ease-out,
      width 0.2s ease-out,
      height 0.2s ease-out;
  }
}

.guide-ring {
  /* 智能体聊天窗开着时，亮框在它下面，气泡在它上面 */
  z-index: var(--erp-layer-guide-ring);
  border: 2px solid var(--erp-color-brand);
  border-radius: var(--erp-radius-surface);
  box-shadow: 0 0 0 4px color-mix(in srgb, var(--erp-color-brand) 25%, transparent);
  pointer-events: none;

  &[hidden] {
    display: none;
  }
}

.guide-bubble {
  width: max-content;
  max-width: 340px;
  padding: 10px 14px 12px;
  border-radius: var(--erp-radius-surface);
  color: var(--erp-color-text-inverse);
  background: var(--erp-color-brand);
  box-shadow: 0 8px 24px color-mix(in srgb, var(--erp-shadow-color) 28%, transparent);
}

.guide-close {
  display: flex;
  width: 24px;
  height: 24px;
  flex: none;
  align-items: center;
  justify-content: center;
  margin: 0 -6px 0 auto;
  border: 0;
  border-radius: var(--erp-radius-control);
  color: inherit;
  background: none;
  cursor: pointer;
}

.guide-list {
  max-height: 180px;
  margin-top: 6px;
  overflow: auto;
  font-size: 14px;
  line-height: 24px;
}

.guide-action {
  min-height: 32px;
  margin-top: 8px;
  padding: 4px 14px;
  border: 1px solid currentcolor;
  border-radius: var(--erp-radius-control);
  color: inherit;
  background: none;
  font-size: 14px;
  cursor: pointer;
}

.guide-close,
.guide-action {
  &:hover {
    background: color-mix(in srgb, currentcolor 18%, transparent);
  }

  &:focus-visible {
    outline: 2px solid currentcolor;
    outline-offset: 1px;
  }
}
</style>
