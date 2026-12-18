from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_reviewer
from ..models import User
from .mail import MailError, send_new_request_mail, send_review_result_mail
from .models import ConfirmJobType, ConfirmRequest, ConfirmReview, ConfirmReviewAction, ConfirmStatus
from .scheduler import is_within_immediate_notify_window, now_kst

router = APIRouter(prefix="/confirm-requests", tags=["confirm"])


class ConfirmRequestCreate(BaseModel):
    task_name: str = Field(min_length=1, max_length=255)
    task_url: str | None = Field(default=None, max_length=1000)
    file_path: str | None = Field(default=None, max_length=500)
    memo: str | None = None
    job_type: ConfirmJobType | None = None


class ConfirmReviewCreate(BaseModel):
    action: ConfirmReviewAction
    comment: str | None = None


def _require_url_or_path(body: ConfirmRequestCreate) -> None:
    if not body.task_url and not body.file_path:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "업무 URL 또는 파일 경로 중 하나는 입력해야 합니다.")


def _serialize(request: ConfirmRequest, requester: User, reviewer: User | None = None) -> dict:
    return {
        "id": request.id,
        "task_name": request.task_name,
        "task_url": request.task_url,
        "file_path": request.file_path,
        "memo": request.memo,
        "job_type": request.job_type,
        "status": request.status,
        "requester_id": request.requester_id,
        "requester_name": requester.name,
        "created_at": request.created_at,
        "updated_at": request.updated_at,
        "reviews": [
            {
                "action": review.action,
                "comment": review.comment,
                "created_at": review.created_at,
            }
            for review in request.reviews
        ],
    }


def _notify_reviewer(db: Session, request: ConfirmRequest, requester: User) -> None:
    """등록/재제출 직후 호출. 11~16시(KST)면 즉시 발송, 그 외 시간이면
    scheduler.py의 11시 종합 발송에 맡기고 여기서는 아무것도 하지 않는다."""
    if not is_within_immediate_notify_window(now_kst()):
        return
    reviewers = db.query(User).filter(User.role == "reviewer").all()
    if not reviewers:
        return
    for reviewer in reviewers:
        try:
            send_new_request_mail(reviewer.email, request, requester.name)
        except MailError:
            continue  # 한 명에게 실패해도 나머지 발송은 계속
    request.notified_at = now_kst()
    db.commit()


@router.post("", status_code=status.HTTP_201_CREATED)
def create_request(
    body: ConfirmRequestCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    _require_url_or_path(body)
    request = ConfirmRequest(
        requester_id=user.id,
        job_type=(body.job_type.value if body.job_type else user.default_job_type),
        task_name=body.task_name,
        task_url=body.task_url,
        file_path=body.file_path,
        memo=body.memo,
    )
    db.add(request)
    db.commit()
    db.refresh(request)
    _notify_reviewer(db, request, user)
    return _serialize(request, user)


@router.get("/mine")
def list_mine(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    requests = db.scalars(
        select(ConfirmRequest).where(ConfirmRequest.requester_id == user.id)
        .order_by(ConfirmRequest.created_at.desc())
    ).all()
    return [_serialize(r, user) for r in requests]


@router.get("")
def list_all(db: Session = Depends(get_db), _reviewer: User = Depends(require_reviewer)):
    requests = db.scalars(
        select(ConfirmRequest).order_by(ConfirmRequest.created_at.desc())
    ).all()
    requesters = {u.id: u for u in db.query(User).all()}
    return [_serialize(r, requesters[r.requester_id]) for r in requests]


@router.post("/{request_id}/review")
def review_request(
    request_id: int, body: ConfirmReviewCreate,
    db: Session = Depends(get_db), reviewer: User = Depends(require_reviewer),
):
    request = db.get(ConfirmRequest, request_id)
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "요청을 찾을 수 없습니다.")
    if request.status != ConfirmStatus.PENDING.value:
        raise HTTPException(status.HTTP_409_CONFLICT, "이미 처리된 요청입니다.")
    if body.action == ConfirmReviewAction.NEEDS_FIX and not body.comment:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "수정요청에는 코멘트가 필요합니다.")

    request.status = (
        ConfirmStatus.APPROVED.value if body.action == ConfirmReviewAction.APPROVED
        else ConfirmStatus.NEEDS_FIX.value
    )
    db.add(ConfirmReview(request_id=request.id, reviewer_id=reviewer.id, action=body.action.value, comment=body.comment))
    db.commit()
    db.refresh(request)

    requester = db.get(User, request.requester_id)
    try:
        send_review_result_mail(requester.email, request, body.comment)
    except MailError:
        pass  # 검토 자체는 이미 반영됐다 — 메일 실패로 되돌리지 않는다

    return _serialize(request, requester)


@router.post("/{request_id}/resubmit")
def resubmit_request(
    request_id: int, body: ConfirmRequestCreate,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    """수정요청 받은 건을 재작업 후 같은 건으로 다시 올린다 — 새 건을
    만들지 않고 pending으로 되돌려, 이력(reviews)이 한 건에 모이게 한다."""
    request = db.get(ConfirmRequest, request_id)
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "요청을 찾을 수 없습니다.")
    if request.requester_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "본인 요청만 재제출할 수 있습니다.")
    if request.status != ConfirmStatus.NEEDS_FIX.value:
        raise HTTPException(status.HTTP_409_CONFLICT, "수정요청 상태인 건만 재제출할 수 있습니다.")

    _require_url_or_path(body)
    request.task_name = body.task_name
    request.task_url = body.task_url
    request.file_path = body.file_path
    request.memo = body.memo
    if body.job_type:
        request.job_type = body.job_type.value
    request.status = ConfirmStatus.PENDING.value
    request.notified_at = None
    db.commit()
    db.refresh(request)
    _notify_reviewer(db, request, user)
    return _serialize(request, user)
