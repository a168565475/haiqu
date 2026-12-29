<script setup lang="ts">
import { readRuns } from './emphasis';
import './rich-text.scss';

/** 只看不改的红字、加大 */
defineProps<{ text: string }>();
</script>

<template>
  <span class="whitespace-pre-wrap">
    <span v-for="(run, index) in readRuns(text)" :key="index" :class="{ 'is-red': run.red, 'is-big': run.big }">
      {{ run.text }}
    </span>
  </span>
</template>
