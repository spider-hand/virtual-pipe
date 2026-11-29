import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, shallowRef } from 'vue'

import GenerationExportForm from '@/components/GenerationExportForm.vue'
import { createTestPlugins } from '@/__tests__/testSetup'
import type { GenerationMapResult } from '@/types/generationMap'

const datasets = [
  {
    id: 'newest',
    name: '同じ名前',
    created_at: '2026-11-30T12:00:00Z',
    district_id: '13101',
    prefecture_id: '',
    files: ['lines.csv'],
    area: {
      code: '13101',
      label: '東京都 千代田区',
      label_en: 'Tokyo Chiyoda',
      bounds: [139, 35, 140, 36],
    },
  },
  {
    id: 'older',
    name: '同じ名前',
    created_at: '2026-11-29T12:00:00Z',
    district_id: '',
    prefecture_id: '01',
    files: ['points.parquet'],
    area: { code: '01', label: '北海道', label_en: 'Hokkaido', bounds: [140, 41, 146, 46] },
  },
]

const wrappers: ReturnType<typeof mount>[] = []

const render = (active = true) => {
  const wrapper = mount(
    defineComponent({
      components: { GenerationExportForm },
      setup: () => ({
        active: shallowRef(active),
        result: shallowRef<GenerationMapResult | null>(null),
      }),
      template:
        '<GenerationExportForm :active="active" :generation-result="result" @select="result = $event" />',
    }),
    { global: { plugins: createTestPlugins() } },
  )

  wrappers.push(wrapper)
  return wrapper
}

afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('dataset export selection', () => {
  it('should render the default state', () => {
    const request = vi.fn<typeof fetch>()
    vi.stubGlobal('fetch', request)

    const wrapper = render(false)

    expect(request).not.toHaveBeenCalled()
    expect(wrapper.get('select').element.value).toBe('')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
  })

  it('should display only dataset names and preserve the selected dataset across tab visits', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockImplementation(async () => Response.json(datasets)),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.get('select').element.value).toBe('newest')
    expect(
      wrapper
        .findAll('option')
        .slice(1)
        .map((option) => option.text()),
    ).toEqual(['同じ名前', '同じ名前'])
    await wrapper.get('select').setValue('older')
    expect(wrapper.vm.result).toMatchObject({
      generationId: 'older',
      area: { code: '01' },
      files: ['points.parquet'],
    })
    wrapper.vm.active = false
    await flushPromises()
    wrapper.vm.active = true
    await flushPromises()
    expect(wrapper.get('select').element.value).toBe('older')
  })

  it('should show an empty state without an exportable selection', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(Response.json([])))
    const wrapper = render()
    await flushPromises()

    expect(wrapper.get('[role="status"]').text()).toBe('No generated datasets yet.')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
  })

  it('should allow retry after the dataset list cannot be loaded', async () => {
    const request = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(Response.json(datasets))
    vi.stubGlobal('fetch', request)
    const wrapper = render()
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('Could not load datasets.')
    await wrapper.get('button[type="button"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('select').element.value).toBe('newest')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('should export the selected dataset by name and prevent selection changes during download', async () => {
    let resolve!: (response: Response) => void
    const request = vi.fn<typeof fetch>().mockImplementation(async (url) =>
      String(url).endsWith('/export/')
        ? new Promise((accept) => {
            resolve = accept
          })
        : Response.json(datasets),
    )
    vi.stubGlobal('fetch', request)
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:export')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function () {
      expect(this.download).toBe('同じ名前.zip')
    })
    const wrapper = render()
    await flushPromises()
    await wrapper.get('select').setValue('older')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(wrapper.get('select').attributes('disabled')).toBeDefined()
    expect(wrapper.get('button[type="submit"]').attributes('aria-busy')).toBe('true')
    expect(request).toHaveBeenLastCalledWith(
      '/api/generations/older/export/',
      expect.objectContaining({ method: 'GET' }),
    )
    resolve(new Response(new Blob(['zip'])))
    await flushPromises()
    expect(click).toHaveBeenCalledOnce()
    expect(wrapper.get('select').attributes('disabled')).toBeUndefined()
  })

  it('should show export errors only for the affected dataset and allow another selection', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn<typeof fetch>()
        .mockImplementation(async (url) =>
          String(url).endsWith('/export/')
            ? Response.json({ detail: 'Cannot export lines.csv: shape.' }, { status: 422 })
            : Response.json(datasets),
        ),
    )
    const wrapper = render()
    await flushPromises()
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('Cannot export lines.csv: shape.')
    await wrapper.get('select').setValue('older')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
  })

  it('should keep datasets exportable when their area information is missing', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(Response.json([{ ...datasets[0], area: null }])),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.findAll('option')[1]!.text()).toBe('同じ名前')
    expect(wrapper.get('[role="status"]').text()).toContain('Area information is unavailable')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
  })
})
