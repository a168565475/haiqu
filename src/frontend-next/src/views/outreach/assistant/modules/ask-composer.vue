<script setup lang="ts">
import type { AssistantState } from '../use-assistant';
import QuestionForm from './question-form.vue';

/** 新对话：先选要做的事，再写问题 */
const props = defineProps<{ assistant: AssistantState }>();
const {
  canAsk,
  groupedScenarios,
  scenarioId,
  scenario,
  pasteFirst,
  companyId,
  companyOptions,
  companyLoading,
  ask,
  pickScenario,
  searchCompanies,
  submit
} = props.assistant;

function loadCompanies() {
  if (!companyOptions.value.length) searchCompanies('');
}
</script>

<template>
  <main class="min-h-0 min-w-0 flex-col gap-12px overflow-auto">
    <section class="border-1 border-line rounded-8px border-solid bg-surface px-16px py-12px" aria-label="选要做的事">
      <h2 class="mb-8px text-15px font-600">1. 选要做的事</h2>
      <div
        v-for="block in groupedScenarios"
        :key="block.group"
        class="flex gap-12px py-6px"
        role="group"
        :aria-label="block.group"
      >
        <h3 class="w-80px shrink-0 text-secondary leading-32px">{{ block.group }}</h3>
        <div class="min-w-0 flex flex-1 flex-wrap gap-8px">
          <button
            v-for="item in block.items"
            :key="item.id"
            type="button"
            class="scenario"
            :class="{ 'is-active': item.id === scenarioId }"
            :aria-pressed="item.id === scenarioId"
            @click="pickScenario(item.id)"
          >
            {{ item.title }}
            <span v-if="item.web" class="text-12px text-secondary">可联网</span>
          </button>
        </div>
      </div>
    </section>

    <section
      v-if="canAsk"
      class="border-1 border-line rounded-8px border-solid bg-surface px-16px py-12px"
      aria-label="写问题"
      @paste="ask.onPaste"
    >
      <header class="mb-10px flex flex-wrap items-center gap-12px">
        <h2 class="text-15px font-600">2. 写问题</h2>
        <span class="text-secondary">{{ scenario?.title }}</span>
        <ElSelect
          v-model="companyId"
          class="ml-auto w-280px!"
          filterable
          remote
          clearable
          :remote-method="searchCompanies"
          :loading="companyLoading"
          placeholder="关联客户（可不选）"
          aria-label="关联客户"
          @focus="loadCompanies"
        >
          <ElOption v-for="item in companyOptions" :key="item.id" :label="item.name" :value="item.id">
            <span class="flex justify-between gap-16px">
              {{ item.name }}
              <span class="text-12px text-secondary">
                {{ [item.country_code, item.grade].filter(Boolean).join(' · ') }}
              </span>
            </span>
          </ElOption>
        </ElSelect>
      </header>
      <QuestionForm
        :state="ask"
        :can-web="Boolean(scenario?.web)"
        :always-paste="pasteFirst"
        placeholder="写要问的问题"
        submit-text="提问"
        :rows="{ paste: 7, min: 3, max: 8 }"
        @submit="submit"
      />
    </section>
  </main>
</template>

<style scoped lang="scss">
.scenario {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 12px;
  border: 1px solid var(--erp-color-border);
  border-radius: 6px;
  background: var(--erp-color-surface);

  &:hover {
    border-color: var(--erp-color-brand);
  }

  &.is-active {
    border-color: var(--erp-color-brand);
    background: var(--erp-color-selected);
    color: var(--erp-color-selected-text);
    font-weight: 600;
  }
}
</style>
