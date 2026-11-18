from collections.abc import AsyncIterator
from typing import Literal, cast

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import parse_options_header
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .dxf_import import (
    MAX_DXF_BYTES,
    DxfImportError,
    ImportedOutline,
    ImportErrorCode,
    Units,
    import_outline,
)

router = APIRouter(prefix="/api/parts", tags=["parts"])
MAX_REQUEST_BYTES = MAX_DXF_BYTES + 64 * 1024
UploadErrorCode = ImportErrorCode | Literal["invalid_upload"]


class ImportedPart(ImportedOutline):
    filename: str


class ImportFailure(BaseModel):
    code: UploadErrorCode
    message: str
    details: dict[str, str | int | list[str]]


class BoundedMultipart(MultiPartParser):
    """Enforce the file limit before Starlette writes each chunk to its spool."""

    file_bytes = 0
    complete = False

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        if self._current_part.file is not None:
            self.file_bytes += end - start
            if self.file_bytes > MAX_DXF_BYTES:
                raise DxfImportError("file_too_large", "The DXF file exceeds 5 MiB.")
        super().on_part_data(data, start, end)

    def on_end(self) -> None:
        self.complete = True

    def close_uploads(self) -> None:
        # Starlette closes these on MultiPartException. Other exits, including
        # size errors and disconnects, can occur before it returns a FormData.
        for spool in self._files_to_close_on_error:
            spool.close()


async def _bounded_body(request: Request) -> AsyncIterator[bytes]:
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > MAX_REQUEST_BYTES:
            raise DxfImportError("file_too_large", "The multipart request exceeds the upload limit.")
        yield chunk


def _error(
    status: int, code: UploadErrorCode, message: str, **details: str | int | list[str],
) -> JSONResponse:
    payload = ImportFailure(code=code, message=message, details=details)
    return JSONResponse(status_code=status, content=payload.model_dump())


def _display_filename(filename: str | None) -> str:
    basename = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    display = "".join(char for char in basename if char.isprintable()).strip()
    return display[:255] or "part.dxf"


@router.post(
    "/import-dxf",
    response_model=ImportedPart,
    responses={
        400: {"model": ImportFailure, "description": "Invalid multipart upload"},
        413: {"model": ImportFailure, "description": "Upload exceeds size limit"},
        422: {"model": ImportFailure, "description": "Drawing cannot be imported as a part"},
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {"type": "string", "format": "binary", "description": "ASCII DXF, up to 5 MiB"},
                            "units": {"type": "string", "enum": ["mm", "in"], "description": "Units for a unitless drawing"},
                        },
                    },
                },
            },
        },
    },
)
async def import_dxf(request: Request) -> ImportedPart | JSONResponse:
    media_type, options = parse_options_header(request.headers.get("content-type", ""))
    boundary = options.get(b"boundary", b"")
    if media_type != b"multipart/form-data" or not 1 <= len(boundary) <= 70:
        return _error(400, "invalid_upload", "Send multipart/form-data with a file and optional units field.")

    length = request.headers.get("content-length")
    if length is not None:
        if not length.isascii() or not length.isdecimal() or len(length) > 20:
            return _error(400, "invalid_upload", "Invalid Content-Length header.")
        if int(length) > MAX_REQUEST_BYTES:
            return _error(413, "file_too_large", "The multipart request exceeds the upload limit.")

    parser = BoundedMultipart(
        request.headers,
        _bounded_body(request),
        max_files=1,
        max_fields=1,
        max_part_size=16,
    )
    try:
        form = await parser.parse()
        file = form.get("file")
        unit_choice = form.get("units")
        if (
            not parser.complete
            or not isinstance(file, UploadFile)
            or set(form) - {"file", "units"}
            or unit_choice not in (None, "mm", "in")
        ):
            return _error(400, "invalid_upload", "Send one file field and optional units of mm or in.")
        outline = await run_in_threadpool(
            import_outline, await file.read(MAX_DXF_BYTES + 1), cast(Units | None, unit_choice),
        )
        return ImportedPart(filename=_display_filename(file.filename), **outline.model_dump())
    except (MultiPartException, MultipartParseError):
        return _error(400, "invalid_upload", "The multipart upload is malformed or has unexpected fields.")
    except DxfImportError as error:
        status = 413 if error.code == "file_too_large" else 422
        return _error(status, error.code, str(error), **error.details)
    finally:
        parser.close_uploads()
