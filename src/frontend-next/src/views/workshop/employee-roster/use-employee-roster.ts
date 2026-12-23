import { computed, onBeforeUnmount, reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  addLocalEmployee,
  fetchWorkshopConfigDetail,
  fetchWorkshopConfigList,
  fetchWorkshopEmployeeOptions,
  setRosterHidden,
  updateWorkshopConfig
} from '@/api/workshopConfig';
import { apiErrorMessage } from '@/utils/api-error';
import { useAuthStore } from '@/stores/auth';
import type { WorkshopEmployee, WorkshopOption } from '@/types/workshopConfig';

export type RosterView = 'SHOWN' | 'REMOVED';

/** 车间员工名单：移除只影响本车间显示，添加的人只在本车间出现 */
export function useEmployeeRoster(lockedWorkshop?: string) {
  const auth = useAuthStore();
  const can = (action: 'view' | 'change') =>
    auth.user?.is_superuser === true || auth.hasPermission(`workshop_config.${action}_workshopemployee`);
  const canView = computed(() => can('view'));
  const canChange = computed(() => can('change'));

  const view = ref<RosterView>('SHOWN');
  const keyword = ref('');
  const workshop = ref(lockedWorkshop ?? '');
  const workshops = ref<WorkshopOption[]>([]);
  const editableWorkshops = ref<WorkshopOption[]>([]);
  const rows = ref<WorkshopEmployee[]>([]);
  const page = ref(1);
  const pageSize = ref(50);
  const total = ref(0);
  const loading = ref(false);
  const error = ref('');
  const busy = ref(false);
  let latest = 0;

  const canAdd = computed(() => canChange.value && editableWorkshops.value.length > 0);

  async function load(): Promise<void> {
    if (!canView.value) return;
    latest += 1;
    const request = latest;
    loading.value = true;
    error.value = '';
    try {
      const result = await fetchWorkshopConfigList<WorkshopEmployee>('employees', {
        page: page.value,
        page_size: pageSize.value,
        q: keyword.value.trim() || undefined,
        workshop: workshop.value || undefined,
        roster: view.value
      });
      if (request !== latest) return;
      // 移除本页最后一人后退回上一页
      if (page.value > 1 && result.meta.total_pages < page.value) {
        page.value = Math.max(1, result.meta.total_pages);
        await load();
        return;
      }
      rows.value = result.data;
      total.value = result.meta.total;
    } catch (cause) {
      if (request !== latest) return;
      rows.value = [];
      total.value = 0;
      error.value = apiErrorMessage(cause, { fallback: '员工名单加载失败，请重试。' });
    } finally {
      if (request === latest) loading.value = false;
    }
  }

  async function start() {
    if (!canView.value) return;
    try {
      const options = await fetchWorkshopEmployeeOptions();
      workshops.value = options.workshops;
      editableWorkshops.value = options.editable_workshops.filter(
        item => item.status === 'ACTIVE' && (!lockedWorkshop || item.id === lockedWorkshop)
      );
    } catch (cause) {
      error.value = apiErrorMessage(cause, { fallback: '车间选项加载失败，请重试。' });
      return;
    }
    await load();
  }

  function search() {
    page.value = 1;
    return load();
  }

  function changeView(value: RosterView) {
    view.value = value;
    return search();
  }

  async function changeRoster(row: WorkshopEmployee, hidden: boolean) {
    if (busy.value) return;
    if (hidden) {
      try {
        await ElMessageBox.confirm(
          '只是本车间的名单里不再显示，员工档案、考勤和以前的报工都不变。需要时可在“已移除”里恢复。',
          `移除“${row.name}”？`,
          { confirmButtonText: '移除', cancelButtonText: '取消' }
        );
      } catch {
        return;
      }
    }
    await run(() => setRosterHidden(row.id, hidden), hidden ? '已移除' : '已恢复');
  }

  /** 以前被标为“已离岗”的人，仍可在这里恢复 */
  function resume(row: WorkshopEmployee) {
    return run(async () => {
      const detail = await fetchWorkshopConfigDetail<WorkshopEmployee>('employees', row.id);
      await updateWorkshopConfig('employees', row.id, { status: 'ACTIVE' }, detail.etag);
    }, '已恢复任职');
  }

  async function run(action: () => Promise<unknown>, done: string) {
    if (busy.value) return;
    busy.value = true;
    try {
      await action();
      ElMessage.success(done);
      await load();
    } catch (cause) {
      ElMessage.error(apiErrorMessage(cause, { fallback: '操作失败，请刷新后核对。' }));
    } finally {
      busy.value = false;
    }
  }

  const addForm = reactive({ visible: false, workshop: '', name: '', error: '' });

  function openAdd() {
    const current = editableWorkshops.value.find(item => item.id === workshop.value);
    const only = editableWorkshops.value.length === 1 ? editableWorkshops.value[0].id : '';
    Object.assign(addForm, { visible: true, workshop: current?.id ?? only, name: '', error: '' });
  }

  async function saveAdd() {
    if (busy.value) return;
    const name = addForm.name.trim();
    addForm.error = '';
    if (!addForm.workshop) addForm.error = '请选择车间。';
    else if (!name) addForm.error = '请填写姓名。';
    if (addForm.error) return;
    busy.value = true;
    try {
      await addLocalEmployee(addForm.workshop, name);
      addForm.visible = false;
      ElMessage.success(`已添加${name}`);
      await changeView('SHOWN');
    } catch (cause) {
      addForm.error = apiErrorMessage(cause, { fallback: '添加失败，请核对后重试。' });
    } finally {
      busy.value = false;
    }
  }

  const editForm = reactive({
    visible: false,
    employee: null as WorkshopEmployee | null,
    etag: '',
    workshop: '',
    position: '',
    isSupervisor: false,
    error: ''
  });

  async function openEdit(row: WorkshopEmployee) {
    if (busy.value) return;
    busy.value = true;
    try {
      const { data, etag } = await fetchWorkshopConfigDetail<WorkshopEmployee>('employees', row.id);
      Object.assign(editForm, {
        visible: true,
        employee: data,
        etag,
        workshop: data.workshop ?? data.role_workshop ?? '',
        position: data.position,
        isSupervisor: data.is_supervisor,
        error: ''
      });
    } catch (cause) {
      ElMessage.error(apiErrorMessage(cause, { fallback: '员工资料读取失败，请刷新后重试。' }));
    } finally {
      busy.value = false;
    }
  }

  async function saveEdit() {
    if (busy.value || !editForm.employee) return;
    const position = editForm.position.trim();
    editForm.error = '';
    if (!editForm.workshop) editForm.error = '请选择车间。';
    else if (!position) editForm.error = '请填写岗位。';
    if (editForm.error) return;
    busy.value = true;
    try {
      await updateWorkshopConfig(
        'employees',
        editForm.employee.id,
        { workshop: editForm.workshop, position, is_supervisor: editForm.isSupervisor },
        editForm.etag
      );
      editForm.visible = false;
      ElMessage.success('已保存');
      await load();
    } catch (cause) {
      editForm.error = apiErrorMessage(cause, { fallback: '保存失败，请核对后重试。' });
    } finally {
      busy.value = false;
    }
  }

  onBeforeUnmount(() => {
    latest += 1;
  });

  return {
    canView,
    canChange,
    canAdd,
    view,
    keyword,
    workshop,
    workshops,
    editableWorkshops,
    rows,
    page,
    pageSize,
    total,
    loading,
    error,
    busy,
    start,
    load,
    search,
    changeView,
    changeRoster,
    resume,
    addForm,
    openAdd,
    saveAdd,
    editForm,
    openEdit,
    saveEdit
  };
}
