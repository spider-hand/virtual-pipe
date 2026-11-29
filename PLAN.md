# Generate synthetic datasets from sample-derived templates

Status: Upload storage, completion notifications, asynchronous template analysis, template selection, and read-only definition inspection implemented. Generation/Entity storage and entity vector tiles are defined. The legacy AttributeSet/PipeSet workflow, including its APIs, jobs, tiles, viewing, and exports, has been removed. Analysis rejects unresolved column settings before saving definitions. Geometry settings belong to each column rule; analysis rejects files with more than one geometry column or more than one FK column. Generation creation, job queueing, status retrieval, and frontend polling are implemented. Background generation creates related spatial and non-spatial entities from saved definitions, records success or failure atomically, and completes frontend polling; template editing is deferred beyond the first release. Successful generations are displayed on the map through Martin entity tiles, with file-level visibility controls for lines, points, and polygons. The Export tab selects historical successful generations, navigates to their district or prefecture, updates their map layers, and exports the selected generation as a ZIP containing all declared CSV/Parquet files, including non-spatial and hidden files, with geometry converted to the saved output CRS and encoding.

## Objective

Replace the need to define attributes individually with a workflow that infers a validated template from a group of sample files. Users select a template and an existing Japanese district or prefecture, preview the expected output, and generate related synthetic files matching that template.

The first release supports CSV and Parquet. Infer rules from sample data and save only fully resolved column settings. Template editing is deferred beyond the first release.

## Target behavior

### Templates and analysis

A template describes each output file's name, format, ordered columns, value types, nullability, allowed values or ranges, PK/FK definitions, and per-column geometry type, storage representation, and CRS. Store source row counts and schema metadata; geometry size statistics needed for generation remain future work.

- Parse the first 100 data rows of each file locally, excluding CSV headers, and serialize them as model input text. Preserve exact file/column names, original formats, column order, CSV cell text, Parquet schema metadata, identifiers, and the distinction between NULL and empty strings. Parquet sample values are converted to text for inference; exact value reproduction is not required. Represent binary geometry explicitly.
- Send all file samples together to the OpenAI Responses API and request a template through Structured Outputs. The model infers column types, nullability, choices/ranges, PK/FK assignments, and geometry interpretation. It must return boolean nullability based only on the supplied rows: true when a column contains NULL or an empty string, false otherwise, and true for every column when there are no rows. Whitespace-only strings count as values; unsampled rows and Parquet schema nullability do not influence this setting.
- The prompt gives concise inference guidance and treats uploaded contents as data. Choose the most plausible supported types and rules when a reasonable interpretation exists; complete certainty and exact reproduction are unnecessary. Infer single-column PK/FK references using names and observed values; account for referenced rows potentially falling outside the sampled prefix. Leave assignments unset when there is no reasonable supported interpretation.
- Validate the returned template's executable structure: supported rules, valid ranges, existing reference targets, compatible key types, and acyclic dependencies. Require boolean nullability and string geometry CRS in the response schema. Reject unknown value types, null rules, and incomplete geometry settings before saving the complete result. Local validation does not recheck nullability against the sample cells or supplement model answers. Fail analysis with the filename, column, and unresolved setting; leave existing definition and analysis metadata unchanged. Inference accuracy is best-effort and limited to the supplied rows.
- Allow zero or one FK column per file. If analysis infers multiple FK columns in the same file, fail the job with the filename and all FK column names, even when they reference the same target. Preserve saved definitions and analysis metadata. Separate files may each have one FK column.
- Require each file to have a geometry column or an FK column (both are allowed). A file with neither is not an entity or an attached attribute file; fail analysis with its filename, even if it has a PK. Preserve saved definitions and analysis metadata.
- Record original row counts and model identifier. Submitted row counts are derived as min(source_row_count, 100). Retain original row counts for future file-level generation counts; use a streaming record count for CSV when needed.
- Use Celery for asynchronous analysis with status and error reporting. Configure the OpenAI key and model through backend/worker environment variables.
- Bound file count, upload size, serialized input size, and API timeouts. Report oversized inputs clearly. Stored uploads are retained until explicitly deleted.

