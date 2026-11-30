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

    // Verify that filenames, columns, and generation rules are readable without editing controls.
    expect(wrapper.findAll('h3').map((heading) => heading.text())).toEqual([
      '管路.csv',
      '設備.parquet',
    ])
    expect(wrapper.findAll('dt').map((term) => term.text())).toEqual([
      'idPrimary key',
      'material',
      'geometry',
      'center',
      'pipe_id',
    ])
    for (const text of [
      'NULL allowed',
      'NULL not allowed',
      'PVC, 鋼',
      'LineString · WKT · EPSG:4326',
      'Point · HEX_WKB · EPSG:6677',
      'Foreign key: 管路.csv → id',
    ])
      expect(wrapper.text()).toContain(text)
    expect(wrapper.find('input, select, button').exists()).toBe(false)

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
