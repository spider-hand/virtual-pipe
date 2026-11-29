<script setup lang="ts">
import { computed, ref, shallowRef, toRef, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import AreaSearch from '@/components/AreaSearch.vue'
import TemplateDefinitionPreview from '@/components/TemplateDefinitionPreview.vue'
import DistrictSearch from '@/components/DistrictSearch.vue'
import FormField from '@/components/FormField.vue'
import SelectField from '@/components/SelectField.vue'
import { useTemplatesQuery } from '@/composables/useTemplatesQuery'
import { usePrefecturesQuery } from '@/composables/usePrefecturesQuery'
import type { District, Prefecture } from '@/services'
import { isLatinQuery, normalizeLatinQuery } from '@/utils/areaSearch'

const { t } = useI18n({ useScope: 'global' })

const props = defineProps<{ active: boolean }>()

const emit = defineEmits<{
  areaChange: [area: District | Prefecture | null]
}>()

const id = useId()

const { templates, isTemplatesFetching, isTemplatesError, loadTemplates } = useTemplatesQuery(
  toRef(() => props.active),
)

const selectedTemplateId = ref('')

const selectedTemplate = computed(() =>
  templates.value.find(({ id }) => id === selectedTemplateId.value),
)

const options = computed(() => [
  { value: '', label: t('components.PipeSetGenerator.selectTemplate'), disabled: true },
  ...templates.value.map(({ id, name }) => ({ value: id, label: name })),
])

watch(templates, () => {
  if (!selectedTemplate.value) selectedTemplateId.value = ''
})

const areaTypes = ['district', 'prefecture'] as const
const areaType = ref<(typeof areaTypes)[number]>('district')
const area = shallowRef<District | Prefecture | null>(null)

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
  <div class="generator">
    <div class="template-picker">
      <FormField :label="t('components.PipeSetGenerator.template')">
        <SelectField
          v-model="selectedTemplateId"
          :options="options"
          :disabled="isTemplatesFetching || isTemplatesError || !templates.length"
        />
      </FormField>
      <p v-if="isTemplatesFetching" role="status">
        {{ t('components.PipeSetGenerator.loading') }}
      </p>
      <template v-else-if="isTemplatesError">
        <p class="error" role="alert">{{ t('components.PipeSetGenerator.loadFailed') }}</p>
        <button type="button" @click="loadTemplates()">
          {{ t('components.PipeSetGenerator.retry') }}
        </button>
      </template>
      <p v-else-if="!templates.length" role="status">
        {{ t('components.PipeSetGenerator.empty') }}
      </p>
      <p v-else-if="!selectedTemplate" role="status">
        {{ t('components.PipeSetGenerator.unselected') }}
      </p>
    </div>

    <template v-if="selectedTemplate">
      <TemplateDefinitionPreview
        v-if="selectedTemplate.definition"
        :definition="selectedTemplate.definition"
      />
      <p v-else class="error" role="alert">
        {{ t('components.PipeSetGenerator.invalidDefinition') }}
      </p>
    </template>

    <fieldset class="area-types">
      <legend>{{ t('components.PipeSetGenerator.areaType') }}</legend>
      <label v-for="type in areaTypes" :key="type">
        <input v-model="areaType" type="radio" :name="`${id}-area-type`" :value="type" />
        {{ t(`components.PipeSetGenerator.${type}`) }}
      </label>
    </fieldset>

    <DistrictSearch
      v-if="areaType === 'district'"
      @select="setArea"
      @clear-selection="setArea(null)"
    />
    <AreaSearch
      v-else
      mode="prefecture"
      :results="prefectureResults"
      :loading="isPrefecturesFetching"
      :unavailable="isPrefecturesError"
      @search="prefectureSearch = $event"
      @clear-search="prefectureSearch = ''"
      @select="setArea"
      @clear-selection="setArea(null)"
    />

    <p>{{ t('components.PipeSetGenerator.generationUnavailable') }}</p>
  </div>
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

button:hover {
  background: var(--color-surface-strong);
}

button:focus-visible {
  outline: 2px solid var(--color-ink);
  outline-offset: 2px;
}
</style>
