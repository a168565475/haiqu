<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { CircleCheck, CircleClose, CopyDocument, Loading, Right } from '@element-plus/icons-vue';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import MarkdownText from '@/components/common/markdown-text.vue';
import type { AssistantDraft, AssistantRemembered, AssistantTurn } from '@/types/assistant';
import { usePageOpener } from '../use-page-opener';
import FileChip from './file-chip.vue';
import ProposalCard from './proposal-card.vue';
import LetterCard from './letter-card.vue';
import ScheduleCard from './schedule-card.vue';
import TaskCard from './task-card.vue';
import WatchCard from './watch-card.vue';
import TodoCard from './todo-card.vue';

const props = defineProps<{ turn: AssistantTurn }>();
const assistant = useAssistantStore();
const route = useRoute();
const openPage = usePageOpener();

const waitingText = computed(() => {
  const { turn } = props;
  if (turn.status === 'QUEUED' && turn.queue_ahead) return `前面还有 ${turn.queue_ahead} 个问题`;
  return '正在处理';
});
const stopText = computed(() => {
  if (props.turn.status === 'STOPPED') return '已停止';
  return props.turn.error;
});
const time = computed(() => formatDateTime(props.turn.finished_at ?? props.turn.created_at));
/** 打开页面有按钮、记住了什么另外列，都不算“查了什么” */
const steps = computed(() => props.turn.steps.filter(step => !['open_page', 'remember'].includes(step.tool)));
const draftText = ({ title, state }: AssistantDraft) =>
  ({
    OPEN: `${title}：等你核对后保存，30 分钟内有效`,
    SAVED: `${title}：已保存`,
    EXPIRED: `${title}：过了 30 分钟，没有保存`
  })[state];
const undone = ref<AssistantRemembered[]>([]);
const undoing = ref('');
const todoCards = computed(() => props.turn.actions.filter(action => action.todos?.length));
/** 只放 http 开头的网址，别的一律不当链接 */
const webPages = computed(() =>
  props.turn.actions.flatMap(action => action.pages ?? []).filter(page => /^https?:\/\//i.test(page.url))
);
const letters = computed(() => props.turn.actions.flatMap(action => action.draft ?? []));
const sources = computed(() => props.turn.actions.filter(action => action.sources?.length));
// 同一个页面只放一个按钮：程序放了入口，模型又开了一次也不重复
const buttons = computed(() =>
  props.turn.actions.filter(
    (action, index, all) =>
      !action.todos &&
      !action.sources &&
      !action.draft &&
      !action.pages &&
      all.findIndex(other => other.path === action.path) === index
  )
);
/** 次数用完没查完的，可以转到后台接着查；只给最后一问 */
const canGoOn = computed(
  () =>
    props.turn.unfinished &&
    !props.turn.tasks.length &&
    Boolean(assistant.status?.runs_tasks) &&
    assistant.turns.at(-1)?.id === props.turn.id
);
const answered = computed(() => !props.turn.active && Boolean(props.turn.answer));

async function copyAnswer() {
  try {
    await navigator.clipboard.writeText(props.turn.answer);
    ElMessage.success('已复制');
  } catch {
    ElMessage.error('浏览器不允许复制，请手动选择文字。');
  }
}

async function undo(item: AssistantRemembered) {
  undoing.value = item.id;
  try {
    await assistant.undoRemembered(props.turn.id, item);
    undone.value.push(item);
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, { fallback: '没有撤销成功，请再试一次。' }));
  } finally {
    undoing.value = '';
  }
}

async function report() {
  let note = '';
  if (!props.turn.reported) {
    try {
      const result = await ElMessageBox.prompt('哪里不对？管理员会看到这一问和回答。', '答得不对', {
        inputPlaceholder: '可不写',
        inputType: 'textarea',
        confirmButtonText: '提交',
        cancelButtonText: '取消',
        inputValidator: value => (value ?? '').length <= 500 || '请控制在 500 字以内'
      });
      note = result.value ?? '';
    } catch {
      return;
    }
  }
  try {
    await assistant.report(props.turn.id, !props.turn.reported, note);
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, { fallback: '没有提交成功，请再试一次。' }));
  }
}
</script>

