import { click, input, option, save, select, taskAttr, type GuideStep } from './warehouseSteps'
import { internalReceiptTitle } from '@/utils/internalReceipt'

type Workshop = 'METAL' | 'SEWING' | 'ASSEMBLY'
interface TrainingContext {
  workshop: Workshop
  taskNumber: string
  actors: Record<'worker-a' | 'worker-b' | 'reporter-c' | 'reporter-d', { name: string }>
  lessonData: {
    operations: string[]
    schemeNames: string[]
    cuttingSchemeNames?: string[]
    cuttingOperations?: string[]
    cuttingParts?: { name: string }[]
    parts: { name: string }[]
  }
}
interface Lesson {
  id: string
  title: string
  path: string
  steps: GuideStep[]
  requires?: string[]
  prepareAt?: number
}

const plans = {
  METAL: '/workshop/plans/metalworking', SEWING: '/workshop/plans/sewing',
  ASSEMBLY: '/workshop/plans/assembly', CUTTING: '/workshop/plans/cutting',
}
const byOperation = (name: string) => `tr:has([data-operation=${JSON.stringify(name)}])`
const openMetalPicker = '[data-testid="choose-metal-operations"]'
const metalPicker = '.el-dialog:has(.wr-metal-operation-pipe)'
const metalChoiceArea = `${openMetalPicker}, ${metalPicker} .el-dialog__body`

