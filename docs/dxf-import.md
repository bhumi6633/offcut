# DXF import API

`POST /api/parts/import-dxf` consumes `multipart/form-data` with one required binary field named `file` and an optional text field named `units` with value `mm` or `in`. The basename of the supplied filename is display metadata. DXF parsing determines whether the file is supported.

## Supported drawing

- ASCII DXF with one modelspace entity, a closed `LWPOLYLINE`. Convex and concave outlines are accepted in either winding direction. The closing flag must be set even if the last coordinate repeats the first.
- Use straight segments, standard extrusion `(0, 0, 1)`, zero elevation and thickness, and zero bulges and widths. Additional outlines, holes, self-intersections, degenerate shapes, annotations and other modelspace entities are rejected. Only modelspace supplies part geometry.
- The importer uses `$INSUNITS` value 4 for millimetres and 1 for inches. Value 0 or a missing declaration requires an explicit choice. A conflicting choice or another declared unit is rejected. [ezdxf units](https://ezdxf.readthedocs.io/en/stable/concepts/units.html)
- The upload limit is 5 MiB plus up to 64 KiB of multipart overhead. Each document is limited to 10,000 DXF structure records and 150,000 non-comment tags. The outline is limited to 1,024 input vertices and source and local coordinates within ±1,000,000 mm. Validation uses the [native polygon contract](geometry.md).

## Response

HTTP 200 returns `filename`, `source_units` (`mm`, `in` or `unitless`), `resolved_units` (`mm` or `in`), and `mm_per_source_unit` (1 or 25.4). `outline_mm` contains XY pairs in the original order, with an optional repeated closing pair removed. Its minimum X and Y are zero, and Y points up. `source_origin_mm` is the original minimum X and Y after unit conversion. `translation_mm` is its negation. In millimetres, source coordinates plus this translation give local coordinates, subject to floating-point rounding.

The response includes native `area_mm2`, `bounds_mm` and `vertex_count`, plus `width_mm` and `height_mm` derived from the bounds. `warnings` is an empty array for accepted drawings because no modelspace annotations or extra geometry are skipped.

## Errors

Errors use `{"code":"…","message":"…","details":{…}}`. Details include entity types, handles or limits when available.

| HTTP | Code | Meaning |
| --- | --- | --- |
| 400 | `invalid_upload` | The multipart envelope or fields are invalid. |
| 413 | `file_too_large` | The file or multipart request exceeded its byte limit. |
| 422 | `invalid_dxf` | The input is malformed or uses binary DXF. |
| 422 | `unsupported_entity` | Modelspace contains another entity type, such as `CIRCLE` or `INSERT`. |
| 422 | `unsupported_geometry` | The outline is missing, open, curved, wide, or outside the supported XY plane. |
| 422 | `multiple_outlines` | More than one modelspace polyline was found. |
| 422 | `missing_units` | Resend the file with `units=mm` or `units=in`. |
| 422 | `unsupported_units` | The file declares unsupported units or the selection conflicts with its declared units. |
| 422 | `invalid_polygon` | The outline is degenerate, self-intersecting, or otherwise invalid under the native contract. |
| 422 | `geometry_limit_exceeded` | A record, tag, vertex, or coordinate limit was exceeded. |

The server enforces upload limits while receiving the multipart data and closes upload spools on success and failure. The DXF is parsed in a worker thread. Durable storage and parser process isolation are future work. Run this upload endpoint locally or within a trusted environment.
