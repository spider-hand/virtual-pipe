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

      const panel = wrapper.get('[role="tabpanel"][id$="-generate"]')
      expect(panel.isVisible()).toBe(false)
      await wrapper.get('[role="tab"][aria-controls$="-generate"]').trigger('click')
      if (areaType === 'prefecture') {
        await wrapper.get('input[value="prefecture"]').setValue()
      }

      const input = wrapper.get('input[role="combobox"]')

      await input.trigger('focus')
      if (areaType === 'district') {
        await input.setValue('横浜市')
        await vi.advanceTimersByTimeAsync(200)
      }
      await flushPromises()
      await wrapper.get('[role="option"]').trigger('click')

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

      await input.setValue('横浜')
      expect(setData).toHaveBeenLastCalledWith({ type: 'FeatureCollection', features: [] })

      wrapper.unmount()
    },
  )

  it('should preserve the map when returning from road data setup', async () => {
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

    await wrapper.get('a[href="/setup"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('h1').text()).toBe('Road data')

    await wrapper.get('a[href="/"]').trigger('click')
    await flushPromises()
    expect(createMap).toHaveBeenCalledTimes(1)

    wrapper.unmount()
  })
})

describe('generation result visibility', () => {
  it('should show the latest successful result with stable colors and reset checks on replacement', async () => {
    const wrapper = mount(MapPage, {
      global: {
        stubs: { Map: true, PipeSidebar: true, RoadDataStatus: true },
        plugins: createTestPlugins(),
      },
    })
    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false)

    const files = Array.from({ length: 13 }, (_, index) => `file-${index}.csv`)
    wrapper
      .getComponent(PipeSidebar)
      .vm.$emit('generationComplete', { generationId: 'first', name: 'First', area: null, files })
    await flushPromises()
    const map = wrapper.getComponent(MapComponent)
    const initialLayers = map.props('entityLayers')!
    expect(initialLayers.map(({ color }) => color)).toEqual([...ENTITY_COLORS, ENTITY_COLORS[0]])
    expect(initialLayers.every(({ visible }) => visible)).toBe(true)
    expect(wrapper.findAll('input[type="checkbox"]')).toHaveLength(13)

    await wrapper.get('input[type="checkbox"]').setValue(false)
    expect(map.props('entityLayers')?.[0]).toEqual({
      file: files[0],
      color: ENTITY_COLORS[0],
      visible: false,
    })
    expect(map.props('generationResult')?.generationId).toBe('first')

    wrapper.getComponent(PipeSidebar).vm.$emit('generationComplete', {
      generationId: 'second',
      name: 'Second',
      area: null,
      files: ['new.csv'],
    })
    await flushPromises()
    expect(map.props('generationResult')?.generationId).toBe('second')
    expect(map.props('entityLayers')).toEqual([
      { file: 'new.csv', color: ENTITY_COLORS[0], visible: true },
    ])
    expect(wrapper.findAll('input[type="checkbox"]')).toHaveLength(1)
    wrapper.unmount()
  })
})

it('should navigate and replace layers for the exported dataset while preserving generation inputs', async () => {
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
    global: { stubs: { Map: true, RoadDataStatus: true }, plugins: createTestPlugins() },
  })

  try {
    const map = wrapper.getComponent(MapComponent)
    const generate = wrapper.get('[id$="-panel-generate"]')
    const exports = wrapper.get('[id$="-panel-export"]')

    await wrapper.get('[role="tab"][id$="-generate"]').trigger('click')
    await generate.get('input.text-input').setValue('Next dataset')
    await generate.get('input[value="prefecture"]').setValue(true)
    await flushPromises()
    await generate.get('input[role="combobox"]').trigger('focus')
    await generate.get('[role="option"]').trigger('click')
    expect(map.props('areaBounds')).toEqual(generationArea.bounds)

    await wrapper.get('[role="tab"][id$="-export"]').trigger('click')
    await flushPromises()
    expect(map.props('generationResult')?.generationId).toBe('first')
    expect(map.props('areaBounds')).toEqual(datasets[0]!.area.bounds)
    await wrapper.get('input[type="checkbox"]').setValue(false)
    await exports.get('select').setValue('second')
    expect(map.props('generationResult')?.generationId).toBe('second')
    expect(map.props('areaBounds')).toEqual(datasets[1]!.area.bounds)
    expect(map.props('entityLayers')).toEqual([
      { file: 'points.parquet', color: ENTITY_COLORS[0], visible: true },
    ])

    await wrapper.get('[role="tab"][id$="-generate"]').trigger('click')
    expect(map.props('areaBounds')).toEqual(generationArea.bounds)
    expect(generate.get('input.text-input').element.value).toBe('Next dataset')
    expect(generate.get('input[role="combobox"]').element.value).toBe('神奈川県')
    expect(generate.find('button[aria-busy]').exists()).toBe(false)
    await wrapper.get('[role="tab"][id$="-export"]').trigger('click')
    await flushPromises()
    expect(exports.get('select').element.value).toBe('second')
    expect(map.props('areaBounds')).toEqual(datasets[1]!.area.bounds)
  } finally {
    wrapper.unmount()
    vi.unstubAllGlobals()
  }
})
