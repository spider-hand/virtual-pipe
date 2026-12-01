<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import FormField from '@/components/FormField.vue'
import SelectField from '@/components/SelectField.vue'
import type { GenerationList } from '@/services'
import type { GenerationMapResult } from '@/types/generationMap'

const props = defineProps<{
  generations: GenerationList[]
  generationResult?: GenerationMapResult | null
  fetching: boolean
  error: boolean
  disabled: boolean
}>()

const emit = defineEmits<{ select: [result: GenerationMapResult]; retry: [] }>()

const { t } = useI18n()

const options = computed(() => [
  { value: '', label: t('components.DatasetSelector.selectDataset'), disabled: true },
  ...props.generations.map(({ id, name }) => ({ value: id, label: name })),
])

const selectedGenerationId = computed({
  get: () => props.generationResult?.generationId ?? '',
  set: (id: string) => {
    const generation = props.generations.find((item) => item.id === id)

    if (generation)
      emit('select', {
        generationId: generation.id,
        name: generation.name,
        area: generation.area,
        files: generation.files,
      })
  },
})
</script>

<template>
  <section class="dataset-selector">
    <FormField :label="t('components.DatasetSelector.dataset')">
      <SelectField
        v-model="selectedGenerationId"
        :options="options"
        :disabled="disabled || fetching || error || !generations.length"
      />
    </FormField>
    <p v-if="fetching" role="status">{{ t('components.DatasetSelector.loading') }}</p>
    <template v-else-if="error">
      <p role="alert">{{ t('components.DatasetSelector.loadFailed') }}</p>
      <button type="button" @click="emit('retry')">
        {{ t('components.DatasetSelector.retry') }}
      </button>
    </template>
    <p v-else-if="!generations.length" role="status">{{ t('components.DatasetSelector.empty') }}</p>
    <p v-if="generationResult && !generationResult.area" role="status">
      {{ t('components.DatasetSelector.areaUnavailable') }}
    </p>
  </section>
</template>

<style scoped>
.dataset-selector {
  display: grid;
  min-width: 0;
  gap: var(--space-xs);
  padding: var(--space-xs);
  border: 1px solid var(--color-hairline);
  border-radius: var(--radius-lg);
  background: var(--color-canvas);
  color: var(--color-ink);
  font: var(--font-body-sm);
}

p {
  margin: 0;
}

[role='alert'] {
  color: var(--color-error);
}

button {
  min-height: 44px;
  border: 0;
  border-radius: var(--radius-md);
  background: var(--color-surface-card);
  color: var(--color-ink);
  cursor: pointer;
  font: var(--font-button);
}

button:hover {
  background: var(--color-surface-strong);
}

button:focus-visible {
  outline: 2px solid var(--color-ink);
  outline-offset: 2px;
}
</style>
