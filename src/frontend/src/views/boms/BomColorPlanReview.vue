<script setup lang="ts">
import { computed, ref } from 'vue'
import type { BomColorAssignment, BomColorDraftResult, BomColorPlan } from '@/types/bom'

const props = defineProps<{
  plan: BomColorPlan
  fileName: string
  busy: boolean
  result: BomColorDraftResult | null
}>()
const emit = defineEmits<{ edit: [id: string] }>()
const approval = defineModel<BomColorAssignment[] | null>({ required: true })
const selected = ref(props.plan.blocks.map(block => block.product_id))
const active = ref<number | null>(0)
const product = (id: string) => props.plan.products.find(item => item.id === id)
const choices = (quantity: number) => props.plan.products.filter(item => item.quantity === quantity)
const canSwap = computed(() => props.plan.blocks.some(block => choices(block.quantity).length > 1))
const valid = computed(() => selected.value.length > 1 && selected.value.length === props.plan.products.length
  && new Set(selected.value).size === props.plan.products.length
  && props.plan.blocks.every((block, i) => product(selected.value[i])?.quantity === block.quantity))
const total = computed(() => props.plan.products.reduce((sum, item) => sum + Number(item.quantity), 0))
const lines = computed(() => active.value === null ? props.plan.common : props.plan.blocks[active.value].lines)
const showShares = computed(() => active.value === null && lines.value.some(line => line.by_product))

function swap(index: number, id: string) {
  const other = selected.value.indexOf(id)
  if (props.busy || other === index || other < 0 || props.plan.blocks[index].quantity !== props.plan.blocks[other].quantity) return
  approval.value = null
  selected.value[other] = selected.value[index]
  selected.value[index] = id
  active.value = index
}

function confirm(checked: boolean | string | number) {
  approval.value = checked && valid.value
    ? props.plan.blocks.map((block, i) => ({ key: block.key, product_id: selected.value[i] }))
    : null
}
</script>

