import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

import { createTestPlugins } from '@/__tests__/testSetup'
import TemplateUploadForm from '@/components/TemplateUploadForm.vue'

const state = vi.hoisted(() => ({
  createTemplate: vi.fn<(input: { name: string; files: File[] }) => void>(),
}))

const templateStatus = ref('idle')
const templateFailureReason = ref('')
const isTemplateBusy = ref(false)
const isTemplateError = ref(false)

vi.mock('@/composables/useTemplatesQuery', () => ({
  useTemplatesQuery: () => ({
    ...state,
    templateStatus,
    templateFailureReason,
    isTemplateBusy,
    isTemplateError,
  }),
}))

const render = () => mount(TemplateUploadForm, { global: { plugins: createTestPlugins() } })

const select = async (wrapper: ReturnType<typeof render>, files: File[]) => {
  const input = wrapper.get('input[type="file"]')
  Object.defineProperty(input.element, 'files', { value: files, configurable: true })
  await input.trigger('change')
}

describe('template upload form', () => {
  beforeEach(() => {
    state.createTemplate.mockReset()
    templateStatus.value = 'idle'
    templateFailureReason.value = ''
    isTemplateBusy.value = false
    isTemplateError.value = false
  })

  it('should render the default state', () => {
    // Open the template upload form.
    const wrapper = render()

    // Verify that the form starts empty, with no validation errors.
    expect(wrapper.get('input:not([type])').element.value).toBe('')
    expect(wrapper.findAll('li')).toHaveLength(0)
    expect(wrapper.get('input[type="file"]').attributes('hidden')).toBeDefined()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()

    wrapper.unmount()
  })

  it('should open file selection from the choose files button', async () => {
    // Open the template upload form.
    const wrapper = render()
    const input = wrapper.get<HTMLInputElement>('input[type="file"]')
    const click = vi.spyOn(input.element, 'click').mockImplementation(() => {})

    // Choose files using the visible button.
    await wrapper.get('.drop-zone button').trigger('click')

    // Verify that the browser file picker is requested.
    expect(click).toHaveBeenCalledOnce()
    click.mockRestore()

    wrapper.unmount()
  })

  it('should append selected and dropped files, remove a file, and submit the remaining samples', async () => {
    // Open the template upload form.
    const wrapper = render()
    const csv = new File(['a'], 'pipes.csv')
    const parquet = new File(['b'], 'valves.parquet')

    // Enter a template name.
    await wrapper.get('input:not([type])').setValue('Demo')

    // Choose a CSV sample and drop a Parquet sample into the form.
    await select(wrapper, [csv])
    await wrapper.get('.drop-zone').trigger('drop', { dataTransfer: { files: [parquet] } })

    // Verify that both samples appear in the file list.
    expect(wrapper.findAll('li')).toHaveLength(2)

    // Remove the CSV sample and submit the remaining file.
    await wrapper.get('button[aria-label="Remove pipes.csv"]').trigger('click')
    await wrapper.get('form').trigger('submit')

    // Verify that the template is submitted with its name and only the remaining sample.
    expect(state.createTemplate).toHaveBeenCalledExactlyOnceWith({ name: 'Demo', files: [parquet] })

    wrapper.unmount()
  })

  it('should show missing name and file errors without submitting', async () => {
    // Open the template upload form.
    const wrapper = render()

    // Submit the form.
    await wrapper.get('form').trigger('submit')

    // Verify that both missing fields are explained and no template is submitted.
    expect(wrapper.text()).toContain('Enter a template name.')
    expect(wrapper.text()).toContain('Choose at least one file.')
    expect(state.createTemplate).not.toHaveBeenCalled()

    wrapper.unmount()
  })

  it('should prevent file changes and submissions while processing', async () => {
    // Open the template upload form.
    const wrapper = render()

    // Choose a sample and let its analysis begin.
    await select(wrapper, [new File(['a'], 'pipes.csv')])
    isTemplateBusy.value = true
    templateStatus.value = 'analyzing'
    await flushPromises()

    // Verify that analysis progress is shown and all inputs and buttons are disabled.
    expect(wrapper.get('[role="status"]').text()).toBe('Analyzing files…')
    expect(
      wrapper
        .findAll('input, button')
        .every((element) => element.attributes('disabled') !== undefined),
    ).toBe(true)

    // Try dropping another file and submitting again while analysis is running.
    await wrapper
      .get('.drop-zone')
      .trigger('drop', { dataTransfer: { files: [new File(['b'], 'other.csv')] } })
    await wrapper.get('form').trigger('submit')

    // Verify that the file list stays unchanged and no additional template is submitted.
    expect(wrapper.findAll('li')).toHaveLength(1)
    expect(state.createTemplate).not.toHaveBeenCalled()

    wrapper.unmount()
  })

  it('should render analysis failures as text and preserve the input', async () => {
    // Open the template upload form.
    const wrapper = render()

    // Enter a template name.
    await wrapper.get('input:not([type])').setValue('Demo')

    // Let analysis fail with an error message containing markup.
    templateStatus.value = 'failed'
    isTemplateError.value = true
    templateFailureReason.value = '<b>Invalid column</b>'
    await flushPromises()

    // Verify that the error appears as plain text and the entered name is preserved.
    expect(wrapper.get('[role="alert"]').text()).toContain('<b>Invalid column</b>')
    expect(wrapper.find('b').exists()).toBe(false)
    expect(wrapper.get('input:not([type])').element.value).toBe('Demo')

    wrapper.unmount()
  })
})
