import { ref, watch } from 'vue';
import { updateSearchSettings } from '@/api/outreach';
import type { SearchPageState } from './use-search-page';

/** 搜索设置窗口：不保存就关闭时，恢复成已保存的内容 */
export function useSearchSettings({ etag, form, dirty, resetForm, apply, load, run }: SearchPageState) {
  const settingsOpen = ref(false);
  const settingsError = ref('');

  watch(settingsOpen, open => {
    settingsError.value = '';
    if (!open && dirty.value) resetForm();
  });

  async function saveSettings() {
    const version = etag.value;
    if (!version) return;
    const result = await run('settings', () => updateSearchSettings({ ...form }, version), {
      errorTo: settingsError
    });
    if (result) {
      apply(result);
      settingsOpen.value = false;
    } else await load();
  }

  return { settingsOpen, settingsError, saveSettings };
}
