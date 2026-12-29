"""Export API routes for generating and downloading verified Excel reports."""

import asyncio
import logging
from collections.abc import Iterator
from typing import Any

from fastapi import Header, HTTPException
from fastapi.responses import FileResponse

from src.adapters.netiq_http.client import NetIQHttpClient
from src.schemas.export import ExportRequest, ExportResponse
from src.tools.data_extraction.retrieval import ReportRetrievalService, saved_query
from src.settings.loader import load_limits_config
from src.security.authentication import AuthManager, AuthenticationError
from src.session.identity import session_user_context
from src.session.result_store import (
    ResultAccessDeniedError,
    ResultNotFoundError,
    VerifiedResult,
    default_result_store,
)
from src.tools.export.excel import (
    ExportedFileRecord,
    ExportNotFoundError,
    ExportSecurityError,
    default_excel_export_service,
)

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
log = logging.getLogger(__name__)
_netiq = NetIQHttpClient(read_timeout=load_limits_config()["export"]["page_timeout_seconds"])


def _has_more(result: VerifiedResult) -> bool:
    """The answer showed only its first page: a plain LIVE report answer, not a comparison (no NETIQ total) or rows filtered
    in Python ("only Nokia" on shown rows)."""
    total = result.total_records
    return (result.mode == "LIVE" and bool(result.report_id) and (total is not None and total > len(result.rows) or result.has_next)
            and "followup_filter" not in result.applied_filters)


async def _netiq_file(result: VerifiedResult, permitted_circles: list[str]) -> bytes | None:
    """NETIQ's own file with every record, when the answer showed only its first page; None means make our own."""
    if not _has_more(result) or result.applied_filters.get("circles") or isinstance(result.applied_filters.get("vendor"), list):
        # circles joined: NETIQ's file would hold every circle; vendors joined: it takes one
        return None
    query = saved_query(result.report_id, result.circle, result.applied_filters)
    try:
        return await _netiq.export_report_file(query, permitted_circles, total=result.total_records)
    except Exception as err:  # logged in tools.log; our own file (every page read from NETIQ) is the fallback
        log.warning("netiq_export_fallback", extra={"result_id": result.result_id, "error": str(err)[:300]})
        return None


async def _our_file(result: VerifiedResult, permitted_circles: list[str]) -> ExportedFileRecord:
    """Our own Excel file: every record, read from NETIQ page by page while the file is written; else the rows shown."""
    make, loop = default_excel_export_service.generate_excel, asyncio.get_running_loop()
    if _has_more(result):
        pages = ReportRetrievalService(http_client=_netiq).every_page(
            saved_query(result.report_id, result.circle, result.applied_filters), permitted_circles)

        async def next_page() -> list[dict[str, Any]] | None:
            return await anext(pages, None)

        def rows() -> Iterator[dict[str, Any]]:  # runs in the thread that writes the file
            while (page := asyncio.run_coroutine_threadsafe(next_page(), loop).result()) is not None:
                yield from page

        try:
            return await asyncio.to_thread(make, result, rows())
        except Exception as err:  # noqa: BLE001 - the rows on the screen are the fallback
            log.warning("excel_pages_fallback", extra={"result_id": result.result_id, "error": str(err)[:300]})
    return await asyncio.to_thread(make, result)


async def export_report(
    body: ExportRequest,
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_netiq_api_key: str | None = Header(default=None, alias="X-NETIQ-API-KEY"),
    x_session_id: str | None = Header(default=None, alias="X-Session-ID"),
) -> ExportResponse:
    """Generate an Excel (.xlsx) workbook from a verified backend result."""
    try:
        # NETIQ login (Streamlit chat) first: the chat's results belong to that user.
        user = session_user_context(x_session_id) or AuthManager.authenticate_incoming_request(
            authorization=authorization, api_key=x_netiq_api_key)
    except AuthenticationError as err:
        raise HTTPException(status_code=401, detail=str(err))

    try:
        result = default_result_store.get_result(
            result_id=body.result_id,
            username=user.username,
            is_admin=user.is_admin,
            permitted_circles=user.permitted_circles,
        )
    except ResultNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err))
    except ResultAccessDeniedError as err:
        raise HTTPException(status_code=403, detail=str(err))

    most = _netiq.export_limits["max_records"]
    if _has_more(result) and result.total_records > most:
        raise HTTPException(status_code=413, detail=(
            f"This answer has {result.total_records:,} records and one Excel file here takes up to {most:,}. "
            "Ask for one circle or one vendor, then export again."))
    content = await _netiq_file(result, user.permitted_circles)
    try:
        if content is not None:
            rec = default_excel_export_service.save_file(result, content, row_count=result.total_records)
        else:
            rec = await _our_file(result, user.permitted_circles)
    except ExportSecurityError as err:
        raise HTTPException(status_code=403, detail=str(err))
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Failed to generate Excel export: {err}")

    return ExportResponse(
        status="COMPLETED",
        fileId=rec.file_id,
        fileName=rec.file_name,
        downloadUrl=f"/v1/export/{rec.file_id}",
        rowCount=rec.row_count,
    )


async def download_export(
    file_id: str,
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_netiq_api_key: str | None = Header(default=None, alias="X-NETIQ-API-KEY"),
    x_session_id: str | None = Header(default=None, alias="X-Session-ID"),
) -> FileResponse:
    """Download a previously generated Excel export after verifying ownership."""
    try:
        # NETIQ login (Streamlit chat) first: the chat's results belong to that user.
        user = session_user_context(x_session_id) or AuthManager.authenticate_incoming_request(
            authorization=authorization, api_key=x_netiq_api_key)
    except AuthenticationError as err:
        raise HTTPException(status_code=401, detail=str(err))

    try:
        rec = default_excel_export_service.get_file_record(
            file_id=file_id,
            username=user.username,
            is_admin=user.is_admin,
        )
    except ExportSecurityError as err:
        raise HTTPException(status_code=403, detail=str(err))
    except ExportNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err))

    return FileResponse(
        path=str(rec.file_path),
        media_type=XLSX_MIME,
        filename=rec.file_name,
        headers={"Content-Disposition": f'attachment; filename="{rec.file_name}"'},
    )
