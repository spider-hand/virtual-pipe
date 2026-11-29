import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { createTestPlugins } from '@/__tests__/testSetup'
import { template } from '@/__tests__/fixtures/templates'
import PipeSetGenerator from '@/components/PipeSetGenerator.vue'

const wrappers: ReturnType<typeof mount>[] = []

const render = (active = true) => {
  const wrapper = mount(PipeSetGenerator, {
    props: { active },
    global: { plugins: createTestPlugins() },
  })

  wrappers.push(wrapper)
  return wrapper
}

const respond = (templates: unknown = [template]) => {
  const request = vi
    .fn<typeof fetch>()
    .mockImplementation(async (url) =>
      Response.json(String(url).startsWith('/api/templates/') ? templates : []),
    )

  vi.stubGlobal('fetch', request)
  return request
}

afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  vi.unstubAllGlobals()
})

describe('template selection', () => {
  it('should render the default state', async () => {
    const request = respond()

    const wrapper = render(false)

    expect(request).not.toHaveBeenCalled()
    expect(wrapper.get('select').element.value).toBe('')
    expect(wrapper.find('section').exists()).toBe(false)
    expect(wrapper.find('button[type="submit"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('Generation from templates is not available yet.')
    await wrapper.setProps({ active: true })
    await flushPromises()
    expect(request).toHaveBeenCalledWith(
      '/api/templates/?status=succeeded',
      expect.objectContaining({ method: 'GET' }),
    )
    expect(wrapper.text()).toContain('Select a template to preview its definition.')
  })

  it('should display the selected template and replace it when another is selected', async () => {
    const other = {
      ...template,
      id: 'other',
      name: 'Other',
      definition: {
        files: [{ ...template.definition.files[1], filename: 'other.csv', format: 'csv' }],
      },
    }

    const request = respond([template, other])

    const wrapper = render()
    await flushPromises()
    await wrapper.get('select').setValue(template.id)
    expect(wrapper.text()).toContain('管路.csv')
    await wrapper.get('select').setValue(other.id)
    expect(wrapper.text()).toContain('other.csv')
    expect(wrapper.text()).not.toContain('material')
    expect(
      request.mock.calls.every(
        ([url, init]) => !String(url).includes('attribute-sets') && init?.method === 'GET',
      ),
    ).toBe(true)
  })

  it('should preserve the selection on revisiting and clear it when the template disappears', async () => {
    const request = respond()

    const wrapper = render()
    await flushPromises()
    await wrapper.get('select').setValue(template.id)
    await wrapper.setProps({ active: false })
    await wrapper.setProps({ active: true })
    await flushPromises()
    expect(wrapper.get('select').element.value).toBe(template.id)
    request.mockImplementation(async () => Response.json([]))
    await wrapper.setProps({ active: false })
    await wrapper.setProps({ active: true })
    await flushPromises()
    expect(wrapper.get('select').element.value).toBe('')
    expect(wrapper.find('section').exists()).toBe(false)
  })

  it('should show loading until the templates arrive', async () => {
    respond()
    let finish!: (response: Response) => void
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>((url) =>
        String(url).includes('templates')
          ? new Promise((resolve) => {
              finish = resolve
            })
          : Promise.resolve(Response.json([])),
      ),
    )

    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('Loading templates…')
    expect(wrapper.get('select').element.disabled).toBe(true)
    finish(Response.json([template]))
    await flushPromises()
    expect(wrapper.get('select').element.disabled).toBe(false)
  })

  it('should guide users to upload samples when no templates are ready', async () => {
    respond([])
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('Upload sample files in the Template tab')
    expect(wrapper.get('select').element.disabled).toBe(true)
  })

  it('should recover from a failed list request when retried', async () => {
    const request = respond()
    request.mockImplementation(async (url) =>
      String(url).includes('templates') ? new Response(null, { status: 503 }) : Response.json([]),
    )
    const wrapper = render()
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Could not load templates.')
    request.mockImplementation(async (url) =>
      Response.json(String(url).includes('templates') ? [template] : []),
    )
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('select').text()).toContain(template.name)
  })

  it.each([
    null,
    {},
    { files: [{ columns: null }] },
    { files: [{ ...template.definition.files[0], columns: [{ name: 'bad', rule: null }] }] },
  ])(
    'should explain a missing or invalid definition without breaking area selection: %j',
    async (definition) => {
      respond([{ ...template, definition }])
      const wrapper = render()
      await flushPromises()
      await wrapper.get('select').setValue(template.id)
      expect(wrapper.get('[role="alert"]').text()).toContain('missing or invalid definition')
      expect(wrapper.find('input[role="combobox"]').exists()).toBe(true)
    },
  )
})
