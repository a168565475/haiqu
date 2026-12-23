import { computed, ref, watch } from 'vue';
import type { Ref } from 'vue';

/** 接口一次返回全部记录的列表，在本页分页显示；筛选后记录变少时退到最后一页 */
export function useLocalPaging<Row>(rows: Readonly<Ref<Row[]>>) {
  const page = ref(1);
  const pageSize = ref(50);
  const pageRows = computed(() => rows.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value));

  watch([() => rows.value.length, pageSize], ([count, size]) => {
    page.value = Math.min(page.value, Math.max(1, Math.ceil(count / size)));
  });

  return { page, pageSize, pageRows };
}
