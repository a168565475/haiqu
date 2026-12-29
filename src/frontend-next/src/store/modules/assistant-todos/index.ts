import { computed, ref, watch } from 'vue';
import { defineStore } from 'pinia';
import { fetchTodoNumbers } from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { localStg } from '@/utils/storage';
import { useAuthStore } from '@/stores/auth';
import type { AssistantTodoGroup, AssistantTodoNumbers } from '@/types/assistant';

/** 打开智能体时，数字超过这么久才重新取 */
const STALE = 60_000;
const today = () => new Date().toDateString();

/** 等着他办的事，给小助手和智能体首页用。跟着菜单角标一起变，办完数字就少 */
export const useAssistantTodosStore = defineStore('assistant-todos', () => {
  const assistant = useAssistantStore();
  const auth = useAuthStore();
  const menu = useMenuTodoStore();
  const found = ref<AssistantTodoNumbers['groups']>([]);
  const unread = ref(0);
  const tried = ref(false);
  const loaded = ref(false);
  /** 两边都取过一次了，不管取没取到 */
  const ready = computed(() => tried.value && menu.ready);
  /** 两边都真取到了，总数才作准 */
  const whole = computed(() => loaded.value && menu.loaded);

  /** 有事的几类，只有条数，没有明细；菜单角标里有的直接用角标的数 */
  const groups = computed<AssistantTodoGroup[]>(() =>
    found.value.flatMap(({ badge, count: own, ...group }) => {
      const value = badge ? (menu[badge[0]] as Record<string, number>)[badge[1]] : own;
      return value ? [{ ...group, count: value, rows: [], hint: '' }] : [];
    })
  );
  const count = computed(() => groups.value.reduce((sum, group) => sum + group.count, 0));
  /** 管理员切换成某员工时，是那位员工 */
  const owner = computed(() => (assistant.usable && auth.user ? String(auth.user.id) : ''));

  let latest = 0;
  let loadedAt = 0;

  async function load() {
    if (!owner.value) return;
    latest += 1;
    const request = latest;
    loadedAt = Date.now();
    try {
      const result = await fetchTodoNumbers();
      if (request !== latest) return;
      found.value = result.groups;
      unread.value = result.unread;
      loaded.value = true;
    } catch {
      // 下次角标变了再取
    } finally {
      if (request === latest) tried.value = true;
    }
  }

  const loadIfStale = () => (Date.now() - loadedAt > STALE ? load() : undefined);

  /** 今天说过“有几件事等着办”没有，一个账号一天一次 */
  const told = () => localStg.get('assistantGreeted')?.[owner.value] === today();
  function markTold() {
    localStg.set('assistantGreeted', { ...localStg.get('assistantGreeted'), [owner.value]: today() });
  }

  watch(
    owner,
    () => {
      latest += 1;
      found.value = [];
      unread.value = 0;
      tried.value = false;
      loaded.value = false;
      load();
    },
    { immediate: true }
  );
  watch(() => menu.changes, load);

  return { groups, count, unread, ready, whole, load, loadIfStale, told, markTold };
});
