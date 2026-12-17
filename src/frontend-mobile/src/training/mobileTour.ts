import type { TrainingContext, TrainingLesson, TrainingStep } from '@/types/workshopTraining'
import { semiReceiptTitle } from '@/utils/planDisplay'

const categoryLabels = { METAL: '金工', SEWING: '车缝', CUTTING: '裁剪', ASSEMBLY: '装配' }
type Category = keyof typeof categoryLabels
const step = (selector: string, hint: string, why: string, options: Partial<TrainingStep> = {}): TrainingStep =>
  ({ selector, hint, why, event: 'click', ...options })
const field = (selector: string, hint: string, why: string) => step(selector, hint, why, { event: 'change' })
const pick = (name: string, value: string, why: string, row = '', optional = false) => [
  step(`${row} [data-field="${name}"]`.trim(), `点这里选择${name}。`, why, { optional }),
  step(`.wage-picker[aria-label="选择${name}"] .wage-picker-option`, `点「${value}」。`, why, { text: value, optional }),
]
const post = (path: string) => ({ success: { method: 'POST' as const, path } })
function courseOperation(c: TrainingContext, cutting = false) {
  if (cutting) return c.lessonData.cuttingOperations![0]!
  const preferred = { METAL: '割管', SEWING: '订中皮', ASSEMBLY: '堆架子' }[c.workshop]
  return c.lessonData.operations.includes(preferred) ? preferred : c.lessonData.operations[0]!
}

function wage(c: TrainingContext, cutting = false): TrainingLesson {
  const craft = c.crafts[cutting ? 1 : 0]
  const card = `.wage-target[data-task-number="${c.taskNumber}"][data-craft="${craft}"]`
  const op = courseOperation(c, cutting)
  const metal = c.workshop === 'METAL'
  const opRow = `.wage-line[data-operation=${JSON.stringify(op)}]`
  const parts = c.lessonData.parts
  const part = parts.find(p => p.name.includes('中皮')) || parts[0]
  const pieces = cutting ? c.lessonData.cuttingParts!.slice(0, 2) : []
  const schemes = cutting ? c.lessonData.cuttingSchemeNames! : c.lessonData.schemeNames
  return { id: cutting ? 'cutting-wage' : 'wage', title: cutting ? '裁剪工价' : '创建工价', path: '/m/wage-schemes', steps: [
    step('.wage-search input', `在生产任务单号里输入 ${c.taskNumber}，然后点键盘上的完成。`, '同款产品可能有好几张单，任务单号能区分它们。', { event: 'change', role: 'director' }),
    step('.wage-search-button', '点搜索，找这张练习单。', '把这张单的产品和工艺筛出来，方便核对。'),
    step(`${card} .wage-target-action button`, `核对工艺「${craft}」，点新建工价。`, '价格要建在实际要做的产品和工艺上。'),
    step('.wage-form-page .wage-lines, .wage-product-choice', '查看这张工价单。', '先找准要定价的工序，再往对应行填单价。', { event: 'visible' }),
    ...(metal ? [
      step('.wage-form-page .work-footer button', '选一支管的部位、工序，填练习单价。同一支管点「同部位再加一道」，换管点「再加一道工序」。选好后再提交。',
        '每个管件和工序可以分别定价。管件、工序和单价都可以自己选，不用照抄示例。', {
          freeSelectors: '.wage-form-page .wage-lines, .wage-picker[aria-modal="true"]',
          noteBefore: '.wage-form-page .wage-lines', ...post('/wage-schemes/[^/]+/submit/$'),
        }),
    ] : [
      ...(schemes.length > 1 ? pick('工价方案', schemes[0]!, '方案决定这张单按哪组工序定价。') : []),
      ...(schemes.length === 1 ? [step('.wage-fixed-part', `这张单只有「${schemes[0]}」一个方案，已自动带出。`, '确认方案后，就按它列出的工序定价。', { event: 'manual' })] : []),
      ...(cutting ? [step(`${opRow} [data-field="裁片"]`, '打开裁片列表，选出组成一套的裁片。', '按套定工价，要先说清一套里有哪些裁片。'),
        ...pieces.map(piece => step('.wage-picker-option', `勾选「${piece.name}」。`, '勾上的裁片会计入这一套。', { text: piece.name })),
        step('.wage-picker-done', '核对裁片后，点完成。', '把选好的裁片放到这道工序下，一起按套计价。')] : part ? pick('部位', part.name, '选准产品部位，这笔工价才会对应实际加工的部件。', opRow, true) : []),
      ...(c.workshop === 'ASSEMBLY' ? c.lessonData.operations.map(name =>
        field(`.wage-line[data-operation=${JSON.stringify(name)}] .wage-price input`, `给「${name}」填 1 元／次。`, '报工时，这道装配工序按完成次数和这里的单价计价。'))
        : [field(`${opRow} .wage-price input`, `给「${op}」填 1 元／${cutting ? '套' : '次'}。`, cutting ? '这道工序按套计价，填的是做完一套的工价。' : '报工时，完成一次这道工序就按这里的单价算。')]),
      step('.work-footer button', '核对价格和单位，点提交交给厂长审批。', '厂长批准后，主管才能按这套工价报工。', post('/wage-schemes/[^/]+/submit/$')),
    ]),
  ] }
}

