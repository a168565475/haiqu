<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useMediaQuery } from '@vueuse/core';
import answered from '@/assets/assistant/answered.webp';
import idle from '@/assets/assistant/idle.webp';
import offline from '@/assets/assistant/offline.webp';
import thinking from '@/assets/assistant/thinking.webp';
import unread from '@/assets/assistant/unread.webp';
import liveAnswered from '@/assets/assistant/live/answered.webp';
import liveIdle from '@/assets/assistant/live/idle.webp';
import liveListening from '@/assets/assistant/live/listening.webp';
import liveSleeping from '@/assets/assistant/live/sleeping.webp';
import liveSpeaking from '@/assets/assistant/live/speaking.webp';
import liveThinking from '@/assets/assistant/live/thinking.webp';
import liveUnread from '@/assets/assistant/live/unread.webp';
import liveWaking from '@/assets/assistant/live/waking.webp';
import type { Mood } from './mood';

/** 小助手的脸。会动的图用到哪张才下载哪张；系统要求少动，就用不动的 */
const props = defineProps<{ mood: Mood }>();

/** 不动的，会动的，是不是只放一遍 */
const faces: Record<Mood, { still: string; live?: string; once?: boolean }> = {
  idle: { still: idle, live: liveIdle },
  thinking: { still: thinking, live: liveThinking },
  listening: { still: idle, live: liveListening },
  speaking: { still: idle, live: liveSpeaking },
  unread: { still: unread, live: liveUnread },
  answered: { still: answered, live: liveAnswered, once: true },
  sleeping: { still: offline, live: liveSleeping, once: true },
  waking: { still: idle, live: liveWaking, once: true },
  offline: { still: offline }
};
const calm = useMediaQuery('(prefers-reduced-motion: reduce)');
const face = computed(() => faces[props.mood]);
const picture = ref(face.value.still);
const downloaded = new Map<string, Blob>();
let current = '';

function drop() {
  if (current) URL.revokeObjectURL(current);
  current = '';
}

/**
 * 只放一遍的，浏览器放完就停在最后一帧，下次用同一个地址不会从头放。每次换一个临时地址才会重新开始，图不用再下载。
 */
async function fromTheStart(url: string) {
  let blob = downloaded.get(url);
  if (!blob) {
    blob = await (await fetch(url)).blob();
    downloaded.set(url, blob);
  }
  return URL.createObjectURL(blob);
}

watch(
  [face, calm],
  async ([{ still, live, once }]) => {
    const wanted = face.value;
    if (calm.value || !live) {
      drop();
      picture.value = still;
      return;
    }
    if (!once) {
      drop();
      picture.value = live;
      return;
    }
    const url = await fromTheStart(live).catch(() => '');
    if (wanted !== face.value) {
      if (url) URL.revokeObjectURL(url);
      return;
    }
    drop();
    current = url;
    picture.value = url || still;
  },
  { immediate: true }
);
onBeforeUnmount(drop);
</script>

<template>
  <img :src="picture" alt="" draggable="false" />
</template>
