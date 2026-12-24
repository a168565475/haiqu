import { computed, inject, onBeforeUnmount, provide, reactive, ref } from 'vue';
import type { InjectionKey, Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchSearchPage, outreachErrorMessage } from '@/api/outreach';
import { useAuthStore } from '@/stores/auth';
import type { SearchPage, SearchSettings, Versioned } from '@/types/outreach';
import { isActiveRun, withChinese } from './search-display';

const POLL_DELAY = 5000;

const emptySettings = (): Omit<SearchSettings, 'updated_at' | 'guided_presets'> => ({
  markets: [],
  products: [],
  buyer_types: [],
  exclude_domains: [],
  companies_per_search: 10,
  max_markets_per_search: 5,
  auto_enabled: false,
  auto_searches_per_day: 10,
  repeat_after_days: 30,
  research_daily_limit: 10,
  research_auto_enabled: true,
  research_auto_daily_limit: 20,
  active_customers: [],
  owner_id: null
});

interface RunOptions {
  /** 成功提示；空字符串表示不提示 */
  success?: string;
  /** 在窗口里提交时，失败原因写进窗口而不是弹提示 */
  errorTo?: Ref<string>;
}

/** 全球猎手整页共用的数据：设置、渠道、搜索记录都在一个接口里，任何修改都返回整页最新内容 */
export function useSearchPage() {
  const auth = useAuthStore();
  const canView = computed(() => auth.hasPermission('outreach.view_searchsettings'));
  const canEdit = computed(() => auth.hasPermission('outreach.change_searchsettings'));
  const canRun = computed(() => auth.hasPermission('outreach.add_searchrun'));

  const loading = ref(false);
  const errorMessage = ref('');
  const page = ref<SearchPage | null>(null);
  const etag = ref<string | null>(null);
  const busy = ref('');
  /** 搜索设置窗口里正在填的内容 */
  const form = reactive(emptySettings());
  let timer: number | undefined;

  const dirty = computed(() => {
    const saved = page.value?.settings;
    if (!saved) return false;
    return (Object.keys(form) as Array<keyof typeof form>).some(
      key => JSON.stringify(form[key]) !== JSON.stringify(saved[key])
    );
  });

  function resetForm() {
    if (!page.value) return;
    const { updated_at: _updatedAt, guided_presets: _presets, ...values } = page.value.settings;
    Object.assign(form, JSON.parse(JSON.stringify(values)));
  }

  function schedulePoll() {
    window.clearTimeout(timer);
    if (page.value?.runs.some(isActiveRun)) timer = window.setTimeout(() => load(true), POLL_DELAY);
  }

  /** keepForm：设置窗口里有没保存的内容时，后台刷新不能冲掉 */
  function apply(result: Versioned<SearchPage>, keepForm = false) {
    page.value = result.data;
    etag.value = result.etag;
    if (!keepForm) resetForm();
    schedulePoll();
  }

  async function load(quiet = false) {
    if (!quiet) loading.value = true;
    errorMessage.value = '';
    try {
      const result = await fetchSearchPage();
      apply(result, quiet && dirty.value);
    } catch (error) {
      errorMessage.value = outreachErrorMessage(error);
    } finally {
      loading.value = false;
    }
  }

  async function run<T>(key: string, task: () => Promise<T>, options: RunOptions = {}): Promise<T | null> {
    const { success = '已保存', errorTo } = options;
    busy.value = key;
    if (errorTo) errorTo.value = '';
    try {
      const result = await task();
      if (success) ElMessage.success(success);
      return result;
    } catch (error) {
      if (errorTo) errorTo.value = outreachErrorMessage(error);
      else ElMessage.error(outreachErrorMessage(error));
      return null;
    } finally {
      busy.value = '';
    }
  }

  onBeforeUnmount(() => window.clearTimeout(timer));

  const settings = computed(() => page.value?.settings);
  const options = computed(() => page.value?.options);
  const productCatalog = computed(() => options.value?.products ?? []);
  const buyerCatalog = computed(() => options.value?.buyer_types ?? []);

  return {
    canView,
    canEdit,
    canRun,
    loading,
    errorMessage,
    page,
    etag,
    busy,
    form,
    dirty,
    resetForm,
    apply,
    load,
    run,
    countryOptions: computed(() => options.value?.countries ?? []),
    owners: computed(() => options.value?.owners ?? []),
    productCatalog,
    buyerCatalog,
    pinnedMarkets: computed(() => settings.value?.markets ?? []),
    searchProducts: computed(() => withChinese(settings.value?.products ?? [], productCatalog.value)),
    searchBuyerTypes: computed(() => withChinese(settings.value?.buyer_types ?? [], buyerCatalog.value)),
    searchChannel: computed(() => page.value?.channels.find(channel => channel.automated) ?? null),
    nextAuto: computed(() => {
      const next = page.value?.next_auto;
      return next?.market ? [next.market, next.product, next.buyer_type].filter(Boolean).join(' · ') : '—';
    })
  };
}

export type SearchPageState = ReturnType<typeof useSearchPage>;
const searchPageKey: InjectionKey<SearchPageState> = Symbol('outreach-search-page');

export const provideSearchPage = (state: SearchPageState) => provide(searchPageKey, state);

export function useSearchPageContext(): SearchPageState {
  const state = inject(searchPageKey);
  if (!state) throw new Error('全球猎手的窗口只能放在全球猎手页里使用');
  return state;
}