function plan(c: TrainingContext, category: Category, action: string, why: string, path?: string): TrainingStep[] {
  return [
    step('.task-search input', `在搜索框输入 ${c.taskNumber}，然后点键盘上的完成。`, '按任务单号找，能区分同款产品的不同订单。', { event: 'change', role: 'director', path }),
    step('.task-search > button', '点搜索。', '筛出这张任务单的排产，方便找到要操作的那一行。'),
    step('.workshop-tabs [role=tab]', `点「${categoryLabels[category]}」看本车间的排产。`, '同一张任务单可能经过几个车间，每个车间各做自己的工序。', { text: categoryLabels[category], optional: true }),
    step(`.plan-list-row[data-task-number="${c.taskNumber}"][data-category="${category}"] .plan-actions button`, `核对单号和产品，点「${action}」。`, why, { text: action }),
  ]
}

function issue(c: TrainingContext): TrainingLesson {
  const metal = c.workshop === 'METAL'
  const materialPicker = '.issue-material-picker[role=dialog]'
  return { id: 'issue', title: '生产领料', path: '/m/production-issue', prepareAt: metal ? undefined : 0, steps: [
    ...plan(c, c.workshop, '申请领料', '从排产行领料，仓库就知道这批料用在哪张单、哪个产品上。'),
    ...(metal ? [
      step(`${materialPicker} footer button`, '选自己这次要加工的管件所用的原管，可以多选，再点「确认选择」。',
        '领料、报工和交仓按同一个管件核对。', { freeSelectors: `${materialPicker} .picker-options`, noteBefore: `${materialPicker} .picker-tabs` }),
    ] : [
      step(`${materialPicker} [role=tab]`, '点「半成品」。这张练习单的半成品已备好。', c.workshop === 'SEWING' ? '车缝从这里领裁好的裁片。' : '装配从这里领取上道车间交仓的缝制部件。', { text: '半成品' }),
      step(`${materialPicker} [role=tabpanel][aria-label="半成品"] [data-in-stock=true] input`, '看「本次可领」，勾选一项有库存的半成品。', '核对部位和单位，就知道领的是哪件、能领多少。'),
      step('.issue-material-picker footer button', '点确认选择，把物料带入申请。', '只有带进申请的物料，才能填写这次要领多少。'),
    ]),
    step('.recipient-trigger', '点领料人，选这次到仓库领料的人。', '让仓库知道这批料要交给谁。'),
    step('.issue-picker-popup .van-picker__confirm', '上下滑动找到领料人，然后点确认。', '确认后，这个人的名字会记在领料单上。'),
    step('.submit-bar button', metal ? '按行填「这次要领」的根数，再点「提交领料申请」。如要换原管，可以重新选择物料。'
      : '在「这次要领」填 1 个表内单位，核对半成品后提交。',
    metal ? '仓库按原管根数发料。后面报工、交仓按这些原管对应的管件练习。'
      : '仓库按所选半成品的单位发货，数量要和实物对得上。',
    { freeSelectors: `.issue-selection, .issue-material, ${materialPicker}, .van-dialog .van-dialog__footer`,
      noteBefore: '.issue-selection', ...post('/material-issues/[^/]+/submit/$') }),
  ] }
}

