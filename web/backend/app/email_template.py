"""시스템 메일(가입 인증, 컨펌 알림)이 공유하는 HTML 뼈대 — 메일 클라이언트는
flex/grid를 지원하지 않으므로 테이블 레이아웃 + 인라인 스타일만 쓴다."""

_ACCENT = "#0052cc"

_JOB_TYPE_CHIP = {
    "planner": ("#eff6ff", "#1d4ed8", "기획"),
    "designer": ("#fdf2f8", "#be185d", "디자인"),
}


def render_email(preheader: str, body_html: str) -> str:
    """상단 브랜드 바 + 흰 카드 + 하단 안내 문구로 된 공통 틀. preheader는
    받은메일함 미리보기 줄에 뜨는 숨김 텍스트."""
    return (
        '<!doctype html><html><head><meta charset="utf-8"></head>'
        '<body style="margin:0;padding:0;background:#f1f3f6;'
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;\">"
        f'<span style="display:none;max-height:0;overflow:hidden;">{preheader}</span>'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="background:#f1f3f6;padding:32px 16px;"><tr><td align="center">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="max-width:560px;background:#ffffff;border-radius:12px;overflow:hidden;">'
        f'<tr><td style="background:{_ACCENT};padding:18px 28px;">'
        '<span style="color:#fff;font-size:15px;font-weight:700;letter-spacing:.2px;">UX Insight</span>'
        "</td></tr>"
        f'<tr><td style="padding:28px 28px 8px;color:#172b4d;font-size:14px;line-height:1.6;">{body_html}</td></tr>'
        '<tr><td style="padding:16px 28px 28px;color:#97a0af;font-size:12px;">'
        "이 메일은 UX Insight 시스템에서 자동 발송되었습니다."
        "</td></tr>"
        "</table></td></tr></table></body></html>"
    )


def button(url: str, label: str = "바로가기") -> str:
    return (
        f'<p style="margin:20px 0 4px;"><a href="{url}" '
        f'style="display:inline-block;padding:11px 22px;background:{_ACCENT};color:#ffffff;'
        'text-decoration:none;border-radius:8px;font-weight:700;font-size:14px;">'
        f"{label}</a></p>"
    )


def job_type_chip(job_type: str, fallback_label: str) -> str:
    bg, fg, label = _JOB_TYPE_CHIP.get(job_type, ("#eef0f3", "#44546f", fallback_label))
    return (
        f'<span style="display:inline-block;padding:2px 10px;border-radius:999px;'
        f'background:{bg};color:{fg};font-size:12px;font-weight:700;">{label}</span>'
    )


def comment_box(label: str, comment: str) -> str:
    """팀장 반려 코멘트 등, 눈에 띄어야 하는 코멘트를 강조 박스로."""
    return (
        '<div style="margin-top:12px;padding:12px 14px;background:#fef2f2;border-radius:8px;">'
        f'<div style="font-size:12px;font-weight:700;color:#b91c1c;">{label}</div>'
        f'<p style="margin:4px 0 0;color:#7a271a;">{comment}</p>'
        "</div>"
    )
