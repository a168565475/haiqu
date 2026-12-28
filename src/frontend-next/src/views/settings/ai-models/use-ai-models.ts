import { computed, markRaw, reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import type { AiModule, ModelClient } from '@/api/ai-models';
import { outreachErrorMessage } from '@/api/outreach';
import type { StatusTone } from '@/components/list/status-tone';
import type { AiConnectionTest, AiKey } from '@/types/outreach';
import { LOW_BALANCE, keyErrorLabel, providerName, settingsForm, testLine } from './model-display';
import { useModelKeys } from './use-model-keys';
import { useModelSettings } from './use-model-settings';

interface ModuleSetup {
  key: AiModule;
  title: string;
  client: ModelClient;
  canEdit: boolean;
}

/** 获客、企业智能体各有各的接口、权限和 Key，互相看不到对方的 */
export function useModelModule({ key, title, client, canEdit }: ModuleSetup) {
  const state = useModelSettings(client, canEdit);
  // 放进表格时不能再包一层响应式，不然里面的 ref 会被拆开
  return markRaw({ key, title, client, canEdit, state, keys: useModelKeys(client, state) });
}
export type ModelModule = ReturnType<typeof useModelModule>;

export type ServiceKey = 'writing' | 'searching' | 'assistant';
type Choice = {
  provider?: string;
  write_provider?: string;
  search_provider?: string;
  own_connection?: boolean;
};

/** 这件事用的是哪一家。获客选了假模型时，用 OpenAI 的那几样都换成假的 */
export function providerOf(service: ServiceKey, choice: Choice) {
  if (service === 'assistant') return choice.provider ?? 'openai';
  const chosen = (service === 'writing' ? choice.write_provider : choice.search_provider) ?? 'openai';
  return chosen === 'openai' && choice.provider === 'fake' ? 'fake' : chosen;
}

const SERVICES: Array<{ key: ServiceKey; module: AiModule; name: string; covers: string }> = [
  { key: 'writing', module: 'outreach', name: '获客：写信', covers: '写信、检查、翻译、看回信、核验官网' },
  { key: 'searching', module: 'outreach', name: '获客：上网搜', covers: '找客户、背调、找联系人、智能体上网查' },
  { key: 'assistant', module: 'assistant', name: '企业智能体', covers: '聊天、带路、办事' }
];

export interface ServiceStatus {
  tone: StatusTone;
  label: string;
  /** 出问题时怎么办，或者刚测完的结果；正常时是空的 */
  help: string;
}
export interface Service {
  key: ServiceKey;
  name: string;
  covers: string;
  module: ModelModule;
  status: ServiceStatus;
}

/** 写信、上网搜用 OpenAI 时是同一个型号，只在一行里能改：写信用 OpenAI 就在写信那行，不然在上网搜那行 */
const SHARED = ['openai_model', 'reasoning_effort'];
export const sharedModelRow = (choice: Choice): ServiceKey =>
  choice.write_provider === 'deepseek' && choice.search_provider !== 'deepseek' ? 'searching' : 'writing';

const other = (provider: string) => (provider === 'deepseek' ? 'OpenAI' : 'DeepSeek');

/** 一页管三件事：一起存，一起测，各自说清楚现在正不正常 */
export function useAiModels(modules: ModelModule[]) {
  const saving = ref(false);
  /** 正在测的 Key；三件事一起测时是 all */
  const testing = ref('');
  const failures = reactive<Partial<Record<ServiceKey, string>>>({});
  const tests = reactive<Partial<Record<ServiceKey, AiConnectionTest>>>({});
  const keyTest = ref<{ module: AiModule; id: string; result: AiConnectionTest } | null>(null);
  const moduleOf = (key: AiModule) => modules.find(item => item.key === key);
  const visible = SERVICES.filter(item => moduleOf(item.module));

  /** 这一行改没改。两行共用的 OpenAI 型号，算在能改它的那一行；收起来的那几样算在写信这一行 */
  function rowChanged(service: ServiceKey, { state }: ModelModule) {
    if (!state.settings.value || !state.settingsDirty.value) return false;
    if (service === 'assistant') return true;
    const saved = settingsForm(state.settings.value);
    const shared = sharedModelRow(state.form);
    return (Object.keys(saved) as Array<keyof typeof saved>)
      .filter(name => state.form[name] !== saved[name])
      .some(name => {
        if (SHARED.includes(name)) return service === shared;
        return service === (name === 'search_provider' ? 'searching' : 'writing');
      });
  }

  function lowBalance(module: ModelModule, keys: AiKey[]) {
    const left = keys.map(key => {
      if (key.provider !== 'deepseek') return key.balance_usd === null ? null : (key.remaining_cny ?? null);
      const shown = module.keys.balances[key.id] ?? '';
      return shown.startsWith('¥') ? Number(shown.slice(1)) : null;
    });
    return left.length && left.every(value => value !== null && value < LOW_BALANCE)
      ? left.reduce<number>((sum, value) => sum + (value ?? 0), 0)
      : null;
  }

  /** 看已经保存、正在生效的那一家 */
  function keyStatus(name: string, provider: string, module: ModelModule): ServiceStatus {
    const usable = module.keys.keysOf(provider).filter(key => key.is_active);
    if (!usable.length) {
      if (provider === 'openai' && module.state.settings.value?.env_key_available)
        return { tone: 'done', label: '正常', help: '' };
      const help = `${name}现在用不了：在下面添加或启用一个 ${providerName(provider)} 的 Key，或者换成 ${other(provider)}。`;
      return { tone: 'danger', label: '没有可用的 Key', help };
    }
    if (usable.every(key => key.last_error_code)) {
      const label = keyErrorLabel(usable[0].last_error_code);
      const todo = usable[0].last_error_code === 'QUOTA_EXCEEDED' ? '去充值' : '换一个 Key';
      const help = `${providerName(provider)} 的 Key 上次都没用成：${todo}，或者换成 ${other(provider)}。`;
      return { tone: 'danger', label, help };
    }
    const left = lowBalance(module, usable);
    if (left !== null)
      return {
        tone: 'waiting',
        label: '余额不多',
        help: `${providerName(provider)} 只剩 ¥${left.toFixed(2)}，用完就停了。`
      };
    return { tone: 'done', label: '正常', help: '' };
  }

  function statusOf(service: ServiceKey, name: string, module: ModelModule): ServiceStatus {
    const saved = module.state.settings.value;
    if (!saved) return { tone: 'neutral', label: '读取中', help: '' };
    if (failures[service]) return { tone: 'danger', label: '没存成', help: `没存成：${failures[service]}` };
    if (rowChanged(service, module)) return { tone: 'waiting', label: '还没保存', help: '' };
    const tested = tests[service];
    if (tested) {
      const label = tested.ok ? '正常' : '连不上';
      return { tone: tested.ok ? 'done' : 'danger', label, help: tested.ok ? testLine(tested) : tested.error };
    }
    const provider = providerOf(service, saved);
    if (provider === 'fake') return { tone: 'neutral', label: '假模型，不花钱', help: '' };
    if (service === 'assistant' && provider === 'openai' && saved.own_connection === false) {
      const lender = moduleOf('outreach');
      return lender ? keyStatus(name, provider, lender) : { tone: 'neutral', label: '沿用获客的', help: '' };
    }
    return keyStatus(name, provider, module);
  }

  const services = computed<Service[]>(() =>
    visible.map(({ key, module, name, covers }) => {
      const owner = moduleOf(module)!;
      return { key, name, covers, module: owner, status: statusOf(key, name, owner) };
    })
  );

  const editable = modules.filter(item => item.canEdit);
  const dirty = computed(() => editable.some(item => item.state.settingsDirty.value));
  const clear = (rows: object) => Object.keys(rows).forEach(key => Reflect.deleteProperty(rows, key));
  // 又改了就不再显示上一次的结果
  watch(
    () => editable.map(item => JSON.stringify(item.state.form)),
    () => clear(failures)
  );

  /** 三行一次存完：哪一行没存成就在哪一行写原因，存成的不退回 */
  async function saveAll(silent = false) {
    saving.value = true;
    clear(failures);
    clear(tests);
    const failed: string[] = [];
    await Promise.all(
      editable.map(async module => {
        const rows = visible.filter(item => item.module === module.key && rowChanged(item.key, module));
        const reason = await module.state.save();
        if (!reason) return;
        rows.forEach(item => {
          failures[item.key] = reason;
          failed.push(item.name);
        });
      })
    );
    saving.value = false;
    if (failed.length) ElMessage.error(`${failed.join('、')}没有存成，原因写在那一行下面`);
    else if (!silent) ElMessage.success('已保存，立即生效');
    return !failed.length;
  }

  async function testModule(module: ModelModule) {
    const rows = visible.filter(item => item.module === module.key);
    const saved = module.state.settings.value!;
    const providers = [...new Set(rows.map(item => providerOf(item.key, saved)))].filter(name => name !== 'fake');
    await Promise.all(
      providers.map(async provider => {
        // 获客的接口不指定 Key 时测的是 OpenAI；要测 DeepSeek 得说是哪个 Key
        const key = module.keys.keysOf(provider).find(item => item.is_active);
        if (module.key === 'outreach' && provider === 'deepseek' && !key) return;
        const id = module.key === 'outreach' && provider === 'deepseek' ? key!.id : undefined;
        const result = await module.client
          .test(id)
          .catch(error => ({ ok: false, error: outreachErrorMessage(error) }) as AiConnectionTest);
        rows.filter(item => providerOf(item.key, saved) === provider).forEach(item => (tests[item.key] = result));
      })
    );
    await module.state.load(true);
  }

  /** 测之前先保存改动，没存成就不测 */
  async function testAll() {
    if (dirty.value && !(await saveAll(true))) return;
    testing.value = 'all';
    clear(tests);
    await Promise.all(editable.map(testModule));
    testing.value = '';
  }

  /** 单独测一个 Key 时不保存：可能正准备换过去，先看能不能用 */
  async function testKey(module: ModelModule, key: AiKey) {
    testing.value = key.id;
    keyTest.value = null;
    try {
      keyTest.value = { module: module.key, id: key.id, result: await module.client.test(key.id) };
      await module.state.load(true);
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      testing.value = '';
    }
  }

  /** 这个 Key 现在有没有在用：同一家里排最前、启用着的那个 */
  function inUse(module: ModelModule, key: AiKey) {
    const saved = module.state.settings.value;
    if (!saved || module.keys.keysOf(key.provider).find(item => item.is_active)?.id !== key.id) return false;
    if (module.key === 'assistant')
      return saved.provider === key.provider && (key.provider === 'deepseek' || saved.own_connection !== false);
    return visible.some(item => item.module === module.key && providerOf(item.key, saved) === key.provider);
  }

  return { modules, services, saving, testing, keyTest, dirty, editable, saveAll, testAll, testKey, inUse };
}

export type AiModelsState = ReturnType<typeof useAiModels>;