function report(c: TrainingContext, cutting = false): TrainingLesson {
  const assembly = c.workshop === 'ASSEMBLY'
  const metal = c.workshop === 'METAL'
  const fillEmployee = (name: string, index: number, entry = '.report-entry') => {
    const person = `${entry} .report-employee-row:nth-child(${index + 1} of .report-employee-row)`
    return [
      step(`${person} .report-choice`, `点员工，给${name}填本次完成量。`, '先确定是谁做的，才能把这道工序的次数记到本人名下。'),
      step('.report-picker-options .van-cell', `选择${name}。`, '选中谁，接下来填的完成量就归谁。', { text: name }),
      ...(assembly ? [step(`${person} .van-radio`, `为${name}选 1 线。`, '把这名员工的完成量记到实际开工的装配线。', { text: '1 线' })] : []),
      field(`${person} .report-quantity input`, `在${name}的本次次数里填 1。`, '每人填自己这次完成的次数，合计时才能算准。'),
    ]
  }
  const op = courseOperation(c, cutting)
  const firstEntry = `.report-entry[data-operation=${JSON.stringify(op)}]`
  return { id: 'report', title: assembly ? '主管报工 · 两人做同一道工序' : '主管直接报工', path: '/m/production-report', requires: ['wage'], steps: [
    ...plan(c, cutting ? 'CUTTING' : c.workshop, '生产报工', '从对应产品报工，完成量就会记在这张任务单上。', '/m/production-report'),
    step('.craft-row .report-button:not(:disabled), .report-entry .report-choice', '等报工表加载。', '表里列出了这个产品可以报工的工艺或工序。', { event: 'visible' }),
    step('.craft-row .report-button:not(:disabled)', '点已批准工价对应工艺的报工。', '选好工艺，才能按对应工价记录各道工序的次数。', { optional: true }),
    ...(!metal ? fillEmployee(c.actors['reporter-c'].name, 0, firstEntry) : []),
    ...(assembly ? [step(`${firstEntry} .report-add-employee`, '同一道工序还有人一起做，在这道工序下面点「加员工」。', '每人有自己的一行，才能分别记录两个人的完成量。'), ...fillEmployee(c.actors['reporter-d'].name, 1, firstEntry),
      ...c.lessonData.operations.filter(name => name !== op).flatMap(name => fillEmployee(c.actors['reporter-c'].name, 0, `.report-entry[data-operation=${JSON.stringify(name)}]`))] : []),
    ...(metal ? [
      step('.report-work-page .work-footer button', '任选做过的管件和工序，选员工、填次数，再提交并确认。进入交仓练习时会备好可用数量。',
        '一个管件有好几道工序时，可交仓数量要看各道工序都完成了多少。', {
          freeSelectors: '.report-entry, .report-picker, .van-dialog .van-dialog__footer', noteBefore: '.report-entry',
          ...post('/workshop-reporting/work-reports/$'),
        }),
    ] : [
      step('.work-footer button', '核对每个人各做了多少，点提交报工。', '提交前把人和次数对应好，避免把产量记给别人。'),
      step('.van-dialog__confirm', '看清人数和次数，确认提交。', '确认后，这次完成量才会生成报工记录。', post('/workshop-reporting/work-reports/$')),
    ]),
  ] }
}

