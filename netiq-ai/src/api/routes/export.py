"""Export API routes for generating and downloading verified Excel reports."""

import logging

from fastapi import Header, HTTPException
from fastapi.responses import FileResponse

from src.adapters.netiq_http.client import NetIQHttpClient
from src.schemas.export import ExportRequest, ExportResponse
from src.tools.data_extraction.retrieval import saved_query
from src.security.authentication import AuthManager, AuthenticationError
from src.session.identity import session_user_context
from src.session.result_store import (
    ResultAccessDeniedError,
    ResultNotFoundError,
    VerifiedResult,
    default_result_store,
)
from src.tools.export.excel import (
    ExportNotFoundError,
    ExportSecurityError,
    default_excel_export_service,
)

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
log = logging.getLogger(__name__)
_netiq = NetIQHttpClient()


async def _netiq_file(result: VerifiedResult, permitted_circles: list[str]) -> bytes | None:
    """NETIQ's own file with every record, when the answer showed only its first page; None means use our own.

    Only plain LIVE report answers: not comparisons (no NETIQ total), not rows filtered in Python
    ("only Nokia" on shown rows), and not more records than the export limit.
    """
    total = result.total_records
    if (result.mode != "LIVE" or not result.report_id or total is None or total <= len(result.rows)
            or total > _netiq.export_max_records or "followup_filter" in result.applied_filters
            or result.applied_filters.get("circles")):  # several circles joined: NETIQ's file would hold every circle
        return None
    query = saved_query(result.report_id, result.circle, result.applied_filters)
    try:
        return await _netiq.export_report_file(query, permitted_circles)
    except Exception as err:  # logged in tools.log; our own file (first page + the real total) is the fallback
        log.warning("netiq_export_fallback", extra={"result_id": result.result_id, "error": str(err)[:300]})
        return None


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

    content = await _netiq_file(result, user.permitted_circles)
    try:
        if content is not None:
            rec = default_excel_export_service.save_file(result, content, row_count=result.total_records)
        else:
            rec = default_excel_export_service.generate_excel(result)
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