export function desktopLessons({ workshop, taskNumber, lessonData: data, actors }: TrainingContext): Lesson[] {
  const metal = workshop === 'METAL', sewing = workshop === 'SEWING', assembly = workshop === 'ASSEMBLY'
  const plan = plans[workshop]
  const preferred = sewing ? '订中皮' : assembly ? '堆架子' : data.operations[0]!
  const operation = data.operations.includes(preferred) ? preferred : data.operations[0]!
  const otherAssembly = assembly ? data.operations.filter(name => name !== operation) : []
  const staff = [actors['worker-a'].name, actors['worker-b'].name] as const
  const planMenu = (name: string, why: string, path: string): GuideStep[] => [
    { ...click(`.plan-row-actions${taskAttr(taskNumber)}[data-ready="true"] button`, `找到任务单 ${taskNumber}，点这一行的「选择」。`,
      '从任务单对应的产品行进入，接下来的操作才会记在这件产品上。'), role: 'director', path },
    click('.el-dropdown-menu__item:not(.is-disabled)', `点「${name}」。`, why, name),
  ]

  function wage(cutting = false): Lesson {
    const page = cutting ? plans.CUTTING : plan
    const op = cutting ? data.cuttingOperations![0]! : operation
    const row = byOperation(op)
    const picker = cutting ? 'cutting-group-select' : 'bom-display-select'
    const groups = cutting ? data.cuttingSchemeNames : data.schemeNames
    const steps = planMenu('新建工价', '先定好每道工序的单价，报工时才能按完成量算工资。', page)
    if (metal) {
      steps.push(
        {
          ...click(`${metalPicker} .el-dialog__footer button`, '任选管件和工序。同一根管可选多道，也可以再点一次取消。选好后点「生成明细」。',
            '每个管件和工序的组合会生成一行，各填各的工价。', '生成明细'),
          freeSelectors: metalChoiceArea, noteBefore: '.wr-metal-operation-pipe, .wr-wage-line-table',
        },
      )
    } else {
      steps.push(
        click('[data-testid="choose-operation-scheme"]', '点「选择方案」，看这个产品有哪些工序。', '已有方案整理好了常用工序，可以一次带入工价表。'),
        click(`button[aria-label=${JSON.stringify('选用工价方案 ' + groups![0])}]`, `在「${groups![0]}」旁点「选用」。`, '选与这件产品做法相符的方案，后面才能给对应工序填单价。'),
      )
      if (sewing) {
        const parts = cutting ? data.cuttingParts!.slice(0, 2) : [data.parts.find(p => p.name.includes('中皮')) || data.parts[0]!]
        steps.push(click(`${row} [data-testid="${picker}"] .el-select__wrapper`, `在「${op}」这一行选择${cutting ? '组成一套的裁片' : '缝制部位'}。`,
          cutting ? '先说清一套包括哪些裁片，大家报套数时才有同一个标准。' : '标明缝制部位，员工才能看懂这道工序具体做在哪里。'))
        for (const part of parts) {
          steps.push(option(`选择「${part.name}」。`, cutting ? '这片属于同一套，组里的裁片做齐后才算完成一套。' : '这个部位将和工序一起显示，方便按实物核对。', part.name))
        }
      }
    }
    if (!metal) {
      steps.push(input(`${row} input[aria-label="申报工价"]`, `给「${op}」填每${cutting ? '套' : '次'} 0.60 元。`,
        cutting ? '这里填一整套裁片的价钱，报工时按做齐的套数计价。' : '这里填做一次的价钱，之后用批准的单价乘以实际完成次数。'))
    }
    for (const name of otherAssembly) {
      steps.push(input(`${byOperation(name)} input[aria-label="申报工价"]`, `给「${name}」填每次 0.40 元。`, '各道工序的工价可以不同，做哪道就按哪道的单价报工。'))
    }
    const submitHint = metal ? '给每一行填上练习单价。可用「工价选择」补选，点行尾的删除按钮去掉多选的行。填好后点「提交」。' : '检查单价，提交给厂长审批。'
    const submit = save('[data-testid="wage-scheme-form"] footer button', submitHint, '厂长核准工价后，主管才能用这套单价报工。',
      '/wage-schemes/[^/]+/submit/$', '提交')
    if (metal) {
      submit.freeSelectors = [metalChoiceArea, `${metalPicker} .el-dialog__footer button`,
        '.wr-wage-line-table .el-input__wrapper:has(input[aria-label="申报工价"])', '.wr-wage-line-table button[aria-label="删除明细"]'].join(', ')
      submit.noteBefore = '.wr-metal-operation-pipe, .wr-wage-line-table'
    }
    steps.push(submit)
    return { id: cutting ? 'cutting-wage' : 'wage', title: cutting ? '创建裁剪工价' : '创建工价方案', path: page, steps }
  }

  const issue: Lesson = {
    id: 'issue', title: '生产领料', path: plan, prepareAt: metal ? undefined : 0, steps: [
      ...planMenu('生产领料', '开领料单，把这批产品需要的材料和数量报给仓库。', plan),
      select('领料人', '点领料人，选实际来领料的人。', '领料单上要留经手人，仓库发料时可以核对。'),
      option('本次由练习员工甲领料。', '选定后，仓管能从单上看到这批材料交给谁。', staff[0]),
      metal ? click('.material-issue-form button', '点「添加原材料」，查看本单的物料。', '先从这件产品的用料清单里找，能减少拿错规格的情况。', '添加原材料')
        : click('[data-testid="semi-partition"] header button', '点「添加半成品」。这张练习单的半成品已备好。', sewing ? '车缝先领裁好的裁片，再按部位缝制。' : '装配可以领取上道车间已交仓的缝制部件。'),
      ...(metal ? [{
        ...click('.el-dialog:has(.candidate-table tr.is-picked [data-can-issue="true"]) .el-dialog__footer button',
          '核对部位和规格，勾选你要加工且有库存的管材，再点「完成选择」。', '领对管材，后面报工、交仓才能对上这次加工的部件。', '完成选择'),
        freeSelectors: '.candidate-table tr:has([data-can-issue="true"])', noteBefore: '.candidate-table',
      }, {
        ...save('.material-issue-form button', '按原管根数填写本次要领的数量，再点「提交仓库审核」。', '仓库按整根发料，切成几支要另算。',
          '/material-issues/[^/]+/submit/$', '提交仓库审核'),
        freeSelectors: '[data-testid="raw-partition"] .quantity-input', noteBefore: '[data-testid="raw-partition"] .el-table',
      }] : [
        click('.candidate-table button[data-can-issue="true"]', '找到有库存的半成品，点这一行的「添加」。', '先核对部位和单位，再把需要领的半成品带入申请。'),
        click('.el-dialog__footer button', '点「加入本次领料」，把半成品带入申请。', '材料进入明细后，才能填写这一次真正要领的数量。', '加入本次领料'),
        input('[data-testid="semi-partition"] .quantity-input input', '本次练习领 1 个表内单位，填 1。', '仓库按这一行的单位发料，要让单上的数量和实物一致。'),
        save('.material-issue-form button', '核对物料和数量，点「提交仓库审核」。', '提交后，仓管才能按这张单核对材料并办理出库。', '/material-issues/[^/]+/submit/$', '提交仓库审核'),
      ]),
    ],
  }

  function reportSteps(cutting = false): GuideStep[] {
    const openReport = planMenu('计件报工', '主管从这里登记员工实际做了哪些工序、做了多少。', cutting ? plans.CUTTING : plan)
    const submit = save('.wr-report-actions button', '核对生产日期、员工和本次完成量，点「提交报工」。',
      '提交后会生成报工记录，可以按日期和任务单查到。', '/work-reports/$', '提交报工')
    if (metal) {
      return [...openReport, {
        ...submit,
        hint: '按管件和工序逐行选员工、填完成次数，没做的行留空。核对后点「提交报工」。',
        why: '同一根管有多道工序，能交仓的支数要看其中完成最少的那道。',
        freeSelectors: ['.wr-work-report-table .el-select__wrapper:has([aria-label="选择报工员工"])',
          '.wr-work-report-table .el-input__wrapper:has(input[aria-label="本次报工数量"])',
          '.wr-report-employee-options .el-select-dropdown__item:not(.is-disabled)', '.wr-confirm-message-box .el-message-box__btns button'].join(', '),
        noteBefore: '.wr-work-report-table',
      }]
    }
    const reporters = [actors['reporter-c'].name, actors['reporter-d'].name] as const
    const op = cutting ? data.cuttingOperations![0]! : operation
    const row = byOperation(op)
    const employee = (name: string, who: string) => [
      click(`${byOperation(name)} .el-select__wrapper:has([aria-label="选择报工员工"])`, `在「${name}」这一行选择实际做工的人。`,
        '报工按工序记到人，先确定这一道是谁做的。'),
      option(`选择${who}。`, '接下来填的完成量会记在所选员工名下。', who),
    ]
    const steps = [...openReport, ...employee(op, reporters[0])]
    if (assembly) {
      steps.push(option('丁也做了这道工序，再勾选报工员工丁。', '同一道工序有两个人做，分别选中后才能各记各的量。', reporters[1]))
      const closeEmployeeList = (name: string) =>
        click(`${byOperation(name)} [data-operation]`, `选好员工，点「${name}」收起名单。`, '收起名单就能看到工序行，继续逐项核对报工明细。')
      steps.push(closeEmployeeList(op))
      for (const other of otherAssembly) steps.push(...employee(other, reporters[0]), closeEmployeeList(other))
      steps.push(select('统一选择装配线', '两人都在一线。点表头的装配线选择框。', '这次大家都在同一条线，可以一次给整单选好产线。'),
        option('选「1线」，这一单统一使用一线。', '报工记录会带上实际工作的装配线，方便以后按线核对。', '1线'),
        click(`${row} input[aria-label="填写员工报工数量"]`, '点本次报工，展开两名员工各自的数量框。', '两个人做同一道工序，需要分别填写每个人做的次数。'),
        input(`input[aria-label="${reporters[0]}报工数量"]`, '丙做了 8 次，在丙的名字下填 8。', '这里只算丙自己完成的次数，丁的次数留在丁那一栏。'),
        input(`input[aria-label="${reporters[1]}报工数量"]`, '丁做了 4 次，在丁的名字下填 4。', '分开记录后，两个人的计件工资才能按各自的工作量算。'))
      for (const other of otherAssembly) {
        steps.push(input(`${byOperation(other)} input[aria-label="本次报工数量"]`, `丙另做了「${other}」6 次，在这行填 6。`, '同一员工做了不同工序，要分行记量，才能用对单价。'))
      }
    } else {
      steps.push(input(`${row} input[aria-label="本次报工数量"]`, cutting ? '整组裁片做齐 6 套，在这里填 6。' : '报工员工丙做了 8 次，填 8。',
        cutting ? '这道工序按整套计价，散片的总片数和做齐的套数不同。' : '员工这次的计件工资要用本次实际完成的次数来算。'))
    }
    steps.push(submit)
    return steps
  }

  const assignment: Lesson = {
    id: 'assign', title: '给员工派工', path: plan, requires: ['wage'], steps: [
      { ...click('.workshop-plan-list .erp-list-heading button', '在作业计划上方点「员工派工」。', '先把活派到人，员工下班填数量时才知道该报哪张单。', '员工派工'), role: 'director', path: plan },
      ...(assembly ? [
        click(`input[aria-label="选择${staff[0]}"]`, '同一道工序派两人，先勾选练习员工甲。', '先圈定这次做工的人，任务才会派给对应员工。'),
        click(`input[aria-label="选择${staff[1]}"]`, '再勾选练习员工乙。', '两人一起做这道工序，两个人都需要收到自己的任务。'),
        click('.app-window-dialog button', '点「给所选员工派工」。', '可以一次给选中的员工派同一项工作，再逐人核对。', '给所选员工派工'),
      ] : [click(`button[aria-label="调整${staff[0]}的派工"]`, '找到练习员工甲，点这一行的「派工」。', '从员工这一行进入，就能看到并调整他负责的工作。')]),
      select('选择生产任务单或产品', '打开任务单选择框。', '派工要落在具体订单和产品上，员工填量时才不会串单。'),
      option(`选 ${taskNumber} 和对应产品。`, '一个任务单可能有多种产品，工序要挂在实际做的产品上。', taskNumber),
      select('选择工序', '打开可派的工序。', '选好产品后，还要定下来让员工做哪道工序。'),
      { ...click('.assignment-operation-options .el-select-dropdown__item:not(.is-disabled)',
        metal ? '点列表中高亮的工序，把它派给员工甲。' : `选「${operation}」，它会出现在派工明细中。`,
        '下班填数量时，员工能看到自己负责的这道工序。', metal ? undefined : operation),
        reopenSelector: '.assignment-editor .el-select__wrapper:has([aria-label="选择工序"][aria-expanded="false"])' },
      ...(assembly ? staff.flatMap((person, i) => [
        click(`table[aria-label="调整派工明细"] tbody tr:nth-child(${i + 1}) .assembly-line-select .el-select__wrapper`, `给${person}安排装配线。`, '同一工序可以派给多人，装配线要按每个人的安排填写。'),
        option('选择 1 线。', '这条派工会标明一线，核对时能看出员工在哪条线做。', '1 线'),
      ]) : []),
      save('.app-window-dialog button', '对照员工、任务单和工序，点「保存派工」。', '保存后，员工打开下班报工就能按自己收到的任务填量。', '/employee-assignments/$', '保存派工', 'PUT'),
    ],
  }

  function receipt(cutting = false): Lesson {
    const page = cutting ? plans.CUTTING : plan
    const title = assembly ? '成品入库' : internalReceiptTitle(cutting ? 'CUTTING' : workshop)
    const steps = cutting ? reportSteps(true) : []
    const prepareAt = steps.length
    steps.push(...planMenu(title,
      assembly ? '装配好的产品要交成品仓，从这里登记这次交货。' : '车间加工好的半成品要交仓，从这里登记这批交货。', page))
    steps.push(input(assembly ? '.assembly-receipt-table input[aria-label$="本次入库数量"]:not(:disabled)' : 'input[aria-label$="本次入库"]:not(:disabled)',
      metal ? '看这一行的可入库数量，填写实际交仓的支数。练习可以先填 1 支。' : '这次交仓 2 个表内单位。先看可入数量，再填 2。',
      '按本次实际交仓数量填写，仓库收货时要和实物对数。'))
    if (metal) steps.push(click('.footer-bar button', '点「提交待入库」，打开数量核对窗口。', '发给仓库之前，再对一遍这批管件的交仓数量。', '提交待入库'))
    steps.push(save(assembly || metal ? '.el-dialog__footer button' : '.footer-bar button',
      '核对日期和数量，提交这张入库申请。', '仓库收到申请后，才能按单核对实物并确认收到的货。', assembly ? '/assembly-finished-receipts/(?:batch/)?$' : '/semi-finished-receipts/$',
      assembly ? '提交' : metal ? '提交申请' : '提交待入库'))
    return { id: assembly ? 'finished' : cutting ? 'cutting-receipt' : 'semi', prepareAt,
      title, path: page,
      requires: cutting ? ['issue', 'cutting-wage'] : ['issue', 'report'], steps }
  }

  return [
    wage(), ...(sewing ? [wage(true)] : []), issue,
    { id: 'report', title: assembly ? '主管报工 · 同工序多人' : '主管直接报工', path: plan, requires: ['wage'], steps: reportSteps() },
    assignment,
    { id: 'review', title: '核实并提交员工报工', path: '/workshop/work-reports', requires: ['assign'], steps: [
      { ...click('.wr-pending-entry', '点「今日待提交」。角标是需要核实的明细数。', '员工填的数量先到这里，主管核对后才能生成报工单。'), role: 'director', path: '/workshop/work-reports' },
      click('.pending-orders tbody button', `找到今天的 ${taskNumber}，点单号看各人的工序和数量。`, '同一任务单的员工明细放在一起，方便逐人对数。', taskNumber),
      save('[aria-label="任务单报工明细"] button', '逐行核对员工和数量，准确后点「整单提交」。', '一次确认同单明细，系统会按产品、车间和工价方案生成报工单。', '/pending-work-reports/groups/[^/]+/confirm/$', '整单提交'),
      click('[aria-label="提交状态"] .el-radio-button', '点「已提交」，查看刚才核实的记录。', '提交过的单据归在这里，方便确认哪些已经处理完。', '已提交'),
      click('.pending-orders tbody button', `点 ${taskNumber}，看同单员工共同生成的报工编号。`, '打开原任务单，可以对照每条员工明细记到了哪张报工单。', taskNumber),
      { selector: '.pending-details .report-reference', hint: '这里显示实际生成的报工单号。', why: '记下编号，之后查报工记录就能找到这次提交。', event: 'visible' },
    ] }, ...(sewing ? [receipt(true)] : []), receipt(),
  ]
}

export function registerDesktopTour() {
  const runtime = window as Window & { __HQ_TRAINING__?: TrainingContext; hqGuide?: { register: (config: { lessons: Lesson[] }) => void } }
  if (runtime.__HQ_TRAINING__) runtime.hqGuide?.register({ lessons: desktopLessons(runtime.__HQ_TRAINING__) })
}