function assign(c: TrainingContext): TrainingLesson {
  const names = [c.actors['worker-a'].name, c.actors['worker-b'].name]
  const assembly = c.workshop === 'ASSEMBLY'
  return { id: 'assign', title: '给员工派工', path: '/m/employee-assignments', requires: ['wage'], steps: [
    ...(assembly ? [
      step('.dispatch-header .primary-action', '两人做同一道工序，点「批量派工」。', '批量派工可以把同一道工序一次安排给几个人。', { role: 'director' }),
      ...names.map(name => step(`input[aria-label="选择${name}"]`, `勾选${name}。`, '勾中的员工会一起收到接下来选的工序。')),
      step('.batch-footer .primary-action', '两位员工都选好后，点下一步。', '先确定人员，再给他们安排共同的任务。'),
    ] : [step(`.worker[aria-label="${names[0]}"] .edit-action`, `找到${names[0]}，点他旁边的派工。`, '从员工自己的这一行进去，就能把任务派给本人。', { role: 'director' })]),
    step('.assignment-editor footer button', '点添加工序，打开可派任务。', '一人可以领到多项任务，每项要指明做哪道工序。', { text: '添加工序', optional: true }),
    step('.assignment-editor nav button', `选择${categoryLabels[c.workshop]}工序。`, '先选车间，列表里就能找到本车间可以派的工序。', { text: categoryLabels[c.workshop], optional: true }),
    step('.assignment-editor button.product', `选生产任务单 ${c.taskNumber}。`, '把任务派在对应产品下，员工填的数量才归到这张单。', { text: c.taskNumber }),
    ...(c.workshop === 'METAL' ? [
      step('.assignment-editor footer .van-button--primary', '勾选这位员工要做的管件和工序，可以多选。选好后点「加入派工」。',
        '选中的每项派工都会出现在员工的下班填报中。', { text: '加入派工', freeSelectors: '.assignment-editor .operation', noteBefore: '.assignment-editor .operation' }),
    ] : [
      step('.assignment-editor .operation:has(input:not(:disabled))', `勾选「${courseOperation(c)}」。`, '这里选的工序，就是员工下班需要填完成量的那一项。', { text: courseOperation(c) }),
      step('.assignment-editor footer .van-button--primary', '点加入派工，看这次为谁安排了什么。', '先放进待保存的清单，方便一起核对。', { text: '加入派工' }),
    ]),
    ...(assembly ? names.flatMap(name => [
      step(`.assignment-editor [aria-label="${name}的装配线"]`, `给${name}选装配线。`, '每个装配员工都要对应到自己实际开工的生产线。'),
      step('.van-action-sheet__item', '点「1 线」。', '选中的生产线会跟这名员工的派工一起保存。', { text: '1 线' }),
    ]) : []),
    step('.assignment-editor footer .van-button--primary', '核对员工和工序，点保存派工。', '保存后，员工才会在自己的下班打卡页看到这项任务。', { text: '保存派工', success: { method: 'PUT', path: '/workshop-reporting/employee-assignments/$' } }),
  ] }
}

function review(c: TrainingContext): TrainingLesson {
  return { id: 'review', title: '主管核实员工报工', path: '/m/production-report?view=today', requires: ['assign'], steps: [
    step('.pending-toolbar input[type=date]', '这里按员工填写的日期查询。本次保留今天。', '先选对日期，才能找到要核实的那一天的记录。', { event: 'manual' }),
    step('.pending-row .detail-table', `在 ${c.taskNumber} 下面逐行核对员工、工序和数量。同一任务单的记录一起提交。`, '同单多人可以一起提交，先逐行确认每个人做了多少。', { event: 'manual' }),
    step('.pending-row .order-actions .submit', '点「核实并提交此任务单」，系统会生成报工单。', '核实后，这张任务单上确认过的数量才记入报工单。', post('/pending-work-reports/groups/[^/]+/confirm/$')),
  ] }
}

function receipt(c: TrainingContext, cutting = false): TrainingLesson {
  const finished = c.workshop === 'ASSEMBLY'
  const title = finished ? '成品入库' : semiReceiptTitle(cutting ? 'CUTTING' : c.workshop)
  const reporting = cutting ? report(c, true).steps : []
  return { id: finished ? 'finished' : cutting ? 'cutting-receipt' : 'semi', title, path: cutting ? '/m/production-report' : '/m/production-receipt', prepareAt: reporting.length, requires: cutting ? ['issue', 'cutting-wage'] : ['issue', 'report'], steps: [
    ...reporting,
    ...plan(c, cutting ? 'CUTTING' : c.workshop, title, '从对应产品交仓，收到的货就能追到这张任务单。', '/m/production-receipt'),
    field(finished ? '.receipt-quantity input:not(:disabled)' : '.semi-quantity input:not(:disabled)', '先看这项剩余可入数量，本次入库填 1。', '按这次实际交仓的数量填，避免把已交过的货再记一次。'),
    step('.work-footer button', '核对入库数量和收货日期，提交给仓库。', '仓管收到交仓记录后，才能核对实物并确认入库。', post(finished ? '/assembly-finished-receipts/(?:batch/)?$' : '/semi-finished-receipts/$')),
  ] }
}

export function registerMobileTour() {
  const c = window.__HQ_TRAINING__
  if (!c || !window.hqGuide) return
  const sewing = c.workshop === 'SEWING'
  window.hqGuide.register({ lessons: [
    wage(c), ...(sewing ? [wage(c, true)] : []), issue(c), report(c), assign(c), review(c),
    ...(sewing ? [receipt(c, true)] : []), receipt(c),
  ] })
}
