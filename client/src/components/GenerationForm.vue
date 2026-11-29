<script setup lang="ts">
import { computed, ref, shallowRef, toRef, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import AreaSearch from '@/components/AreaSearch.vue'
import TemplateDefinitionPreview from '@/components/TemplateDefinitionPreview.vue'
import DistrictSearch from '@/components/DistrictSearch.vue'
import FormField from '@/components/FormField.vue'
import SelectField from '@/components/SelectField.vue'
import { useGenerationExportQuery } from '@/composables/useGenerationExportQuery'
import { useGenerationsQuery } from '@/composables/useGenerationsQuery'
import { useTemplatesQuery } from '@/composables/useTemplatesQuery'
import { usePrefecturesQuery } from '@/composables/usePrefecturesQuery'
import type { District, Prefecture } from '@/services'
import type { GenerationMapResult } from '@/types/generationMap'
import { isLatinQuery, normalizeLatinQuery } from '@/utils/areaSearch'

const { t } = useI18n({ useScope: 'global' })

const props = defineProps<{ active: boolean; generationResult?: GenerationMapResult | null }>()

const emit = defineEmits<{
  areaChange: [area: District | Prefecture | null]
  generationComplete: [result: GenerationMapResult]
}>()

const id = useId()

const { templates, isTemplatesFetching, isTemplatesError, loadTemplates } = useTemplatesQuery(
  toRef(() => props.active),
)

const {
  generation,
  generationStatus,
  generationFailureReason,
  isGenerationBusy,
  createGeneration,
} = useGenerationsQuery()

const {
  exportGeneration,
  isGenerationExportPending,
  isGenerationExportError,
  generationExportError,
  generationExportId,
} = useGenerationExportQuery()

const selectedTemplateId = ref('')

const selectedTemplate = computed(() =>
  templates.value.find(({ id }) => id === selectedTemplateId.value),
)

const options = computed(() => [
  { value: '', label: t('components.GenerationForm.selectTemplate'), disabled: true },
  ...templates.value.map(({ id, name }) => ({ value: id, label: name })),
])

watch(templates, () => {
  if (!selectedTemplate.value) selectedTemplateId.value = ''
})

const isGenerationError = computed(() =>
  ['submitFailed', 'failed', 'notFound', 'statusUnavailable'].includes(generationStatus.value),
)

const areaTypes = ['district', 'prefecture'] as const
const areaType = ref<(typeof areaTypes)[number]>('district')
const area = shallowRef<District | Prefecture | null>(null)

const canCreateGeneration = computed(
  () => Boolean(selectedTemplate.value?.definition && area.value) && !isGenerationBusy.value,
)

let submittedFiles: string[] = []

let notifiedGenerationId = ''

watch(generation, (value) => {
  if (value?.status !== 'succeeded' || value.id === notifiedGenerationId) return

  notifiedGenerationId = value.id
  emit('generationComplete', { generationId: value.id, files: [...submittedFiles] })
})

const submit = () => {
  const definition = selectedTemplate.value?.definition

  if (!canCreateGeneration.value || !area.value || !definition) return

  submittedFiles = definition.files
    .filter(({ columns }) => columns.some(({ rule }) => rule.kind === 'geometry'))
    .map(({ filename }) => filename)

  void createGeneration({
    templateId: selectedTemplateId.value,
    ...(areaType.value === 'district'
      ? { districtId: area.value.code }
      : { prefectureId: area.value.code }),
  })
}

const prefectureSearch = ref('')

const { prefectures, isPrefecturesFetching, isPrefecturesError } = usePrefecturesQuery(
  toRef(() => props.active),
)

const normalizeQuery = (query: string) => query.normalize('NFKC').replace(/\s+/gu, '')

const prefectureResults = computed(() => {
  const text = prefectureSearch.value
  if (isLatinQuery(text)) {
    const query = normalizeLatinQuery(text)

    return prefectures.value.filter(({ labelEn }) =>
      normalizeLatinQuery(labelEn ?? '').includes(query),
    )
  }

  const query = normalizeQuery(text)
  return prefectures.value.filter(({ label }) => normalizeQuery(label).includes(query))
})

const setArea = (next: District | Prefecture | null) => {
  if (area.value === next) return

  area.value = next
  emit('areaChange', next)
}

watch(areaType, () => {
  setArea(null)
  prefectureSearch.value = ''
})
</script>

<template>
  <form class="generator" @submit.prevent="submit">
    <div class="template-picker">
      <FormField :label="t('components.GenerationForm.template')">
        <SelectField
          v-model="selectedTemplateId"
          :options="options"
          :disabled="
            isGenerationBusy || isTemplatesFetching || isTemplatesError || !templates.length
          "
        />
      </FormField>
      <p v-if="isTemplatesFetching" role="status">
        {{ t('components.GenerationForm.loading') }}
      </p>
      <template v-else-if="isTemplatesError">
        <p class="error" role="alert">{{ t('components.GenerationForm.loadFailed') }}</p>
        <button type="button" @click="loadTemplates()">
          {{ t('components.GenerationForm.retry') }}
        </button>
      </template>
    </div>

    <template v-if="selectedTemplate">
      <TemplateDefinitionPreview
        v-if="selectedTemplate.definition"
        :definition="selectedTemplate.definition"
      />
      <p v-else class="error" role="alert">
        {{ t('components.GenerationForm.invalidDefinition') }}
      </p>
    </template>

    <fieldset class="area-types" :disabled="isGenerationBusy">
      <legend>{{ t('components.GenerationForm.areaType') }}</legend>
      <label v-for="type in areaTypes" :key="type">
        <input v-model="areaType" type="radio" :name="`${id}-area-type`" :value="type" />
        {{ t(`components.GenerationForm.${type}`) }}
      </label>
    </fieldset>

    <DistrictSearch
      v-if="areaType === 'district'"
      :disabled="isGenerationBusy"
      @select="setArea"
      @clear-selection="setArea(null)"
    />
    <AreaSearch
      v-else
      mode="prefecture"
      :disabled="isGenerationBusy"
      :results="prefectureResults"
      :loading="isPrefecturesFetching"
      :unavailable="isPrefecturesError"
      @search="prefectureSearch = $event"
      @clear-search="prefectureSearch = ''"
      @select="setArea"
      @clear-selection="setArea(null)"
    />
    <button class="generate" type="submit" :disabled="!canCreateGeneration">
      {{ t('components.GenerationForm.submit') }}
    </button>
    <p
      v-if="generationStatus !== 'idle'"
      :role="isGenerationError ? 'alert' : 'status'"
      :class="{ error: isGenerationError }"
    >
      {{ t(`components.GenerationForm.${generationStatus}`) }}
      <template v-if="generationStatus === 'failed' && generationFailureReason">
        {{ generationFailureReason }}
      </template>
    </p>
    <div v-if="generationResult" class="export-actions">
      <button
        type="button"
        :disabled="isGenerationExportPending"
        :aria-busy="isGenerationExportPending"
        @click="exportGeneration(generationResult.generationId)"
      >
        {{
          t(
            isGenerationExportPending
              ? 'components.GenerationForm.exporting'
              : 'components.GenerationForm.export',
          )
        }}
      </button>
      <p v-if="isGenerationExportPending" role="status">
        {{ t('components.GenerationForm.exporting') }}
      </p>
      <p
        v-if="isGenerationExportError && generationExportId === generationResult.generationId"
        class="error"
        role="alert"
      >
        {{ t('components.GenerationForm.exportFailed') }}
        {{ generationExportError?.message }}
      </p>
    </div>
  </form>
</template>

<style scoped>
.generator {
  display: grid;
  gap: var(--space-md);
  padding: var(--space-md);
  font: var(--font-body-sm);
}

.area-types {
  display: flex;
  flex-wrap: wrap;
  gap: 0 var(--space-md);
  margin: 0;
  padding: 0;
  border: 0;
}

.area-types legend {
  padding: 0;
}

.area-types label {
  display: inline-flex;
  align-items: center;
  gap: var(--space-xs);
  min-height: 44px;
  cursor: pointer;
}

.area-types input {
  margin: 0;
  accent-color: var(--color-primary);
}

.export-actions,
.template-picker {
  display: grid;
  gap: var(--space-xs);
}

.error {
  color: color-mix(in srgb, var(--color-error) 68%, var(--color-ink));
}

p {
  margin: 0;
  color: var(--color-body);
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

.generate {
  background: var(--color-primary);
  color: var(--color-on-primary);
}

.generate:hover:not(:disabled) {
  background: var(--color-primary-active);
}

.generate:disabled {
  background: var(--color-primary-disabled);
  color: var(--color-body);
  opacity: 1;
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
