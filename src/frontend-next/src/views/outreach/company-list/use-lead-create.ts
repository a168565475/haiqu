import { reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { createLeadCompany, outreachErrorMessage } from '@/api/outreach';

const newForm = () => ({
  name: '',
  website_url: '',
  country_code: '',
  company_type: '',
  notes: '',
  full_name: '',
  title: '',
  email: ''
});

export function useLeadCreate(onCreated: () => unknown) {
  const createVisible = ref(false);
  const saving = ref(false);
  const createError = ref('');
  const form = reactive(newForm());

  function openCreate() {
    Object.assign(form, newForm());
    createError.value = '';
    createVisible.value = true;
  }

  async function submitCreate() {
    if (!form.name.trim()) {
      ElMessage.warning('请填写公司名称');
      return;
    }
    saving.value = true;
    createError.value = '';
    try {
      const { full_name, title, email, company_type, ...company } = form;
      const hasContact = full_name.trim() || email.trim();
      await createLeadCompany({
        ...company,
        company_type: company_type || undefined,
        contact: hasContact ? { full_name, title, email } : undefined
      });
      ElMessage.success('已新建客户');
      createVisible.value = false;
      onCreated();
    } catch (error) {
      createError.value = outreachErrorMessage(error);
    } finally {
      saving.value = false;
    }
  }

  return { createVisible, saving, createError, form, openCreate, submitCreate };
}
