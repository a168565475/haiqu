<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus, Refresh, Search } from '@element-plus/icons-vue'

import { createSuppression, fetchSuppressionReasons, fetchSuppressions, outreachDate, outreachErrorMessage } from '@/api/outreach'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { useOutreachList } from '@/composables/useOutreachList'
import { useAuthStore } from '@/stores/auth'
import type { OutreachChoice } from '@/types/outreach'

const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('mailer.view_suppression'))
const canCreate = computed(() => authStore.hasPermission('mailer.add_suppression'))
const list = useOutreachList(fetchSuppressions, { q: '', reason: '' })
const { rows, total, page, pageSize, loading, errorMessage, filters } = list
const reasons = ref<OutreachChoice[]>([])

const createVisible = ref(false)
const saving = ref(false)
const form = reactive({ kind: 'email' as 'email' | 'domain', value: '', detail: '' })

function openCreate() {
  Object.assign(form, { kind: 'email', value: '', detail: '' })
  createVisible.value = true
}

async function submitCreate() {
  if (!form.value.trim()) {
    ElMessage.warning(form.kind === 'email' ? '请填写邮箱' : '请填写域名')
    return
  }
  saving.value = true
  try {
    await createSuppression({ [form.kind]: form.value, detail: form.detail })
    ElMessage.success('已加入禁止发送名单')
    createVisible.value = false
    list.search()
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  if (!canView.value) return
  await Promise.all([
    fetchSuppressionReasons().then(value => { reasons.value = value }).catch(() => undefined),
    list.load(),
  ])
})
</script>

<template>
  <section class="outreach-page erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看禁止发送名单" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div><h1>禁止发送名单</h1><p>名单里的邮箱和域名，系统一律不会发信；只能新增，不能删除</p></div>
          <el-button v-if="canCreate" class="erp-button-motion" type="primary" :icon="Plus" @click="openCreate">加入名单</el-button>
        </header>
        <section class="filter-panel erp-list-filters">
          <el-input v-model="filters.q" :prefix-icon="Search" clearable placeholder="搜索邮箱 / 域名 / 说明" @keyup.enter="list.search" />
          <el-select v-model="filters.reason" clearable placeholder="原因：全部"><el-option v-for="item in reasons" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <div class="erp-list-filter-actions"><el-button class="erp-button-motion" @click="list.reset">重置</el-button><el-button class="erp-button-motion" type="primary" @click="list.search">查询</el-button></div>
        </section>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="list.load">重试</el-button></template></el-alert>

      <section class="table-card erp-list-data">
        <div class="table-toolbar erp-list-toolbar"><span>共 {{ total }} 条</span><el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="list.load">刷新</el-button></div>
        <div class="erp-list-table-frame">
          <el-table v-loading="loading" height="100%" :data="rows" row-key="id" empty-text="名单为空">
            <el-table-column label="邮箱 / 域名" min-width="240" show-overflow-tooltip><template #default="{ row }">{{ row.email || `整个域名 @${row.domain}` }}</template></el-table-column>
            <el-table-column label="原因" min-width="120" prop="reason_label" />
            <el-table-column label="说明" min-width="280" show-overflow-tooltip><template #default="{ row }">{{ row.detail || '—' }}</template></el-table-column>
            <el-table-column label="加入时间" min-width="170"><template #default="{ row }">{{ outreachDate(row.created_at) }}</template></el-table-column>
          </el-table>
        </div>
        <footer class="erp-list-footer">
          <el-pagination v-if="total" v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="total, sizes, prev, pager, next" @change="list.load" />
        </footer>
      </section>

      <AppWindowDialog v-model="createVisible" title="加入禁止发送名单" :width="480">
        <el-form label-width="70px" @submit.prevent>
          <el-form-item label="类型"><el-radio-group v-model="form.kind"><el-radio value="email">单个邮箱</el-radio><el-radio value="domain">整个域名</el-radio></el-radio-group></el-form-item>
          <el-form-item :label="form.kind === 'email' ? '邮箱' : '域名'" required><el-input v-model="form.value" :placeholder="form.kind === 'email' ? 'name@example.com' : 'example.com'" /></el-form-item>
          <el-form-item label="说明"><el-input v-model="form.detail" maxlength="500" placeholder="例如：客户要求不再联系" /></el-form-item>
        </el-form>
        <template #footer><el-button @click="createVisible = false">取消</el-button><el-button type="primary" :loading="saving" @click="submitCreate">加入</el-button></template>
      </AppWindowDialog>
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.erp-glass-list {
  .page-heading { justify-content: space-between; }
  .page-heading p { margin: 0; font-size: 12px; color: var(--erp-color-text-secondary); }
  .filter-panel > :deep(.el-input) { width: 286px; }
  .filter-panel > :deep(.el-select) { width: 150px; }
  .table-toolbar { justify-content: space-between; font-size: 12px; }
}
</style>
