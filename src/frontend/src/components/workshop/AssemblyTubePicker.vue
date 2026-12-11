<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { createClientUuid } from '@/utils/clientUuid'
import { useAuthStore } from '@/stores/auth'
import { isAxiosError } from 'axios'
import { fetchAssemblyTubes, submitAssemblyTubes } from '@/api/materialIssues'
import type { AssemblyTubeInput, AssemblyTubeOption } from '@/types/materialIssue'

const props = defineProps<{ task: string; workshop: string; recipient: string; issueAt: string; remark: string; disabled: boolean }>()
const emit = defineEmits<{ saved: [id: string]; busy: [value: boolean] }>()
const products = ref<AssemblyTubeOption[]>([]), loading = ref(false), saving = ref(false), error = ref('')
const sets = reactive<Record<string,string>>({}), omitted = reactive(new Set<string>())
const selected = computed(() => products.value.filter(p => Number(sets[p.schedule_product_id]) > 0))
const totals = computed(() => {
  const stocks = new Map<string, { key: string; name: string; spec: string; color: string; need: number; available: number; overOrder: boolean }>()
  for (const product of selected.value) {
    for (const line of product.tubes) {
      const key = line.stock_item_id, need = Number(sets[product.schedule_product_id]) * Number(line.quantity_per_set)
      const row = stocks.get(key) || { key, name: line.material_name, spec: line.specification, color: line.color, need: 0,
        available: Number(line.max_issue_quantity), overOrder: false }
      row.need += need
      row.overOrder ||= need > Number(line.order_remaining)
      stocks.set(key, row)
    }
  }
  return [...stocks.values()]
})
const included = computed(() => totals.value.filter(r => !omitted.has(r.key)))
const invalid = computed(() => Object.values(sets).some(n => n && (!/^\d+$/.test(n) || Number(n) > 2147483647))
  || included.value.some(r => r.need > r.available || !Number.isSafeInteger(r.need))
  || selected.value.some(p => !p.tubes.some(t => !omitted.has(t.stock_item_id))))
const attempt = ref<AssemblyTubeInput>()
const storageKey = ['assembly-tube-issue', useAuthStore().user?.id, props.task, props.workshop].join('/')
function remember(payload?: AssemblyTubeInput) {
  attempt.value = payload
  if (payload) sessionStorage.setItem(storageKey, JSON.stringify(payload))
  else sessionStorage.removeItem(storageKey)
}
function failure(cause: unknown) {
  if (isAxiosError(cause)) {
    const body = cause.response?.data
    return body?.error?.message || body?.detail || (Array.isArray(body) ? body.join('；') : '') || cause.message
  }
  return cause instanceof Error ? cause.message : '领料申请失败。'
}
async function load() {
  loading.value = true; error.value = ''
  try {
    products.value = await fetchAssemblyTubes(props.task, props.workshop)
    if (attempt.value) {
      totals.value.filter(t => !attempt.value!.stock_keys.includes(t.key)).forEach(t => omitted.add(t.key))
      error.value = '有一笔提交结果待核对。'
    }
  }
  catch (e) { error.value = failure(e) }
  finally { loading.value = false }
}
async function submit() {
  if (saving.value || props.disabled) return
  if (!attempt.value && (!props.recipient || !props.issueAt)) { error.value = '请先填写领料人和领料时间。'; return }
  const payload = attempt.value ?? { client_request_id: createClientUuid(), production_task_id: props.task, workshop_id: props.workshop,
    recipient_workshop_employee_id: props.recipient, issue_at: props.issueAt, remark: props.remark,
    products: selected.value.map(p => ({ schedule_product_id: p.schedule_product_id, revision: p.revision, sets: Number(sets[p.schedule_product_id]) })),
    stock_keys: included.value.map(r => r.key) }
  saving.value = true; error.value = ''; emit('busy', true)
  try {
    remember(payload)
    const result = await submitAssemblyTubes(payload)
    remember(); emit('saved', result.id)
  } catch (e) {
    if (isAxiosError(e) && e.response && e.response.status < 500) remember()
    error.value = attempt.value ? '提交结果待核对，请按原申请重试。' : failure(e)
  } finally { saving.value = false; emit('busy', false) }
}
onMounted(() => {
  const saved = sessionStorage.getItem(storageKey)
  if (saved) {
    attempt.value = JSON.parse(saved) as AssemblyTubeInput
    for (const p of attempt.value.products) sets[p.schedule_product_id] = String(p.sets)
    error.value = '有一笔提交结果待核对。'
  }
  void load()
})
</script>
<template>
  <section class="assembly-picker" aria-label="合并领管材">
    <h3>本次装配款和套数</h3>
    <p v-if="loading" role="status">正在读取各款 BOM…</p>
    <fieldset :disabled="disabled || saving || !!attempt">
      <label v-for="p in products" :key="p.schedule_product_id" class="set-row"><span>{{ p.label }}</span>
        <input v-model="sets[p.schedule_product_id]" type="number" min="0" step="1" inputmode="numeric" :aria-label="p.label + '实际套数'" placeholder="0" :disabled="!p.tubes.length" /> 套
        <small v-if="!p.tubes.length">{{ p.blockers.join('；') || '没有可领的已喷塑管件' }}</small></label>
      <p v-if="!loading && !products.length && !error">当前任务没有可选的装配计划。</p>
      <div v-for="r in totals" :key="r.key" class="tube-row">
        <label><input type="checkbox" :checked="!omitted.has(r.key)" @change="omitted.has(r.key) ? omitted.delete(r.key) : omitted.add(r.key)" /> {{ r.name }} · {{ r.spec }} · {{ r.color }}</label>
        <b>本次 {{ r.need }} 支</b><span>可领 {{ r.available }} 支</span>
        <small v-if="r.need > r.available && !omitted.has(r.key)">库存不足</small><small v-else-if="r.overOrder && !omitted.has(r.key)">超过该款订单剩余参考量</small>
      </div>
    </fieldset>
    <p v-if="error" role="alert">{{ error }}</p>
    <button v-if="error && !saving && !attempt" type="button" @click="load">重新读取</button>
    <button type="button" class="submit-tubes" :disabled="disabled || saving || loading || (!attempt && (!included.length || invalid))" @click="submit">{{ attempt && !saving ? '按原申请核对' : '合并提交仓库审核' }}</button>
  </section>
</template>
<style scoped>
.assembly-picker { background: white; padding: 16px; border-radius: 8px; color: #263744; }
.assembly-picker fieldset { padding: 0; margin: 0; border: none; }
.set-row, .tube-row { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-bottom: 1px solid #e3e8ee; flex-wrap: wrap; }
.set-row span, .tube-row label { flex: 1; min-width: 9em; }
.set-row input { width: 5em; padding: 6px; border: 1px solid #b9c6d3; border-radius: 4px; }
.tube-row small, [role=alert] { color: #a44712; }
.submit-tubes { margin-top: 12px; padding: 9px 18px; border: none; border-radius: 5px; background: #176bb6; color: white; }
.submit-tubes:disabled { opacity: .55; }
</style>