### Generation defaults

Generation runs locally from the saved template. Model files, columns, geometry types, and references independently of business categories such as pipes, valves, or facilities.

Generation records have a UUID, required name, creation timestamp, template reference, and district/prefecture code fields. Generation requests select exactly one district or prefecture; the generation API serializer validates the selection and code format, and accepts only successfully analyzed templates with saved definitions. No database constraint enforces exclusive area selection. Entity records have an integer ID, nullable EPSG:4326 geometry, flat JSON attributes excluding geometry, the original filename including its extension, and a generation reference. Non-spatial rows use NULL geometry. Template deletion cascades to its generations and entities. Future writers must call model validation before persistence; JSON shape and filename validation are not database constraints. Generation stores geometry in EPSG:4326 and non-geometry scalar attributes; decimal, date, and timestamp values use strings to preserve their representation. Export restores geometry encoding and CRS from the saved template definition.

Martin publishes `/tiles/entities/{z}/{x}/{y}?generation_id=<uuid>&file=<filename>`. The generation ID is required; an optional exact filename restricts the output. Omitting the filename returns all spatial entities in the generation, allowing clients to style by the `file` property. Empty filenames match only empty filenames; invalid or absent generation IDs and unmatched requests return empty tiles. The `entities` MVT layer contains native integer feature IDs, geometry, and the filename, without entity attributes. NULL and empty geometries are excluded. Legacy `pipes` tiles and PipeSet APIs, jobs, and UI have been removed. Generation creation and status REST endpoints, background entity generation, and frontend polling through terminal states are implemented.

Geometry is a column type, not a file classification. Each geometry column has its own `kind="geometry"` rule with `type`, `encoding`, and `crs`; a file may contain zero or one geometry column. Backend validation rejects analysis results containing multiple geometry columns in the same file, reporting the filename and column names without replacing saved results. No file-level geometry field is stored.

Each spatial file generates one entity per `osm.roads` record intersecting the selected district or prefecture. Use the whole road without clipping, including portions outside the selected area. Source row counts do not affect generation counts. Non-spatial files generate one row per referenced entity, assigning FKs one-to-one in dependency order. Spatial files with FKs also assign references one-to-one. Each file still has at most one geometry column and at most one FK column.

- LineString uses the road geometry unchanged. Point uses a uniformly sampled distance along the road, measured in the road's local UTM zone. Polygon uses a random road point as the center of a 10m square in that UTM zone, transformed back to EPSG:4326. Squares are not aligned to a shared grid. Road points may lie outside the selected area; square boundary overhang and polygon overlap are allowed.
- Generate new integer or string PK sequences starting at 1 per file, overriding choices/ranges for ordinary PKs. UUID PKs use new UUIDs; FK/PK columns inherit the referenced key. Generate referenced records before dependents, including multi-level references.
- Choose choices uniformly; sample numeric/date/timestamp ranges uniformly over representable discrete values, including endpoints. Decimal values respect scale; timestamp values use whole seconds and the specified timezone. Boolean values use equal probabilities. Sequence rules use row numbers; UUID and Faker rules generate fresh values. Faker uses its provider distribution and declared locale. Nullable columns receive generated values rather than NULL. No seed or reproducibility support is required.
- Save EPSG:4326 geometry separately from attributes. Template geometry encoding and output CRS apply to exports. A template definition snapshot remains future work.
- Claim queued jobs atomically, then save all entities and success in one transaction. On failure roll back all entities and record a safe failure reason. Duplicate jobs do not generate again. Missing boundaries, absent roads, no matching roads, invalid definitions, and impossible values fail explicitly.

