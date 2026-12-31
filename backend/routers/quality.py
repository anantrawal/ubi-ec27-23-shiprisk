from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from core.dependencies import get_current_user
from db.session import get_db
from models.orm import DataQualityResult, User
from models.schemas import DataQualityRun

router = APIRouter(prefix="/quality", tags=["data quality"])


@router.get("/latest", response_model=DataQualityRun)
def latest_quality_run(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """GET /quality/latest - data quality checks stored by the most recent pipeline run."""
    newest = db.query(DataQualityResult).order_by(DataQualityResult.id.desc()).first()
    if newest is None:
        return DataQualityRun(passed=0, failed=0, checks=[])
    checks = (
        db.query(DataQualityResult)
        .filter(DataQualityResult.pipeline_run_id == newest.pipeline_run_id)
        .order_by(DataQualityResult.id)
        .all()
    )
    passed = sum(1 for c in checks if c.passed)
    return DataQualityRun(
        pipeline_run_id=newest.pipeline_run_id,
        checked_at=newest.checked_at,
        passed=passed,
        failed=len(checks) - passed,
        checks=checks,
    )
