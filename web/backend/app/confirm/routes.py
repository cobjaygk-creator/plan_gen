import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import CONFIRM_UPLOAD_DIR
from ..database import get_db
from ..deps import get_current_user, require_reviewer
from ..models import User
from .mail import MailError, send_new_request_mail, send_request_discarded_mail, send_review_result_mail
from .models import (
    ConfirmJobType, ConfirmRequest, ConfirmReview, ConfirmReviewAction, ConfirmStatus, has_real_email,
)
from .scheduler import is_within_immediate_notify_window, now_kst

router = APIRouter(prefix="/confirm-requests", tags=["confirm"])

_ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
_MAX_UPLOAD_BYTES = 8 * 1024 * 1024


@router.post("/uploads")
def upload_comment_image(file: UploadFile, _user: User = Depends(get_current_user)) -> dict:
    if file.content_type not in _ALLOWED_IMAGE_TYPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "이미지 파일(png/jpg/gif/webp)만 첨부할 수 있습니다.")
    ext = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}[file.content_type]
    data = file.file.read(_MAX_UPLOAD_BYTES + 1)
    if len(data) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "이미지는 8MB 이하만 첨부할 수 있습니다.")
    name = f"{uuid.uuid4().hex}.{ext}"
    (CONFIRM_UPLOAD_DIR / name).write_bytes(data)
    return {"url": f"/data/confirm-uploads/{name}"}


class ConfirmRequestCreate(BaseModel):
    task_name: str = Field(min_length=1, max_length=255)
    task_url: str | None = Field(default=None, max_length=1000)
    # 프런트에서 최대 3개까지 줄바꿈으로 join해 보낸다("500*3 + 줄바꿈 2개" 여유).
    file_path: str | None = Field(default=None, max_length=1600)
    memo: str | None = None
    job_type: ConfirmJobType | None = None


class ConfirmReviewCreate(BaseModel):
    action: ConfirmReviewAction
    comment: str | None = None


def _require_url_or_path(body: ConfirmRequestCreate) -> None:
    if not body.task_url and not body.file_path:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "업무 URL 또는 파일 경로 중 하나는 입력해야 합니다.")


def _serialize(request: ConfirmRequest, requester: User, users_by_id: dict[int, User] | None = None) -> dict:
    def reviewer_name(review: ConfirmReview) -> str | None:
        if users_by_id is None:
            return None
        reviewer = users_by_id.get(review.reviewer_id)
        return reviewer.name if reviewer else None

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
                "reverted": review.reverted,
                "reviewer_name": reviewer_name(review),
            }
            for review in request.reviews
        ],
    }


def _notify_reviewer(db: Session, request: ConfirmRequest, requester: User, *, always_immediate: bool = False) -> None:
    """등록/재제출 직후 호출. 11~16시(KST)면 즉시 발송, 그 외 시간이면
    scheduler.py의 11시 종합 발송에 맡기고 여기서는 아무것도 하지 않는다.
    단, 재제출(always_immediate=True)은 팀장이 수정요청을 내린 직후라
    시간대와 무관하게 항상 즉시 발송한다."""
    if not always_immediate and not is_within_immediate_notify_window(now_kst()):
        return
    reviewers = [u for u in db.query(User).filter(User.role == "reviewer").all() if has_real_email(u)]
    if not reviewers:
        return
    sent_count = 0
    for reviewer in reviewers:
        try:
            send_new_request_mail(reviewer.email, request, requester.name)
            sent_count += 1
        except MailError:
            continue  # 한 명에게 실패해도 나머지 발송은 계속
    if sent_count == 0:
        # 전원 발송 실패 — notified_at을 찍으면 다음날 11시 종합발송
        # 대상(notified_at IS NULL)에서도 영원히 빠져 알림이 완전히
        # 유실된다. null로 남겨 11시 종합발송 때 재시도되게 한다.
        return
    request.notified_at = now_kst()
    db.commit()