Composite keys, cyclic references, non-key column correlations, sample-derived count ratios, polygon overlap avoidance, and additional spatial placement relationships are outside this release.

## Implementation milestones

### 0. Store sample uploads

- [x] Configure persistent RustFS storage, a private sample bucket, and local browser CORS.
- [x] Create an initial template record with a user-supplied name, `uploading` status, and expected file count, and issue presigned PUT URLs for CSV/Parquet files under `{template_id}/`.
- [x] Keep the model in the initial migration, update OpenAPI and the generated client.

Frontend upload controls and analysis status reporting are implemented. Uploaded files remain until explicitly deleted.

### 1. Define and persist validated templates

- [x] Define the template contract and supported column generation rules, independent of the removed legacy attribute generator.
- [ ] Define supported CSV/Parquet type representations and geometry encodings/CRS handling. Preserve ordered columns, leading-zero string IDs, numeric precision, and NULL behavior. Report unsupported representations clearly.
- [ ] Complete template retrieval APIs. Creating uploads and listing templates are implemented; editing APIs are deferred beyond the first release.
- [x] Require resolved column settings before saving analysis results, and store geometry settings per column rule.
- [x] List templates with saved definitions and optional status filtering; retain single-template analysis status retrieval.
- [ ] Add executable-contract validation and representative multi-file fixtures covering Line, Point, Polygon, a non-spatial table, and PK/FK references.

Completion: a fully resolved multi-file template can be saved and retrieved with ordered columns, nullable values, and PK/FK definitions intact; unsupported or inconsistent rules produce useful validation errors.

### 2. Analyze uploads and infer templates

- [x] Add a RustFS object-created webhook. Compare stored objects under `{template_id}/` with the expected file count and atomically transition the template state before enqueueing analysis to avoid duplicate notification processing. No periodic reconciliation or automatic queue recovery is required for this local tool.
- [x] Register the Celery analysis task. Claim queued jobs atomically and transition through `analyzing` to `succeeded` or `failed`; record queue publishing failures as `failed` with a reason. A process stopping between the database commit and queue publishing can leave a template `queued` without a job.
- [x] Read grouped uploads from RustFS, parse and serialize the first 100 rows of CSV/Parquet locally, retain original row counts, and run asynchronous analysis jobs using Celery.
- [x] Define the inference prompt and structured result contract for column rules, PK/FK assignments, and geometry interpretation.
- [x] Integrate the OpenAI Responses API and backend/worker configuration. Validate and save returned templates with analysis metadata.
- [x] Set upload/input-size limits. Handle malformed files, unsupported representations, queue failure, missing credentials, provider refusal, incomplete responses, timeouts, and rate limits with actionable errors and bounded retries for transient failures.

Completion: a mixed CSV/Parquet group produces a retrievable validated template using at most 100 data records per file while retaining original row counts, Japanese text, leading-zero IDs, nulls, and multiline CSV cells. Empty files can be parsed, but analysis succeeds only if their column settings can be resolved from available metadata. Oversized inputs fail clearly. Mocked API responses verify that valid assignments are saved, invalid/incomplete outputs and provider failures are reported, stored inputs remain available, and retries do not create duplicate templates.

### 3. Generate related datasets from templates

- [x] Add Generation/Entity storage for named spatial and non-spatial files without preserving legacy saved datasets. Normalize stored geometry to EPSG:4326; future exports must transform it to the template's output CRS.
- [x] Publish entity vector tiles scoped to a required generation ID and optional filename, with filename metadata for client styling. Remove legacy PipeSet tiles.
- [x] Define road-based file-level row counts and per-column geometry generation and placement, with at most one geometry column per file.
- [x] Generate attributes, new keys, and one-to-one references in dependency order using those policies.
- [ ] Snapshot the template definition for each generation before template editing is introduced. Exports currently use the linked definition because template editing is unavailable.
- [x] Fail explicitly on missing roads, unusable references, invalid definitions, or impossible values rather than publishing partial datasets.
- [x] Add Generation creation and status APIs, enqueue generation after commit, and connect frontend submission with 10-second status polling until success or failure.
- [x] Implement background generation processing. Ignore duplicate jobs and expose success only when the complete dataset is available; roll back partial entities on failure.

