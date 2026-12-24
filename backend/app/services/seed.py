from app.models.entities import User
from app.core.security import hash_password

from sqlalchemy.orm import Session


def seed_if_empty(db: Session) -> None:
    from app.core.config import settings

    if db.query(User).first() is not None:
        return
    admin = User(
        username=settings.default_admin_username,
        full_name="Administrator",
        password_hash=hash_password(settings.default_admin_password),
        role="admin",
        must_change_password=True,
    )
    operator = User(
        username=settings.default_operator_username,
        full_name="Operations",
        password_hash=hash_password(settings.default_operator_password),
        role="operator",
        must_change_password=True,
    )
    db.add(admin)
    db.add(operator)
    db.commit()
