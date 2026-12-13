<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ManualPayableCandidate, ManualPayableReview } from '@/types/financeOutsourcePayables'
import { compactDecimal } from '@/utils/compactDecimal'
import { isPositivePieceCount } from '@/utils/outsourcingQuantities'

const props = defineProps<{ candidates: ManualPayableCandidate[]; canEdit: boolean; disabled: boolean; unit: string }>()
const emit = defineEmits<{ change: [reviews: ManualPayableReview[], ready: boolean] }>()
const drafts = ref<Array<{ candidate: ManualPayableCandidate; decision: ManualPayableCandidate['decision']; quantity: string; amount: string }>>([])
watch(() => props.candidates, candidates => {
  drafts.value = candidates.map(candidate => ({ candidate, decision: candidate.decision,
    quantity: candidate.decision === 'COVER' ? compactDecimal(candidate.covered_quantity, '') : '',
    amount: candidate.decision === 'COVER' ? compactDecimal(candidate.covered_amount, '') : '' }))
}, { immediate: true })
const reviewed = computed(() => drafts.value.filter(row => row.candidate.editable && row.decision && (
  row.decision !== row.candidate.decision || (row.decision === 'COVER' &&
    (row.quantity !== compactDecimal(row.candidate.covered_quantity, '') || row.amount !== compactDecimal(row.candidate.covered_amount, '')))
)))
watch(() => reviewed.value.map(row => ({ id: row.candidate.id, manual_etag: row.candidate.etag, decision: row.decision as ManualPayableReview['decision'],
  ...(row.decision === 'COVER' ? { quantity: row.quantity.trim(), amount: row.amount.trim() } : {}) })), reviews => {
  emit('change', reviews, reviews.every(row => row.decision !== 'COVER' || (isPositivePieceCount(row.quantity || '') && !!row.amount)))
}, { immediate: true })
</script>

<template>
  <section v-if="drafts.length" class="manual-review">
    <h3>财务手录应付核对</h3>
    <el-table :data="drafts" row-key="candidate.id" border size="small">
      <el-table-column label="手录凭证 / 行" min-width="144"><template #default="{ row }">{{ row.candidate.number }} / {{ row.candidate.line_number }}</template></el-table-column>
      <el-table-column prop="candidate.item_name" label="项目" min-width="110" show-overflow-tooltip />
      <el-table-column label="原数量 / 金额" min-width="128"><template #default="{ row }">{{ compactDecimal(row.candidate.quantity) }} {{ row.candidate.unit }} / {{ row.candidate.amount ?? '—' }} 元</template></el-table-column>
      <el-table-column label="是否同笔" min-width="120"><template #default="{ row }">
        <el-select v-if="canEdit && row.candidate.editable" v-model="row.decision" aria-label="手录核对结果" placeholder="待核对" :disabled="disabled">
          <el-option label="同一笔" value="COVER" /><el-option label="不同业务" value="INDEPENDENT" />
        </el-select><span v-else>{{ row.decision === 'COVER' ? '同一笔' : row.decision === 'INDEPENDENT' ? '不同业务' : '待核对' }}</span>
      </template></el-table-column>
      <el-table-column :label="'重合数量（' + unit + '）'" min-width="115"><template #default="{ row }">
        <el-input v-if="row.decision === 'COVER' && canEdit && row.candidate.editable" v-model="row.quantity" aria-label="手录重合数量" inputmode="numeric" placeholder="正整数" :disabled="disabled" />
        <span v-else>{{ row.decision === 'COVER' ? compactDecimal(row.candidate.covered_quantity) : '—' }}</span>
      </template></el-table-column>
      <el-table-column label="重合金额（元）" min-width="112"><template #default="{ row }">
        <el-input v-if="row.decision === 'COVER' && canEdit && row.candidate.editable" v-model="row.amount" aria-label="手录重合金额" inputmode="decimal" :disabled="disabled" />
        <span v-else>{{ row.decision === 'COVER' ? row.candidate.covered_amount : '—' }}</span>
      </template></el-table-column>
    </el-table>
  </section>
</template>

<style scoped>
h3 { margin: 0 0 10px; font-size: 15px; font-weight: 600; }
</style>
