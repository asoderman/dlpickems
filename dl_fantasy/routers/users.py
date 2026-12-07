from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import User, UserTeam, UserTeamPlayer

router = APIRouter(prefix="/users", tags=["users"])

DbSession = Annotated[Session, Depends(get_db)]


@router.post("", response_model=schemas.User, status_code=status.HTTP_201_CREATED)
def create_user(payload: schemas.UserCreate, db: DbSession) -> User:
    if db.scalar(select(User).where(User.username == payload.username)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this username already exists",
        )
    user = User(username=payload.username, role=payload.role)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this username already exists",
        ) from None
    db.refresh(user)
    return user


@router.get("", response_model=list[schemas.UserSummary])
def list_users(db: DbSession) -> list[User]:
    return list(db.scalars(select(User).order_by(User.id)))


@router.get("/{user_id}", response_model=schemas.User)
def get_user(user_id: int, db: DbSession) -> User:
    user = db.scalar(
        select(User)
        .where(User.id == user_id)
        .options(
            selectinload(User.user_teams)
            .selectinload(UserTeam.roster)
            .selectinload(UserTeamPlayer.player)
        )
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    return user
