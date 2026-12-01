import { mount } from '@vue/test-utils'
import type { FilterSpecification, LayerSpecification, SourceSpecification } from 'maplibre-gl'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import MapComponent from '@/components/Map.vue'

const mocks = vi.hoisted(() => ({
  loaded: undefined as (() => void) | undefined,
  hasEntities: false,
  addSource: vi.fn<(id: string, source: SourceSpecification) => void>(),
  addLayer: vi.fn<(layer: LayerSpecification) => void>(),
  removeLayer: vi.fn<(id: string) => void>(),
  removeSource: vi.fn<(id: string) => void>(),
  setFilter: vi.fn<(id: string, filter: FilterSpecification) => void>(),
  fitBounds: vi.fn<() => void>(),
  setData: vi.fn<(data: unknown) => void>(),
}))

vi.mock('maplibre-gl', () => ({
  Map: class {
    getSource = (id: string) => {
      if (id === 'district-bounds') return { setData: mocks.setData }

      return id === 'entities' && mocks.hasEntities ? {} : undefined
    }
    addSource = (id: string, source: SourceSpecification) => {
      mocks.hasEntities = true
      mocks.addSource(id, source)
    }
    addLayer = mocks.addLayer
    removeLayer = mocks.removeLayer
    removeSource = (id: string) => {
      mocks.hasEntities = false
      mocks.removeSource(id)
    }
    setFilter = mocks.setFilter
    fitBounds = mocks.fitBounds
    remove = () => {}
    once = (_: string, callback: () => void) => {
      mocks.loaded = callback
    }
  },
  setWorkerUrl: vi.fn<() => void>(),
}))

const result = {
  generationId: 'first',
  name: 'First',
  area: null,
  files: ['pipes.csv', 'points.csv', 'areas.csv'],
}

const layers = result.files.map((file, index) => ({
  file,
  color: ['#5F4690', '#1D6996', '#38A6A5'][index]!,
  visible: true,
}))

const render = () => mount(MapComponent, { props: { areaBounds: null, getFitPadding: () => 48 } })

let wrapper: ReturnType<typeof render>

beforeEach(() => {
  vi.clearAllMocks()
  mocks.loaded = undefined
  mocks.hasEntities = false
})

afterEach(() => wrapper.unmount())

