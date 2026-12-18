<script setup lang="ts">
import { ref } from 'vue'
import AccessManagementView from '@/views/settings/AccessManagementView.vue'

const employeeDepartment = ref('all')
</script>

<template>
  <AccessManagementView
    v-model:employee-department="employeeDepartment"
    :employees-only="true"
  />
</template>
