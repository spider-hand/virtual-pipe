import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ref, shallowRef } from 'vue'

import GenerationExportForm from '@/components/GenerationExportForm.vue'
import GenerationPreview from '@/components/GenerationPreview.vue'
import { createTestPlugins } from '@/__tests__/testSetup'
import type { GenerationPreview as GenerationPreviewData } from '@/services'

const { useGenerationsQuery } = vi.hoisted(() => ({
  useGenerationsQuery: vi.fn<() => ReturnType<typeof createGenerationQuery>>(),
}))

vi.mock('@/composables/useGenerationsQuery', () => ({ useGenerationsQuery }))

const dataset = { generationId: 'first', name: 'First', area: null, files: ['pipes.csv'] }

const sample = {
  files: [
    { filename: 'pipes.csv', columns: [{ name: 'id', valueType: 'string' }], rows: [['001']] },
  ],
}

const createGenerationQuery = () => ({
  generationPreview: shallowRef<GenerationPreviewData>(),
  isGenerationPreviewFetching: ref(false),
  isGenerationPreviewError: ref(false),
  loadGenerationPreview: vi.fn<() => void>(),
})

let query: ReturnType<typeof createGenerationQuery>

const wrappers: ReturnType<typeof mount>[] = []

const render = (generationResult: typeof dataset | null = dataset) => {
  const wrapper = mount(GenerationExportForm, {
    props: { active: true, generationResult },
    global: { plugins: createTestPlugins(), stubs: { GenerationPreview: true } },
  })

  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  query = createGenerationQuery()
  useGenerationsQuery.mockReturnValue(query)
})

afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  vi.clearAllMocks()
})

describe('GenerationExportForm', () => {
  it('should render the default state', () => {
    // Open exports before a dataset has been selected.
    const wrapper = render(null)

    // Verify that the dataset card is identified and export is unavailable.
    expect(wrapper.get('[role="status"]').text()).toBe('Select a dataset in the dataset card.')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(wrapper.findComponent(GenerationPreview).exists()).toBe(false)
  })

  it('should display the selected dataset name', () => {
    // Open exports with an available sample.
    query.generationPreview.value = sample
    const wrapper = render()

    // Verify that the form identifies the selected dataset.
    expect(wrapper.get('h2').text()).toBe('First')
  })

  it('should show sample loading without blocking export', () => {
    // Open exports while its sample is loading.
    query.isGenerationPreviewFetching.value = true
    const wrapper = render()

    // Verify that loading is explained while the selected dataset remains exportable.
    expect(wrapper.get('[role="status"]').text()).toBe('Loading sample…')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.findComponent(GenerationPreview).exists()).toBe(false)
  })

  it('should offer sample retry without blocking export', async () => {
    // Open exports after sample retrieval failed.
    query.isGenerationPreviewError.value = true
    const wrapper = render()

    // Request another sample attempt.
    await wrapper.get('button[type="button"]').trigger('click')

    // Verify that failure is explained and retry is delegated while export stays available.
    expect(wrapper.get('[role="alert"]').text()).toContain('Could not load the sample.')
    expect(query.loadGenerationPreview).toHaveBeenCalledOnce()
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
  })

  it('should emit export when the selected dataset is submitted', async () => {
    // Open exports with a selected dataset.
    const wrapper = render()

    // Submit the dataset export.
    await wrapper.get('form').trigger('submit')

    // Verify that export is emitted for the page to handle.
    expect(wrapper.emitted('export')).toEqual([[]])
  })

  it('should prevent another export while a download is pending', async () => {
    // Open exports while its download is already pending.
    const wrapper = render()
    await wrapper.setProps({ exportPending: true })

    // Attempt another submission while downloading.
    await wrapper.get('form').trigger('submit')

    // Verify that progress is shown and no duplicate export is emitted.
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('button[type="submit"]').attributes('aria-busy')).toBe('true')
    expect(wrapper.get('button[type="submit"]').text()).toBe('Exporting…')
    expect(wrapper.emitted('export')).toBeUndefined()
  })

  it('should display the provided export error and remove it when cleared', async () => {
    // Open exports with an error provided by the page.
    const wrapper = render()
    await wrapper.setProps({ exportError: 'Cannot export pipes.csv: shape.' })

    // Verify that the export failure is explained.
    expect(wrapper.get('[role="alert"]').text()).toContain('Cannot export pipes.csv: shape.')

    // Clear the error after the current selection changes.
    await wrapper.setProps({ exportError: undefined })

    // Verify that the previous failure is no longer displayed.
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })
})
