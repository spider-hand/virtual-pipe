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
  remove: vi.fn<() => void>(),
}))

vi.mock('maplibre-gl', () => ({
  Map: class {
    getSource = (id: string) => (id === 'entities' && mocks.hasEntities ? {} : undefined)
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
    remove = mocks.remove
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
    wrapper = render()
    mocks.loaded!()
    expect(mocks.addSource).not.toHaveBeenCalled()
    expect(mocks.addLayer).not.toHaveBeenCalled()
  })

  it.each(['before', 'after'])(
    'should display lines, points and polygons when generation succeeds %s map loading',
    async (timing) => {
      wrapper = render()
      if (timing === 'after') mocks.loaded!()

      await wrapper.setProps({ generationResult: result, entityLayers: layers })
      expect(mocks.addSource).toHaveBeenCalledTimes(timing === 'before' ? 0 : 1)
      if (timing === 'before') mocks.loaded!()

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
    'should display only checked files without fetching a new source: %j',
    async ({ visibleFiles }) => {
      wrapper = render()
      mocks.loaded!()
      await wrapper.setProps({ generationResult: result, entityLayers: layers })
      await wrapper.setProps({
        entityLayers: layers.map((layer) => ({
          ...layer,
          visible: visibleFiles.includes(layer.file),
        })),
      })

      expect(mocks.addSource).toHaveBeenCalledTimes(1)
      const updates = mocks.setFilter.mock.calls.slice(-4)
      expect(updates).toHaveLength(4)
      for (const [, filter] of updates) {
        expect(filter[2]).toEqual(['in', ['get', 'file'], ['literal', visibleFiles]])
      }
      expect(mocks.fitBounds).not.toHaveBeenCalled()
    },
  )

  it('should replace the previous generation and dispose the map on unmount', async () => {
    wrapper = render()
    mocks.loaded!()
    await wrapper.setProps({ generationResult: result, entityLayers: layers })
    await wrapper.setProps({ generationResult: { ...result, generationId: 'second' } })
    expect(mocks.removeLayer).toHaveBeenCalledTimes(4)
    expect(mocks.removeSource).toHaveBeenCalledExactlyOnceWith('entities')
    expect(mocks.addSource).toHaveBeenLastCalledWith('entities', {
      type: 'vector',
      tiles: [`${window.location.origin}/tiles/entities/{z}/{x}/{y}?generation_id=second`],
    })
    expect(mocks.removeSource.mock.invocationCallOrder[0]).toBeLessThan(
      mocks.addSource.mock.invocationCallOrder[1]!,
    )
    wrapper.unmount()
    expect(mocks.remove).toHaveBeenCalledTimes(1)
  })
})