@router.post("", status_code=status.HTTP_201_CREATED)
def create_request(
    body: ConfirmRequestCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    """항상 임시저장(draft)으로 만든다 — 팀장에게는 보이지 않고, 담당자가
    별도로 제출(submit)해야 비로소 pending이 돼 검토 대상이 된다."""
    _require_url_or_path(body)
    job_type = body.job_type.value if body.job_type else user.default_job_type
    if not job_type:
        # 요청에 job_type을 안 넘겼고 계정에 기본 직무도 없는 경우 — DB
        # 컬럼이 NOT NULL이라 이대로 두면 500(IntegrityError)으로 떨어진다.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "기획/디자인 구분을 선택해야 합니다.")
    request = ConfirmRequest(
        requester_id=user.id,
        job_type=job_type,
        task_name=body.task_name,
        task_url=body.task_url,
        file_path=body.file_path,
        memo=body.memo,
        status=ConfirmStatus.DRAFT.value,
    )
    db.add(request)
    db.commit()
    db.refresh(request)
    return _serialize(request, user)


@router.patch("/{request_id}")
def update_draft(
    request_id: int, body: ConfirmRequestCreate,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    """임시저장 상태인 내용을 수정한다 — 제출 전까지는 몇 번이든 고칠 수
    있다."""
    request = db.get(ConfirmRequest, request_id)
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "요청을 찾을 수 없습니다.")
    if request.requester_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "본인 요청만 수정할 수 있습니다.")
    if request.status != ConfirmStatus.DRAFT.value:
        raise HTTPException(status.HTTP_409_CONFLICT, "임시저장 상태인 건만 수정할 수 있습니다.")

    _require_url_or_path(body)
    request.task_name = body.task_name
    request.task_url = body.task_url
    request.file_path = body.file_path
    request.memo = body.memo
    if body.job_type:
        request.job_type = body.job_type.value
    db.commit()
    db.refresh(request)
    return _serialize(request, user)


@router.post("/{request_id}/submit")
def submit_draft(
    request_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    """임시저장 건을 팀장에게 제출한다 — 이 시점부터 비로소 대기(pending)
    상태가 돼 검토 대상이 되고, 팀장 알림 메일 대상이 된다."""
    request = db.get(ConfirmRequest, request_id)
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "요청을 찾을 수 없습니다.")
    if request.requester_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "본인 요청만 제출할 수 있습니다.")
    if request.status != ConfirmStatus.DRAFT.value:
        raise HTTPException(status.HTTP_409_CONFLICT, "임시저장 상태인 건만 제출할 수 있습니다.")

    request.status = ConfirmStatus.PENDING.value
    request.notified_at = None
    db.commit()
    db.refresh(request)
    _notify_reviewer(db, request, user)
    return _serialize(request, user)


@router.delete("/{request_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_request(
    request_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    """임시저장 또는 반려(수정요청) 상태인 건을 완전히 폐기한다. 이미
    제출돼 팀장이 보고 있는(pending) 건이나 승인된 건은 폐기할 수 없다."""
    request = db.get(ConfirmRequest, request_id)
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "요청을 찾을 수 없습니다.")
    if request.requester_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "본인 요청만 삭제할 수 있습니다.")
    if request.status not in (ConfirmStatus.DRAFT.value, ConfirmStatus.NEEDS_FIX.value):
        raise HTTPException(status.HTTP_409_CONFLICT, "임시저장 또는 반려 상태인 건만 삭제할 수 있습니다.")

    # needs_fix(반려) 건을 재제출 없이 폐기하는 거라면, 그 반려를 내린
    # 팀장은 이 건이 재작업 중인지 포기됐는지 알 길이 없다 — 지우기
    # 전에 마지막 처리자를 기억해뒀다가 삭제 뒤 알린다.
    last_reviewer_id: int | None = None
    if request.status == ConfirmStatus.NEEDS_FIX.value:
        last_review = max(request.reviews, key=lambda r: r.created_at, default=None)
        if last_review is not None:
            last_reviewer_id = last_review.reviewer_id
    task_name = request.task_name

    for review in list(request.reviews):
        db.delete(review)
    db.delete(request)
    db.commit()

    if last_reviewer_id is not None:
        reviewer = db.get(User, last_reviewer_id)
        if reviewer is not None and has_real_email(reviewer):
            try:
                send_request_discarded_mail(reviewer.email, task_name, user.name)
            except MailError:
                pass
    return None


