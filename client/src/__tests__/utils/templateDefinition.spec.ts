import { describe, expect, it } from 'vitest'

import { definition } from '@/__tests__/fixtures/templates'
import { parseTemplateDefinition } from '@/utils/templateDefinition'

const withColumn = (column: unknown) => ({
  files: [{ ...definition.files[0]!, columns: [column] }],
})

describe('template definition validation', () => {
  it.each(['Point', 'LineString', 'MultiLineString', 'Polygon'])(
    'should accept a %s geometry column',
    (type) => {
      const value = withColumn({
        name: 'shape',
        value_type: 'geometry',
        nullable: false,
        rule: { kind: 'geometry', type, encoding: 'wkt', crs: 'EPSG:4326' },
      })

      expect(parseTemplateDefinition(value)).toEqual(value)
    },
  )

  it.each(['null', 'empty'])('should accept a nullable %s column without a rule', (valueType) => {
    const value = withColumn({ name: 'missing', value_type: valueType, nullable: true, rule: null })

    expect(parseTemplateDefinition(value)).toEqual(value)
  })

  it.each([
    { value_type: 'null', nullable: false, rule: null },
    { value_type: 'null', nullable: true, rule: { kind: 'choices', values: [''] } },
    { value_type: 'string', nullable: true, rule: null },
    { value_type: 'empty', nullable: false, rule: null },
    { value_type: 'empty', nullable: true, rule: { kind: 'choices', values: [''] } },
  ])('should reject an inconsistent column definition (%j)', (column) => {
    expect(parseTemplateDefinition(withColumn({ name: 'value', ...column }))).toBeNull()
  })

  it('should accept empty strings as choices for a nullable string column', () => {
    const value = withColumn({
      name: 'empty',
      value_type: 'string',
      nullable: true,
      rule: { kind: 'choices', values: [''] },
    })

    expect(parseTemplateDefinition(value)).toEqual(value)
  })
})
