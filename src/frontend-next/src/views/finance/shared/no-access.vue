<script setup lang="ts">
defineProps<{ message: string }>();
</script>

<template>
  <ElAlert :title="message" type="warning" :closable="false" show-icon />
</template>
