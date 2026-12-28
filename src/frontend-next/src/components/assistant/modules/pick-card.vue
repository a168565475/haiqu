<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import StatusTag from '@/components/list/status-tag.vue';
import type { AssistantPick, AssistantPickAnswer, AssistantPickField } from '@/types/assistant';

/** 选项卡：办事还缺哪几项，点完程序接着办；这里只选，不办 */
const props = defineProps<{ pick: AssistantPick; turnId: string }>();
const assistant = useAssistantStore();

const now = ref(Date.now());
const timer = setInterval(() => (now.value = Date.now()), 5000);
onBeforeUnmount(() => clearInterval(timer));
/** 开着页面放久了，到点就按过期显示；真正的判断在服务器 */
const state = computed(() =>
  props.pick.state === 'WAITING' && Date.parse(props.pick.expires_at) <= now.value ? 'EXPIRED' : props.pick.state
);

const answers = reactive<Record<string, AssistantPickAnswer>>({});
watch(
  () => props.pick.fields_to_pick,
  (fields, before) => {
    for (const field of fields) {
      const known = new Set(field.rows.map(row => row.value));
      const kept = before && answers[field.name];
      // 选项换过以后，还在的照留，打的字也留着
      answers[field.name] = {
        values: kept ? kept.values.filter(value => field.kind !== 'CHOICE' || known.has(value)) : [],
        text: kept ? kept.text : ''
      };
    }
  },
  { immediate: true }
);

const filled = (field: AssistantPickField) =>
  field.optional || answers[field.name]!.values.length > 0 || Boolean(answers[field.name]!.text.trim());
const ready = computed(
  () =>
    props.pick.fields_to_pick.every(filled) &&
    props.pick.fields_to_pick.some(({ name }) => answers[name]!.values.length || answers[name]!.text.trim())
);
/** 只有一项、只能选一个：点了就接着办，不用再点“确定” */
const atOnce = computed(() => {
  const [only, ...rest] = props.pick.fields_to_pick;
  return !rest.length && only?.kind === 'CHOICE' && !only.many;
});

/** 这一问还没答完时先不能点，服务器也不收 */
const answering = computed(() => Boolean(assistant.turns.find(turn => turn.id === props.turnId)?.active));
const working = ref('');
const problem = ref('');

async function run(name: string, work: () => Promise<void>) {
  if (working.value) return;
  working.value = name;
  problem.value = '';
  try {
    await work();
  } catch (error) {
    problem.value = apiErrorMessage(error, { fallback: '没有成功，请再试一次。' });
  } finally {
    working.value = '';
  }
}

const submit = () => run('choose', () => assistant.choose(props.turnId, props.pick.id, filledIn()));
const more = () => run('more', () => assistant.chooseMore(props.turnId, props.pick.id));

function filledIn() {
  return Object.fromEntries(
    props.pick.fields_to_pick.map(({ name }) => [
      name,
      { values: [...answers[name]!.values], text: answers[name]!.text.trim() }
    ])
  );
}

function press(field: AssistantPickField, value: string) {
  const answer = answers[field.name]!;
  const on = answer.values.includes(value);
  if (field.many) answer.values = on ? answer.values.filter(one => one !== value) : [...answer.values, value];
  else {
    answer.values = on ? [] : [value];
    if (field.kind === 'CHOICE') answer.text = '';
  }
  if (atOnce.value && answer.values.length) submit();
}

const allOf = (field: AssistantPickField) => {
  const answer = answers[field.name]!;
  answer.values = answer.values.length === field.rows.length ? [] : field.rows.map(row => row.value);
};

/** 自己打的，和点的二选一；能选几个的，两样都算 */
function typing(field: AssistantPickField, text: string) {
  answers[field.name]!.text = text;
  if (!field.many && text) answers[field.name]!.values = [];
}

const today = new Date();
today.setHours(0, 0, 0, 0);
const isPast = (day: Date) => day < today;
</script>

