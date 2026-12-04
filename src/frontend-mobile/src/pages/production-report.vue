<script setup lang="ts">
import ProductionWorkspace from '@/components/ProductionWorkspace.vue'
import WorkPage from '@/components/WorkPage.vue'
import ProductionSectionTabs from '@/components/ProductionSectionTabs.vue'
import PendingWorkReports from '@/components/PendingWorkReports.vue'
import { useRoute } from 'vue-router'
import { ref } from 'vue'
import { useAuthStore } from '@/stores/auth'

defineOptions({ name: 'ProductionReportPage' })

const route = useRoute()
const auth = useAuthStore()
const refreshVersion = ref(0)
const pending = ref<InstanceType<typeof PendingWorkReports>>()
</script>

<template>
  <WorkPage v-if="route.query.view === 'today'" title="生产报工" section="report" home>
    <ProductionSectionTabs section="report" :records="false" today :refresh-version="refreshVersion" @refresh-visible="pending?.refreshWhenIdle()" />
    <PendingWorkReports v-if="auth.hasPermission('workshop_reporting.view_workreport')" ref="pending" @refresh-count="refreshVersion++" />
    <p v-else class="error-panel" role="alert">当前账号没有查看报工记录的权限。</p>
  </WorkPage>
  <ProductionWorkspace v-else section="report" />
</template>
