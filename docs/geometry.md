# Polygon inspection contract

Send one outer boundary as `{"vertices_mm": [[x, y], ...]}`. Coordinates are JSON numbers in millimetres, finite and within ±1,000,000 mm. Provide 3 to 1,024 pairs, including any closing vertex. Each successive pair defines a straight edge, with an implicit edge from the last vertex to the first. Both winding directions are accepted. Holes are unsupported.

The engine removes one final vertex if it exactly equals the first. All remaining vertices must be distinct. Straight-through collinear vertices are retained. Edges must be longer than 10⁻⁹ mm. Adjacent edges may meet at their shared endpoint, and near-collinear backtracking is rejected. Nonadjacent edges may neither cross nor touch. An endpoint within 10⁻⁹ mm of the other edge's line and inside its bounding box expanded by the same tolerance is treated as touching. Areas at or below 10⁻⁹ mm² are rejected.

The bounded pairwise edge check takes quadratic time and uses floating-point arithmetic. Area uses the absolute shoelace sum with coordinates relative to the first vertex. Bounds are axis-aligned extrema. The engine returns area, bounds and the vertex count after normalization. Python callers receive `ValueError` for invalid geometry.

## HTTP API

`GET /health` returns HTTP 200 with `{"status":"ready"}` after the application has imported the native extension.

`POST /api/geometry/inspect` returns HTTP 200 with `area_mm2`, `bounds_mm` (the `min` and `max` points, each with `x` and `y`), and `vertex_count`. Subtract the corresponding minimum from each maximum to obtain width and height.

Invalid input returns HTTP 422. `code` is `invalid_request` for JSON or schema errors and `invalid_geometry` for a polygon rejected by the native engine. Each entry in `issues` contains a `location` path and a human-readable `message`.

```json
{
  "code": "invalid_geometry",
  "issues": [
    {
      "location": ["body", "vertices_mm"],
      "message": "Nonadjacent polygon edges intersect or touch."
    }
  ]
}
```