@router.get("/mine")
def list_mine(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    requests = db.scalars(
        select(ConfirmRequest).where(ConfirmRequest.requester_id == user.id)
        .order_by(ConfirmRequest.created_at.desc())
    ).all()
    users_by_id = {u.id: u for u in db.query(User).all()}
    return [_serialize(r, user, users_by_id) for r in requests]


@router.get("")
def list_all(db: Session = Depends(get_db), _reviewer: User = Depends(require_reviewer)):
    """임시저장(draft) 건은 아직 제출 전이라 팀장에게 보이면 안 된다."""
    requests = db.scalars(
        select(ConfirmRequest)
        .where(ConfirmRequest.status != ConfirmStatus.DRAFT.value)
        .order_by(ConfirmRequest.created_at.desc())
    ).all()
    requesters = {u.id: u for u in db.query(User).all()}
    return [_serialize(r, requesters[r.requester_id], requesters) for r in requests]


@router.post("/{request_id}/review")
def review_request(
    request_id: int, body: ConfirmReviewCreate,
    db: Session = Depends(get_db), reviewer: User = Depends(require_reviewer),
):
    request = db.get(ConfirmRequest, request_id)
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "요청을 찾을 수 없습니다.")
    if request.status not in (ConfirmStatus.PENDING.value, ConfirmStatus.NEEDS_FIX.value):
        raise HTTPException(status.HTTP_409_CONFLICT, "이미 처리된 요청입니다.")
    if request.status == ConfirmStatus.NEEDS_FIX.value and body.action != ConfirmReviewAction.APPROVED:
        # 수정요청 상태에서 팀장이 할 수 있는 건 승인완료뿐이다(다시
        # 수정요청하는 건 의미가 없다) — 재검토가 필요하면 /revert로
        # 미승인으로 되돌린 뒤 다시 검토해야 한다.
        raise HTTPException(status.HTTP_409_CONFLICT, "수정요청 상태인 건은 승인만 할 수 있습니다.")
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
    if has_real_email(requester):
        try:
            send_review_result_mail(requester.email, request, body.comment)
        except MailError:
            pass  # 검토 자체는 이미 반영됐다 — 메일 실패로 되돌리지 않는다

    users_by_id = {u.id: u for u in db.query(User).all()}
    return _serialize(request, requester, users_by_id)


@router.post("/{request_id}/revert")
def revert_needs_fix(
    request_id: int, db: Session = Depends(get_db), _reviewer: User = Depends(require_reviewer),
):
    """팀장이 자신이 내린 수정요청/컨펌완료 처리를 취소하고 다시
    컨펌대기(pending) 상태로 되돌린다. 담당자에게 이미 알림이 간 건이라
    재알림은 보내지 않는다. 취소하는 거라 카드 본문(활성 처리 표시)에는
    더 이상 보이지 않아야 하지만, 기록 자체는 지우지 않고 reverted=True로
    표시만 해 이력 팝업에서는 "취소됨"으로 계속 조회할 수 있게 한다."""
    request = db.get(ConfirmRequest, request_id)
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "요청을 찾을 수 없습니다.")
    if request.status not in (ConfirmStatus.NEEDS_FIX.value, ConfirmStatus.APPROVED.value):
        raise HTTPException(status.HTTP_409_CONFLICT, "수정요청 또는 컨펌완료 상태인 건만 취소할 수 있습니다.")

    last_review = (
        db.query(ConfirmReview)
        .filter(ConfirmReview.request_id == request.id)
        .order_by(ConfirmReview.created_at.desc())
        .first()
    )
    if last_review is not None:
        last_review.reverted = True

    request.status = ConfirmStatus.PENDING.value
    db.commit()
    db.refresh(request)

    requester = db.get(User, request.requester_id)
    users_by_id = {u.id: u for u in db.query(User).all()}
    return _serialize(request, requester, users_by_id)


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
    if body.memo:
        # 재제출 시 단 메모는 request.memo를 덮어써 이전 내용이 사라지고,
        # 팀장 쪽에는 그 코멘트를 볼 방법이 없었다 — 이력(reviews)에도
        # 남겨 팀장이 "재요청하며 뭐라고 썼는지" 확인할 수 있게 한다.
        # action="resubmitted"는 ConfirmReviewAction(팀장 전용 승인/반려
        # 액션)과 별개의 값이라 /review 엔드포인트 입력으로는 들어올 수
        # 없다 — 여기서만 직접 생성한다.
        db.add(ConfirmReview(request_id=request.id, reviewer_id=user.id, action="resubmitted", comment=body.memo.strip()))
    db.commit()
    db.refresh(request)
    _notify_reviewer(db, request, user, always_immediate=True)
    users_by_id = {u.id: u for u in db.query(User).all()}
    return _serialize(request, user, users_by_id)
