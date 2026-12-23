<script setup lang="ts">
import { useAuthStore } from '@/stores/auth';
import ProductionWorkbench from '../production/index.vue';
import DirectorWorkbench from './modules/director-workbench.vue';

/** 车间主管（和有在职档案的超级管理员）看自己车间的排产；其他人看生产口径的车间页 */
defineProps<{ role: 'workshop' }>();
const auth = useAuthStore();
</script>

<template>
  <DirectorWorkbench
    v-if="auth.isWorkshopDirector || (auth.user?.is_superuser && auth.user.employee?.status === 'ACTIVE')"
    :key="auth.identityGeneration"
  />
  <ProductionWorkbench v-else :role="role" />
</template>
