<script setup lang="ts">
import {
  Map as MapLibreMap,
  setWorkerUrl,
  type GeoJSONSource,
  type ExpressionSpecification,
  type FilterSpecification,
  type PaddingOptions,
} from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import 'maplibre-gl/dist/maplibre-gl.css'
import { onMounted, onUnmounted, useTemplateRef, watch } from 'vue'

import type { EntityMapLayer, GenerationMapResult } from '@/types/generationMap'

defineOptions({ name: 'PipeMap' })

type Bounds = [number, number, number, number]

const props = defineProps<{
  generationResult?: GenerationMapResult | null
  entityLayers?: EntityMapLayer[]
  areaBounds: number[] | null
  showAreaBoundary?: boolean
  getFitPadding: (width: number, height: number) => number | PaddingOptions
}>()

const container = useTemplateRef<HTMLDivElement>('container')

const osmAttribution =
  '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'

let map: MapLibreMap | undefined

let styleReady = false

const entityLayerKinds = [
  ['entities-fill', 'Polygon'],
  ['entities-outline', 'Polygon'],
  ['entities-line', 'LineString'],
  ['entities-point', 'Point'],
] as const

const entityFilter = (geometry: string): FilterSpecification => [
  'all',
  ['==', ['geometry-type'], geometry],
  [
    'in',
    ['get', 'file'],
    [
      'literal',
      (props.entityLayers ?? []).filter(({ visible }) => visible).map(({ file }) => file),
    ],
  ],
]

const updateEntityVisibility = () => {
  if (!styleReady || !map?.getSource('entities')) return

  for (const [id, geometry] of entityLayerKinds) {
    map.setFilter(id, entityFilter(geometry))
  }
}

const showGeneration = () => {
  if (!styleReady || !map) return

  if (map.getSource('entities')) {
    for (const [id] of entityLayerKinds) map.removeLayer(id)

    map.removeSource('entities')
  }

  const result = props.generationResult
  if (!result) return

  const [firstLayer, ...otherLayers] = props.entityLayers ?? []

  const color: string | ExpressionSpecification = firstLayer
    ? [
        'match',
        ['get', 'file'],
        firstLayer.file,
        firstLayer.color,
        ...otherLayers.flatMap(({ file, color }) => [file, color]),
        '#666666',
      ]
    : '#666666'

  map.addSource('entities', {
    type: 'vector',
    tiles: [
      `${window.location.origin}/tiles/entities/{z}/{x}/{y}?generation_id=${encodeURIComponent(result.generationId)}`,
    ],
  })

  map.addLayer({
    id: 'entities-fill',
    type: 'fill',
    source: 'entities',
    'source-layer': 'entities',
    filter: entityFilter('Polygon'),
    paint: { 'fill-color': color, 'fill-opacity': 0.3 },
  })

  map.addLayer({
    id: 'entities-outline',
    type: 'line',
    source: 'entities',
    'source-layer': 'entities',
    filter: entityFilter('Polygon'),
    paint: { 'line-color': color, 'line-width': 2 },
  })

  map.addLayer({
    id: 'entities-line',
    type: 'line',
    source: 'entities',
    'source-layer': 'entities',
    filter: entityFilter('LineString'),
    paint: { 'line-color': color, 'line-width': 3 },
  })

  map.addLayer({
    id: 'entities-point',
    type: 'circle',
    source: 'entities',
    'source-layer': 'entities',
    filter: entityFilter('Point'),
    paint: {
      'circle-color': color,
      'circle-radius': 5,
      'circle-stroke-color': '#ffffff',
      'circle-stroke-width': 1,
    },
  })
}

watch(() => props.generationResult, showGeneration)

watch(() => props.entityLayers, updateEntityVisibility, { deep: true })

const readBounds = (bounds: number[] | null): Bounds | null => {
  const [west, south, east, north] = bounds ?? []
  if (west === undefined || south === undefined || east === undefined || north === undefined) {
    return null
  }

  return [west, south, east, north]
}

const fitMapBounds = (bounds: Bounds) => {
  if (!map || !container.value) return

  const { clientWidth, clientHeight } = container.value
  map.fitBounds(bounds, { padding: props.getFitPadding(clientWidth, clientHeight) })
}

const showAreaBounds = (bounds: Bounds | null) => {
  const source = map?.getSource<GeoJSONSource>('district-bounds')
  if (!source) return

  if (!bounds) {
    source.setData({ type: 'FeatureCollection', features: [] })
    return
  }

  const [west, south, east, north] = bounds
  source.setData({
    type: 'Polygon',
    coordinates: [
      [
        [west, south],
        [east, south],
        [east, north],
        [west, north],
        [west, south],
      ],
    ],
  })
}

watch(
  [() => props.areaBounds, () => props.showAreaBoundary],
  ([value, showBoundary], [previousBounds]) => {
    const bounds = readBounds(value)
    showAreaBounds(showBoundary === false ? null : bounds)

    if (bounds && value !== previousBounds) fitMapBounds(bounds)
  },
)

onMounted(() => {
  if (!container.value) return

  setWorkerUrl(workerUrl)

  map = new MapLibreMap({
    container: container.value,
    center: [139.6917, 35.6895],
    zoom: 4.5,
    style: {
      version: 8,
      sources: {
        basemap: {
          type: 'raster',
          tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
          tileSize: 256,
          maxzoom: 19,
          attribution: osmAttribution,
        },
        'district-bounds': {
          type: 'geojson',
          data: { type: 'FeatureCollection', features: [] },
        },
      },
      layers: [
        {
          id: 'background',
          type: 'background',
          paint: { 'background-color': '#f5f5f5' },
        },
        {
          id: 'basemap',
          type: 'raster',
          source: 'basemap',
          paint: { 'raster-saturation': -0.45 },
        },
        {
          id: 'district-bounds-fill',
          type: 'fill',
          source: 'district-bounds',
          paint: { 'fill-color': '#17608a', 'fill-opacity': 0.12 },
        },
        {
          id: 'district-bounds-outline',
          type: 'line',
          source: 'district-bounds',
          paint: { 'line-color': '#17608a', 'line-width': 2, 'line-dasharray': [3, 2] },
        },
      ],
    },
  })

  map.once('style.load', () => {
    styleReady = true
    showGeneration()
    showAreaBounds(props.showAreaBoundary === false ? null : readBounds(props.areaBounds))
  })
})

onUnmounted(() => map?.remove())
</script>

<template>
  <div ref="container" class="map-canvas"></div>
</template>

<style scoped>
.map-canvas {
  position: absolute;
  inset: 0;
  z-index: 0;
}
</style>
