<script setup lang="ts">
import { computed, toRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import FormField from '@/components/FormField.vue'
import SelectField from '@/components/SelectField.vue'
import { useGenerationsQuery } from '@/composables/useGenerationsQuery'
import { useGenerationExportQuery } from '@/composables/useGenerationExportQuery'
import type { GenerationMapResult } from '@/types/generationMap'

const { t } = useI18n({ useScope: 'global' })

const props = defineProps<{
  active: boolean
  generationResult?: GenerationMapResult | null
}>()

const emit = defineEmits<{ select: [result: GenerationMapResult | null] }>()

const { generations, isGenerationsFetching, isGenerationsError, loadGenerations } =
  useGenerationsQuery(toRef(() => props.active))

const {
  exportGeneration,
  isGenerationExportPending,
  isGenerationExportError,
  generationExportError,
  generationExportId,
} = useGenerationExportQuery()

const selectGeneration = (id: string) => {
  const generation = generations.value.find((item) => item.id === id)

  emit(
    'select',
    generation
      ? {
          generationId: generation.id,
          name: generation.name,
          area: generation.area,
          files: generation.files,
        }
      : null,
  )
}

const selectedGenerationId = computed({
  get: () => props.generationResult?.generationId ?? '',
  set: selectGeneration,
})

const options = computed(() => [
  { value: '', label: t('components.GenerationExportForm.selectDataset'), disabled: true },
  ...generations.value.map((generation) => ({
    value: generation.id,
    label: generation.name,
  })),
])

watch([() => props.active, generations, isGenerationsFetching, isGenerationsError], () => {
  if (!props.active || isGenerationsFetching.value || isGenerationsError.value) return
  if (generations.value.some(({ id }) => id === selectedGenerationId.value)) return

  selectGeneration(generations.value[0]?.id ?? '')
})

const submit = () => {
  const result = props.generationResult

  if (result) void exportGeneration(result.generationId, result.name)
}
</script>

<template>
  <form class="export-form" @submit.prevent="submit">
    <FormField :label="t('components.GenerationExportForm.dataset')">
      <SelectField
        v-model="selectedGenerationId"
        :options="options"
        :disabled="
          isGenerationExportPending ||
          isGenerationsFetching ||
          isGenerationsError ||
          !generations.length
        "
      />
    </FormField>
    <p v-if="isGenerationsFetching" role="status">
      {{ t('components.GenerationExportForm.loading') }}
    </p>
    <template v-else-if="isGenerationsError">
      <p class="error" role="alert">{{ t('components.GenerationExportForm.loadFailed') }}</p>
      <button type="button" @click="loadGenerations()">
        {{ t('components.GenerationExportForm.retry') }}
      </button>
    </template>
    <p v-else-if="!generations.length" role="status">
      {{ t('components.GenerationExportForm.empty') }}
    </p>
    <p v-if="generationResult && !generationResult.area" role="status">
      {{ t('components.GenerationExportForm.areaUnavailable') }}
    </p>
    <button
      class="export"
      type="submit"
      :disabled="!generationResult || isGenerationExportPending"
      :aria-busy="isGenerationExportPending"
    >
      {{
        t(
          isGenerationExportPending
            ? 'components.GenerationExportForm.exporting'
            : 'components.GenerationExportForm.export',
        )
      }}
    </button>
    <p
      v-if="isGenerationExportError && generationExportId === generationResult?.generationId"
      class="error"
      role="alert"
    >
      {{ t('components.GenerationExportForm.exportFailed') }}
      {{ generationExportError?.message }}
    </p>
  </form>
</template>

<style scoped>
.export-form {
  display: grid;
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
</style>
