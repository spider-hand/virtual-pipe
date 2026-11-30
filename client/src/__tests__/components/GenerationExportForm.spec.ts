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
      props: { active: Boolean },
      setup: () => ({
        result: shallowRef<GenerationMapResult | null>(null),
      }),
      template:
        '<GenerationExportForm :active="active" :generation-result="result" @select="result = $event" />',
    }),
    { props: { active }, global: { plugins: createTestPlugins() } },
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
    // Open the export form before its tab is active.
    vi.stubGlobal('fetch', vi.fn<typeof fetch>())

    const wrapper = render(false)

    // Verify that no dataset is selected and exporting is unavailable.
    expect(wrapper.get('select').element.value).toBe('')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
  })

  it('should display only dataset names and preserve the selected dataset across tab visits', async () => {
    // Open the export form with saved datasets available.
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockImplementation(async () => Response.json(datasets)),
    )
    const wrapper = render()
    await flushPromises()

    // Verify that the newest dataset is selected and both options display only their names.
    expect(wrapper.get('select').element.value).toBe('newest')
    expect(
      wrapper
        .findAll('option')
        .slice(1)
        .map((option) => option.text()),
    ).toEqual(['同じ名前', '同じ名前'])

    // Choose the older dataset that has the same display name.
    await wrapper.get('select').setValue('older')

    // Verify that select is emitted with the chosen dataset, area, and files.
    expect(wrapper.getComponent(GenerationExportForm).emitted('select')?.at(-1)).toEqual([
      {
        generationId: 'older',
        name: datasets[1]!.name,
        area: { code: '01', label: '北海道', labelEn: 'Hokkaido', bounds: [140, 41, 146, 46] },
        files: ['points.parquet'],
      },
    ])

    // Leave the export tab, then return and wait for its dataset list to refresh.
    await wrapper.setProps({ active: false })
    await flushPromises()
    await wrapper.setProps({ active: true })
    await flushPromises()

    // Verify that the older dataset stays selected after returning to the tab.
    expect(wrapper.get('select').element.value).toBe('older')
  })

  it('should show an empty state without an exportable selection', async () => {
    // Open the export form when no generated datasets are available.
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(Response.json([])))
    const wrapper = render()
    await flushPromises()

    // Verify that the empty state explains why exporting is unavailable.
    expect(wrapper.get('[role="status"]').text()).toBe('No generated datasets yet.')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
  })

  it('should allow retry after the dataset list cannot be loaded', async () => {
    // Open the export form with a failed list request that succeeds on retry.
    const request = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(Response.json(datasets))
    vi.stubGlobal('fetch', request)
    const wrapper = render()
    await flushPromises()

    // Verify that the failed list request is explained.
    expect(wrapper.get('[role="alert"]').text()).toContain('Could not load datasets.')

    // Retry loading the dataset list.
    await wrapper.get('button[type="button"]').trigger('click')
    await flushPromises()

    // Verify that the newest dataset is selected and the loading error is cleared.
    expect(wrapper.get('select').element.value).toBe('newest')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('should export the selected dataset by name and prevent selection changes during download', async () => {
    // Keep the download pending so its progress can be observed.
    let resolve!: (response: Response) => void
    const request = vi.fn<typeof fetch>().mockImplementation(async (url) =>
      String(url).endsWith('/older/export/')
        ? new Promise((accept) => {
            resolve = accept
          })
        : Response.json(datasets),
    )
    vi.stubGlobal('fetch', request)
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:export')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    const downloads: string[] = []

    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function () {
      downloads.push(this.download)
    })
    const wrapper = render()
    await flushPromises()

    // Choose the older dataset that has the same display name.
    await wrapper.get('select').setValue('older')

    // Export the selected dataset and wait for the server response.
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    // Verify that the dataset cannot change during the download and progress is shown.
    expect(wrapper.get('select').attributes('disabled')).toBeDefined()
    expect(wrapper.get('button[type="submit"]').attributes('aria-busy')).toBe('true')

    // Let the selected dataset download finish.
    resolve(new Response(new Blob(['zip'])))
    await flushPromises()

    // Verify that the archive uses the dataset name and selection is available again.
    expect(downloads).toEqual(['同じ名前.zip'])
    expect(wrapper.get('select').attributes('disabled')).toBeUndefined()
  })

  it('should show export errors only for the affected dataset and allow another selection', async () => {
    // Open the export form with saved datasets available.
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

    // Export the selected dataset and wait for the server response.
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    // Verify that the export failure is explained for the selected dataset.
    expect(wrapper.get('[role="alert"]').text()).toContain('Cannot export lines.csv: shape.')

    // Choose the older dataset that has the same display name.
    await wrapper.get('select').setValue('older')

    // Verify that the error is cleared and the selected dataset is available.
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
  })

  it('should keep datasets exportable when their area information is missing', async () => {
    // Open the export form with saved datasets available.
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(Response.json([{ ...datasets[0], area: null }])),
    )
    const wrapper = render()
    await flushPromises()

    // Verify that the dataset remains selectable and exportable with an explanation of its missing area.
    expect(wrapper.findAll('option')[1]!.text()).toBe('同じ名前')
    expect(wrapper.get('[role="status"]').text()).toContain('Area information is unavailable')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
  })
})
