<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import FormField from '@/components/FormField.vue'
import SelectField from '@/components/SelectField.vue'
import type { GenerationPreview } from '@/services'

const props = defineProps<{ preview: GenerationPreview }>()

const { t } = useI18n()

const selectedFile = ref(props.preview.files[0]?.filename ?? '')

const selectedCell = ref<{ column: string; value: string | null } | null>(null)

const file = computed(() =>
  props.preview.files.find(({ filename }) => filename === selectedFile.value),
)

const fileOptions = computed(() =>
  props.preview.files.map(({ filename }) => ({ value: filename, label: filename })),
)

watch(
  () => props.preview,
  () => {
    selectedFile.value = props.preview.files[0]?.filename ?? ''
    selectedCell.value = null
  },
)

watch(selectedFile, () => {
  selectedCell.value = null
})

const displayValue = (value: string | null) =>
  value === null ? 'NULL' : value === '' ? t('components.GenerationPreview.emptyString') : value
</script>

<template>
  <div class="generation-preview">
    <p class="hint">{{ t('components.GenerationPreview.hint') }}</p>
    <FormField :label="t('components.GenerationPreview.file')">
      <SelectField v-model="selectedFile" :options="fileOptions" :disabled="!fileOptions.length" />
    </FormField>
    <section v-if="file">
      <div class="table-scroll" tabindex="0" :aria-label="file.filename">
        <table :aria-label="file.filename">
          <thead>
            <tr>
              <td></td>
              <th v-for="column in file.columns" :key="column.name" scope="col">
                {{ column.name }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, rowIndex) in file.rows" :key="rowIndex">
              <th scope="row">{{ rowIndex + 1 }}</th>
              <td v-for="(value, columnIndex) in row" :key="columnIndex">
                <button
                  type="button"
                  class="cell"
                  :class="{ missing: value === null || value === '' }"
                  @click="selectedCell = { column: file.columns[columnIndex]!.name, value }"
                >
                  {{ displayValue(value) }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!file.rows.length" class="empty" role="status">
        {{ t('components.GenerationPreview.empty') }}
      </p>
      <div v-if="selectedCell" class="cell-detail" role="status">
        <strong>{{ selectedCell.column }}</strong>
        <pre>{{ displayValue(selectedCell.value) }}</pre>
      </div>
    </section>
  </div>
</template>

<style scoped>
.generation-preview {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  gap: var(--space-sm);
}

section {
  min-width: 0;
}

.hint,
.empty {
  margin: 0;
  color: var(--color-body);
  font: var(--font-caption);
}

.table-scroll {
  max-width: 100%;
  overflow: auto;
  max-height: 50dvh;
  border: 1px solid var(--color-hairline);
  border-radius: var(--radius-sm);
}

table {
  border-collapse: separate;
  border-spacing: 0;
  width: 100%;
  font: var(--font-body-sm);
  font-variant-numeric: tabular-nums;
}

th,
td {
  border-top: 1px solid var(--color-hairline);
  border-inline-end: 1px solid var(--color-hairline);
  text-align: start;
}

th {
  padding: var(--space-xs);
  background: var(--color-surface-soft);
  font-weight: 600;
  white-space: nowrap;
}

thead th {
  position: sticky;
  top: 0;
  z-index: 1;
}

td {
  padding: 0;
}

.cell {
  display: block;
  width: 100%;
  min-width: 100px;
  max-width: 240px;
  min-height: 44px;
  padding: var(--space-xs);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  border: 0;
  background: var(--color-canvas);
  color: var(--color-ink);
  text-align: start;
  cursor: pointer;
  font: inherit;
}

.missing {
  color: var(--color-muted);
  font-style: italic;
}

button:hover {
  background: var(--color-surface-strong);
}

button:focus-visible,
.table-scroll:focus-visible {
  outline: 2px solid var(--color-ink);
  outline-offset: -2px;
}

.cell-detail {
  margin-top: var(--space-sm);
  padding: var(--space-xs);
  background: var(--color-surface-soft);
  border-radius: var(--radius-sm);
  font: var(--font-caption);
}

pre {
  margin: var(--space-xxs) 0 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font: var(--font-body-sm);
}
</style>
