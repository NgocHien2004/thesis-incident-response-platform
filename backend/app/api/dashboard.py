from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session
from database import get_db
from app.core.dependencies import get_current_user
from app.core.constants import INCIDENT_STATUSES, VERIFICATION_STATUSES
from app.models.user import User
from app.models.incident import Incident, AttackType, IncidentStatusHistory
from app.models.alert import Alert

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

def _avg(values):
    if not values:
        return {"seconds": None, "count": 0}
    return {"seconds": round(sum(values) / len(values)), "count": len(values)}

@router.get("")
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    by_status = dict(db.query(Incident.status, func.count(Incident.id)).group_by(Incident.status).all())
    by_type = dict(db.query(Incident.attack_type, func.count(Incident.id)).group_by(Incident.attack_type).all())
    names = {t.code: t.name_vi for t in db.query(AttackType).all()}
    by_label = db.query(Alert.predicted_label, func.count(Alert.id)).group_by(Alert.predicted_label).all()
    by_ver = dict(db.query(Alert.verification_status, func.count(Alert.id)).group_by(Alert.verification_status).all())
    verified, dismissed = by_ver.get("verified", 0), by_ver.get("dismissed", 0)
    decided = verified + dismissed
    unassigned = db.query(Alert).filter(Alert.incident_id.is_(None)).count()
    # Theo từng nhãn: tỉ lệ bỏ qua = precision vận hành của loại cảnh báo đó (căn cứ chỉnh ngưỡng hoặc tắt cờ nguy hiểm)
    by_label_ver = {}
    for label, st, n in (db.query(Alert.predicted_label, Alert.verification_status, func.count(Alert.id))
                         .group_by(Alert.predicted_label, Alert.verification_status).all()):
        by_label_ver.setdefault(label, {})[st] = n
    dismissal_by_label = []
    for label, v in by_label_ver.items():
        ok, no, un = v.get("verified", 0), v.get("dismissed", 0), v.get("unverified", 0)
        dismissal_by_label.append({"label": label, "verified": ok, "dismissed": no, "unverified": un,
                                   "rate": round(no / (ok + no), 4) if ok + no else None})
    dismissal_by_label.sort(key=lambda x: -(x["verified"] + x["dismissed"] + x["unverified"]))
    # MTTA: từ lúc tạo sự cố đến lần đầu chuyển Đang xử lý. MTTR: từ lúc tạo đến resolved_at, chỉ tính sự cố
    # đang ở Đã xử lý hoặc Đã đóng (mở lại rồi xử lý lại thì resolved_at là lần cuối). Tính bằng Python để chạy
    # đúng trên cả SQL Server lẫn SQLite.
    first_ack = dict(db.query(IncidentStatusHistory.incident_id, func.min(IncidentStatusHistory.changed_at))
                     .filter(IncidentStatusHistory.new_status == "in_progress")
                     .group_by(IncidentStatusHistory.incident_id).all())
    incs = db.query(Incident.id, Incident.status, Incident.created_at, Incident.resolved_at).all()
    mtta = _avg([max((first_ack[i.id] - i.created_at).total_seconds(), 0) for i in incs if i.id in first_ack])
    mttr = _avg([max((i.resolved_at - i.created_at).total_seconds(), 0) for i in incs
                 if i.status in ("resolved", "closed") and i.resolved_at])
    return {
        "incidents_total": sum(by_status.values()),
        "incidents_by_status": {s: by_status.get(s, 0) for s in INCIDENT_STATUSES},
        "incidents_by_attack_type": [{"code": c, "name_vi": names.get(c, c), "count": n}
                                     for c, n in sorted(by_type.items(), key=lambda kv: -kv[1])],
        "alerts_total": sum(n for _, n in by_label),
        "alerts_unassigned": unassigned,
        "alerts_by_label": [{"label": l, "count": n} for l, n in sorted(by_label, key=lambda kv: -kv[1])],
        "alerts_by_verification": {s: by_ver.get(s, 0) for s in VERIFICATION_STATUSES},
        # Tỉ lệ bỏ qua = Bỏ qua / (Đã xác minh + Bỏ qua); chưa có cảnh báo nào được quyết định thì không tính
        "false_positive_rate": round(dismissed / decided, 4) if decided else None,
        "mtta_seconds": mtta["seconds"], "mtta_count": mtta["count"],
        "mttr_seconds": mttr["seconds"], "mttr_count": mttr["count"],
        "dismissal_by_label": dismissal_by_label,
    }