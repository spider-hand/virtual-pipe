import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick, ref, shallowRef } from 'vue'

import { createTestPlugins } from '@/__tests__/testSetup'
import { template } from '@/__tests__/fixtures/templates'
import GenerationForm from '@/components/GenerationForm.vue'
import DistrictSearch from '@/components/DistrictSearch.vue'
import AreaSearch from '@/components/AreaSearch.vue'
import type { GenerationCreate, GenerationStatus } from '@/services'
import type { TemplateDefinition } from '@/types/templateDefinition'

const mocks = vi.hoisted(() => ({
  useGenerationsQuery: vi.fn<() => ReturnType<typeof createGenerationQuery>>(),
  useTemplatesQuery: vi.fn<() => ReturnType<typeof createTemplateQuery>>(),
  usePrefecturesQuery: vi.fn<() => ReturnType<typeof createPrefectureQuery>>(),
}))

vi.mock('@/composables/useGenerationsQuery', () => ({
  useGenerationsQuery: mocks.useGenerationsQuery,
}))
vi.mock('@/composables/useTemplatesQuery', () => ({ useTemplatesQuery: mocks.useTemplatesQuery }))
vi.mock('@/composables/usePrefecturesQuery', () => ({
  usePrefecturesQuery: mocks.usePrefecturesQuery,
}))

const district = { code: '01101', label: '札幌市中央区', bounds: [141, 43, 142, 44] }

const prefecture = { code: '01', label: '北海道', labelEn: 'Hokkaido', bounds: [140, 41, 146, 46] }

const createGenerationQuery = () => ({
  generation: shallowRef<GenerationStatus>(),
  generationStatus: ref('idle'),
  generationFailureReason: ref(''),
  isGenerationBusy: ref(false),
  isGenerationError: ref(false),
  createGeneration: vi.fn<(input: GenerationCreate) => void>(),
})

const createTemplateQuery = () => ({
  templates: shallowRef<
    Array<Omit<typeof template, 'definition'> & { definition: TemplateDefinition | null }>
  >([template]),
  isTemplatesFetching: ref(false),
  isTemplatesError: ref(false),
  loadTemplates: vi.fn<() => void>(),
})

const createPrefectureQuery = () => ({
  prefectures: ref([prefecture]),
  isPrefecturesFetching: ref(false),
  isPrefecturesError: ref(false),
})

let generationQuery: ReturnType<typeof createGenerationQuery>

let templateQuery: ReturnType<typeof createTemplateQuery>

const wrappers: ReturnType<typeof mount>[] = []

const render = () => {
  const wrapper = mount(GenerationForm, {
    props: { active: true },
    global: {
      plugins: createTestPlugins(),
      stubs: { DistrictSearch: true, AreaSearch: true, TemplateDefinitionPreview: true },
    },
  })

  wrappers.push(wrapper)
  return wrapper
}

const enterInputs = async (wrapper: ReturnType<typeof render>, areaType = 'district') => {
  // Enter valid generation inputs and receive the selected area from its search control.
  await wrapper.get('input.text-input').setValue('生成データ')
  await wrapper.get('select').setValue(template.id)
  if (areaType === 'prefecture') {
    await wrapper.get('input[value="prefecture"]').setValue(true)
    wrapper.getComponent(AreaSearch).vm.$emit('select', prefecture)
  } else {
    wrapper.getComponent(DistrictSearch).vm.$emit('select', district)
  }
  await nextTick()
}

beforeEach(() => {
  generationQuery = createGenerationQuery()
  templateQuery = createTemplateQuery()
  mocks.useGenerationsQuery.mockReturnValue(generationQuery)
  mocks.useTemplatesQuery.mockReturnValue(templateQuery)
  mocks.usePrefecturesQuery.mockReturnValue(createPrefectureQuery())
})

afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  vi.clearAllMocks()
})