Completion: a fixture template generates unique PKs, valid FKs, the chosen file-level row counts, and valid values for every geometry column using whole intersecting roads. Duplicate jobs do not regenerate entities; missing roads, invalid reference definitions, or generation failures leave no partial dataset. Reproducibility is not required.

### 4. Add the upload, inspection, preview, and generation workflow

- [x] Add upload controls, analysis status and failure reasons, saved-template selection, and read-only definition details including PK/FK and per-column geometry settings.
- [x] Replace the frontend attribute-set editor and generation controls with template selection and definition inspection in the Generate Pipes tab. Preserve area selection; remove legacy saved-dataset viewing, exports, backend attribute-set APIs, and generation implementations.
- [ ] Show expected file structure and a small synthetic data preview using the same backend generation logic. Keep references consistent within previews.
- [x] Keep template selection and existing district/prefecture selection together without requiring individual attribute entry.
- [x] Connect the selected template and area to Generation creation, queueing, and status feedback. Submission, background dataset generation, and status feedback through success/failure are implemented.
- [x] Preserve existing area selection and map interactions; display generated LineString, Point, and Polygon entities through Martin after generation succeeds. Add per-spatial-file checkboxes below the road data menu. Keep the previous successful result during subsequent generation or failure, and replace it with all files visible on success.
- [x] Add accessible loading, empty, error, and retry states for template selection, and handle missing or malformed saved definitions without breaking area selection. Preserve upload status and error handling.
- [x] Add generation submission, queue, processing, success, and error feedback.
- [ ] Add data-preview loading, empty, and error states once preview is implemented.

Completion: users can upload samples, inspect and revisit a template after reload, select it, preview related rows, choose an area, and generate a dataset. Empty lists and analysis/generation errors provide actionable feedback; existing map interactions remain usable.

### 5. Export multiple files and verify the complete workflow

- [x] Export all declared files together in a ZIP, preserving supported filenames, per-file CSV/Parquet formats, ordered columns, types, nulls, and geometry representations. Reject unsafe or duplicate filenames and unsupported or lossy conversions explicitly.
- [x] Verify generated PK/FK integrity and read exported files back to check their contracts. Automated tests cover mixed CSV/Parquet, LineString/Point/Polygon, all supported geometry encodings, CRS conversion, precision, nulls, and empty files. A browser smoke test also verifies generation-to-export with related CSV files and a hidden map layer.
- [x] Add an Export tab with historical successful Generation selection, synchronized map navigation and layers, and named ZIP downloads. Preserve the previous successful result during later generation or failure.
- [x] Add historical successful Generation selection, including after reload.
- [ ] Verify later template edits cannot alter historical output once editing is introduced.
- [ ] Document OpenAI environment configuration, external transmission of sampled rows, the 100-row policy and accepted inference limitations, supported file/geometry representations, template analysis failures, resource limits, and explicit upload deletion.
- [ ] Run a manual end-to-end smoke test with non-sensitive samples and a configured OpenAI account. Verify generation and export work without API access once a template exists.

Completion: upload-to-export works for the representative multi-file group. Reading the ZIP contents back confirms filenames, formats, ordered schemas, values, and references. Template edits leave historical Generation exports unchanged, and supported-format limits are documented.

## Named datasets and export selection