<template>
  <section class="content-card color-review">
    <h2>{{ result ? '分款草稿' : '核对分款方案' }}</h2>
    <p class="source">{{ plan.task_number }} · {{ fileName }} · 工作表「{{ plan.sheet_name }}」 · {{ plan.products.length }} 款，共 {{ total }} 件</p>

    <template v-if="result">
      <ElAlert type="success" :closable="false" show-icon
        :title="result.replayed ? '已找回上次创建的草稿，没有重复建单。' : '分款草稿已保存，请逐款打开核对。'" />
      <table aria-label="分款草稿列表">
        <thead><tr><th>任务款色</th><th>件数</th><th>BOM 编号</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="draft in result.drafts" :key="draft.id">
            <td>{{ product(draft.product_id)?.color }} · {{ product(draft.product_id)?.name }}</td>
            <td>{{ product(draft.product_id)?.quantity }}</td>
            <td>{{ draft.bom_number }}</td>
            <td><ElButton link type="primary" @click="emit('edit', draft.id)">打开草稿</ElButton></td>
          </tr>
        </tbody>
      </table>
    </template>

    <template v-else>
      <ElAlert v-if="plan.warnings.length" type="warning" :closable="false" show-icon>
        <p v-for="warning in plan.warnings" :key="warning">{{ warning }}</p>
      </ElAlert>
      <p class="hint">{{ canSwap ? '如需调整，在下拉框选择相同件数的另一款，两款会交换分区。' : '按原表分区逐款核对颜色和件数。' }}共用料按款列出用量，整单采购只算一次。</p>
      <div class="scroll">
        <table aria-label="原表分区与任务款色">
          <thead><tr><th>原表分区</th><th>原表件数</th><th>对应任务款色</th><th>任务件数</th><th>用料明细</th></tr></thead>
          <tbody>
            <tr v-for="(block, i) in plan.blocks" :key="block.key" :class="{ active: active === i }">
              <td>{{ block.title }} <ElTag v-if="selected[i] !== block.product_id" size="small" type="warning">已调整</ElTag></td>
              <td>{{ block.quantity }}</td>
              <td>
                <ElSelect :model-value="selected[i]" :aria-label="block.title + '对应任务款色'"
                  :disabled="busy || choices(block.quantity).length < 2" @change="swap(i, $event)">
                  <ElOption v-for="item in choices(block.quantity)" :key="item.id" :value="item.id"
                    :label="[item.color, item.code, item.name].filter(Boolean).join(' · ')" />
                </ElSelect>
              </td>
              <td>{{ product(selected[i])?.quantity }}</td>
              <td><ElButton link type="primary" :aria-pressed="active === i" @click="active = i">专用 {{ block.lines.length }} 行</ElButton></td>
            </tr>
            <tr v-if="plan.common.length" :class="{ active: active === null }">
              <td colspan="4">整单共用 · {{ total }} 件</td>
              <td><ElButton link type="primary" :aria-pressed="active === null" @click="active = null">共用 {{ plan.common.length }} 行</ElButton></td>
            </tr>
          </tbody>
        </table>
      </div>

      <h3>{{ active === null ? '整单共用料' : product(selected[active])?.color + ' · 专用料' }}（{{ lines.length }} 行）</h3>
      <div class="scroll lines">
        <table aria-label="分款用料明细">
          <thead>
            <tr>
              <th>原行</th><th>分区</th><th>品名</th><th>规格</th><th>单位</th><th>单耗</th>
              <template v-if="showShares"><th v-for="item in plan.products" :key="item.id">{{ item.color }}用量</th></template>
              <th>总耗</th><th>{{ active === null ? '整单采购量' : '本款采购量' }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(line, i) in lines" :key="i">
              <td>{{ line.row }}</td><td>{{ line.section }}</td><td>{{ line.name }}</td>
              <td>{{ line.specification || '—' }}</td><td>{{ line.unit || '—' }}</td><td>{{ line.per_unit || '—' }}</td>
              <template v-if="showShares"><td v-for="item in plan.products" :key="item.id">{{ line.by_product?.[item.id] || '—' }}</td></template>
              <td>{{ line.total || '—' }}</td>
              <td>{{ line.purchase || '—' }}<small v-if="line.review" class="review-note">{{ line.review }}</small></td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!valid" role="alert">分区和任务款色未能逐一对应，请重新核对任务与原表。</p>
      <ElCheckbox :model-value="Boolean(approval)" :disabled="busy || !valid" @change="confirm">
        已核对用料表版本、每款的颜色和数量、共用料采购量，确认按此方案创建草稿
      </ElCheckbox>
    </template>
  </section>
</template>

<style scoped>
.color-review { min-width: 0; font-size: 13px; line-height: 1.6; }
h2 { margin: 0; font-family: "Noto Serif SC", "Songti SC", serif; font-size: 21px; line-height: 32px; }
p { margin: 0; }
.source { color: var(--erp-color-text-secondary); margin: 4px 0 10px; overflow-wrap: anywhere; }
.hint, h3 { margin: 12px 0 6px; }
h3 { font-size: 15px; font-weight: 500; }
.scroll { overflow: auto; }
.lines { max-height: 262px; }
table { width: 100%; border-spacing: 0; font-variant-numeric: tabular-nums; }
th, td { border-bottom: 1px solid var(--erp-table-border); padding: 5px 10px; text-align: left; }
th { background: var(--erp-table-header-background); font-weight: 500; white-space: nowrap; color: var(--erp-table-header-text); }
.lines th { position: sticky; top: 0; }
.lines td { min-width: 52px; overflow-wrap: anywhere; }
.lines td:nth-child(3), .lines td:nth-child(4) { min-width: 105px; }
.review-note { display: block; min-width: 150px; max-width: 270px; font-size: 12px; color: var(--el-color-warning-dark-2); }
.active { background: var(--erp-color-selected); }
.el-select { min-width: 240px; }
.el-checkbox { margin-top: 14px; max-width: 100%; height: auto; white-space: normal; }
[role=alert]:not(.el-alert) { color: var(--erp-color-danger); }
</style>