describe('GenerationForm', () => {
  it('should render the default state', () => {
    // Open generation tools before entering inputs.
    const wrapper = render()

    // Verify that generation is unavailable and no validation or progress feedback is shown.
    expect(wrapper.get('input.text-input').element.value).toBe('')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
  })

  it('should preserve entered inputs across tab visits and clear a removed template', async () => {
    // Open generation tools and enter a valid draft.
    const wrapper = render()
    await enterInputs(wrapper)

    // Leave generation tools and return.
    await wrapper.setProps({ active: false })
    await wrapper.setProps({ active: true })

    // Verify that returning preserves the draft and keeps generation available.
    expect(wrapper.get('input.text-input').element.value).toBe('生成データ')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()

    // Remove the selected template from the available list.
    templateQuery.templates.value = []
    await nextTick()

    // Verify that generation now requires a new template selection.
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
  })

  it('should show template loading feedback', () => {
    // Open the form while its template query is fetching.
    templateQuery.isTemplatesFetching.value = true
    const wrapper = render()

    // Verify the form's own loading feedback.
    expect(wrapper.get('[role="status"]').text()).toBe('Loading templates…')
  })

  it('should offer retry after template retrieval fails', async () => {
    // Open the form after template retrieval failed.
    templateQuery.isTemplatesError.value = true
    const wrapper = render()

    // Request another template retrieval attempt.
    await wrapper.get('button[type="button"]').trigger('click')

    // Verify that the form explains the failure and delegates retry.
    expect(wrapper.get('[role="alert"]').text()).toContain('Could not load templates.')
    expect(templateQuery.loadTemplates).toHaveBeenCalledOnce()
  })

  it('should explain an unavailable template definition', async () => {
    // Open generation tools with an unparseable template represented by the query as null.
    templateQuery.templates.value = [{ ...template, definition: null }]
    const wrapper = render()

    // Select the template.
    await wrapper.get('select').setValue(template.id)

    // Verify that the form explains why generation is unavailable.
    expect(wrapper.get('[role="alert"]').text()).toContain('missing or invalid definition')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
  })

  it.each(['district', 'prefecture'])(
    'should submit valid inputs for the selected %s',
    async (areaType) => {
      // Open the form and enter a valid draft.
      const wrapper = render()
      await enterInputs(wrapper, areaType)

      // Verify that valid inputs allow generation.
      expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()

      // Submit the draft.
      await wrapper.get('form').trigger('submit')

      // Verify that the selected resource IDs and name are submitted.
      expect(generationQuery.createGeneration).toHaveBeenCalledExactlyOnceWith({
        name: '生成データ',
        templateId: template.id,
        ...(areaType === 'district'
          ? { districtId: district.code }
          : { prefectureId: prefecture.code }),
      })
    },
  )

  it('should emit generationComplete once with the submitted area and spatial files', async () => {
    // Submit a dataset using the current template definition.
    const wrapper = render()
    await enterInputs(wrapper)
    await wrapper.get('form').trigger('submit')

    // Remove the template while the query reports successful completion in a hidden tab.
    await wrapper.setProps({ active: false })
    templateQuery.templates.value = []
    generationQuery.generation.value = { id: 'first', status: 'succeeded' }
    await nextTick()

    // Verify that generationComplete uses the submitted snapshot rather than the refreshed template list.
    expect(wrapper.emitted('generationComplete')).toEqual([
      [{ generationId: 'first', name: '生成データ', area: district, files: ['管路.csv'] }],
    ])

    // Receive the same completed generation again.
    generationQuery.generation.value = { id: 'first', status: 'succeeded' }
    await nextTick()

    // Verify that completion is not published twice.
    expect(wrapper.emitted('generationComplete')).toHaveLength(1)
  })

  it.each(['queued', 'failed'] as const)(
    'should not emit generationComplete for a %s result',
    async (status) => {
      // Submit a dataset with valid inputs.
      const wrapper = render()
      await enterInputs(wrapper)
      await wrapper.get('form').trigger('submit')

      // Receive an unfinished or failed generation from the query.
      generationQuery.generation.value = { id: 'first', status }
      await nextTick()

      // Verify that no successful replacement is emitted.
      expect(wrapper.emitted('generationComplete')).toBeUndefined()
    },
  )

  it.each([
    ['queued', false, 'Waiting for generation…'],
    ['generating', false, 'Generating dataset…'],
    ['succeeded', false, 'Generation complete.'],
    ['failed', true, 'Generation failed. Queue unavailable'],
    ['notFound', true, 'The generation could not be found.'],
    ['statusUnavailable', true, 'Could not check the status. Retrying automatically…'],
  ] as const)('should show %s feedback from the generation state', (status, error, message) => {
    // Open the form with generation state supplied by its query.
    generationQuery.generationStatus.value = status
    generationQuery.isGenerationError.value = error
    generationQuery.generationFailureReason.value = 'Queue unavailable'
    const wrapper = render()

    // Verify the form's progress or failure feedback.
    expect(wrapper.get(`[role="${error ? 'alert' : 'status'}"]`).text()).toBe(message)
  })

  it('should prevent generation while existing work is busy', async () => {
    // Enter a valid draft before existing work becomes busy.
    const wrapper = render()
    await enterInputs(wrapper)
    generationQuery.isGenerationBusy.value = true
    await nextTick()

    // Attempt another submission while generation is busy.
    await wrapper.get('form').trigger('submit')

    // Verify that the form blocks submission and disables its own input controls.
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('input.text-input').attributes('disabled')).toBeDefined()
    expect(wrapper.get('fieldset').attributes('disabled')).toBeDefined()
    expect(generationQuery.createGeneration).not.toHaveBeenCalled()
  })

  it.each(['', '   ', 'a/b', 'name.', 'CON', 'a'.repeat(101), 'あ'.repeat(81)])(
    'should reject an invalid dataset name: %j',
    async (name) => {
      // Enter otherwise valid generation inputs.
      const wrapper = render()
      await enterInputs(wrapper)

      // Enter an invalid name and leave the field.
      await wrapper.get('input.text-input').setValue(name)
      await wrapper.get('input.text-input').trigger('blur')

      // Verify that the field explains its error and generation is unavailable.
      expect(wrapper.get('[role="alert"]').text()).not.toBe('')
      expect(wrapper.get('input.text-input').attributes('aria-invalid')).toBe('true')
      expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    },
  )

  it('should emit areaChange for selection and clear it when the area type changes', async () => {
    // Enter generation inputs with a selected district.
    const wrapper = render()
    await enterInputs(wrapper)

    // Change the area type to prefecture.
    await wrapper.get('input[value="prefecture"]').setValue(true)

    // Verify that areaChange reports the district and then clears it, requiring another selection.
    expect(wrapper.emitted('areaChange')).toEqual([[district], [null]])
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
  })

  it('should emit areaChange when a selected district is cleared', async () => {
    // Enter a valid draft with a selected district.
    const wrapper = render()
    await enterInputs(wrapper)

    // Receive a cleared selection from district search.
    wrapper.getComponent(DistrictSearch).vm.$emit('clearSelection')
    await nextTick()

    // Verify that areaChange clears the area and prevents generation.
    expect(wrapper.emitted('areaChange')?.at(-1)).toEqual([null])
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
  })
})
