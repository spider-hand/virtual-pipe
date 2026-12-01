import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import DatasetSelector from '@/components/DatasetSelector.vue'
import { createTestPlugins } from '@/__tests__/testSetup'

const generation = {
  id: 'first',
  name: 'Same name',
  createdAt: new Date(),
  districtId: '13101',
  prefectureId: '',
  area: null,
  files: ['pipes.csv'],
}

const render = (props = {}) =>
  mount(DatasetSelector, {
    props: { generations: [], fetching: false, error: false, disabled: false, ...props },
    global: { plugins: createTestPlugins() },
  })

describe('DatasetSelector', () => {
  it('should render the default state', () => {
    // Render the dataset card without saved datasets.
    const wrapper = render()

    // Verify that selection is disabled and the empty state is explained.
    expect(wrapper.get('select').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[role="status"]').text()).toBe('No generated datasets yet.')
    wrapper.unmount()
  })

  it('should emit select with the chosen dataset even when display names match', async () => {
    // Render different datasets with matching names.
    const wrapper = render({ generations: [generation, { ...generation, id: 'second' }] })

    // Choose the second dataset.
    await wrapper.get('select').setValue('second')

    // Verify that select identifies the dataset independently of its name.
    expect(wrapper.emitted('select')).toEqual([
      [{ generationId: 'second', name: 'Same name', area: null, files: ['pipes.csv'] }],
    ])
    wrapper.unmount()
  })

  it.each([{ fetching: true }, { error: true }, { disabled: true }])(
    'should prevent selection while unavailable with %o',
    (state) => {
      // Render saved datasets while the card is busy or unavailable.
      const wrapper = render({ generations: [generation], ...state })

      // Verify that the dataset cannot be changed.
      expect(wrapper.get('select').attributes('disabled')).toBeDefined()
      wrapper.unmount()
    },
  )

  it('should emit retry when the dataset list is unavailable', async () => {
    // Render the dataset card after a list request failure.
    const wrapper = render({ error: true })

    // Retry the failed request.
    await wrapper.get('button').trigger('click')

    // Verify that retry is emitted and the failure is explained.
    expect(wrapper.emitted('retry')).toEqual([[]])
    expect(wrapper.get('[role="alert"]').text()).toContain('Could not load datasets.')
    wrapper.unmount()
  })
  it('should explain a missing dataset area while keeping selection available', () => {
    // Render a selected dataset whose area metadata is unavailable.
    const wrapper = render({
      generations: [generation],
      generationResult: {
        generationId: generation.id,
        name: generation.name,
        area: null,
        files: generation.files,
      },
    })

    // Verify that the card explains the missing area and keeps the dataset selectable.
    expect(wrapper.get('[role="status"]').text()).toContain('Area information is unavailable')
    expect(wrapper.get('select').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })
})
