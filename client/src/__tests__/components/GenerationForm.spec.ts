import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { createTestPlugins } from '@/__tests__/testSetup'
import { template } from '@/__tests__/fixtures/templates'
import GenerationForm from '@/components/GenerationForm.vue'

const wrappers: ReturnType<typeof mount>[] = []

const render = (active = true) => {
  const wrapper = mount(GenerationForm, {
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
    expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
    await wrapper.setProps({ active: true })
    await flushPromises()
    expect(request).toHaveBeenCalledWith(
      '/api/templates/?status=succeeded',
      expect.objectContaining({ method: 'GET' }),
    )
    expect(wrapper.find('p').exists()).toBe(false)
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
    expect(request.mock.calls.every(([, init]) => init?.method === 'GET')).toBe(true)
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

  it('should disable template selection without a status message when no templates are ready', async () => {
    respond([])
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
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

const generationId = '7fc19571-3276-49e3-9ef0-4ccb7cd1d599'

const district = { code: '01101', label: '札幌市中央区', bounds: [141, 43, 142, 44] }

const prefecture = { code: '01', label: '北海道', bounds: [140, 41, 146, 46] }

const respondToGeneration = (
  creationStatus = 201,
  statusResponse = () => Response.json({ id: generationId, status: 'queued' }),
) => {
  const request = vi.fn<typeof fetch>().mockImplementation(async (url, init) => {
    const path = String(url)
    if (path === '/api/generations/' && init?.method === 'POST') {
      return creationStatus === 201
        ? Response.json({ id: generationId, status: 'queued' }, { status: 201 })
        : new Response(null, { status: creationStatus })
    }
    if (path.startsWith('/api/generations/')) return statusResponse()
    if (path.startsWith('/api/templates/')) return Response.json([template])
    if (path.startsWith('/api/prefectures/')) return Response.json([prefecture])
    if (path.startsWith('/api/districts/')) return Response.json([district])

    throw new Error(`Unexpected request: ${path}`)
  })
  vi.stubGlobal('fetch', request)
  return request
}

const selectGenerationInputs = async (wrapper: ReturnType<typeof render>, areaType: string) => {
  await flushPromises()
  await wrapper.get('select').setValue(template.id)
  if (areaType === 'prefecture') {
    await wrapper.get('input[value="prefecture"]').setValue(true)
  }
  const search = wrapper.get('input[role="combobox"]')
  await search.trigger('focus')
  await search.setValue(areaType === 'district' ? '札幌' : '北海道')
  await vi.advanceTimersByTimeAsync(200)
  await flushPromises()
  await wrapper.get('[role="option"]').trigger('click')
}

describe('generation submission', () => {
  afterEach(() => vi.useRealTimers())

  it.each([
    ['district', { district_id: '01101' }],
    ['prefecture', { prefecture_id: '01' }],
  ])(
    'should submit the selected template and %s and keep polling while the tab is hidden',
    async (areaType, area) => {
      vi.useFakeTimers()
      const request = respondToGeneration()
      const wrapper = render()
      await flushPromises()
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)
      await wrapper.get('select').setValue(template.id)
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)
      await selectGenerationInputs(wrapper, areaType)
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(false)
      await wrapper.get('form').trigger('submit')
      await flushPromises()

      const post = request.mock.calls.find(([, init]) => init?.method === 'POST')!
      expect(JSON.parse(post[1]!.body as string)).toEqual({ template_id: template.id, ...area })
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)
      expect(wrapper.get<HTMLSelectElement>('select').element.disabled).toBe(true)
      expect(wrapper.get<HTMLFieldSetElement>('fieldset').element.disabled).toBe(true)
      expect(wrapper.get<HTMLInputElement>('input[role="combobox"]').element.disabled).toBe(true)
      expect(wrapper.get('[role="status"]').text()).toBe('Waiting for generation…')
      await wrapper.setProps({ active: false })
      await vi.advanceTimersByTimeAsync(10_000)
      expect(
        request.mock.calls.some(([url]) => String(url) === `/api/generations/${generationId}/`),
      ).toBe(true)
    },
  )

  it.each([
    [
      'succeeded',
      () => Response.json({ id: generationId, status: 'succeeded' }),
      'Generation complete.',
      'status',
      false,
    ],
    [
      'failed',
      () =>
        Response.json({ id: generationId, status: 'failed', failure_reason: 'Queue unavailable' }),
      'Generation failed. Queue unavailable',
      'alert',
      false,
    ],
    [
      'not found',
      () => new Response(null, { status: 404 }),
      'The generation could not be found.',
      'alert',
      false,
    ],
    [
      'temporarily unavailable',
      () => new Response(null, { status: 503 }),
      'Could not check the status. Retrying automatically…',
      'alert',
      true,
    ],
    [
      'generating',
      () => Response.json({ id: generationId, status: 'generating' }),
      'Generating dataset…',
      'status',
      true,
    ],
  ] as const)(
    'should show feedback and only continue polling for an active generation: %s',
    async (_, response, message, role, busy) => {
      vi.useFakeTimers()
      const request = respondToGeneration(201, response)
      const wrapper = render()
      await selectGenerationInputs(wrapper, 'prefecture')
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      await vi.advanceTimersByTimeAsync(10_000)
      expect(wrapper.get(`[role="${role}"]`).text()).toBe(message)
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(busy)

      const statusRequests = () =>
        request.mock.calls.filter(([url]) => String(url) === `/api/generations/${generationId}/`)

      expect(wrapper.emitted('generationComplete') ?? []).toEqual(
        message === 'Generation complete.' ? [[{ generationId, files: ['管路.csv'] }]] : [],
      )

      const previousCount = statusRequests().length

      await vi.advanceTimersByTimeAsync(30_000)
      expect(statusRequests().length > previousCount).toBe(busy)
      expect(wrapper.emitted('generationComplete') ?? []).toHaveLength(
        message === 'Generation complete.' ? 1 : 0,
      )
    },
  )

  it('should keep the submitted file list when the template is refreshed during generation', async () => {
    vi.useFakeTimers()
    const request = respondToGeneration(201, () =>
      Response.json({ id: generationId, status: 'succeeded' }),
    )
    const wrapper = render()
    await selectGenerationInputs(wrapper, 'prefecture')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    request.mockImplementation(async (url) => {
      if (String(url).startsWith('/api/templates/')) return Response.json([])
      if (String(url).startsWith('/api/prefectures/')) return Response.json([prefecture])
      return Response.json({ id: generationId, status: 'succeeded' })
    })
    await wrapper.setProps({ active: false })
    await wrapper.setProps({ active: true })
    await flushPromises()
    expect(wrapper.get('select').element.value).toBe('')
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.emitted('generationComplete')).toEqual([[{ generationId, files: ['管路.csv'] }]])
  })

  it('should keep the last published result while another generation queues or fails', async () => {
    vi.useFakeTimers()
    const request = respondToGeneration(201, () =>
      Response.json({ id: generationId, status: 'succeeded' }),
    )
    const wrapper = render()
    await selectGenerationInputs(wrapper, 'prefecture')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(10_000)
    const published = [[{ generationId, files: ['管路.csv'] }]]
    expect(wrapper.emitted('generationComplete')).toEqual(published)

    const nextId = '64fa4d36-c9da-418a-9725-f3608c27964d'
    request.mockImplementation(async (_, init) =>
      Response.json({
        id: nextId,
        status: init?.method === 'POST' ? 'queued' : 'failed',
      }),
    )
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="status"]').text()).toBe('Waiting for generation…')
    expect(wrapper.emitted('generationComplete')).toEqual(published)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.get('[role="alert"]').text()).toBe('Generation failed.')
    expect(wrapper.emitted('generationComplete')).toEqual(published)
  })

  it('should allow submitting again after creation fails', async () => {
    vi.useFakeTimers()
    const request = respondToGeneration(503)
    const wrapper = render()
    await selectGenerationInputs(wrapper, 'prefecture')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Could not start generation.')
    expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(false)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(request.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(2)
  })

  it('should require selecting a new area after changing the area type', async () => {
    vi.useFakeTimers()
    respondToGeneration()
    const wrapper = render()
    await selectGenerationInputs(wrapper, 'district')
    await wrapper.get('input[value="prefecture"]').setValue(true)
    expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)
  })
})

