import { computed, reactive, ref } from 'vue';
import { createGuidedRun, readGuidedSentence } from '@/api/outreach';
import type { GuidedRequest } from '@/types/outreach';
import type { SearchPageState } from './use-search-page';

const DEFAULT_COUNT = 10;

const emptyRequest = (): GuidedRequest => ({
  preset: '',
  markets: [],
  products: [],
  buyer_types: [],
  size: 'ANY',
  pains: [],
  directions: [],
  note: '',
  count: DEFAULT_COUNT
});

const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value));

/** 指令搜索：选一套现成指令，再点选国家、数量等，组成一段指令 */
export function useGuidedSearch({ page, load, run }: SearchPageState) {
  const guidedForm = reactive(emptyRequest());
  const guidedError = ref('');
  /** 点过“开始搜索”后，没填的必填项标红 */
  const checked = ref(false);
  /** 「自己写一句」：展开没有、写了什么 */
  const writing = ref(false);
  const sentence = ref('');
  let opened = 0;

  const presets = computed(() => page.value?.settings.guided_presets ?? []);
  const options = computed(() => page.value?.guided);
  const missing = computed(() => ({
    markets: checked.value && !guidedForm.markets.length,
    products: checked.value && !guidedForm.products.length,
    directions: checked.value && !guidedForm.directions.length
  }));
  const cost = computed(() => {
    const { count, directions, markets } = guidedForm;
    if (!options.value || !count || !directions.length) return 0;
    const { per_run, per_company } = options.value.cost_rates_cny;
    // 每个国家搜几次，和后端 guided.split 一致
    const times = Math.max(
      Math.min(directions.length, count),
      Math.ceil(count / (page.value?.settings.companies_per_search || 1))
    );
    return markets.length * (times * per_run + count * per_company);
  });

  /** 换一套：国家、数量、补充保留，其他按这套填 */
  function choosePreset(id: string) {
    const preset = presets.value.find(item => item.id === id);
    if (!preset) return;
    const { id: _id, name: _name, ...choice } = clone(preset);
    Object.assign(guidedForm, choice, { preset: id });
  }

  /** 打开窗口时：带出这个人上次的选择；第一次用就选第一套 */
  function resetGuided() {
    opened += 1;
    writing.value = false;
    sentence.value = '';
    guidedError.value = '';
    checked.value = false;
    Object.assign(guidedForm, emptyRequest());
    const last = options.value?.last;
    if (last) Object.assign(guidedForm, clone(last));
    else choosePreset(presets.value[0]?.id ?? '');
    // 上次用的那套后来被删了：内容照旧，只是不选中任何一套
    if (!presets.value.some(item => item.id === guidedForm.preset)) guidedForm.preset = '';
  }

  /** 认出来的填进表单，由业务员确认后再搜。国家、品类没说到就清空标红，其他没说到的保留 */
  async function fillFromSentence() {
    const window = opened;
    const found = await run('sentence', () => readGuidedSentence(sentence.value.trim()), {
      success: '',
      errorTo: guidedError
    });
    if (!found || window !== opened) return;
    const { preset, ...said } = found;
    if (preset && preset !== guidedForm.preset) choosePreset(preset);
    Object.assign(guidedForm, said);
    checked.value = true;
  }

  /** 返回是否已经排上 */
  async function startGuided() {
    checked.value = true;
    if (Object.values(missing.value).some(Boolean)) return false;
    const created = await run('guided', () => createGuidedRun(clone(guidedForm)), {
      success: '',
      errorTo: guidedError
    });
    if (!created) return false;
    await load(true);
    return true;
  }

  return {
    guidedForm,
    guidedError,
    presets,
    options,
    missing,
    cost,
    writing,
    sentence,
    choosePreset,
    resetGuided,
    fillFromSentence,
    startGuided
  };
}
