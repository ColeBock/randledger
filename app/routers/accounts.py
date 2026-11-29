from decimal import Decimal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.ledger import Account, LedgerEntry, User
from app.schemas.account import AccountCreate, AccountOut, DepositRequest

router = APIRouter(prefix="/accounts", tags=["Accounts"])


@router.post("", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
def create_account(
    payload: AccountCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    account = Account(
        user_id=current_user.id,
        currency=payload.currency,
        balance=Decimal("0.00"),
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


@router.get("", response_model=list[AccountOut])
def list_accounts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    stmt = select(Account).where(Account.user_id == current_user.id).order_by(Account.id)
    return list(db.scalars(stmt).all())


@router.post("/{account_id}/deposit", response_model=AccountOut)
def deposit_funds(
    account_id: int,
    payload: DepositRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    account = db.scalar(
        select(Account)
        .where(Account.id == account_id, Account.user_id == current_user.id)
        .with_for_update()
    )
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")

    account.balance += payload.amount
    db.add(
        LedgerEntry(
            account_id=account.id,
            amount=payload.amount,
            entry_type="CREDIT",
            idempotency_key=f"deposit-{uuid4()}",
            reference=payload.reference,
        )
    )
    db.commit()
    db.refresh(account)
    return account