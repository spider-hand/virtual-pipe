CREATE FUNCTION public.entity_mvt(z integer, x integer, y integer, query_params json)
RETURNS bytea
LANGUAGE sql
STABLE
AS $$
    WITH request AS (
        SELECT
            CASE
                WHEN pg_input_is_valid(query_params->>'generation_id', 'uuid')
                THEN (query_params->>'generation_id')::uuid
            END AS generation_id,
            query_params->>'file' AS file,
            ST_TileEnvelope(z, x, y) AS bounds,
            ST_Transform(ST_TileEnvelope(z, x, y, margin => 64.0 / 4096), 4326) AS buffered_bounds
    ),
    tile AS (
        SELECT
            entity.id,
            entity.file,
            ST_AsMVTGeom(ST_Transform(entity.geometry, 3857), request.bounds, 4096, 64) AS geom
        FROM public.pipesets_entity AS entity
        CROSS JOIN request
        WHERE entity.generation_id = request.generation_id
          AND (request.file IS NULL OR entity.file = request.file)
          AND entity.geometry && request.buffered_bounds
          AND NOT ST_IsEmpty(entity.geometry)
    )
    SELECT ST_AsMVT(tile, 'entities', 4096, 'geom', 'id')
    FROM tile
    WHERE geom IS NOT NULL;
$$;
