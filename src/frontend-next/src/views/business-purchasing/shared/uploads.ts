import { ref } from 'vue';

/** 正在传的文件有几个；没传完就保存会漏掉图片 */
export const uploading = ref(0);
