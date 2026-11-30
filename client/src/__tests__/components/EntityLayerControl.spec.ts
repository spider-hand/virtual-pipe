import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import EntityLayerControl from '@/components/EntityLayerControl.vue'
import { createTestPlugins } from '@/__tests__/testSetup'

const layers = [
  { file: '管路.csv', color: '#5F4690', visible: true },
  { file: '設備.parquet', color: '#1D6996', visible: true },
]

const render = () =>
  mount(EntityLayerControl, {
    props: { modelValue: layers },
    global: { plugins: createTestPlugins() },
  })

describe('entity visibility controls', () => {
  it('should render the default state', () => {
    // Show visibility controls for two generated files.
    const wrapper = render()

    // Verify that both filenames are displayed and both files start checked.
    expect(wrapper.get('h2').text()).toBe('Generated entities')
    expect(wrapper.findAll('label').map((label) => label.text())).toEqual(
      layers.map(({ file }) => file),
    )
    expect(wrapper.findAll<HTMLInputElement>('input').every(({ element }) => element.checked)).toBe(
      true,
    )

    wrapper.unmount()
  })

  it('should toggle a file without changing colors or other files', async () => {
    // Show visibility controls for two generated files.
    const wrapper = render()

    // Uncheck the first file.
    await wrapper.get('input').setValue(false)

    // Verify that update:modelValue is emitted with only the first file hidden.
    const updated = [{ ...layers[0], visible: false }, layers[1]]
    expect(wrapper.emitted('update:modelValue')).toEqual([[updated]])

    // Apply the updated visibility and check the first file again.
    await wrapper.setProps({ modelValue: updated })
    await wrapper.get('input').setValue(true)

    // Verify that update:modelValue is emitted with both files visible again.
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual([layers])

    wrapper.unmount()
  })
})