describe('generation export controls', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.useRealTimers()
  })

  it('should show export only when a successful generation is displayed', async () => {
    respond()

    const wrapper = render(false)

    expect(wrapper.findAll('button').some((button) => button.text() === 'Export')).toBe(false)
    await wrapper.setProps({ generationResult: { generationId, files: ['roads.csv'] } })
    expect(wrapper.findAll('button').some((button) => button.text() === 'Export')).toBe(true)
  })

  it('should export the displayed generation after a later generation fails', async () => {
    vi.useFakeTimers()
    vi.stubGlobal(
      'URL',
      class extends URL {
        static createObjectURL = vi.fn<() => string>(() => 'blob:export')
        static revokeObjectURL = vi.fn<(url: string) => void>()
      },
    )
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

    const request = respondToGeneration(503)

    const wrapper = render()

    await wrapper.setProps({ generationResult: { generationId, files: ['roads.csv'] } })
    await selectGenerationInputs(wrapper, 'district')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    request.mockImplementation(async () => new Response(new Blob(['zip'])))
    await wrapper
      .findAll('button')
      .find((button) => button.text() === 'Export')!
      .trigger('click')
    await flushPromises()
    expect(request).toHaveBeenLastCalledWith(
      `/api/generations/${generationId}/export/`,
      expect.objectContaining({ method: 'GET' }),
    )
    await vi.advanceTimersByTimeAsync(1000)
  })

  it('should show export progress and an actionable error without changing the displayed generation', async () => {
    respond()

    const wrapper = render(false)

    await wrapper.setProps({ generationResult: { generationId, files: ['roads.csv'] } })

    let resolve!: (response: Response) => void

    const request = vi.fn<typeof fetch>().mockImplementation(
      () =>
        new Promise((accept) => {
          resolve = accept
        }),
    )

    vi.stubGlobal('fetch', request)
    await wrapper
      .findAll('button')
      .find((button) => button.text() === 'Export')!
      .trigger('click')
    await flushPromises()
    expect(wrapper.get('button[aria-busy="true"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[role="status"]').text()).toBe('Exporting…')
    resolve(Response.json({ detail: 'Cannot export roads.csv: shape.' }, { status: 422 }))
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Export failed. Please try again.')
    expect(wrapper.get('[role="alert"]').text()).toContain('roads.csv: shape')
    await wrapper.setProps({
      generationResult: { generationId: 'next-generation', files: ['other.csv'] },
    })
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(
      wrapper
        .findAll('button')
        .find((button) => button.text() === 'Export')!
        .attributes('disabled'),
    ).toBeUndefined()
  })
})
