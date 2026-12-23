import { onBeforeUnmount, ref } from 'vue';
import { ElMessage } from 'element-plus';

const imageTypes = ['image/jpeg', 'image/png', 'image/gif', 'image/webp'];
const MAX_IMAGE_SIZE = 5 * 1024 * 1024;

/** 普通颜色的图片：先在窗口里预览，保存资料时才上传或清除 */
export function useColorImage() {
  const fileInputKey = ref(0);
  const selectedImageFile = ref<File>();
  const imagePreviewUrl = ref('');
  const clearExistingImage = ref(false);

  function setPreview(url: string) {
    if (imagePreviewUrl.value.startsWith('blob:')) URL.revokeObjectURL(imagePreviewUrl.value);
    imagePreviewUrl.value = url;
  }

  function resetImage(url = '') {
    setPreview(url);
    selectedImageFile.value = undefined;
    clearExistingImage.value = false;
    fileInputKey.value += 1;
  }

  function markImageForClear() {
    resetImage();
    clearExistingImage.value = true;
  }

  function chooseImage(event: Event) {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    const typeAllowed = imageTypes.includes(file.type);
    if (!typeAllowed || file.size <= 0 || file.size > MAX_IMAGE_SIZE) {
      ElMessage.warning(typeAllowed ? '图片必须大于 0 字节且不超过 5MB。' : '仅支持 JPG、PNG、GIF 或 WebP 图片。');
      input.value = '';
      return;
    }
    setPreview(URL.createObjectURL(file));
    selectedImageFile.value = file;
    clearExistingImage.value = false;
  }

  onBeforeUnmount(() => setPreview(''));

  return {
    fileInputKey,
    selectedImageFile,
    imagePreviewUrl,
    clearExistingImage,
    resetImage,
    markImageForClear,
    chooseImage
  };
}
