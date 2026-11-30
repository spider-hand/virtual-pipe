import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import type { MapOptions } from 'maplibre-gl'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from '@/App.vue'
import MapPage from '@/pages/MapPage.vue'
import MapComponent from '@/components/Map.vue'
import PipeSidebar from '@/components/PipeSidebar.vue'
import { ENTITY_COLORS } from '@/constants/entityColors'
import { router } from '@/router'
import { createTestPlugins } from '@/__tests__/testSetup'

const { fitBounds, setData, createMap, onLoad, addSource, addLayer } = vi.hoisted(() => ({
  fitBounds: vi.fn<() => void>(),
  setData: vi.fn<() => void>(),
  createMap: vi.fn<(options: MapOptions) => void>(),
  onLoad: vi.fn<(event: string, callback: () => void) => void>(),
  addSource: vi.fn<() => void>(),
  addLayer: vi.fn<() => void>(),
}))

vi.mock('maplibre-gl', () => ({
  Map: class {
    constructor(options: MapOptions) {
      createMap(options)
    }

    fitBounds = fitBounds
    getSource = (id: string) => {
      if (id === 'district-bounds') return { setData }
    }
    addSource = addSource
    addLayer = addLayer
    once = onLoad
    remove = vi.fn<() => void>()
  },
  setWorkerUrl: vi.fn<() => void>(),
}))

const mountMap = () =>
  mount(MapPage, {
    global: {
      plugins: createTestPlugins(),
      stubs: { RouterLink: RouterLinkStub, RoadDataStatus: true },
    },
  })

describe('MapPage', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
  })

  it.each(['district', 'prefecture'])(
    'should fit and highlight the chosen %s until the search text is edited',
    async (areaType) => {
      // Open the map with a matching district or prefecture available.
      vi.useFakeTimers()

      const bounds = [139.5, 35.4, 139.7, 35.5]

      const result = {
        code: areaType === 'district' ? '14104' : '14',
        label: areaType === 'district' ? '神奈川県 横浜市 中区' : '神奈川県',
        bounds,
      }

      const fetch = vi
        .fn<typeof globalThis.fetch>()
        .mockResolvedValueOnce(Response.json([]))
        .mockResolvedValueOnce(Response.json(areaType === 'prefecture' ? [result] : []))
        .mockResolvedValueOnce(Response.json([result]))
      vi.stubGlobal('fetch', fetch)

      const wrapper = mountMap()

      // Verify that the generation panel is initially hidden.
      const panel = wrapper.get('[role="tabpanel"][id$="-generate"]')
      expect(panel.isVisible()).toBe(false)

      // Open generation tools and choose the area type.
      await wrapper.get('[role="tab"][aria-controls$="-generate"]').trigger('click')
      if (areaType === 'prefecture') {
        await wrapper.get('input[value="prefecture"]').setValue()
      }

      const input = wrapper.get('input[role="combobox"]')

      // Search for an area and select its suggestion.
      await input.trigger('focus')
      if (areaType === 'district') {
        await input.setValue('横浜市')
        await vi.advanceTimersByTimeAsync(200)
      }
      await flushPromises()
      await wrapper.get('[role="option"]').trigger('click')

      // Verify that the map frames the selected area and highlights its boundary.
      expect(fitBounds).toHaveBeenCalledExactlyOnceWith(bounds, { padding: 48 })
      expect(setData).toHaveBeenLastCalledWith({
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
      })

      // Edit the search text after selecting the area.
      await input.setValue('横浜')

      // Verify that the previous area highlight is removed from the map.
      expect(setData).toHaveBeenLastCalledWith({ type: 'FeatureCollection', features: [] })

      wrapper.unmount()
    },
  )

  it('should preserve the map when returning from road data setup', async () => {
    // Open the map with road data available.
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockImplementation(async (url) =>
        url === '/api/road-data/'
          ? Response.json({
              regions: ['shikoku'],
              has_roads: true,
              active_region: 'shikoku',
              cached_regions: ['shikoku'],
              setup: null,
            })
          : Response.json([]),
      ),
    )
    await router.push({ name: 'map' })

    const wrapper = mount(App, { global: { plugins: [...createTestPlugins(), router] } })
    await flushPromises()

    // Navigate to road data setup.
    await wrapper.get('a[href="/setup"]').trigger('click')
    await flushPromises()

    // Verify that the road data setup page is displayed.
    expect(wrapper.get('h1').text()).toBe('Road data')

    // Return to the map.
    await wrapper.get('a[href="/"]').trigger('click')
    await flushPromises()

    // Verify that the existing map is preserved rather than recreated.
    expect(wrapper.get('.map-canvas').isVisible()).toBe(true)
    expect(createMap).toHaveBeenCalledTimes(1)

    wrapper.unmount()
  })
})

