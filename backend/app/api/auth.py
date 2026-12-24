from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.security import create_access_token, hash_password, verify_password
from app.database.session import get_db
from app.models.entities import User
from app.schemas.dto import LoginRequest, PasswordChange, TokenResponse, UserCreate, UserOut, UserUpdate
from app.services.audit import write_audit

router = APIRouter(prefix="/auth", tags=["auth"])


def _out(user: User) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.query(User).filter(User.username == body.username.strip()).one_or_none()
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    token = create_access_token(user.id, user.role, user.username)
    return TokenResponse(access_token=token, user=_out(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return _out(user)


@router.post("/change-password", response_model=UserOut)
def change_password(
    body: PasswordChange,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    write_audit(db, user, "change_password", "user", user.id, {})
    db.commit()
    db.refresh(user)
    return _out(user)


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _: User = Depends(require_admin)) -> list[UserOut]:
    return [_out(user) for user in db.query(User).order_by(User.username).all()]


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    body: UserCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin),
) -> UserOut:
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status_code=409, detail="Username already exists")
    user = User(
        username=body.username.strip(),
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role=body.role,
        must_change_password=True,
    )
    db.add(user)
    db.flush()
    write_audit(db, actor, "create_user", "user", user.id, {"username": user.username, "role": user.role})
    db.commit()
    db.refresh(user)
    return _out(user)


@router.put("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    body: UserUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin),
) -> UserOut:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if body.role is not None:
        user.role = body.role
    if body.full_name is not None:
        user.full_name = body.full_name
    if body.is_active is not None:
        if user.id == actor.id and not body.is_active:
            raise HTTPException(status_code=400, detail="You cannot disable your own account")
        user.is_active = body.is_active
    if body.password:
        user.password_hash = hash_password(body.password)
        user.must_change_password = True
    db.flush()
    if db.query(User).filter(User.role == "admin", User.is_active.is_(True)).count() == 0:
        db.rollback()
        raise HTTPException(status_code=400, detail="At least one active administrator is required")
    write_audit(db, actor, "update_user", "user", user.id, body.model_dump(exclude_none=True, exclude={"password"}))
    db.commit()
    db.refresh(user)
    return _out(user)
