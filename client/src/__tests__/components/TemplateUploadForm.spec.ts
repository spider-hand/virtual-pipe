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

vi.mock('@/composables/useTemplatesQuery', () => ({
  useTemplatesQuery: () => ({ ...state, templateStatus, templateFailureReason, isTemplateBusy }),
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
  })

  it('should render the default state', () => {
    const wrapper = render()
    expect(wrapper.get('input:not([type])').element.value).toBe('')
    expect(wrapper.findAll('li')).toHaveLength(0)
    expect(wrapper.get('input[type="file"]').attributes('hidden')).toBeDefined()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })

  it('should open file selection from the choose files button', async () => {
    const wrapper = render()
    const input = wrapper.get<HTMLInputElement>('input[type="file"]')
    const click = vi.spyOn(input.element, 'click').mockImplementation(() => {})

    await wrapper.get('.drop-zone button').trigger('click')

    expect(click).toHaveBeenCalledOnce()
    click.mockRestore()
    wrapper.unmount()
  })

  it('should append selected and dropped files, remove a file, and submit the remaining samples', async () => {
    const wrapper = render()
    const csv = new File(['a'], 'pipes.csv')
    const parquet = new File(['b'], 'valves.parquet')
    await wrapper.get('input:not([type])').setValue('Demo')
    await select(wrapper, [csv])
    await wrapper.get('.drop-zone').trigger('drop', { dataTransfer: { files: [parquet] } })
    expect(wrapper.findAll('li')).toHaveLength(2)
    await wrapper.get('button[aria-label="Remove pipes.csv"]').trigger('click')
    await wrapper.get('form').trigger('submit')
    expect(state.createTemplate).toHaveBeenCalledExactlyOnceWith({ name: 'Demo', files: [parquet] })
    wrapper.unmount()
  })

  it('should show missing name and file errors without submitting', async () => {
    const wrapper = render()
    await wrapper.get('form').trigger('submit')
    expect(wrapper.text()).toContain('Enter a template name.')
    expect(wrapper.text()).toContain('Choose at least one file.')
    expect(state.createTemplate).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('should prevent file changes and submissions while processing', async () => {
    const wrapper = render()
    await select(wrapper, [new File(['a'], 'pipes.csv')])
    isTemplateBusy.value = true
    templateStatus.value = 'analyzing'
    await flushPromises()
    expect(wrapper.get('[role="status"]').text()).toBe('Analyzing files…')
    expect(
      wrapper
        .findAll('input, button')
        .every((element) => element.attributes('disabled') !== undefined),
    ).toBe(true)
    await wrapper
      .get('.drop-zone')
      .trigger('drop', { dataTransfer: { files: [new File(['b'], 'other.csv')] } })
    await wrapper.get('form').trigger('submit')
    expect(wrapper.findAll('li')).toHaveLength(1)
    expect(state.createTemplate).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('should render analysis failures as text and preserve the input', async () => {
    const wrapper = render()
    await wrapper.get('input:not([type])').setValue('Demo')
    templateStatus.value = 'failed'
    templateFailureReason.value = '<b>Invalid column</b>'
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('<b>Invalid column</b>')
    expect(wrapper.find('b').exists()).toBe(false)
    expect(wrapper.get('input:not([type])').element.value).toBe('Demo')
    wrapper.unmount()
  })
})
