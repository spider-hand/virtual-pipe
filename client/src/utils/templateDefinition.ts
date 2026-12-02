import type {
  TemplateColumn,
  TemplateDefinition,
  TemplateFile,
  TemplateRule,
} from '@/types/templateDefinition'

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

const isOneOf = (value: unknown, choices: string[]): value is string =>
  typeof value === 'string' && choices.includes(value)

const isNullableString = (value: unknown) => value === null || typeof value === 'string'

const isRule = (value: unknown): value is TemplateRule => {
  if (!isRecord(value)) return false

  switch (value.kind) {
    case 'choices':
      return (
        Array.isArray(value.values) &&
        value.values.length > 0 &&
        value.values.every((item) => typeof item === 'string')
      )
    case 'integer_range':
    case 'decimal_range':
    case 'date_range':
    case 'timestamp_range':
      return (
        typeof value.min === 'string' &&
        typeof value.max === 'string' &&
        (value.kind !== 'decimal_range' ||
          (Number.isInteger(value.scale) && Number(value.scale) >= 0)) &&
        (value.kind !== 'timestamp_range' || isNullableString(value.timezone))
      )
    case 'sequence':
    case 'uuid':
    case 'boolean':
      return true
    case 'faker':
      return (
        isOneOf(value.provider, ['text', 'name', 'address', 'company', 'email', 'phone']) &&
        isOneOf(value.locale, ['ja_JP', 'en_US'])
      )
    case 'foreign_key':
      return typeof value.filename === 'string' && typeof value.column === 'string'
    case 'geometry':
      return (
        isOneOf(value.type, ['Point', 'LineString', 'MultiLineString', 'Polygon']) &&
        isOneOf(value.encoding, ['wkt', 'ewkt', 'wkb', 'hex_wkb', 'geojson']) &&
        typeof value.crs === 'string' &&
        value.crs.trim().length > 0
      )
    default:
      return false
  }
}

const isColumn = (value: unknown): value is TemplateColumn =>
  isRecord(value) &&
  typeof value.name === 'string' &&
  (value.value_type === 'null' || value.value_type === 'empty'
    ? value.nullable === true && value.rule === null
    : isOneOf(value.value_type, [
        'string',
        'integer',
        'decimal',
        'boolean',
        'date',
        'timestamp',
        'geometry',
      ]) &&
      typeof value.nullable === 'boolean' &&
      isRule(value.rule))

const isFile = (value: unknown): value is TemplateFile =>
  isRecord(value) &&
  typeof value.filename === 'string' &&
  isOneOf(value.format, ['csv', 'parquet']) &&
  Number.isSafeInteger(value.source_row_count) &&
  Number(value.source_row_count) >= 0 &&
  isNullableString(value.primary_key) &&
  Array.isArray(value.columns) &&
  value.columns.length > 0 &&
  value.columns.every(isColumn)

export const parseTemplateDefinition = (value: unknown): TemplateDefinition | null => {
  if (
    !isRecord(value) ||
    !Array.isArray(value.files) ||
    !value.files.length ||
    !value.files.every(isFile)
  )
    return null

  return { files: value.files }
}
