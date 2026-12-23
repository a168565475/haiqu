import { onBeforeUnmount, ref } from 'vue';

/** 水单预览：只显示最后一次点开的；关闭或来源变化后，迟到的图片不再弹出 */
export function useImagePreview(onError: (error: unknown) => void) {
  const preview = ref({ url: '', name: '' });
  let latest = 0;

  function hidePreview() {
    latest += 1;
    if (preview.value.url) URL.revokeObjectURL(preview.value.url);
    preview.value = { url: '', name: '' };
  }

  async function showPreview(name: string, load: () => Promise<Blob>) {
    hidePreview();
    const request = latest;
    try {
      const blob = await load();
      if (request === latest) preview.value = { url: URL.createObjectURL(blob), name };
    } catch (error) {
      if (request === latest) onError(error);
    }
  }

  onBeforeUnmount(hidePreview);

  return { preview, showPreview, hidePreview };
}