- Generation creation requires a name. Trim surrounding whitespace, allow duplicate names, and limit the saved name to 100 Unicode characters and 240 UTF-8 bytes. Reject filename separators, control characters, `<>:"|?*`, trailing periods, and Windows reserved device names. The first field in the generation form is labeled "Name" without a required marker; it remains a required input.
- `GET /api/generations/` returns successful generations ordered by creation time descending and UUID ascending for ties. Include ID, name, creation time, district/prefecture codes, nullable area metadata (Japanese/English labels and bounds), and spatial filenames in template order. Resolve area metadata in batches; unavailable catalog data does not block listing or export.
- Keep list retrieval in `useGenerationsQuery`, alongside creation and status polling. The Export tab contains a dataset selector and the export button; the generation form has no export controls. Options display only the dataset name; selection uses the Generation ID, including when names are duplicated. No extra navigation links or map labels are added.
- On first opening Export after reload, select the latest successful generation. Later tab visits retain the selection. Selecting another generation navigates to its district/prefecture and replaces entity layers with all spatial files visible. Missing area metadata leaves the selected dataset exportable and shows a navigation-unavailable message.
- Generation success selects the new result, refreshes the list, and updates the map without switching tabs. Pending or failed generation preserves the previous result. Export selection does not change generation-form inputs; returning to Generate restores its selected area on the map while retaining entity layers. Tab changes alone do not reset layer visibility.
- Downloads use the saved name plus `.zip` in both the HTTP response and browser download. Disable the export selector and button during a download. Export still includes every declared file regardless of layer visibility. Keep loading, empty, error, and retry states without extra navigation links.
- The required name is integrated into `0001_initial.py`; no additional migration is created. Reset the development app tables without a backup by reversing and reapplying that migration with server, worker, and Martin stopped. Preserve OSM roads, storage, and downloads.

## Export contract and limits

- `GET /api/generations/{id}/export/` synchronously builds `{name}.zip` from stored entities and the linked template definition. It requires a successful generation (409 otherwise), returns 404 for missing generations and 422 for invalid or unsupported saved data, and does not call OpenAI or read uploaded samples. No template snapshot is stored while editing is unavailable.
- Export includes every declared file regardless of map visibility, retains exact supported filenames and column order, and orders rows by Entity ID without adding internal IDs. Empty files retain their headers or schema. ZIPs are built in temporary disk files before delivery, with batched entity reads and Parquet writes; files are released after delivery or failure. Large exports require sufficient server temporary disk space and browser Blob memory.
- CSV output is UTF-8 without BOM, comma-separated, with CRLF record separators and quoted non-NULL cells. Unquoted empty cells represent NULL; quoted empty strings remain empty strings. Original CP932/BOM and quoting style are not reproduced. Values retain string identifiers, decimal text precision, and ISO dates/timestamps; booleans are `true`/`false`.
- Parquet restores ordered fields, scalar Arrow types, nullability, numeric precision and scale, and timestamp unit/timezone from the saved Arrow IPC schema. Supported fields are strings, integers, finite floating-point/decimal values, booleans, dates, timestamps, and binary geometry. Missing schemas, nested/unsupported types, overflows and lossy conversions fail explicitly. Auxiliary sample schema/field metadata is omitted, including row indexes and geometry bounds; exports do not generate GeoParquet metadata.
- Geometry is transformed from EPSG:4326 into the saved output CRS, then restored as WKT, EWKT, WKB, hex WKB or GeoJSON in its declared column. Raw WKB requires a Parquet binary field; CSV raw WKB is rejected. EWKT requires an EPSG identifier. Entity geometry and attributes are not modified by export.

## Analysis contract and limits

