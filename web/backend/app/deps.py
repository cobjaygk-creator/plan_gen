from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .config import ADMIN_EMAILS
from .database import get_db
from .models import User


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user_id = request.session.get("user_id")
    if user_id is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "로그인이 필요합니다.")
    user = db.get(User, user_id)
    if user is None:
        request.session.clear()  # stale session pointing at a deleted account
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "로그인이 필요합니다.")
    # SessionMiddleware는 session이 "변경"된 요청에만 쿠키를 다시 써서
    # 서명 타임스탬프와 만료 시계를 갱신한다 — 그냥 읽기만 하면 로그인한
    # 순간부터 고정된 SESSION_MAX_AGE_SECONDS 뒤에 무조건 로그아웃된다.
    # 매 요청마다 다시 써서, 계속 쓰는 동안은 세션이 갱신되는 슬라이딩
    # 방식으로 만든다(완전히 손을 놓은 세션만 그 뒤로 만료된다).
    request.session["user_id"] = user_id
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """접속 통계처럼 로그인한 다른 계정에게까지 보여주면 안 되는 화면용 —
    프런트의 AdminRoute(ADMIN_EMAILS 기준)와 같은 계정들만 통과시킨다.
    기존 관리자 전용 화면(기획서 생성 등)은 로그인만 요구하고 프런트에서만
    숨겨왔지만, 다른 계정의 접속 IP가 노출되는 이 화면은 서버 쪽에서도
    실제로 막는다."""
    if user.email not in ADMIN_EMAILS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "관리자만 볼 수 있습니다.")
    return user


def require_reviewer(user: User = Depends(get_current_user)) -> User:
    """컨펌 시스템에서 전체 요청 조회 + 승인/수정요청 액션은 팀장과
    마스터 담당자(User.role == "reviewer")만 할 수 있다."""
    if user.role != "reviewer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "검토 권한이 없습니다.")
    return user


def get_current_user_optional(request: Request, db: Session = Depends(get_db)) -> User | None:
    """업계동향/타사 이벤트/타사 사이트처럼 로그인 없이도 열람 가능한
    엔드포인트용 — 세션이 없거나 만료됐어도 401을 던지지 않고 None을
    돌려준다. 화면 쪽 접근 제어(어떤 메뉴를 보여줄지)는 프런트가 하고,
    여기서는 "로그인 자체를 요구하지 않는다"만 보장한다."""
    user_id = request.session.get("user_id")
    if user_id is None:
        return None
    user = db.get(User, user_id)
    if user is None:
        request.session.clear()
        return None
    request.session["user_id"] = user_id  # get_current_user와 동일한 슬라이딩 갱신
    return user
