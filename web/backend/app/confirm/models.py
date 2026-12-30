"""컨펌(검토요청) 시스템 데이터 모델.

흐름: 담당자가 작성해 임시저장(draft, 본인만 보임) -> 제출하면 팀장에게
보이는 대기 상태(pending) -> 팀장/마스터가 검토(approved 또는
needs_fix) -> needs_fix(반려)면 담당자가 재작업 후 같은 건을 재제출해
다시 pending으로 돌아간다(새 건을 만들지 않는다 — 한 업무에 대한 이력이
한 곳에 모이도록). draft와 needs_fix 상태는 담당자가 직접 폐기(삭제)할
수도 있다.

notified_at은 "이 pending 상태에 대해 팀장에게 이미 메일을 보냈는지"를
표시한다 — 등록/재제출 시점에 null로 돌아가고, 즉시발송이든 11시 종합
발송이든 실제로 메일에 담겨 나가면 그 시각으로 채워진다. 같은 pending
건이 두 경로(즉시+종합) 모두에서 중복 발송되는 걸 막는 용도."""
import enum
from datetime import datetime, timezone

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base
from ..models import UTCDateTime


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def has_real_email(user: "User") -> bool:
    """실제 메일 발송 대상 필터 — "team"/"plan"/"design" 같은 아이디 로그인
    테스트 계정(role은 real signup과 동일해도 email 칸엔 실제 주소가 아닌
    문자열이 들어있다)에겐 보내지 않는다. 실제 가입(화이트리스트 이메일)
    계정만 "@"가 있는 진짜 주소 형식이라 이걸로 걸러낼 수 있다."""
    return "@" in user.email


class ConfirmJobType(str, enum.Enum):
    PLANNER = "planner"
    DESIGNER = "designer"


class ConfirmStatus(str, enum.Enum):
    DRAFT = "draft"
    PENDING = "pending"
    APPROVED = "approved"
    NEEDS_FIX = "needs_fix"


class ConfirmReviewAction(str, enum.Enum):
    APPROVED = "approved"
    NEEDS_FIX = "needs_fix"


class ConfirmRequest(Base):
    __tablename__ = "confirm_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    job_type: Mapped[str] = mapped_column(String(20))
    task_name: Mapped[str] = mapped_column(String(255))
    task_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(1600), nullable=True)
    memo: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=ConfirmStatus.PENDING.value, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow, onupdate=_utcnow)
    notified_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    # 컨펌대기 상태로 오래(장기 미처리) 방치됐을 때 리마인드 메일을 몇 번
    # 보냈는지가 아니라 "마지막으로 언제 리마인드했는지"만 기록한다 —
    # 등록/재제출 시 notified_at처럼 null로 되돌리지 않고, 검토가 끝나면
    # (status가 pending을 벗어나면) 더 이상 안 쓰이는 값이라 그대로 둬도 된다.
    last_reminded_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    reviews: Mapped[list["ConfirmReview"]] = relationship(
        back_populates="request", order_by="ConfirmReview.created_at",
    )


class ConfirmReview(Base):
    """팀장/마스터의 검토 액션 이력 — 재제출될 때마다 쌓여 몇 번 오갔는지
    그대로 드러난다."""

    __tablename__ = "confirm_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("confirm_requests.id"), index=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(20))
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_utcnow)
    # 팀장이 "수정취소"/"컨펌취소"로 이 처리를 되돌렸는지 — 되돌려도
    # 기록은 지우지 않고 이 플래그만 세운다. 카드 본문에는 더 이상 보이지
    # 않지만(활성 처리가 아니므로) 이력 팝업에는 "취소됨"으로 계속 남는다.
    reverted: Mapped[bool] = mapped_column(Boolean, default=False)

    request: Mapped["ConfirmRequest"] = relationship(back_populates="reviews")
