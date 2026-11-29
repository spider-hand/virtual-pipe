import type { TemplateDefinition } from '@/types/templateDefinition'

export const definition: TemplateDefinition = {
  files: [
    {
      filename: '管路.csv',
      format: 'csv',
      source_row_count: 1200,
      primary_key: 'id',
      columns: [
        { name: 'id', value_type: 'string', nullable: false, rule: { kind: 'sequence' } },
        {
          name: 'material',
          value_type: 'string',
          nullable: true,
          rule: { kind: 'choices', values: ['PVC', '鋼'] },
        },
        {
          name: 'geometry',
          value_type: 'geometry',
          nullable: false,
          rule: { kind: 'geometry', type: 'LineString', encoding: 'wkt', crs: 'EPSG:4326' },
        },
        {
          name: 'center',
          value_type: 'geometry',
          nullable: true,
          rule: { kind: 'geometry', type: 'Point', encoding: 'hex_wkb', crs: 'EPSG:6677' },
        },
      ],
    },
    {
      filename: '設備.parquet',
      format: 'parquet',
      source_row_count: 0,
      primary_key: null,
      columns: [
        {
          name: 'pipe_id',
          value_type: 'string',
          nullable: false,
          rule: { kind: 'foreign_key', filename: '管路.csv', column: 'id' },
        },
      ],
    },
  ],
}

export const template = {
  id: 'mains',
  name: 'Water mains',
  status: 'succeeded',
  file_count: 2,
  definition,
}
