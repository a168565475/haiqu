import { computed, ref, watch } from 'vue';
import { defineStore } from 'pinia';
import { fetchMyTodoNumbers } from '@/api/myTodos';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import type { AssistantTodoGroup } from '@/types/assistant';
import type { MyTodoNumber } from '@/types/myTodos';

/** 角标重新读过时，数字超过这么久的跟着重新取 */
const STALE = 50_000;

/** 等着他办的事，右上角和小助手用同一份。跟着菜单角标一起变，办完数字就少 */
export const useMyTodosStore = defineStore('my-todos', () => {
  const menu = useMenuTodoStore();
  const found = ref<MyTodoNumber[]>([]);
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
  /** 轮到他办的有几件；过了日子的另外列，不算在里面，不然数字一直很大，没人看 */
  const count = computed(() => groups.value.reduce((sum, group) => sum + (group.late ? 0 : group.count), 0));

  let latest = 0;
  let loadedAt = 0;

  async function load() {
    if (!menu.identity) return;
    latest += 1;
    const request = latest;
    loadedAt = Date.now();
    try {
      const result = await fetchMyTodoNumbers();
      if (request !== latest) return;
      found.value = result;
      loaded.value = true;
    } catch {
      // 下次角标重新读时再取
    } finally {
      if (request === latest) tried.value = true;
    }
  }

  const loadIfStale = () => (Date.now() - loadedAt > STALE ? load() : undefined);

  // 换了账号，前一个账号的马上清掉
  watch(
    () => menu.identity,
    () => {
      latest += 1;
      found.value = [];
      tried.value = false;
      loaded.value = false;
      load();
    },
    { immediate: true }
  );
  watch(() => menu.changes, load);
  // 别人新交上来的，菜单角标不一定会变
  watch(() => menu.counts, loadIfStale);

  return { groups, count, ready, whole, load, loadIfStale };
});
