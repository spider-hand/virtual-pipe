import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import { definition } from '@/__tests__/fixtures/templates'
import { createTestPlugins } from '@/__tests__/testSetup'
import TemplateDefinitionPreview from '@/components/TemplateDefinitionPreview.vue'
import type { TemplateColumn, TemplateRule } from '@/types/templateDefinition'

const render = (value = definition) =>
  mount(TemplateDefinitionPreview, {
    props: { definition: value },
    global: { plugins: createTestPlugins() },
  })

describe('template definition preview', () => {
  it('should render the default state', () => {
    // Show a template containing related files and generation rules.
    const wrapper = render()

    // Verify that files are selectable and only the first file's definition is displayed.
    expect(wrapper.findAll('option').map((option) => option.text())).toEqual([
      '管路.csv',
      '設備.parquet',
    ])
    expect(wrapper.get('select').element.value).toBe('管路.csv')
    expect(wrapper.get('.file').attributes('aria-label')).toBe('管路.csv')
    expect(wrapper.findAll('dt').map((term) => term.text())).toEqual([
      'idPrimary key',
      'material',
      'geometry',
      'center',
    ])
    for (const text of [
      'NULL allowed',
      'NULL not allowed',
      'PVC, 鋼',
      'LineString · WKT · EPSG:4326',
      'Point · HEX_WKB · EPSG:6677',
    ])
      expect(wrapper.text()).toContain(text)
    expect(wrapper.find('input, button').exists()).toBe(false)

    wrapper.unmount()
  })

  it('should display a null column without a generation rule', () => {
    // Show a template with a null-only column.
    const wrapper = render({
      files: [
        {
          ...definition.files[0]!,
          columns: [{ name: 'missing', value_type: 'null', nullable: true, rule: null }],
        },
      ],
    })

    // Verify that the null type and constant null generation are described.
    expect(wrapper.get('.value-type').text()).toBe('Null')
    expect(wrapper.text()).toContain('Always NULL')
    expect(wrapper.text()).toContain('NULL allowed')

    wrapper.unmount()
  })

  it('should display an empty column without a generation rule', () => {
    // Show a template with an empty-string column.
    const wrapper = render({
      files: [
        {
          ...definition.files[0]!,
          columns: [{ name: 'reserved_note', value_type: 'empty', nullable: true, rule: null }],
        },
      ],
    })

    // Verify that the empty type and constant empty-string generation are described.
    expect(wrapper.get('.value-type').text()).toBe('Empty string')
    expect(wrapper.text()).toContain('Always an empty string')

    wrapper.unmount()
  })

  it('should display only the selected file definition', async () => {
    // Show a template with two related files.
    const wrapper = render()

    // Select the second file.
    await wrapper.get('select').setValue('設備.parquet')

    // Verify that the selected file replaces the previous definition.
    expect(wrapper.get('.file').attributes('aria-label')).toBe('設備.parquet')
    expect(wrapper.findAll('dt').map((term) => term.text())).toEqual(['pipe_id'])
    expect(wrapper.get('.file').text()).toContain('Foreign key: 管路.csv → id')
    expect(wrapper.get('.file').text()).not.toContain('LineString')

    wrapper.unmount()
  })

  it('should select the first file when the template definition changes', async () => {
    // Show a template with its second file selected.
    const wrapper = render()
    await wrapper.get('select').setValue('設備.parquet')

    // Replace the definition while keeping both filenames available.
    await wrapper.setProps({ definition: { files: [...definition.files] } })

    // Verify that the replacement definition starts at the first file.
    expect(wrapper.get('select').element.value).toBe('管路.csv')
    expect(wrapper.get('.file').attributes('aria-label')).toBe('管路.csv')

    wrapper.unmount()
  })

  it('should display the only file without requiring a selection', () => {
    // Show a template containing a single file.
    const wrapper = render({ files: [definition.files[1]!] })

    // Verify that its definition is immediately available.
    expect(wrapper.findAll('option')).toHaveLength(1)
    expect(wrapper.get('select').element.value).toBe('設備.parquet')
    expect(wrapper.findAll('dt').map((term) => term.text())).toEqual(['pipe_id'])

    wrapper.unmount()
  })

  it('should disable file selection when the definition has no files', () => {
    // Show an empty definition.
    const wrapper = render({ files: [] })

    // Verify that no stale file definition or selectable option is shown.
    expect(wrapper.get('select').attributes('disabled')).toBeDefined()
    expect(wrapper.findAll('option')).toHaveLength(0)
    expect(wrapper.find('.file').exists()).toBe(false)

    wrapper.unmount()
  })

  it.each<[TemplateRule, string]>([
    [{ kind: 'integer_range', min: '1', max: '10' }, '1 to 10'],
    [
      { kind: 'decimal_range', min: '1.20', max: '2.00', scale: 2 },
      '1.20 to 2.00 · Decimal places: 2',
    ],
    [{ kind: 'date_range', min: '2020-01-01', max: '2021-01-01' }, '2020-01-01 to 2021-01-01'],
    [
      {
        kind: 'timestamp_range',
        min: '2020-01-01T00:00:00+09:00',
        max: '2021-01-01T00:00:00+09:00',
        timezone: 'Asia/Tokyo',
      },
      'Timezone: Asia/Tokyo',
    ],
    [
      { kind: 'geometry', type: 'MultiLineString', encoding: 'wkt', crs: 'EPSG:4326' },
      'MultiLineString · WKT · EPSG:4326',
    ],
    [{ kind: 'sequence' }, 'Sequential'],
    [{ kind: 'uuid' }, 'UUID'],
    [{ kind: 'boolean' }, 'True / false'],
    [{ kind: 'faker', provider: 'address', locale: 'ja_JP' }, 'Generated address · ja_JP'],
    [
      { kind: 'geometry', type: 'Polygon', encoding: 'geojson', crs: 'EPSG:4326' },
      'Polygon · GEOJSON · EPSG:4326',
    ],
  ])('should describe the %j generation rule', (rule, expected) => {
    // Prepare a template column with the generation rule being previewed.
    const valueTypes: Record<TemplateRule['kind'], TemplateColumn['value_type']> = {
      choices: 'string',
      integer_range: 'integer',
      decimal_range: 'decimal',
      date_range: 'date',
      timestamp_range: 'timestamp',
      sequence: 'string',
      uuid: 'string',
      boolean: 'boolean',
      faker: 'string',
      foreign_key: 'string',
      geometry: 'geometry',
    }

    // Show the template definition preview.
    const wrapper = render({
      files: [
        {
          ...definition.files[0]!,
          primary_key: null,
          columns: [{ name: 'value', value_type: valueTypes[rule.kind], nullable: false, rule }],
        },
      ],
    })

    // Verify that the column rule is described in the preview.
    expect(wrapper.text()).toContain(expected)

    wrapper.unmount()
  })

  it('should label timestamps without a timezone explicitly', () => {
    // Show the template definition preview.
    const wrapper = render({
      files: [
        {
          ...definition.files[0]!,
          columns: [
            {
              name: 'created',
              value_type: 'timestamp',
              nullable: false,
              rule: {
                kind: 'timestamp_range',
                min: '2020-01-01T00:00:00',
                max: '2021-01-01T00:00:00',
                timezone: null,
              },
            },
          ],
        },
      ],
    })

    // Verify that the preview explicitly labels the missing timezone.
    expect(wrapper.text()).toContain('Timezone: None (naive)')

    wrapper.unmount()
  })
})
