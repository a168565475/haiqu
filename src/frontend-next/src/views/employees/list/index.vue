<script setup lang="ts">
import { ref } from 'vue';
import AccessPage from '@/views/settings/access/index.vue';

const employeeDepartment = ref('all');
</script>

<template>
  <AccessPage v-model:employee-department="employeeDepartment" employees-only />
</template>