- The English inference prompt and strict Pydantic response contract live in the backend. Pass the contract through Responses Structured Outputs rather than duplicating its JSON Schema in the prompt text. The definition stores ordered files and columns, generation rules, single-column keys, and geometry interpretation. Locally measured source metadata is merged after response validation.
- Model responses prefer concrete supported types and rules over `unknown` or `null` when a reasonable interpretation exists. Use `unknown` for column types and `null` for rules or geometry types/encodings only when evidence is insufficient or no supported interpretation fits; untyped all-empty columns are not automatically converted to strings. These values fail validation before persistence. Nullability must be boolean, and geometry CRS must be a nonblank string. Best-effort inference does not bypass contract validation or add local inference, default filling, or automatic re-analysis. `primary_key=null` means no key assignment, and timestamp `timezone=null` means naive values; both remain valid. No issues field is stored. Nullability accuracy depends on the model; local code neither determines nor overrides it.
- Geometry settings live in each column rule as `{kind: "geometry", type, encoding, crs}`. Geometry types and rules must match in both directions. The model preserves CRS explicitly supplied by SRID or metadata; when CRS information is absent, it returns `EPSG:4326` as the output CRS for newly generated geometry. It does not infer the source CRS from coordinate values. The default does not identify the source CRS or transform sample coordinates, and local code does not fill in missing CRS values. There is no file-level geometry field; non-spatial files need no geometry settings. Existing definitions need no migration because no data has been saved.
- Rules include choices, integer/decimal/date/timestamp ranges, boolean, sequence classification (without source numbering or formatting settings), UUID, Faker categories, foreign keys, and geometry. Timestamp rules support ISO/Parquet datetime representations and preserve timezone awareness. Generated timestamps use whole seconds; source fractional-second precision is not inferred. Faker categories are text, name, address, company, email, and phone, with ja_JP or en_US locales; local generation supports all categories.
- CSV supports UTF-8 (including BOM) and CP932; original cell text and multiline fields are retained. Parquet uses PyArrow and includes serialized Arrow schema metadata, textual sample values and explicit hex binary values. Arrow handles value-to-text conversion without custom precision-preservation code.
- Each file contributes at most its first 100 data rows. Total CSV record counts are measured locally; Parquet row counts come from metadata. Empty tables with valid columns are accepted by parsing, but unresolved inference still fails; missing or duplicate column names are rejected.
- Analysis accepts at most 20 files, 20 MiB per file, 100 MiB total stored input, and 2 MiB of serialized sample input. Limits are checked again while downloading; excess input fails without silently truncating columns or values. A 100-row sample can still exceed input or provider token limits when cells or schema metadata are large.
- Configure OPENAI_API_KEY and optionally OPENAI_MODEL (default gpt-6.1-sol) for the server and worker. Calls use Responses Structured Outputs, store=false, a 60-second SDK timeout, and at most two SDK retries for transient errors.
- Source files remain in storage. Duplicate jobs do not repeat analysis. Worker interruption after claiming a job can leave it analyzing; automatic recovery is not included.
- Generation creation commits before publishing to Celery with queue publishing retries disabled. Publishing failures mark the Generation failed and return HTTP 503. A process stopping between commit and publishing can leave a queued record without a job; automatic recovery is not included. Generation tasks claim queued records, generate locally without OpenAI calls, and save entities and success atomically or roll back entities and record failure. Worker interruption after claiming can leave a generation generating; automatic recovery and retries are not included. The frontend polls every 10 seconds while queued/generating, including across tab changes and temporary status errors, and stops on success, failure, 404, or component disposal. The map displays the selected historical generation or the latest successful generation in the current session, using one entity vector tile source and filename filters. Spatial files receive colors in definition order from the fixed palette #5F4690, #1D6996, #38A6A5, #0F8554, #73AF48, #EDAD08, #E17C05, #CC503E, #94346E, #6F4070, #994E95, #666666, cycling after 12 files. Non-spatial files are omitted from map controls. Previous successful results remain visible during generation and failure; a new success resets all checkboxes. The Export tab loads historical successful generations and initially selects the newest result after reload; template snapshots remain future work. Seeds are not required.
- Definition, analysis metadata, Generation/Entity models, and the entity tile function are integrated into the initial migration. Editing an already applied initial migration does not update an existing database; it requires a fresh development database. Legacy data is discarded; no additional migration is created.
