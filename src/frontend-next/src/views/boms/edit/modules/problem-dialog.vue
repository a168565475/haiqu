<script setup lang="ts">
import { computed } from 'vue';
import { injectBomEditor } from '../use-bom-editor';

/** 确认没通过时一次列全：哪一行、缺什么，点一下跳过去 */
const { problems, problemsOpen, problemsTitle, openProblem } = injectBomEditor();
const title = computed(() => problemsTitle.value || `还有 ${problems.value.length} 处要补，补完才能确认`);
</script>

<template>
  <ElDialog v-model="problemsOpen" :title="title" width="560px" align-center append-to-body>
    <ul class="problem-list">
      <li v-for="(problem, index) in problems" :key="index">
        <button v-if="problem.lineIndex >= 0" type="button" @click="openProblem(problem)">
          <span class="font-500">{{ problem.place }}</span>
          <span class="text-secondary">{{ problem.message }}</span>
        </button>
        <p v-else>{{ problem.message }}</p>
      </li>
    </ul>
    <template #footer>
      <ElButton type="primary" @click="problemsOpen = false">{{ problemsTitle ? '回去改' : '回去补' }}</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped lang="scss">
.problem-list {
  max-height: 50vh;
  overflow: auto;
  margin: 0;
  padding: 0;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-control);
  list-style: none;

  li + li {
    border-top: 1px solid var(--erp-color-border);
  }

  button,
  p {
    display: flex;
    flex-direction: column;
    gap: 2px;
    width: 100%;
    margin: 0;
    padding: 8px 12px;
    border: 0;
    color: inherit;
    background: transparent;
    font: inherit;
    text-align: left;
  }

  button {
    cursor: pointer;

    &:hover {
      background: var(--erp-color-subtle);
    }

    &:focus-visible {
      outline: 2px solid var(--erp-color-brand);
      outline-offset: -2px;
    }
  }
}
</style>
