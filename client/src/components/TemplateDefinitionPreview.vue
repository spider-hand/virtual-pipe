<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import FormField from '@/components/FormField.vue'
import SelectField from '@/components/SelectField.vue'
import type { TemplateDefinition, TemplateRule } from '@/types/templateDefinition'

const props = defineProps<{ definition: TemplateDefinition }>()

const { t } = useI18n({ useScope: 'global' })

const id = useId()

const selectedFilename = ref(props.definition.files[0]?.filename ?? '')

const file = computed(() =>
  props.definition.files.find(({ filename }) => filename === selectedFilename.value),
)

const fileOptions = computed(() =>
  props.definition.files.map(({ filename }) => ({ value: filename, label: filename })),
)

watch(
  () => props.definition,
  () => {
    selectedFilename.value = props.definition.files[0]?.filename ?? ''
  },
)

const ruleDetails = (rule: TemplateRule | null) => {
  const key = 'components.TemplateDefinitionPreview'

  if (rule === null) return t(`${key}.alwaysNull`)

  switch (rule.kind) {
    case 'choices':
      return t(`${key}.choices`, { values: rule.values.join(t(`${key}.choiceSeparator`)) })
    case 'integer_range':
    case 'date_range':
      return t(`${key}.range`, { min: rule.min, max: rule.max })
    case 'decimal_range':
      return t(`${key}.decimalRange`, { min: rule.min, max: rule.max, scale: rule.scale })
    case 'timestamp_range':
      return t(`${key}.timestampRange`, {
        min: rule.min,
        max: rule.max,
        timezone: rule.timezone ?? t(`${key}.noTimezone`),
      })
    case 'sequence':
    case 'uuid':
    case 'boolean':
      return t(`${key}.rules.${rule.kind}`)
    case 'faker':
      return t(`${key}.faker`, {
        provider: t(`${key}.providers.${rule.provider}`),
        locale: rule.locale,
      })
    case 'foreign_key':
      return t(`${key}.foreignKey`, { filename: rule.filename, column: rule.column })
    case 'geometry':
      return t(`${key}.geometry`, {
        type: rule.type,
        encoding: rule.encoding.toUpperCase(),
        crs: rule.crs,
      })
  }
}
</script>

<template>
  <section :aria-labelledby="`${id}-preview`" class="definition-preview">
    <h2 :id="`${id}-preview`">{{ t('components.TemplateDefinitionPreview.preview') }}</h2>
    <FormField :label="t('components.TemplateDefinitionPreview.file')">
      <SelectField
        v-model="selectedFilename"
        :options="fileOptions"
        :disabled="!fileOptions.length"
      />
    </FormField>
    <section v-if="file" :key="file.filename" :aria-label="file.filename" class="file">
      <dl class="preview">
        <div v-for="column in file.columns" :key="column.name">
          <dt>
            {{ column.name
            }}<span v-if="file.primary_key === column.name" class="primary-key">{{
              t('components.TemplateDefinitionPreview.primaryKeyLabel')
            }}</span>
          </dt>
          <dd class="value-type">
            {{ t(`components.TemplateDefinitionPreview.types.${column.value_type}`) }}
          </dd>
          <dd>
            {{
              t(
                `components.TemplateDefinitionPreview.${column.nullable ? 'nullable' : 'notNullable'}`,
              )
            }}
          </dd>
          <dd>
            {{
              column.value_type === 'empty'
                ? t('components.TemplateDefinitionPreview.alwaysEmpty')
                : ruleDetails(column.rule)
            }}
          </dd>
        </div>
      </dl>
    </section>
  </section>
</template>

<style scoped>
.definition-preview,
.file {
  display: grid;
  min-width: 0;
  gap: var(--space-xxs);
  overflow-wrap: anywhere;
}

.definition-preview {
  gap: var(--space-md);
}

h2 {
  margin: 0;
  font: var(--font-body-sm);
}

.preview {
  display: grid;
  margin: 0;
  padding: 0 var(--space-sm);
  border: 1px solid var(--color-hairline);
  border-radius: var(--radius-md);
  background: var(--color-surface-soft);
}

.preview > div {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, auto);
  gap: var(--space-xxs) var(--space-sm);
  padding: var(--space-xs) 0;
}

.preview > div + div {
  border-top: 1px solid var(--color-hairline);
}

dt {
  font-weight: 600;
}

.primary-key {
  display: block;
  color: var(--color-body);
  font: var(--font-caption);
}

dd {
  grid-column: 1 / -1;
  margin: 0;
  color: var(--color-body);
}

.value-type {
  grid-column: 2;
  text-align: end;
}
</style>