<template>
  <article class="flex-col gap-10px">
    <p class="question">{{ turn.question }}</p>
    <div v-if="turn.uploads.length" class="flex flex-wrap justify-end gap-8px" aria-label="一起发的文件">
      <FileChip v-for="file in turn.uploads" :key="file.id" :file="file" />
    </div>

    <ul v-if="steps.length" class="steps" aria-label="查过的内容">
      <li v-for="step in steps" :key="step.position" :title="step.detail || undefined">
        <ElIcon :class="step.succeeded ? 'text-success' : 'text-secondary'">
          <CircleCheck v-if="step.succeeded" />
          <CircleClose v-else />
        </ElIcon>
        {{ step.label }}
      </li>
    </ul>

    <MarkdownText v-if="turn.answer" :source="turn.answer" :links="turn.links" />
    <p v-if="turn.active" class="waiting" role="status">
      <ElIcon class="is-loading"><Loading /></ElIcon>
      {{ waitingText }}
    </p>
    <p
      v-if="!turn.active && stopText"
      :class="turn.status === 'STOPPED' ? 'text-secondary' : 'text-danger'"
      role="alert"
    >
      {{ stopText }}
    </p>

    <ProposalCard v-for="card in turn.proposals" :key="card.id" :proposal="card" :turn-id="turn.id" />

    <TaskCard v-for="task in turn.tasks" :key="task.id" :task="task" :turn-id="turn.id" />
    <WatchCard v-for="item in turn.watches" :key="item.id" :item="item" />
    <ScheduleCard v-for="item in turn.schedules" :key="item.id" :item="item" />
    <ElButton v-if="canGoOn" class="self-start" @click="assistant.send('转到后台接着查完', route.path)">
      转到后台接着查完
    </ElButton>

    <div v-if="turn.exports.length" class="flex flex-wrap gap-8px" aria-label="导出的文件">
      <FileChip v-for="file in turn.exports" :key="file.id" :file="file" />
    </div>

    <ul v-if="turn.memories.length || undone.length" class="flex-col gap-4px text-13px" aria-label="记住的内容">
      <li v-for="item in turn.memories" :key="item.id" class="flex-y-center gap-4px">
        <span class="[overflow-wrap:anywhere] min-w-0">已记住：{{ item.text }}</span>
        <ElButton
          text
          type="primary"
          :loading="undoing === item.id"
          :aria-label="`撤销 ${item.text}`"
          @click="undo(item)"
        >
          撤销
        </ElButton>
      </li>
      <li v-for="item in undone" :key="item.id" class="text-secondary">已撤销：{{ item.text }}</li>
    </ul>

    <p v-for="item in sources" :key="item.title" class="[overflow-wrap:anywhere] text-13px text-secondary">
      {{ item.title }}：{{ item.sources!.map(page => `《${page}》`).join('、') }}
    </p>
    <p v-if="webPages.length" class="flex flex-wrap gap-x-10px gap-y-4px text-13px text-secondary">
      网上来源：
      <a
        v-for="page in webPages"
        :key="page.url"
        :href="page.url"
        target="_blank"
        rel="noopener noreferrer nofollow"
        class="text-primary"
      >
        {{ page.title }}
      </a>
    </p>
    <LetterCard v-for="(letter, index) in letters" :key="index" :letter="letter" />
    <TodoCard v-for="card in todoCards" :key="card.title" :groups="card.todos!" />

    <div v-if="buttons.length" class="flex flex-wrap gap-8px">
      <ElButton v-for="action in buttons" :key="action.path" @click="openPage(action.path, action.guide)">
        {{ action.guide ? `${action.title}：一步步带我${action.guide.name}` : action.title }}
        <ElIcon class="ml-6px"><Right /></ElIcon>
      </ElButton>
    </div>

    <ul v-if="turn.drafts.length" class="text-13px text-secondary" aria-label="备好的表">
      <li v-for="item in turn.drafts" :key="item.id">{{ draftText(item) }}</li>
    </ul>

    <details v-if="!turn.active && turn.warnings.length" class="text-13px text-secondary">
      <summary class="cursor-pointer">数据提示 {{ turn.warnings.length }} 条</summary>
      <ul class="mt-4px list-disc pl-20px">
        <li v-for="warning in turn.warnings" :key="warning">{{ warning }}</li>
      </ul>
    </details>

    <footer v-if="answered" class="flex items-center gap-4px text-12px text-secondary">
      <time class="mr-4px">{{ time }}</time>
      <ElButton text :icon="CopyDocument" @click="copyAnswer">复制</ElButton>
      <ElButton text :type="turn.reported ? 'danger' : undefined" :aria-pressed="turn.reported" @click="report">
        {{ turn.reported ? '已标记答得不对' : '答得不对' }}
      </ElButton>
    </footer>
  </article>
</template>

<style scoped lang="scss">
.question {
  align-self: flex-end;
  max-width: 88%;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--erp-color-selected);
  color: var(--erp-color-text-primary);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.steps {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  color: var(--erp-color-text-secondary);
  font-size: 13px;

  li {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }
}

.waiting {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--erp-color-text-secondary);
  font-size: 13px;
}
</style>