describe('generated entity map', () => {
  it('should render the default state', () => {
    // Open the map without a generated dataset.
    wrapper = render()
    mocks.loaded!()

    // Verify that the initial map contains no generated features.
    expect(mocks.addSource).not.toHaveBeenCalled()
    expect(mocks.addLayer).not.toHaveBeenCalled()
  })

  it.each(['before', 'after'])(
    'should display lines, points and polygons when generation succeeds %s map loading',
    async (timing) => {
      // Open the map with generation completing before or after map loading.
      wrapper = render()
      if (timing === 'after') mocks.loaded!()

      // Provide the generated files for display on the map.
      await wrapper.setProps({ generationResult: result, entityLayers: layers })

      // Verify that generated features appear only when the map is ready to display them.
      expect(mocks.addLayer).toHaveBeenCalledTimes(timing === 'before' ? 0 : 4)

      if (timing === 'before') {
        // Finish loading the map so the pending generation can be displayed.
        mocks.loaded!()
      }

      // Verify that the generated dataset is drawn as polygons, lines, and points in its assigned colors.
      expect(mocks.addSource).toHaveBeenCalledExactlyOnceWith('entities', {
        type: 'vector',
        tiles: [`${window.location.origin}/tiles/entities/{z}/{x}/{y}?generation_id=first`],
      })

      const rendered = mocks.addLayer.mock.calls.map(([layer]) => layer as LayerSpecification)
      expect(rendered.map(({ type }) => type)).toEqual(['fill', 'line', 'line', 'circle'])
      for (const layer of rendered) {
        expect(layer).toMatchObject({ source: 'entities', 'source-layer': 'entities' })
        expect(JSON.stringify(layer)).toContain('pipes.csv')
        expect(JSON.stringify(layer)).toContain('#5F4690')
      }
      expect(mocks.fitBounds).not.toHaveBeenCalled()
    },
  )

  it.each([{ visibleFiles: ['pipes.csv'] }, { visibleFiles: [] }])(
    'should display only checked files and preserve the map position: %j',
    async ({ visibleFiles }) => {
      // Open the loaded map with every generated file initially visible.
      wrapper = render()
      mocks.loaded!()
      await wrapper.setProps({ generationResult: result, entityLayers: layers })

      // Change which generated files are checked in the visibility controls.
      await wrapper.setProps({
        entityLayers: layers.map((layer) => ({
          ...layer,
          visible: visibleFiles.includes(layer.file),
        })),
      })

      // Verify that every geometry type shows only checked files while the dataset and map position are preserved.
      expect(mocks.addSource).toHaveBeenCalledTimes(1)
      const updates = mocks.setFilter.mock.calls.slice(-4)
      expect(updates).toHaveLength(4)
      for (const [, filter] of updates) {
        expect(filter[2]).toEqual(['in', ['get', 'file'], ['literal', visibleFiles]])
      }
      expect(mocks.fitBounds).not.toHaveBeenCalled()
    },
  )

  it('should replace the previous generation on the map', async () => {
    // Open the map and display the first generated dataset.
    wrapper = render()
    mocks.loaded!()
    await wrapper.setProps({ generationResult: result, entityLayers: layers })

    // Replace it with a newly generated dataset.
    await wrapper.setProps({ generationResult: { ...result, generationId: 'second' } })

    // Verify that the old dataset is removed and the map displays the new dataset.
    expect(mocks.removeLayer.mock.calls.map(([id]) => id)).toEqual(
      expect.arrayContaining([
        'entities-fill',
        'entities-outline',
        'entities-line',
        'entities-point',
      ]),
    )
    expect(mocks.removeSource).toHaveBeenCalledExactlyOnceWith('entities')
    expect(mocks.addSource).toHaveBeenLastCalledWith('entities', {
      type: 'vector',
      tiles: [`${window.location.origin}/tiles/entities/{z}/{x}/{y}?generation_id=second`],
    })
  })
})

describe('selected area map', () => {
  it.each([true, false])(
    'should frame the selected area with boundary visibility %s',
    async (showAreaBoundary) => {
      // Open the map before an area is selected.
      wrapper = render()
      const bounds = [139.5, 35.4, 139.7, 35.5]

      // Select an area and finish loading the map style.
      await wrapper.setProps({ areaBounds: bounds, showAreaBoundary })
      mocks.loaded!()

      // Verify that the map frames the area and draws its boundary only when requested.
      expect(mocks.fitBounds).toHaveBeenLastCalledWith(bounds, { padding: 48 })
      expect(mocks.setData).toHaveBeenLastCalledWith(
        showAreaBoundary
          ? {
              type: 'Polygon',
              coordinates: [
                [
                  [139.5, 35.4],
                  [139.7, 35.4],
                  [139.7, 35.5],
                  [139.5, 35.5],
                  [139.5, 35.4],
                ],
              ],
            }
          : { type: 'FeatureCollection', features: [] },
      )
    },
  )

  it('should remove the area boundary when the selection is cleared', async () => {
    // Open the map and display an area boundary.
    wrapper = render()
    await wrapper.setProps({ areaBounds: [139.5, 35.4, 139.7, 35.5] })

    // Clear the area selection.
    await wrapper.setProps({ areaBounds: null })

    // Verify that the boundary is removed without another map movement.
    expect(mocks.setData).toHaveBeenLastCalledWith({ type: 'FeatureCollection', features: [] })
    expect(mocks.fitBounds).toHaveBeenCalledTimes(1)
  })
})
