<script setup lang="ts">
import { onMounted, ref, shallowRef, useTemplateRef, watch } from 'vue'

import Map from '@/components/Map.vue'
import DatasetSelector from '@/components/DatasetSelector.vue'
import { useGenerationsQuery } from '@/composables/useGenerationsQuery'
import EntityLayerControl from '@/components/EntityLayerControl.vue'
import PipeSidebar from '@/components/PipeSidebar.vue'
import RoadDataStatus from '@/components/RoadDataStatus.vue'
import type { District, Prefecture } from '@/services'
import { ENTITY_COLORS } from '@/constants/entityColors'
import type { EntityMapLayer, GenerationMapResult } from '@/types/generationMap'

defineOptions({ name: 'MapPage' })

const mapTools = useTemplateRef<HTMLDivElement>('mapTools')

const topControls = useTemplateRef<HTMLDivElement>('topControls')

const sidebarOpen = ref(true)

const areaBounds = shallowRef<number[] | null>(null)

const showAreaBoundary = ref(true)

const generationResult = shallowRef<GenerationMapResult | null>(null)

const entityLayers = ref<EntityMapLayer[]>([])

const {
  generations,
  isGenerationsFetching,
  isGenerationsError,
  loadGenerations,
  exportGeneration,
  isGenerationExportPending,
  isGenerationExportError,
  generationExportError,
  generationExportId,
} = useGenerationsQuery({ active: true })

const showGeneration = (result: GenerationMapResult | null) => {
  areaBounds.value = result?.area ? [...result.area.bounds] : null
  showAreaBoundary.value = false
  if (generationResult.value?.generationId === result?.generationId) return

  generationResult.value = result
  entityLayers.value = (result?.files ?? []).map((file, index) => ({
    file,
    color: ENTITY_COLORS[index % ENTITY_COLORS.length]!,
    visible: true,
  }))
}

const selectInitialGeneration = () => {
  const generation = generations.value[0]

  if (generationResult.value || !generation) return

  showGeneration({
    generationId: generation.id,
    name: generation.name,
    area: generation.area,
    files: generation.files,
  })
}

watch(generations, selectInitialGeneration)

onMounted(selectInitialGeneration)

const downloadGeneration = () => {
  const result = generationResult.value

  if (result) void exportGeneration(result.generationId, result.name)
}

const getFitPadding = (width: number, height: number) => {
  const sidebar = mapTools.value?.querySelector('aside')?.getBoundingClientRect()
  const sidebarRight = sidebar?.right ?? 0
  const topControlsBottom = topControls.value?.getBoundingClientRect().bottom ?? 0

  const fitsBesideSidebar = width - sidebarRight >= 360
  const controlsBottom = fitsBesideSidebar
    ? topControlsBottom
    : Math.max(sidebar?.bottom ?? 0, topControlsBottom)
  const top = height - controlsBottom >= 112 ? Math.max(48, controlsBottom + 24) : 48

  return fitsBesideSidebar
    ? { top, right: 48, bottom: 48, left: sidebarRight + 48 }
    : top > 48
      ? { top, right: 48, bottom: 48, left: 48 }
      : 48
}

const selectArea = (area: District | Prefecture | null, showBoundary = true) => {
  areaBounds.value = area ? [...area.bounds] : null
  showAreaBoundary.value = showBoundary
}
</script>

<template>
  <div class="map-layout">
    <Map
      :area-bounds="areaBounds"
      :show-area-boundary="showAreaBoundary"
      :get-fit-padding="getFitPadding"
      :generation-result="generationResult"
      :entity-layers="entityLayers"
    />
    <div ref="mapTools" class="map-tools">
      <div ref="topControls" class="top-controls">
        <RoadDataStatus />
        <DatasetSelector
          :generations="generations"
          :generation-result="generationResult"
          :fetching="isGenerationsFetching"
          :error="isGenerationsError"
          :disabled="isGenerationExportPending"
          @select="showGeneration"
          @retry="loadGenerations()"
        />
        <EntityLayerControl v-if="generationResult" v-model="entityLayers" />
      </div>
      <PipeSidebar
        v-model:open="sidebarOpen"
        :generation-result="generationResult"
        class="pipe-tools"
        @area-change="selectArea"
        @generation-complete="showGeneration"
        :export-pending="isGenerationExportPending"
        :export-error="
          isGenerationExportError && generationExportId === generationResult?.generationId
            ? generationExportError?.message
            : undefined
        "
        @export="downloadGeneration"
      />
    </div>
  </div>
</template>

<style scoped>
.map-layout {
  position: fixed;
  inset: 0;
}

.map-tools {
  position: absolute;
  inset: var(--space-md);
  z-index: 2;
  display: grid;
  grid-template-columns: minmax(0, 392px) minmax(0, 264px);
  grid-template-rows: minmax(0, 1fr);
  justify-content: space-between;
  align-items: start;
  gap: var(--space-sm);
  pointer-events: none;
}

.top-controls {
  grid-area: 1 / 2;
  display: grid;
  gap: var(--space-xs);
  max-height: 100%;
  overflow: auto;
  overscroll-behavior: contain;
}

.top-controls > * {
  pointer-events: auto;
}

.pipe-tools {
  grid-area: 1 / 1;
}

@media (max-width: 700px) {
  .map-tools {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto minmax(0, 1fr);
  }

  .top-controls {
    grid-area: 1 / 1;
    justify-self: end;
    width: min(100%, 264px);
    max-height: 40dvh;
  }

  .pipe-tools {
    grid-area: 2 / 1;
    width: min(100%, 392px);
    max-height: min(100%, 45dvh);
  }
}
</style>
