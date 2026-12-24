import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { updateSearchSettings } from '@/api/outreach';
import type { GuidedPreset } from '@/types/outreach';
import type { SearchPageState } from './use-search-page';

const MAX_PRESETS = 12;

/** 管理员改现成指令：改的是副本，保存时整份提交 */
export function useGuidedPresets({ page, etag, dirty, apply, load, run }: SearchPageState) {
  const presetsOpen = ref(false);
  const presetsError = ref('');
  const drafts = ref<GuidedPreset[]>([]);
  const activeId = ref('');

  const active = computed(() => drafts.value.find(item => item.id === activeId.value));
  const canAdd = computed(() => drafts.value.length < MAX_PRESETS);
  const canRemove = computed(() => drafts.value.length > 1);

  function openPresets() {
    drafts.value = JSON.parse(JSON.stringify(page.value?.settings.guided_presets ?? []));
    activeId.value = drafts.value[0]?.id ?? '';
    presetsError.value = '';
    presetsOpen.value = true;
  }

  function addPreset() {
    const id = `preset-${Date.now().toString(36)}`;
    drafts.value.push({ id, name: '', products: [], buyer_types: [], size: 'ANY', pains: [], directions: [] });
    activeId.value = id;
  }

  function removePreset() {
    const index = drafts.value.findIndex(item => item.id === activeId.value);
    drafts.value.splice(index, 1);
    activeId.value = drafts.value[Math.max(0, index - 1)]?.id ?? '';
  }

  async function savePresets() {
    const broken = drafts.value.find(item => !item.name.trim() || !item.products.length || !item.directions.length);
    if (broken) {
      activeId.value = broken.id;
      ElMessage.warning('请填名称、主推品类和搜索方向');
      return;
    }
    const version = etag.value;
    if (!version) return;
    const result = await run('presets', () => updateSearchSettings({ guided_presets: drafts.value }, version), {
      errorTo: presetsError
    });
    if (result) {
      // 搜索设置窗口里可能有没保存的内容，不能冲掉
      apply(result, dirty.value);
      presetsOpen.value = false;
    } else await load(true);
  }

  return {
    presetsOpen,
    presetsError,
    drafts,
    activeId,
    active,
    canAdd,
    canRemove,
    openPresets,
    addPreset,
    removePreset,
    savePresets
  };
}