describe('generation result visibility', () => {
  it('should show the latest successful result with stable colors and reset checks on replacement', async () => {
    // Open the map before any generation has completed.
    const wrapper = mount(MapPage, {
      global: {
        stubs: { Map: true, PipeSidebar: true, RoadDataStatus: true },
        plugins: createTestPlugins(),
      },
    })

    // Verify that generated file controls are not shown yet.
    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false)

    // Receive generationComplete from the sidebar with more files than the color palette.
    const files = Array.from({ length: 13 }, (_, index) => `file-${index}.csv`)
    wrapper
      .getComponent(PipeSidebar)
      .vm.$emit('generationComplete', { generationId: 'first', name: 'First', area: null, files })
    await flushPromises()

    // Verify that the page assigns repeating colors and displays every generated file as checked.
    const map = wrapper.getComponent(MapComponent)
    const initialLayers = map.props('entityLayers')!

    const checkboxes = wrapper.findAll<HTMLInputElement>('input[type="checkbox"]')

    expect(initialLayers.map(({ color }) => color)).toEqual([...ENTITY_COLORS, ENTITY_COLORS[0]])
    expect(checkboxes).toHaveLength(13)
    expect(checkboxes.every(({ element }) => element.checked)).toBe(true)

    // Uncheck the first generated file.
    await wrapper.get('input[type="checkbox"]').setValue(false)

    // Verify that the page hides only that file on the current dataset map.
    expect(map.props('entityLayers')?.[0]).toEqual({
      file: files[0],
      color: ENTITY_COLORS[0],
      visible: false,
    })
    expect(map.props('generationResult')?.generationId).toBe('first')

    // Receive generationComplete for a replacement dataset.
    wrapper.getComponent(PipeSidebar).vm.$emit('generationComplete', {
      generationId: 'second',
      name: 'Second',
      area: null,
      files: ['new.csv'],
    })
    await flushPromises()

    // Verify that the replacement dataset is selected and its file starts visible.
    expect(map.props('generationResult')?.generationId).toBe('second')
    expect(map.props('entityLayers')).toEqual([
      { file: 'new.csv', color: ENTITY_COLORS[0], visible: true },
    ])
    expect(wrapper.findAll('input[type="checkbox"]')).toHaveLength(1)
    expect(wrapper.get<HTMLInputElement>('input[type="checkbox"]').element.checked).toBe(true)
    expect(wrapper.get('.filename').text()).toBe('new.csv')

    wrapper.unmount()
  })
})

