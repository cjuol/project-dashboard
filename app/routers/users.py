from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import hash_password, new_api_token, new_password, require_user_api
from app.database import get_db
from app.models import User

router = APIRouter(prefix="/api/users", tags=["users"])


class UserCreate(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    email: str | None = None
    password: str | None = None
    is_admin: bool = False


class UserUpdate(BaseModel):
    email: str | None = None
    is_admin: bool | None = None


class UserRead(BaseModel):
    id: int
    username: str
    email: str | None
    is_admin: bool

    model_config = {"from_attributes": True}


class UserCreateResponse(UserRead):
    password: str
    api_token: str


class PasswordReset(BaseModel):
    password: str | None = None


def require_admin(user: User = Depends(require_user_api)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin only")
    return user


def _validated_password(password: str | None) -> str:
    """Return the provided password (enforced >=8 chars) or a generated one.

    An empty/None password falls back to ``new_password()``, consistent with
    the admin CLI. Explicit short passwords are rejected to match
    ``change_password``."""
    if password and len(password) < 8:
        raise HTTPException(status_code=400, detail="password must be at least 8 characters")
    return password or new_password()


@router.get("", response_model=list[UserRead])
def list_users(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return db.query(User).order_by(User.id).all()


@router.post("", response_model=UserCreateResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    pwd = _validated_password(payload.password)
    user = User(
        username=payload.username,
        email=payload.email,
        password_hash=hash_password(pwd),
        api_token=new_api_token(),
        is_admin=payload.is_admin,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="username already exists")
    db.refresh(user)
    return UserCreateResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        is_admin=user.is_admin,
        password=pwd,
        api_token=user.api_token,
    )


@router.put("/{user_id}", response_model=UserRead)
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    data = payload.model_dump(exclude_unset=True)
    if "is_admin" in data and target.id == admin.id and data["is_admin"] is False:
        raise HTTPException(status_code=400, detail="cannot demote self")
    for key, value in data.items():
        setattr(target, key, value)
    db.commit()
    db.refresh(target)
    return target


@router.post("/{user_id}/reset-password", response_model=UserCreateResponse)
def reset_password(
    user_id: int,
    payload: PasswordReset,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    pwd = _validated_password(payload.password)
    target.password_hash = hash_password(pwd)
    db.commit()
    db.refresh(target)
    return UserCreateResponse(
        id=target.id,
        username=target.username,
        email=target.email,
        is_admin=target.is_admin,
        password=pwd,
        api_token=target.api_token,
    )


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="cannot delete self")
    db.delete(target)
    db.commit()
