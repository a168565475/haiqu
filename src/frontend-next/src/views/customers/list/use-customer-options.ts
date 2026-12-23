import { ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchCustomerOptions } from '@/api/customers';
import { useOptions } from '@/composables/useOptions';
import { toCustomerDictionaryOptions } from '@/utils/referenceOptions';
import type { CustomerOptions } from '@/types/customer';

const FALLBACK_NOTICE = '统一配置暂时不可用，当前页面已回退到兼容选项。';

/** 筛选选项：客户等级优先用已发布的统一配置，取不到时用客户接口自带的选项 */
export function useCustomerOptions(errorMessage: (error: unknown) => string) {
  const grades = useOptions('CUSTOMER_GRADE');
  const options = ref<CustomerOptions | null>(null);
  const loading = ref(false);

  function withPublishedGrades(base: CustomerOptions): CustomerOptions {
    if (grades.configVersion.value === null) return base;
    return { ...base, customer_grades: toCustomerDictionaryOptions(grades.options.value) };
  }

  async function load() {
    loading.value = true;
    const [base, published] = await Promise.allSettled([fetchCustomerOptions(), grades.load()]);
    if (base.status === 'rejected') {
      ElMessage.error(`筛选选项加载失败：${errorMessage(base.reason)}`);
    } else {
      options.value = published.status === 'fulfilled' ? withPublishedGrades(base.value) : base.value;
      if (published.status === 'rejected') ElMessage.warning(FALLBACK_NOTICE);
    }
    loading.value = false;
  }

  watch(grades.options, () => {
    if (options.value && !loading.value) options.value = withPublishedGrades(options.value);
  });

  return { options, loading, load };
}
