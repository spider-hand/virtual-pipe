<script setup lang="ts">
import { computed, ref, shallowRef, useId } from 'vue'
import { useI18n } from 'vue-i18n'

import FormField from '@/components/FormField.vue'
import { useTemplatesQuery } from '@/composables/useTemplatesQuery'
import { getTemplateFilesError } from '@/utils/templateUpload'
import { getSetNameError } from '@/utils/validation'

const { t } = useI18n({ useScope: 'global' })

const id = useId()

const name = ref('')
const nameTouched = ref(false)

const fileInput = ref<HTMLInputElement | null>(null)

const files = shallowRef<File[]>([])
const filesTouched = ref(false)

const { templateStatus, templateFailureReason, isTemplateBusy, createTemplate } =
  useTemplatesQuery()

const nameError = computed(() => getSetNameError(name.value, nameTouched.value))

const filesError = computed(() =>
  filesTouched.value ? getTemplateFilesError(files.value) : undefined,
)

const isTemplateError = computed(() =>
  ['submitFailed', 'uploadFailed', 'failed', 'notFound', 'statusUnavailable'].includes(
    templateStatus.value,
  ),
)

const appendFiles = (selected: FileList | null) => {
  if (isTemplateBusy.value || !selected?.length) return

  files.value = [...files.value, ...Array.from(selected)]
  filesTouched.value = true
}

const selectFiles = (event: Event) => {
  const input = event.target as HTMLInputElement

  appendFiles(input.files)
  input.value = ''
}

const submit = () => {
  if (isTemplateBusy.value) return

  nameTouched.value = true
  filesTouched.value = true
  if (nameError.value || filesError.value) return

  void createTemplate({ name: name.value, files: [...files.value] })
}
</script>

<template>
  <form class="upload-form" novalidate @submit.prevent="submit">
    <FormField :label="t('components.TemplateUploadForm.name')">
      <input
        v-model="name"
        class="text-input"
        required
        :disabled="isTemplateBusy"
        :aria-invalid="Boolean(nameError) || undefined"
        :aria-describedby="nameError ? `${id}-name-error` : undefined"
        @blur="nameTouched = true"
      />
    </FormField>
    <p v-if="nameError" :id="`${id}-name-error`" class="error" role="alert">
      {{
        t(
          `components.TemplateUploadForm.${nameError === 'required' ? 'nameRequired' : 'nameTooLong'}`,
        )
      }}
    </p>

    <div
      class="drop-zone"
      :class="{ disabled: isTemplateBusy }"
      @dragover.prevent
      @drop.prevent="appendFiles($event.dataTransfer?.files ?? null)"
    >
      <p :id="`${id}-hint`">{{ t('components.TemplateUploadForm.dropHint') }}</p>
      <button
        type="button"
        :disabled="isTemplateBusy"
        :aria-describedby="`${id}-hint${filesError ? ` ${id}-files-error` : ''}`"
        @click="fileInput?.click()"
      >
        {{ t('components.TemplateUploadForm.chooseFiles') }}
      </button>
      <input
        ref="fileInput"
        type="file"
        hidden
        multiple
        accept=".csv,.parquet"
        :disabled="isTemplateBusy"
        @change="selectFiles"
      />
    </div>
    <p v-if="filesError" :id="`${id}-files-error`" class="error" role="alert">
      {{ t(`components.TemplateUploadForm.${filesError}`) }}
    </p>
    <ul v-if="files.length" class="files">
      <li v-for="(file, index) in files" :key="index">
        <span class="filename">{{ file.name }}</span>
        <button
          type="button"
          :disabled="isTemplateBusy"
          :aria-label="t('components.TemplateUploadForm.removeFile', { name: file.name })"
          @click="files = files.filter((_, fileIndex) => fileIndex !== index)"
        >
          {{ t('components.TemplateUploadForm.remove') }}
        </button>
      </li>
    </ul>
    <button class="save" type="submit" :disabled="isTemplateBusy">
      {{ t('components.TemplateUploadForm.submit') }}
    </button>
    <p
      v-if="templateStatus !== 'idle'"
      :role="isTemplateError ? 'alert' : 'status'"
      :class="{ error: isTemplateError }"
    >
      {{ t(`components.TemplateUploadForm.${templateStatus}`)
      }}<template v-if="templateStatus === 'failed' && templateFailureReason">
        {{ templateFailureReason }}</template
      >
    </p>
  </form>
</template>

<style scoped>
.upload-form {
  display: grid;
  gap: var(--space-md);
  padding: var(--space-md);
  font: var(--font-body-sm);
}

.drop-zone {
  display: grid;
  gap: var(--space-xs);
  min-width: 0;
  padding: var(--space-md);
  border: 1px dashed var(--color-muted);
  border-radius: var(--radius-md);
}

.files {
  display: grid;
  gap: var(--space-xs);
  margin: 0;
  padding: 0;
  list-style: none;
}

li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-xs);
}

.filename {
  min-width: 0;
  overflow-wrap: anywhere;
}

p {
  margin: 0;
  overflow-wrap: anywhere;
}

.error {
  color: color-mix(in srgb, var(--color-error) 68%, var(--color-ink));
}

button {
  min-height: 44px;
  padding: var(--space-xs) var(--space-md);
  border: 1px solid var(--color-hairline);
  border-radius: var(--radius-md);
  background: var(--color-canvas);
  color: var(--color-ink);
  cursor: pointer;
  font: var(--font-button);
}

.save {
  border-color: transparent;
  background: var(--color-primary);
  color: var(--color-on-primary);
}

button:hover:not(:disabled) {
  background: var(--color-surface-strong);
}

.save:hover:not(:disabled) {
  background: var(--color-primary-active);
}

button:disabled {
  background: var(--color-primary-disabled);
  color: var(--color-body);
  cursor: default;
}

button:focus-visible,
input:focus-visible {
  outline: 2px solid var(--color-ink);
  outline-offset: 2px;
}
</style>
