from uuid import UUID

import ezdxf
from fastapi import APIRouter
from fastapi.responses import Response
from sqlalchemy import text

from .database import PersistenceError, transaction
from .export_formats import FORMATS, MAX_EXPORT_BYTES
from .layout_export import ExportAlgorithm, build_export
from .runs import read_run

router = APIRouter(prefix="/api/jobs", tags=["saved-run exports"])


@router.get("/{job_id}/runs/{run_id}/export/{format_name}")
def download_run(job_id: UUID, run_id: UUID, format_name: str, algorithm: ExportAlgorithm | None = None):
    if format_name not in FORMATS:
        raise PersistenceError(422, "unsupported_export_format", "Use dxf, svg, json, or csv.")
    with transaction() as connection:
        run = read_run(connection, job_id, run_id)
        current_stock = None if run["stock_id"] is None else connection.execute(text("""
            SELECT status, revision FROM stock WHERE id=:id
        """), {"id": run["stock_id"]}).mappings().one_or_none()

    model = build_export(run, current_stock, algorithm)
    media_type, serialize = FORMATS[format_name]
    try:
        content = serialize(model)
    except (ValueError, TypeError, RuntimeError, ezdxf.DXFError) as error:
        raise PersistenceError(500, "export_failed", "The requested artifact could not be serialized.") from error
    if len(content) > MAX_EXPORT_BYTES:
        raise PersistenceError(413, "export_too_large", "The artifact exceeds the 8 MiB export limit.")

    marker = "-historical" if model.context.historical else ""
    filename = f"offcut-{model.run_id}-{model.algorithm}{marker}.{format_name}"
    availability = model.context.current_stock
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Offcut-Historical": "true" if model.context.historical else "false",
        "X-Offcut-Current-Stock": availability.status if availability is not None else "not_recorded",
    })
