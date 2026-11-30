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
  it('should render the default state', () => {
    // Open the form before the generation tab is active.
    respond()

    const wrapper = render(false)

    // Verify that no template is selected, no progress is shown, and generation is unavailable.
    expect(wrapper.get('select').element.value).toBe('')
    expect(wrapper.find('section').exists()).toBe(false)
    expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
  })

  it('should offer available templates when entering the generation tab', async () => {
    // Open the form before visiting the generation tab.
    respond()

    const wrapper = render(false)

    // Enter the generation tab and wait for its templates.
    await wrapper.setProps({ active: true })
    await flushPromises()

    // Verify that templates are selectable and loading feedback has cleared.
    expect(wrapper.get('select').text()).toContain(template.name)
    expect(wrapper.get('select').element.disabled).toBe(false)
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
  })

  it('should display the selected template and replace it when another is selected', async () => {
    // Prepare two templates with different files and columns.
    const other = {
      ...template,
      id: 'other',
      name: 'Other',
      definition: {
        files: [{ ...template.definition.files[1], filename: 'other.csv', format: 'csv' }],
      },
    }

    respond([template, other])

    // Open generation tools, wait for templates, and select the first template.
    const wrapper = render()
    await flushPromises()
    await wrapper.get('select').setValue(template.id)

    // Verify that the selected template files are displayed.
    expect(wrapper.text()).toContain('管路.csv')

    // Select the other template.
    await wrapper.get('select').setValue(other.id)

    // Verify that the preview shows the new file and removes the previous columns.
    expect(wrapper.text()).toContain('other.csv')
    expect(wrapper.text()).not.toContain('material')
  })

  it('should preserve the selection on revisiting and clear it when the template disappears', async () => {
    // Open generation tools and select an available template.
    const request = respond()

    const wrapper = render()
    await flushPromises()
    await wrapper.get('select').setValue(template.id)

    // Leave the generation tab and return to refresh its templates.
    await wrapper.setProps({ active: false })
    await wrapper.setProps({ active: true })
    await flushPromises()

    // Verify that the template stays selected after returning.
    expect(wrapper.get('select').element.value).toBe(template.id)

    // Remove the selected template on the server, then revisit the generation tab.
    request.mockImplementation(async () => Response.json([]))
    await wrapper.setProps({ active: false })
    await wrapper.setProps({ active: true })
    await flushPromises()

    // Verify that the missing template is deselected and its preview disappears.
    expect(wrapper.get('select').element.value).toBe('')
    expect(wrapper.find('section').exists()).toBe(false)
  })

  it('should show loading until the templates arrive', async () => {
    // Open generation tools while its template list is still loading.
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

    // Verify that loading feedback is visible and template selection is unavailable.
    expect(wrapper.text()).toContain('Loading templates…')
    expect(wrapper.get('select').element.disabled).toBe(true)

    // Let the available templates arrive.
    finish(Response.json([template]))
    await flushPromises()

    // Verify that template selection becomes available.
    expect(wrapper.get('select').element.disabled).toBe(false)
  })

  it('should disable template selection without a status message when no templates are ready', async () => {
    // Open generation tools when no templates are ready.
    respond([])
    const wrapper = render()
    await flushPromises()

    // Verify that selection is unavailable and no loading message remains.
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
    expect(wrapper.get('select').element.disabled).toBe(true)
  })

  it('should recover from a failed list request when retried', async () => {
    // Open generation tools when the template list cannot be loaded.
    const request = respond()
    request.mockImplementation(async (url) =>
      String(url).includes('templates') ? new Response(null, { status: 503 }) : Response.json([]),
    )
    const wrapper = render()
    await flushPromises()

    // Verify that the template loading failure is explained.
    expect(wrapper.get('[role="alert"]').text()).toContain('Could not load templates.')

    // Make templates available again, then retry from the error message.
    request.mockImplementation(async (url) =>
      Response.json(String(url).includes('templates') ? [template] : []),
    )
    await wrapper.get('button').trigger('click')
    await flushPromises()

    // Verify that the error is cleared and the template becomes selectable.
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
      // Open generation tools and select a template with a missing or invalid definition.
      respond([{ ...template, definition }])

      const wrapper = render()
      await flushPromises()
      await wrapper.get('select').setValue(template.id)

      // Verify that the definition problem is explained while area selection remains available.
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
  // Enter the dataset name and choose its template.
  await flushPromises()
  await wrapper.get('input.text-input').setValue('生成データ')
  await wrapper.get('select').setValue(template.id)

  // Choose the area type and select a matching search suggestion.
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
    'should submit the selected template and %s and show completion after returning to the tab',
    async (areaType, area) => {
      // Open generation tools with a dataset that will finish while the tab is hidden.
      vi.useFakeTimers()
      const request = respondToGeneration(201, () =>
        Response.json({ id: generationId, status: 'succeeded' }),
      )

      const wrapper = render()
      await flushPromises()

      // Verify that generation is unavailable without the required inputs.
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)

      // Choose a template without selecting an area or entering a name.
      await wrapper.get('select').setValue(template.id)

      // Verify that choosing only a template is insufficient.
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)

      // Enter the dataset name and select the generation area.
      await selectGenerationInputs(wrapper, areaType)

      // Verify that the completed inputs allow generation.
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(false)

      // Submit the dataset and wait for its initial progress.
      await wrapper.get('form').trigger('submit')
      await flushPromises()

      // Verify that the submitted dataset uses the entered name, template, and selected area.
      const post = request.mock.calls.find(([, init]) => init?.method === 'POST')!
      expect(JSON.parse(post[1]!.body as string)).toEqual({
        name: '生成データ',
        template_id: template.id,
        ...area,
      })

      // Verify that generation progress locks further submissions and editing.
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)
      expect(wrapper.get<HTMLSelectElement>('select').element.disabled).toBe(true)
      expect(wrapper.get<HTMLFieldSetElement>('fieldset').element.disabled).toBe(true)
      expect(wrapper.get<HTMLInputElement>('input[role="combobox"]').element.disabled).toBe(true)
      expect(wrapper.get('[role="status"]').text()).toBe('Waiting for generation…')

      // Leave the generation tab and wait for work to finish while it is hidden.
      await wrapper.setProps({ active: false })
      await vi.advanceTimersByTimeAsync(10_000)

      // Verify that generationComplete is emitted before returning to the tab.
      expect(wrapper.emitted('generationComplete')).toHaveLength(1)

      // Return to the generation tab.
      await wrapper.setProps({ active: true })
      await flushPromises()

      // Verify that generation finished while away and the form is available again.
      expect(wrapper.get('[role="status"]').text()).toBe('Generation complete.')
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(false)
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
    'should show %s feedback and update only an unfinished generation',
    async (_, response, message, role, busy) => {
      // Open generation tools with the prepared generation outcome.
      vi.useFakeTimers()
      const request = respondToGeneration(201, response)
      const wrapper = render()

      // Fill in the required inputs, submit, and wait for a progress update.
      await selectGenerationInputs(wrapper, 'prefecture')
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      await vi.advanceTimersByTimeAsync(10_000)

      // Verify the feedback, submission availability, and generationComplete payload for this outcome.
      expect(wrapper.get(`[role="${role}"]`).text()).toBe(message)
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(busy)
      expect(wrapper.emitted('generationComplete') ?? []).toEqual(
        message === 'Generation complete.'
          ? [[{ generationId, name: '生成データ', area: prefecture, files: ['管路.csv'] }]]
          : [],
      )

      // Let the server finish any generation that is still running or retrying.
      request.mockImplementation(async () =>
        Response.json({ id: generationId, status: 'succeeded' }),
      )
      await vi.advanceTimersByTimeAsync(30_000)

      // Verify that unfinished work completes and emits generationComplete once, while terminal results stay unchanged.
      expect(wrapper.get(`[role="${busy ? 'status' : role}"]`).text()).toBe(
        busy ? 'Generation complete.' : message,
      )
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(false)
      expect(wrapper.emitted('generationComplete') ?? []).toEqual(
        busy || message === 'Generation complete.'
          ? [[{ generationId, name: '生成データ', area: prefecture, files: ['管路.csv'] }]]
          : [],
      )
    },
  )

  it('should keep the submitted file list when the template is refreshed during generation', async () => {
    // Open generation tools and submit a dataset using the available template.
    vi.useFakeTimers()
    const request = respondToGeneration(201, () =>
      Response.json({ id: generationId, status: 'succeeded' }),
    )
    const wrapper = render()
    await selectGenerationInputs(wrapper, 'prefecture')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    // Remove the template on the server and revisit the generation tab while work is running.
    request.mockImplementation(async (url) => {
      if (String(url).startsWith('/api/templates/')) return Response.json([])
      if (String(url).startsWith('/api/prefectures/')) return Response.json([prefecture])
      return Response.json({ id: generationId, status: 'succeeded' })
    })
    await wrapper.setProps({ active: false })
    await wrapper.setProps({ active: true })
    await flushPromises()

    // Verify that the removed template is no longer selected.
    expect(wrapper.get('select').element.value).toBe('')

    // Wait for generation to finish.
    await vi.advanceTimersByTimeAsync(10_000)

    // Verify that generationComplete is emitted with the files from the submitted template.
    expect(wrapper.emitted('generationComplete')).toEqual([
      [{ generationId, name: '生成データ', area: prefecture, files: ['管路.csv'] }],
    ])
  })

  it('should keep the last published result while another generation queues or fails', async () => {
    // Submit a dataset and wait for generation to finish.
    vi.useFakeTimers()
    const request = respondToGeneration(201, () =>
      Response.json({ id: generationId, status: 'succeeded' }),
    )
    const wrapper = render()
    await selectGenerationInputs(wrapper, 'prefecture')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(10_000)

    // Verify that generationComplete is emitted with the first successful dataset.
    const published = [
      [{ generationId, name: '生成データ', area: prefecture, files: ['管路.csv'] }],
    ]
    expect(wrapper.emitted('generationComplete')).toEqual(published)

    // Submit another generation that queues and then fails.
    const nextId = '64fa4d36-c9da-418a-9725-f3608c27964d'
    request.mockImplementation(async (_, init) =>
      Response.json({
        id: nextId,
        status: init?.method === 'POST' ? 'queued' : 'failed',
      }),
    )
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    // Verify that progress is shown without emitting a replacement generationComplete result.
    expect(wrapper.get('[role="status"]').text()).toBe('Waiting for generation…')
    expect(wrapper.emitted('generationComplete')).toEqual(published)

    // Wait for the new generation to fail.
    await vi.advanceTimersByTimeAsync(10_000)

    // Verify that failure is explained without replacing the last successful dataset.
    expect(wrapper.get('[role="alert"]').text()).toBe('Generation failed.')
    expect(wrapper.emitted('generationComplete')).toEqual(published)
  })

  it('should allow submitting again after creation fails', async () => {
    // Open generation tools and submit while the server is unavailable.
    vi.useFakeTimers()
    const request = respondToGeneration(503)
    const wrapper = render()
    await selectGenerationInputs(wrapper, 'prefecture')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    // Verify that the creation error is explained and retry is available.
    expect(wrapper.get('[role="alert"]').text()).toContain('Could not start generation.')
    expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(false)

    // Retry after the server becomes available.
    request.mockResolvedValueOnce(
      Response.json({ id: generationId, status: 'queued' }, { status: 201 }),
    )
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    // Verify that the error is replaced by progress and another submission is blocked.
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('[role="status"]').text()).toBe('Waiting for generation…')
    expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)
  })

  it.each(['', '   ', 'a/b', 'name.', 'CON', 'a'.repeat(101), 'あ'.repeat(81)])(
    'should prevent generation and explain an invalid dataset name: %j',
    async (name) => {
      // Open generation tools and fill in valid generation inputs.
      vi.useFakeTimers()
      respondToGeneration()
      const wrapper = render()
      await selectGenerationInputs(wrapper, 'prefecture')

      // Replace the dataset name with the invalid value and leave the field.
      await wrapper.get('input.text-input').setValue(name)
      await wrapper.get('input.text-input').trigger('blur')

      // Verify that generation is unavailable and the name field is marked invalid with an explanation.
      expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)
      expect(wrapper.get('[role="alert"]').text()).not.toBe('')
      expect(wrapper.get('input.text-input').attributes('aria-invalid')).toBe('true')
    },
  )

  it('should require selecting a new area after changing the area type', async () => {
    // Open generation tools and select a district for generation.
    vi.useFakeTimers()
    respondToGeneration()
    const wrapper = render()
    await selectGenerationInputs(wrapper, 'district')

    // Switch from district generation to prefecture generation.
    await wrapper.get('input[value="prefecture"]').setValue(true)

    // Verify that generation requires a new area selection.
    expect(wrapper.get<HTMLButtonElement>('button[type="submit"]').element.disabled).toBe(true)
  })
})
