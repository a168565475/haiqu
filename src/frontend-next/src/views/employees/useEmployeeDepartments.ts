import { computed, type Ref } from 'vue'
import type { AccessDepartment } from '@/types/access'

type Department = Pick<AccessDepartment, 'id' | 'unit_code' | 'unit_name' | 'parent_id'>
type Member = {
  department_ids?: string[]
  department_name?: string
  department?: string
  workshop_name?: string
  display_name?: string
  employee_name?: string
  name?: string
}

const collator = new Intl.Collator('zh-CN', { numeric: true })
function compareGroup(a: string, b: string) {
  if (!a || !b) return Number(!a) - Number(!b)
  return collator.compare(a, b)
}

export function compareEmployees(a: Member, b: Member) {
  return compareGroup((a.department_name ?? a.department ?? '').trim(), (b.department_name ?? b.department ?? '').trim())
    || compareGroup(a.workshop_name ?? '', b.workshop_name ?? '')
    || collator.compare(a.display_name ?? a.employee_name ?? a.name ?? '', b.display_name ?? b.employee_name ?? b.name ?? '')
}

interface Branch {
  id: string
  label: string
  depth: number
  ids: Set<string>
  workshop?: string
}

function matches(row: Member, branch: Branch) {
  return row.department_ids?.some(id => branch.ids.has(id))
    && (branch.workshop === undefined || (row.workshop_name ?? '') === branch.workshop)
}

function departmentBranches(departments: Department[], roster: Member[]) {
  const byParent = new Map<string | null, Department[]>()
  const ids = new Set(departments.map(d => d.id))
  for (const department of departments) {
    const parent = department.parent_id && ids.has(department.parent_id) ? department.parent_id : null
    if (!byParent.has(parent)) byParent.set(parent, [])
    byParent.get(parent)!.push(department)
  }
  const result: Branch[] = []
  function append(department: Department, depth: number, company = false) {
    const branch = {
      id: department.id,
      label: company ? `${department.unit_name}（直属）` : department.unit_name,
      depth,
      ids: new Set([department.id]),
    }
    result.push(branch)
    for (const child of byParent.get(department.id) ?? []) {
      const descendants = append(child, company ? depth : depth + 1)
      if (!company) descendants.forEach(id => branch.ids.add(id))
    }
    if (department.unit_code === 'DEPT_PRODUCTION') {
      // 车间仅用于浏览，保留生产部的真实部门 ID 和角色范围。没车间的只算直接在生产部的，财务、仓储这些下级部门不算。
      const direct = new Set([department.id])
      const workshops = new Set(roster.filter(row => matches(row, row.workshop_name ? branch : { ...branch, ids: direct })).map(row => row.workshop_name || ''))
      const names = [...workshops].filter(Boolean).sort((a, b) => a.localeCompare(b, 'zh-CN'))
      if (workshops.has('')) names.push('')
      for (const workshop of names) {
        result.push({
          id: `workshop:${workshop}`, label: workshop || '未分配车间',
          depth: depth + 1, ids: workshop ? branch.ids : direct, workshop,
        })
      }
    }
    return branch.ids
  }
  // 公司汇总由“全部部门”显示，保留按公司直属查人的入口。
  for (const root of byParent.get(null) ?? []) append(root, 1, root.unit_code === 'HAIQU')
  // 按本页人员范围隐藏空部门。临时查询不改变已有人员的归属或选中范围。
  return result.filter(branch => roster.some(row => matches(row, branch)))
}

export function useEmployeeDepartments<T extends Member>(
  departments: () => Department[],
  members: () => T[],
  selected: Ref<string>,
  roster: () => T[],
) {
  // 搜索只改变人数，不移除已选车间。
  const branches = computed(() => departmentBranches(departments(), roster()))
  const active = computed(() => branches.value.find(b => b.id === selected.value))
  const activeIds = computed(() => active.value?.ids)
  const unassigned = (row: Member) => row.department_ids?.length === 0
  const options = computed(() => {
    const rows = members()
    return [
      { id: 'all', label: '全部部门', depth: 0, count: rows.length },
      ...branches.value.map(branch => ({
        id: branch.id, label: branch.label, depth: branch.depth, count: rows.filter(row => matches(row, branch)).length,
      })),
      ...(roster().some(unassigned)
        ? [{ id: 'none', label: '未分配部门', depth: 0, count: rows.filter(unassigned).length }]
        : []),
    ]
  })
  const visibleRows = computed(() => {
    const rows = members()
    if (selected.value === 'all') return [...rows].sort(compareEmployees)
    if (selected.value === 'none') return rows.filter(unassigned).sort(compareEmployees)
    const branch = active.value
    return branch ? rows.filter(row => matches(row, branch)).sort(compareEmployees) : []
  })
  const activeLabel = computed(() => selected.value === 'none' ? '未分配部门' : active.value?.label)
  return { options, activeIds, activeLabel, visibleRows }
}
