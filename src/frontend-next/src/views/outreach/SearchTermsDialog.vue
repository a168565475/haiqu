<script setup lang="ts">
// 搜索词对照表：英文词 → 各语言当地说法。来源：知识库 / AI 翻译 / 人工改过。
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import BilingualSelect from './BilingualSelect.vue'
import { fetchSearchTerms, fillSearchTerms, outreachErrorMessage, updateSearchTerm } from '@/api/outreach'
import type { SearchTermRow, SearchTermsPage } from '@/types/outreach'

const props = defineProps<{ canEdit: boolean }>()
const open = defineModel<boolean>({ required: true })

const language = ref('ja')
const page = ref<SearchTermsPage | null>(null)
const drafts = ref<Record<string, string[]>>({})
const loading = ref(false)
const busy = ref('')

const SOURCE_TYPE: Record<string, 'success' | 'info' | 'warning' | 'primary'> = { KB: 'success', AI: 'info', MANUAL: 'warning' }
const missing = computed(() => (page.value?.rows || []).filter(row => !row.source).length)

function show(result: SearchTermsPage) {
  page.value = result
  drafts.value = Object.fromEntries(result.rows.map(row => [row.english, [...row.terms]]))
}

async function load() {
  loading.value = true
  try {
    show(await fetchSearchTerms(language.value))
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    loading.value = false
  }
}

function changed(row: SearchTermRow) {
  return JSON.stringify(drafts.value[row.english] || []) !== JSON.stringify(row.terms)
}

async function save(row: SearchTermRow) {
  busy.value = row.english
  try {
    show(await updateSearchTerm({ language: language.value, english: row.english, terms: drafts.value[row.english] || [] }))
    ElMessage.success('已保存')
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    busy.value = ''
  }
}

async function fill() {
  busy.value = 'fill'
  try {
    show(await fillSearchTerms(language.value))
    ElMessage.success('已补全')
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    busy.value = ''
  }
}

watch(open, value => { if (value) void load() })
watch(language, () => { if (open.value) void load() })
</script>

<template>
  <AppWindowDialog v-model="open" title="当地语言词" :width="860">
    <div class="terms-bar">
      <div class="language"><BilingualSelect v-model="language" :options="page?.languages || []" :multiple="false" :clearable="false" show-code /></div>
      <el-button v-if="props.canEdit" :disabled="!missing" :loading="busy === 'fill'" @click="fill">AI 补全（{{ missing }}）</el-button>
    </div>
    <el-table v-loading="loading" :data="page?.rows || []" row-key="english" max-height="560" empty-text="搜索设置里还没有品类和买家类型">
      <el-table-column label="英文" prop="english" width="200" />
      <el-table-column label="当地说法" min-width="380">
        <template #default="{ row }">
          <el-select v-model="drafts[row.english]" multiple filterable allow-create default-first-option :multiple-limit="5"
                     :disabled="!props.canEdit" placeholder="只用英文" style="width: 100%" />
        </template>
      </el-table-column>
      <el-table-column label="来源" width="100">
        <template #default="{ row }"><el-tag v-if="row.source" size="small" :type="SOURCE_TYPE[row.source]">{{ row.source_label }}</el-tag></template>
      </el-table-column>
      <el-table-column v-if="props.canEdit" width="80" align="right">
        <template #default="{ row }">
          <el-button v-if="changed(row)" link type="primary" :loading="busy === row.english" @click="save(row)">保存</el-button>
        </template>
      </el-table-column>
    </el-table>
  </AppWindowDialog>
</template>

<style scoped>
.terms-bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
.language { width: 260px; }
</style>
