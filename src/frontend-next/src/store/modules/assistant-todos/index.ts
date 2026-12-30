import { computed, ref, watch } from 'vue';
import { defineStore } from 'pinia';
import { fetchTodoNumbers } from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { useMyTodosStore } from '@/store/modules/my-todos';
import { localStg } from '@/utils/storage';
import { useAuthStore } from '@/stores/auth';

const today = () => new Date().toDateString();

/** 小助手上的数字和智能体首页的待办：待办和右上角“我的待办”是同一份，这里另外只取没看的消息 */
export const useAssistantTodosStore = defineStore('assistant-todos', () => {
  const assistant = useAssistantStore();
  const auth = useAuthStore();
  const mine = useMyTodosStore();
  const unread = ref(0);
  /** 管理员没有关掉“查我的待办” */
  const listed = ref(false);
  const tried = ref(false);
  const loaded = ref(false);
  const ready = computed(() => tried.value && mine.ready);
  const whole = computed(() => loaded.value && mine.whole);
  const groups = computed(() => (listed.value ? mine.groups : []));
  const count = computed(() => (listed.value ? mine.count : 0));
  /** 管理员切换成某员工时，是那位员工 */
  const owner = computed(() => (assistant.usable && auth.user ? String(auth.user.id) : ''));

  let latest = 0;

  async function load() {
    if (!owner.value) return;
    latest += 1;
    const request = latest;
    try {
      const result = await fetchTodoNumbers();
      if (request !== latest) return;
      unread.value = result.unread;
      listed.value = result.listed;
      loaded.value = true;
    } catch {
      // 下次角标变了再取
    } finally {
      if (request === latest) tried.value = true;
    }
  }

  /** 今天说过“有几件事等着办”没有，一个账号一天一次 */
  const told = () => localStg.get('assistantGreeted')?.[owner.value] === today();
  function markTold() {
    localStg.set('assistantGreeted', { ...localStg.get('assistantGreeted'), [owner.value]: today() });
  }

  watch(
    owner,
    () => {
      latest += 1;
      unread.value = 0;
      listed.value = false;
      tried.value = false;
      loaded.value = false;
      load();
    },
    { immediate: true }
  );
  watch(() => useMenuTodoStore().changes, load);

  return { groups, count, unread, ready, whole, loadIfStale: mine.loadIfStale, told, markTold };
});
