import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'

import AreaSearch from '@/components/AreaSearch.vue'
import { createTestPlugins } from '@/__tests__/testSetup'

const district = {
  code: '14104',
  label: '神奈川県 横浜市 中区',
  bounds: [139.5, 35.4, 139.7, 35.5],
}

const wrappers: ReturnType<typeof mount>[] = []

const render = (results = [district]) => {
  const wrapper = mount(AreaSearch, {
    props: { mode: 'district', results, loading: false, unavailable: false },
    global: { plugins: createTestPlugins() },
  })

  wrappers.push(wrapper)
  return wrapper
}

afterEach(() => wrappers.splice(0).forEach((wrapper) => wrapper.unmount()))

describe('AreaSearch', () => {
  it('should render the default state', () => {
    // Open area search before entering a query.
    const wrapper = render()

    // Verify that suggestions are closed before the user searches.
    expect(wrapper.get('[role="combobox"]').attributes('aria-expanded')).toBe('false')
    expect(wrapper.get('[role="listbox"]').isVisible()).toBe(false)
  })

  it.each(['keyboard', 'pointer'])(
    'should emit select by %s after IME input is committed',
    async (method) => {
      // Open the search control with a matching suggestion supplied by its caller.
      const wrapper = render()
      const input = wrapper.get('input')

      // Compose a district name using the IME.
      await input.trigger('focus')
      await input.trigger('compositionstart')
      await input.setValue('横浜市')

      // Verify that composition keeps suggestions closed and does not emit search.
      expect(wrapper.get('[role="listbox"]').isVisible()).toBe(false)
      expect(wrapper.emitted('search')).toBeUndefined()

      // Commit the text and choose the resulting suggestion.
      await input.trigger('compositionend')
      if (method === 'keyboard') {
        await input.trigger('keydown', { key: 'ArrowDown' })
        await input.trigger('keydown', { key: 'Enter' })
      } else {
        await wrapper.get('[role="option"]').trigger('click')
      }

      // Verify the search and select payloads and the selected label shown in the field.
      expect(wrapper.emitted('search')).toEqual([['横浜市']])
      expect(wrapper.emitted('select')).toEqual([[district]])
      expect(input.element.value).toBe(district.label)
      expect(input.attributes('aria-expanded')).toBe('false')
    },
  )

  it('should emit clearSelection when the selected label is edited', async () => {
    // Select a district through the search control.
    const wrapper = render()
    await wrapper.get('input').trigger('focus')
    await wrapper.get('input').setValue('横浜市')
    await wrapper.get('[role="option"]').trigger('click')
    const previous = wrapper.emitted('clearSelection')?.length ?? 0

    // Edit the chosen label.
    await wrapper.get('input').setValue('府中市')

    // Verify that the selection is cleared and a new search is emitted.
    expect(wrapper.emitted('clearSelection')).toHaveLength(previous + 1)
    expect(wrapper.emitted('search')?.at(-1)).toEqual(['府中市'])
  })
})
