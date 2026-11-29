<script setup lang="ts">
import { useId } from 'vue'
import { useI18n } from 'vue-i18n'

import type { EntityMapLayer } from '@/types/generationMap'

const layers = defineModel<EntityMapLayer[]>({ required: true })

const { t } = useI18n()

const id = useId()

const toggleLayer = (file: string) => {
  layers.value = layers.value.map((layer) =>
    layer.file === file ? { ...layer, visible: !layer.visible } : layer,
  )
}
</script>

<template>
  <section class="entity-layers" :aria-labelledby="id">
    <h2 :id="id">{{ t('components.EntityLayerControl.title') }}</h2>
    <div class="layer-list">
      <label v-for="layer in layers" :key="layer.file">
        <input type="checkbox" :checked="layer.visible" @change="toggleLayer(layer.file)" />
        <span
          class="color-swatch"
          :style="{ backgroundColor: layer.color }"
          aria-hidden="true"
        ></span>
        <span class="filename">{{ layer.file }}</span>
      </label>
    </div>
  </section>
</template>

<style scoped>
.entity-layers {
  min-width: 0;
  padding: var(--space-xs);
  border: 1px solid var(--color-hairline);
  border-radius: var(--radius-lg);
  background: var(--color-canvas);
  color: var(--color-ink);
}

h2 {
  margin: 0 0 var(--space-xxs);
  font: var(--font-caption);
  color: var(--color-muted);
}

.layer-list {
  max-height: min(32dvh, 320px);
  overflow: auto;
  overscroll-behavior: contain;
}

label {
  display: flex;
  align-items: center;
  gap: var(--space-xs);
  min-height: 44px;
  cursor: pointer;
  font: var(--font-body-sm);
}

input {
  flex: none;
  margin: 0;
  accent-color: var(--color-primary);
}

input:focus-visible {
  outline: 2px solid var(--color-ink);
  outline-offset: 2px;
}

.color-swatch {
  flex: none;
  width: 12px;
  height: 12px;
  border-radius: 2px;
}

.filename {
  min-width: 0;
  overflow-wrap: anywhere;
}
</style>
