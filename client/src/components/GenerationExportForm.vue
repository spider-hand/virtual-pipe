<script setup lang="ts">
import { toRef } from 'vue'
import { useI18n } from 'vue-i18n'

import GenerationPreview from '@/components/GenerationPreview.vue'
import { useGenerationsQuery } from '@/composables/useGenerationsQuery'
import type { GenerationMapResult } from '@/types/generationMap'

const { t } = useI18n({ useScope: 'global' })

const props = defineProps<{
  active: boolean
  generationResult?: GenerationMapResult | null
  exportPending?: boolean
  exportError?: string
}>()

const emit = defineEmits<{ export: [] }>()

const {
  generationPreview,
  isGenerationPreviewFetching,
  isGenerationPreviewError,
  loadGenerationPreview,
} = useGenerationsQuery({
  preview: {
    generationId: toRef(() => props.generationResult?.generationId ?? ''),
    active: toRef(() => props.active),
  },
})

const submit = () => {
  if (props.generationResult && !props.exportPending) emit('export')
}
</script>

<template>
  <form class="export-form" @submit.prevent="submit">
    <template v-if="generationResult">
      <h2>{{ generationResult.name }}</h2>
      <p v-if="isGenerationPreviewFetching" role="status">
        {{ t('components.GenerationExportForm.loading') }}
      </p>
      <template v-else-if="isGenerationPreviewError">
        <p class="error" role="alert">{{ t('components.GenerationExportForm.loadFailed') }}</p>
        <button type="button" @click="loadGenerationPreview()">
          {{ t('components.GenerationExportForm.retry') }}
        </button>
      </template>
      <GenerationPreview v-else-if="generationPreview" :preview="generationPreview" />
    </template>
    <p v-else role="status">{{ t('components.GenerationExportForm.empty') }}</p>
    <button
      class="export"
      type="submit"
      :disabled="!generationResult || exportPending"
      :aria-busy="exportPending"
    >
      {{
        t(
          exportPending
            ? 'components.GenerationExportForm.exporting'
            : 'components.GenerationExportForm.export',
        )
      }}
    </button>
    <p v-if="exportError !== undefined" class="error" role="alert">
      {{ t('components.GenerationExportForm.exportFailed') }} {{ exportError }}
    </p>
  </form>
</template>

<style scoped>
.export-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  gap: var(--space-md);
  padding: var(--space-md);
  font: var(--font-body-sm);
}

p {
  margin: 0;
  color: var(--color-body);
}

.error {
  color: color-mix(in srgb, var(--color-error) 68%, var(--color-ink));
}

button {
  min-height: 44px;
  padding: var(--space-xs) var(--space-md);
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  cursor: pointer;
  font: var(--font-button);
  background: var(--color-surface-card);
  color: var(--color-ink);
}

button:hover:not(:disabled) {
  background: var(--color-surface-strong);
}

.export {
  background: var(--color-primary);
  color: var(--color-on-primary);
}

.export:hover:not(:disabled) {
  background: var(--color-primary-active);
}

button:focus-visible {
  outline: 2px solid var(--color-ink);
  outline-offset: 2px;
}

button:disabled {
  cursor: default;
  opacity: 0.5;
}

h2 {
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
  font: var(--font-title-sm);
}
</style>