it('should navigate to exported datasets without area boundaries while preserving generation inputs', async () => {
  // Prepare different areas and files for generation and saved dataset selection.
  const generationArea = {
    code: '14',
    label: '神奈川県',
    label_en: 'Kanagawa',
    bounds: [139, 35, 140, 36],
  }

  const datasets = [
    {
      id: 'first',
      name: 'First',
      created_at: '2026-11-30T12:00:00Z',
      district_id: '13101',
      prefecture_id: '',
      files: ['lines.csv'],
      area: {
        code: '13101',
        label: '東京都 千代田区',
        label_en: 'Tokyo Chiyoda',
        bounds: [139.7, 35.6, 139.8, 35.7],
      },
    },
    {
      id: 'second',
      name: 'Second',
      created_at: '2026-11-29T12:00:00Z',
      district_id: '',
      prefecture_id: '01',
      files: ['points.parquet'],
      area: { code: '01', label: '北海道', label_en: 'Hokkaido', bounds: [140, 41, 146, 46] },
    },
  ]

  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockImplementation(async (url) => {
      if (String(url).startsWith('/api/generations/')) return Response.json(datasets)
      if (String(url).startsWith('/api/prefectures/')) return Response.json([generationArea])
      return Response.json([])
    }),
  )

  const wrapper = mount(MapPage, {
    global: { stubs: { RoadDataStatus: true }, plugins: createTestPlugins() },
  })

  try {
    const map = wrapper.getComponent(MapComponent)
    const generate = wrapper.get('[id$="-panel-generate"]')
    const exports = wrapper.get('[id$="-panel-export"]')

    // Open generation tools to enter or revisit the draft.
    await wrapper.get('[role="tab"][id$="-generate"]').trigger('click')
    await generate.get('input.text-input').setValue('Next dataset')
    await generate.get('input[value="prefecture"]').setValue(true)
    await flushPromises()
    await generate.get('input[role="combobox"]').trigger('focus')
    await generate.get('[role="option"]').trigger('click')

    // Verify that the map targets the draft generation area.
    expect(map.props('areaBounds')).toEqual(generationArea.bounds)
    expect(setData).toHaveBeenLastCalledWith(expect.objectContaining({ type: 'Polygon' }))

    // Open the export tab and wait for saved datasets.
    await wrapper.get('[role="tab"][id$="-export"]').trigger('click')
    await flushPromises()

    // Verify that the map frames the newest saved dataset without an area boundary.
    expect(map.props('generationResult')?.generationId).toBe('first')
    expect(map.props('areaBounds')).toEqual(datasets[0]!.area.bounds)
    expect(fitBounds).toHaveBeenLastCalledWith(datasets[0]!.area.bounds, { padding: 48 })
    expect(setData).toHaveBeenLastCalledWith({ type: 'FeatureCollection', features: [] })

    // Finish loading the map while the export tab is active.
    onLoad.mock.calls.at(-1)![1]()

    // Verify that loading the map keeps the area boundary hidden.
    expect(setData).toHaveBeenLastCalledWith({ type: 'FeatureCollection', features: [] })

    // Hide a file in the current dataset, then select another saved dataset.
    await wrapper.get('input[type="checkbox"]').setValue(false)
    await exports.get('select').setValue('second')

    // Verify that the replacement dataset is selected and its file starts visible.
    expect(map.props('generationResult')?.generationId).toBe('second')
    expect(map.props('areaBounds')).toEqual(datasets[1]!.area.bounds)
    expect(fitBounds).toHaveBeenLastCalledWith(datasets[1]!.area.bounds, { padding: 48 })
    expect(setData).toHaveBeenLastCalledWith({ type: 'FeatureCollection', features: [] })
    expect(map.props('entityLayers')).toEqual([
      { file: 'points.parquet', color: ENTITY_COLORS[0], visible: true },
    ])
    expect(wrapper.get('.filename').text()).toBe('points.parquet')
    expect(wrapper.get<HTMLInputElement>('input[type="checkbox"]').element.checked).toBe(true)

    // Return to generation tools after viewing saved datasets.
    await wrapper.get('[role="tab"][id$="-generate"]').trigger('click')

    // Verify that the draft name, selected area, and its map position are preserved.
    expect(map.props('areaBounds')).toEqual(generationArea.bounds)
    expect(setData).toHaveBeenLastCalledWith(expect.objectContaining({ type: 'Polygon' }))
    expect(generate.get('input.text-input').element.value).toBe('Next dataset')
    expect(generate.get('input[role="combobox"]').element.value).toBe('神奈川県')
    expect(generate.find('button[aria-busy]').exists()).toBe(false)

    // Open the export tab and wait for saved datasets.
    await wrapper.get('[role="tab"][id$="-export"]').trigger('click')
    await flushPromises()

    // Verify that returning to exports restores the dataset area without its boundary.
    expect(exports.get('select').element.value).toBe('second')
    expect(map.props('areaBounds')).toEqual(datasets[1]!.area.bounds)
    expect(setData).toHaveBeenLastCalledWith({ type: 'FeatureCollection', features: [] })
  } finally {
    wrapper.unmount()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
  }
})
