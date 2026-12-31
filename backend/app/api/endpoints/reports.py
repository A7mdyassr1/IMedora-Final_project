"""Printed reports. What each role gets, and where the figures come from: app/services/report_service.py."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser
from app.core.database import get_db
from app.models.user import User
from app.schemas.report import ReportRequest
from app.services.report_service import ReportService

router = APIRouter(prefix="/reports", tags=["reports"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.post("", response_class=Response, summary="Issue a report as PDF or Excel",
             description="Returns the file. Each call issues a new numbered report (RPT-YYYY-NNNNNN) and writes an audit row. "
                         "The number is also the file name and the `X-Report-Number` header.",
             responses={200: {"content": {"application/pdf": {}, XLSX: {}}}})
def issue_report(body: ReportRequest, user: User = CurrentUser, db: Session = Depends(get_db)):
    content, row = ReportService(db).issue(user, body)
    return Response(content, media_type="application/pdf" if body.format == "pdf" else XLSX, headers={
        "Content-Disposition": f'inline; filename="{row.report_number}.{body.format}"', "X-Report-Number": row.report_number,
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
