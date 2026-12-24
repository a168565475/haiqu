<script setup lang="ts">
import { computed } from 'vue';
import { Right } from '@element-plus/icons-vue';
import type { AssistantState } from '../use-assistant';
import QuestionForm from './question-form.vue';
import ReactivateForm from './reactivate-form.vue';

/** 新对话：先选现在是什么情况，再选要哪一条，然后按这一条要的东西填 */
const props = defineProps<{ assistant: AssistantState }>();
const {
  canAsk,
  meta,
  situation,
  situationItems,
  scenarioId,
  scenario,
  pasteFirst,
  companyId,
  companyOptions,
  companyLoading,
  ask,
  pickScenario,
  pickSituation,
  searchCompanies,
  submit,
  submitReactivation
} = props.assistant;

const needsCompany = computed(() => scenario.value?.need === 'COMPANY');
const placeholder = computed(() => {
  if (scenario.value?.hint) return scenario.value.hint;
  return needsCompany.value ? '想重点看什么（可不写）' : '补充（可不写）';
});

function loadCompanies() {
  if (!companyOptions.value.length) searchCompanies('');
}
</script>

<template>
  <main class="min-h-0 min-w-0 flex-col gap-12px overflow-auto">
    <section class="border-1 border-line rounded-8px border-solid bg-surface px-16px py-14px" aria-label="选情况">
      <h2 class="mb-12px text-16px font-600">1. 现在是什么情况</h2>
      <div class="picker">
        <div class="situations" role="group" aria-label="情况">
          <button
            v-for="item in meta?.scenario_groups"
            :key="item"
            type="button"
            class="situation"
            :class="{ 'is-active': item === situation }"
            :aria-pressed="item === situation"
            @click="pickSituation(item)"
          >
            {{ item }}
          </button>
        </div>
        <div class="cards" role="group" :aria-label="situation">
          <button
            v-for="item in situationItems"
            :key="item.id"
            type="button"
            class="card"
            :class="{ 'is-active': item.id === scenarioId }"
            :aria-pressed="item.id === scenarioId"
            @click="pickScenario(item.id)"
          >
            <strong class="card-title">{{ item.title }}</strong>
            <span class="card-flow">
              {{ item.give }}
              <ElIcon class="shrink-0" aria-label="得到"><Right /></ElIcon>
              {{ item.get }}
            </span>
          </button>
        </div>
      </div>
    </section>

    <section
      v-if="canAsk"
      class="border-1 border-line rounded-8px border-solid bg-surface px-16px py-14px"
      :aria-label="scenario?.give"
      @paste="ask.onPaste"
    >
      <header class="mb-12px flex flex-wrap items-center gap-12px">
        <h2 class="text-16px font-600">2. {{ scenario?.give }}</h2>
        <ElSelect
          v-model="companyId"
          :class="needsCompany ? 'w-360px!' : 'ml-auto w-280px!'"
          filterable
          remote
          clearable
          :remote-method="searchCompanies"
          :loading="companyLoading"
          :placeholder="needsCompany ? '搜公司名' : '关联客户（可不选）'"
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
      <ReactivateForm
        v-if="scenarioId === 'reactivate' && meta"
        :options="meta.reactivation"
        :has-company="Boolean(companyId)"
        :sending="ask.sending.value"
        :error="ask.errorText.value"
        @submit="submitReactivation"
      />
      <QuestionForm
        v-else
        :state="ask"
        :can-web="Boolean(scenario?.web)"
        :always-paste="pasteFirst"
        :placeholder="placeholder"
        submit-text="提问"
        :rows="{ paste: 7, min: pasteFirst ? 2 : 3, max: 8 }"
        @submit="submit"
      />
    </section>
  </main>
</template>

<style scoped lang="scss">
.picker {
  display: grid;
  gap: 16px;
  grid-template-columns: 128px minmax(0, 1fr);
}

.situations {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding-right: 16px;
  border-right: 1px solid var(--erp-color-border);
}

.situation {
  height: 36px;
  padding: 0 12px;
  border-radius: 6px;
  color: var(--erp-color-text-primary);
  font-size: 14px;
  text-align: left;
  white-space: nowrap;

  &:hover {
    background: var(--erp-color-hover);
  }

  &.is-active {
    background: var(--erp-color-selected);
    color: var(--erp-color-selected-text);
    font-weight: 600;
  }
}

.cards {
  display: grid;
  align-content: start;
  gap: 10px;
  grid-template-columns: repeat(auto-fill, minmax(236px, 1fr));
}

.card {
  display: flex;
  min-height: 68px;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
  padding: 10px 14px;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: 8px;
  background: var(--erp-color-surface);
  text-align: left;

  &:hover {
    border-color: var(--erp-color-brand);
  }

  &.is-active {
    border-color: var(--erp-color-brand);
    background: var(--erp-color-selected);
    box-shadow: inset 0 0 0 1px var(--erp-color-brand);
  }
}

.card-title {
  color: var(--erp-color-text-primary);
  font-size: 15px;
  font-weight: 600;
  line-height: 22px;
}

.card-flow {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  color: var(--erp-color-text-secondary);
  font-size: 13px;
  line-height: 20px;
}

@media (max-width: 1100px) {
  .picker {
    grid-template-columns: minmax(0, 1fr);
  }

  .situations {
    flex-flow: row wrap;
    padding-right: 0;
    border-right: 0;
  }
}
</style>
