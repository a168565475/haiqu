# 车间操作引导（新建工价）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans。用户已同意直接做，本会话内逐项完成。

**Goal:** 电脑版“教我新建工价”：选单、选工序或方案、填单价、核对提交，全程在真实页面上带着走。

**Architecture:** 通用引导分两层：`useStepGuide` 按响应式条件算出当前一步，`step-guide.vue` 负责亮框和气泡。工价页的步骤写在按需加载的 `wage-guide.vue` 里，直接读表单状态。选单窗口复用作业计划的接口。

**Tech Stack:** Vue 3、TypeScript、Element Plus、Vitest。

**Spec:** `docs/superpowers/specs/2026-12-23-workshop-step-guide-design.md`

## Global Constraints

- 只改 `src/frontend-next`；`pnpm check:erp` 必须通过。
- 不做手机版；不改后端；不改提交内容和校验。
- 不遮屏、不锁操作；引导代码按需加载。

## Review Focus

- 单价刚打出“0”就跳走 → 打字期间停在原处，离开或按回车才走。
- 多选只选了一个就跳走 → 显示已选数量，由用户决定何时继续。
- 方案带出很多工序但只做其中几道 → 填好一道后可点“其余不做”。
- 表格横向滚动或弹窗移动 → 亮框跟着走，不留在原处。
- 切到别的页签 → 引导隐藏，回来继续。

### Task 1: 引导的公用部分

**Files:** Create `src/hooks/use-step-guide.ts`(+spec), `src/components/guide/place-bubble.ts`(+spec), `src/components/guide/step-guide.vue`(+spec)

**Interfaces — Produces:**
- `interface GuideStep { key: string; phase: number; text: string; tip?: string; list?: string[]; target?: () => Element | null | undefined; done: boolean; hold?: 'typing' | 'choosing'; autoFocus?: boolean; action?: { label: string; run: () => void } }`
- `useStepGuide(steps: () => GuideStep[], running: () => boolean): { current: ComputedRef<GuideStep | undefined>; focused: ShallowRef<Element | null>; release: () => void }`
- `placeBubble(target: Box | null, size: Size, view: Size, avoid?: Box | null): { x: number; y: number }`

- [x] 测试：取第一个没完成的步骤；`hold` 步骤在焦点离开前不跳；回车后到下一步并聚焦；停用后不监听。
- [x] 测试：气泡依次试上、右、左、下，不盖住目标和展开的下拉，放不下时夹在屏幕内。
- [x] 实现并通过，提交。

### Task 2: 选单窗口

**Files:** Create `src/views/workshop/guide/wage-task-picker.vue`(+spec), `src/views/workshop/plan-list/plan-wage.ts`；Modify `plan-list/use-plan-actions.ts`, `plan-list/index.vue`, `wage-list/index.vue`

**Interfaces — Produces:** `firstByKey(members, keyOf)`、`wageTargets(members, statuses)`、`wageQuery(row, status)`；窗口 `v-model`、可选 `category`。

- [x] 测试：默认只列没定工价的单；搜索时列出全部并写明状态；点一下带 `guide=1` 打开新建页；没有权限不显示入口。
- [x] 实现并通过，提交。

### Task 3: 新建工价的步骤

**Files:** Create `src/views/workshop/wage-form/wage-steps.ts`, `wage-guide.vue`(+spec)；Modify `wage-form/index.vue`, `use-wage-form.ts`, `modules/metal-operation-dialog.vue`

- [x] 测试：金工（勾工序、生成明细、填价、核对）、车缝（选方案、部位、单价、其余不做）、裁剪（裁片多选）、装配（只填价）；走不下去时写明原因；提交成功后提示等厂长批准；关掉后不再出现。
- [x] 实现并通过，提交。

### Task 4: 实际走一遍

- [x] 用正式数据的本机副本，四种车间各走一遍，检查亮框位置、横向滚动、弹窗、深色主题。
- [x] 测每帧耗时和按需加载的文件大小；跑全量测试、类型检查、lint、构建。
