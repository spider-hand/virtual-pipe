import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import GenerationPreview from '@/components/GenerationPreview.vue'
import { createTestPlugins } from '@/__tests__/testSetup'

const files = ['pipes.csv', 'details.csv'].map((filename) => ({
  filename,
  columns: [{ name: 'id', valueType: 'string' }],
  rows: [],
}))

describe('GenerationPreview', () => {
  it('should render the default state', () => {
    // Render an output file that contains no records.
    const wrapper = mount(GenerationPreview, {
      props: { preview: { files } },
      global: { plugins: createTestPlugins() },
    })

    // Verify that the first file retains its column header and explains the empty sample.
    expect(wrapper.get('select').element.value).toBe('pipes.csv')
    expect(wrapper.get('thead').text()).toBe('id')
    expect(wrapper.get('[role="status"]').text()).toBe('This file has no records.')
    wrapper.unmount()
  })
  it('should show the selected output file and allow inspection of complete values', async () => {
    // Render two files with values that need distinct display representations.
    const wrapper = mount(GenerationPreview, {
      props: {
        preview: {
          files: [
            {
              filename: 'pipes.csv',
              columns: [{ name: 'id', valueType: 'string' }],
              rows: [['001']],
            },
            {
              filename: 'details.csv',
              columns: [{ name: 'note', valueType: 'string' }],
              rows: [[null], [''], ['Long '.repeat(100)]],
            },
          ],
        },
      },
      global: { plugins: createTestPlugins() },
    })

    // Select the related output file and inspect its long value.
    await wrapper.get('select').setValue('details.csv')
    await wrapper.findAll('.cell')[2]!.trigger('click')

    // Verify that the selected table distinguishes NULL and empty text and shows the complete selected value.
    expect(wrapper.get('table').attributes('aria-label')).toBe('details.csv')
    expect(wrapper.get('thead').text()).toBe('note')
    expect(wrapper.findAll('.cell').map((cell) => cell.text())).toEqual([
      'NULL',
      'Empty string',
      'Long '.repeat(100).trim(),
    ])
    expect(wrapper.get('pre').text()).toBe('Long '.repeat(100).trim())

    // Return to the first output file.
    await wrapper.get('select').setValue('pipes.csv')

    // Verify that the first file is restored and the other file's cell detail is cleared.
    expect(wrapper.get('tbody').text()).toContain('001')
    expect(wrapper.find('pre').exists()).toBe(false)
    wrapper.unmount()
  })
})
