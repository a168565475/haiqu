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
import { fetchEmployeeAssignments } from '@/api/employeeAssignments';
import { apiErrorMessage } from '@/utils/api-error';
import { useAuthStore } from '@/stores/auth';
import type { WorkshopEmployee, WorkshopOption } from '@/types/workshopConfig';

export type RosterView = 'SHOWN' | 'REMOVED';

export interface RosterGroup {
  name: string;
  people: WorkshopEmployee[];
}

const PAGE_SIZE = 100;
const categories = ['METAL', 'CUTTING', 'SEWING', 'ASSEMBLY'] as const;

/** 车间员工名单：移除只影响本车间显示，添加的人只在本车间出现 */
export function useEmployeeRoster(lockedWorkshop?: string, workshopName?: string) {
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
  /** 每个人手上正在做的工序；看不到派工的账号没有这一项 */
  const work = ref<Record<string, string[]>>({});
  const loading = ref(false);
  const error = ref('');
  const busy = ref(false);
  let latest = 0;

  const editForm = reactive({
    visible: false,
    employee: null as WorkshopEmployee | null,
    etag: '',
    workshop: '',
    position: '',
    isSupervisor: false,
    error: ''
  });

  const canAdd = computed(() => canChange.value && editableWorkshops.value.length > 0);

  async function readAll() {
    const read = (page: number) =>
      fetchWorkshopConfigList<WorkshopEmployee>('employees', {
        page,
        page_size: PAGE_SIZE,
        q: keyword.value.trim() || undefined,
        workshop: workshop.value || undefined,
        roster: view.value
      });
    const first = await read(1);
    const rest = await Promise.all(Array.from({ length: first.meta.total_pages - 1 }, (_, index) => read(index + 2)));
    return [first, ...rest].flatMap(result => result.data);
  }

  /** 派工分四类计划，各读一次；读不到就不显示，不影响名单 */
  async function loadWork() {
    if (!auth.user?.is_superuser && !auth.hasPermission('workshop_reporting.view_workreport')) return;
    const boards = await Promise.allSettled(categories.map(category => fetchEmployeeAssignments(category)));
    const found: Record<string, string[]> = {};
    boards
      .flatMap(board => (board.status === 'fulfilled' ? board.value.employees : []))
      .forEach(person => {
        const names = person.assignments
          .filter(item => item.status === 'IN_PROGRESS')
          .map(item => `${item.task_number} ${item.operation_name}`);
        if (names.length) found[person.id] = [...new Set([...(found[person.id] ?? []), ...names])];
      });
    work.value = found;
  }

  const groups = computed<RosterGroup[]>(() => {
    const byWorkshop = new Map<string, WorkshopEmployee[]>();
    rows.value.forEach(row => {
      const name = (row.workshop ? row.workshop_name : row.role_workshop_name) || '未安排车间';
      byWorkshop.set(name, [...(byWorkshop.get(name) ?? []), row]);
    });
    // 主管排最前，其他人保持原来的顺序
    return [...byWorkshop].map(([name, people]) => ({
      name,
      people: [...people].sort((a, b) => Number(b.is_supervisor) - Number(a.is_supervisor))
    }));
  });

  async function load(): Promise<void> {
    if (!canView.value) return;
    latest += 1;
    const request = latest;
    loading.value = true;
    error.value = '';
    try {
      const found = await readAll();
      if (request !== latest) return;
      rows.value = found;
    } catch (cause) {
      if (request !== latest) return;
      rows.value = [];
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
      if (workshopName) workshop.value = options.workshops.find(item => item.name === workshopName)?.id ?? '';
      const locked = lockedWorkshop || workshopName;
      editableWorkshops.value = options.editable_workshops.filter(
        item => item.status === 'ACTIVE' && (!locked || item.id === workshop.value)
      );
    } catch (cause) {
      error.value = apiErrorMessage(cause, { fallback: '车间选项加载失败，请重试。' });
      return;
    }
    loadWork();
    await load();
  }

  const search = () => load();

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
    editForm.visible = false;
  }

  /** 以前被标为“已离岗”的人，仍可在这里恢复 */
  function resume(row: WorkshopEmployee) {
    return run(async () => {
      const detail = await fetchWorkshopConfigDetail<WorkshopEmployee>('employees', row.id);
      await updateWorkshopConfig('employees', row.id, { status: 'ACTIVE' }, detail.etag);
    }, '已恢复任职').then(() => {
      editForm.visible = false;
    });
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

  const addForm = reactive({ visible: false, workshop: '', names: '', error: '' });
  /** 加成功过几次、改过几次，给引导看进行到哪一步 */
  const addedCount = ref(0);
  const savedCount = ref(0);
  const addNames = computed(() => [
    ...new Set(
      addForm.names
        .split(/[\n、，,；;]/)
        .map(name => name.trim())
        .filter(Boolean)
    )
  ]);

  function openAdd() {
    const current = editableWorkshops.value.find(item => item.id === workshop.value);
    const only = editableWorkshops.value.length === 1 ? editableWorkshops.value[0].id : '';
    Object.assign(addForm, { visible: true, workshop: current?.id ?? only, names: '', error: '' });
  }

  /** 逐个添加；没加上的名字留在框里，写明原因 */
  async function addAll(names: string[]) {
    const failed: Array<{ name: string; reason: string }> = [];
    for (const name of names) {
      try {
        // 同一个车间的名单一个一个加，出错时才说得清是谁
        // eslint-disable-next-line no-await-in-loop
        await addLocalEmployee(addForm.workshop, name);
      } catch (cause) {
        failed.push({ name, reason: apiErrorMessage(cause, { fallback: '添加失败，请核对后重试。' }) });
      }
    }
    return failed;
  }

  async function saveAdd() {
    if (busy.value) return;
    const names = addNames.value;
    addForm.error = '';
    if (!addForm.workshop) addForm.error = '请选择车间。';
    else if (!names.length) addForm.error = '请填写姓名。';
    else if (names.some(name => name.length > 50)) addForm.error = '姓名太长了，一行写一个人。';
    if (addForm.error) return;
    busy.value = true;
    try {
      const failed = await addAll(names);
      const added = names.length - failed.length;
      if (failed.length) {
        addForm.names = failed.map(item => item.name).join('\n');
        addForm.error = `${added ? `已加 ${added} 人。` : ''}${failed.map(item => `${item.name}：${item.reason}`).join(' ')}`;
      } else addForm.visible = false;
      if (!added) return;
      addedCount.value += 1;
      ElMessage.success(added === 1 && names.length === 1 ? `已添加${names[0]}` : `已添加 ${added} 人`);
      await changeView('SHOWN');
    } finally {
      busy.value = false;
    }
  }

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
      savedCount.value += 1;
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
    groups,
    work,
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
    addNames,
    addedCount,
    savedCount,
    openAdd,
    saveAdd,
    editForm,
    openEdit,
    saveEdit
  };
}

export type EmployeeRoster = ReturnType<typeof useEmployeeRoster>;
