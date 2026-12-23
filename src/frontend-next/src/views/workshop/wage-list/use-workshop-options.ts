import { ref } from 'vue';
import { fetchReportingContext } from '@/api/workshopReporting';

/** 车间筛选选项；取不到时列表照常可用 */
export function useWorkshopOptions() {
  const workshopOptions = ref<Array<{ id: string; name: string }>>([]);
  const filterOptionsLoading = ref(false);
  const filterOptionsFailed = ref(false);

  async function loadFilterOptions() {
    filterOptionsLoading.value = true;
    try {
      const { workshops } = await fetchReportingContext();
      workshopOptions.value = workshops.map(({ id, name }) => ({ id, name }));
      filterOptionsFailed.value = false;
    } catch {
      workshopOptions.value = [];
      filterOptionsFailed.value = true;
    } finally {
      filterOptionsLoading.value = false;
    }
  }

  return { workshopOptions, filterOptionsLoading, filterOptionsFailed, loadFilterOptions };
}