<template>
  <p v-if="state === 'VOID'" class="text-13px text-secondary">{{ pick.label }}：没有选，已作废</p>
  <div v-else-if="state === 'CHOSEN'" class="flex-col gap-6px text-13px">
    <p class="[overflow-wrap:anywhere] text-secondary">
      {{ pick.label }}，已选：{{ pick.chosen.map(row => row.text).join(' · ') }}
    </p>
    <p v-if="pick.outcome">{{ pick.outcome }}</p>
    <p v-if="problem" class="text-danger" role="alert">{{ problem }}</p>
    <ElButton v-if="pick.left" class="self-start" :loading="working === 'more'" @click="more">
      接着下一批（还有 {{ pick.left }} 个）
    </ElButton>
  </div>
  <section v-else class="pick-card" :aria-label="`${pick.label}：选一下`">
    <header class="flex flex-wrap items-center gap-8px">
      <strong class="font-600">{{ pick.label }}</strong>
      <StatusTag v-if="state === 'WAITING'" tone="waiting" label="等你选" />
      <StatusTag v-else tone="neutral" label="已过期" />
    </header>

    <template v-if="state === 'WAITING'">
      <div v-for="field in pick.fields_to_pick" :key="field.name" role="group" :aria-label="field.label" class="field">
        <div class="flex flex-wrap items-center gap-8px">
          <span class="font-600">{{ field.label }}</span>
          <span v-if="field.aside || field.many" class="text-12px text-secondary">
            {{ field.aside || '可以选几个' }}
          </span>
          <ElButton v-if="field.many && field.rows.length > 1" link type="primary" @click="allOf(field)">
            {{ answers[field.name]!.values.length === field.rows.length ? '全不选' : `全选（${field.rows.length}）` }}
          </ElButton>
        </div>
        <p v-if="field.hint" class="text-13px text-danger" role="alert">{{ field.hint }}</p>
        <div v-if="field.rows.length" :class="field.rows.some(row => row.note) ? 'rows' : 'chips'">
          <button
            v-for="row in field.rows"
            :key="row.value"
            type="button"
            class="option"
            :aria-pressed="answers[field.name]!.values.includes(row.value)"
            :disabled="Boolean(working) || (atOnce && answering)"
            @click="press(field, row.value)"
          >
            <span>{{ row.label }}</span>
            <small v-if="row.note">{{ row.note }}</small>
          </button>
        </div>
        <p v-if="field.more" class="text-12px text-secondary">
          还有 {{ field.more }} 个没有列出来{{ field.many ? '，这一批办完可以接着办' : '，直接在下面打' }}
        </p>
        <ElDatePicker
          v-if="field.kind === 'DATE'"
          class="w-full!"
          :model-value="answers[field.name]!.values[0] ?? ''"
          value-format="YYYY-MM-DD"
          placeholder="别的日子"
          :aria-label="`${field.label}，别的日子`"
          :disabled-date="isPast"
          @update:model-value="answers[field.name]!.values = $event ? [String($event)] : []"
        />
        <ElTimeSelect
          v-else-if="field.kind === 'TIME'"
          class="w-full!"
          :model-value="answers[field.name]!.values[0] ?? ''"
          start="06:00"
          step="00:30"
          end="22:00"
          placeholder="别的时间"
          :aria-label="`${field.label}，别的时间`"
          @update:model-value="answers[field.name]!.values = $event ? [String($event)] : []"
        />
        <ElInput
          v-else-if="field.typed"
          :model-value="answers[field.name]!.text"
          :type="field.kind === 'TEXT' ? 'textarea' : 'text'"
          :autosize="field.kind === 'TEXT' ? { minRows: 1, maxRows: 4 } : undefined"
          maxlength="500"
          :placeholder="field.typed"
          :aria-label="field.kind === 'TEXT' ? field.label : `${field.label}，自己打`"
          @update:model-value="typing(field, $event)"
        />
      </div>
      <p v-if="problem" class="text-13px text-danger" role="alert">{{ problem }}</p>
      <footer class="flex flex-wrap items-center gap-8px">
        <ElButton
          type="primary"
          :loading="working === 'choose'"
          :disabled="Boolean(working) || answering || !ready"
          @click="submit"
        >
          选好了
        </ElButton>
        <span class="text-12px text-secondary">选好才接着办，现在还没有办</span>
      </footer>
    </template>
    <p v-else class="text-13px text-secondary">过了 30 分钟，没有选。要办请重新说一次。</p>
  </section>
</template>

<style scoped lang="scss">
.pick-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.rows {
  display: flex;
  overflow-y: auto;
  max-height: 232px;
  flex-direction: column;
  gap: 6px;

  .option {
    flex: none;
    justify-content: space-between;
    text-align: left;
  }
}

.option {
  display: flex;
  min-height: 32px;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 2px 12px;
  padding: 4px 12px;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-surface);
  color: var(--erp-color-text-primary);
  font-size: 13px;

  small {
    color: var(--erp-color-text-secondary);
    font-size: 12px;
  }

  &:hover:not(:disabled) {
    border-color: var(--erp-color-brand);
  }

  &[aria-pressed='true'] {
    border-color: var(--erp-color-brand);
    background: var(--erp-color-selected);
    font-weight: 600;
  }

  &:focus-visible {
    outline: 2px solid var(--erp-color-focus);
    outline-offset: 2px;
  }
}
</style>
