from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ledger import Account, LedgerEntry, User
from app.schemas.transfer import TransferCreate, TransferOut
from app.services.fx import get_fx_rate


def execute_transfer(
    db: Session,
    current_user: User,
    payload: TransferCreate,
    idempotency_key: str,
) -> TransferOut:
    # 1. Idempotency check: if this key was already processed, return the original receipt
    existing_entries = list(
        db.scalars(
            select(LedgerEntry).where(LedgerEntry.idempotency_key == idempotency_key)
        ).all()
    )
    if existing_entries:
        debit = next((e for e in existing_entries if e.entry_type == "DEBIT"), None)
        credit = next((e for e in existing_entries if e.entry_type == "CREDIT"), None)
        if not debit or not credit:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency key already used by another operation",
            )
        from_acc = db.get(Account, debit.account_id)
        to_acc = db.get(Account, credit.account_id)
        if not from_acc or from_acc.user_id != current_user.id or not to_acc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency key already used",
            )
        implied_rate = (credit.amount / debit.amount).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        return TransferOut(
            idempotency_key=idempotency_key,
            from_account_id=from_acc.id,
            to_account_id=to_acc.id,
            source_currency=from_acc.currency,
            target_currency=to_acc.currency,
            debited_amount=debit.amount,
            credited_amount=credit.amount,
            fx_rate=implied_rate,
            rate_source="idempotent_replay",
            idempotent_replay=True,
        )

    if payload.from_account_id == payload.to_account_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot transfer to the same account",
        )

    # 2. Lock both account rows in consistent ID order to prevent deadlocks
    account_ids = sorted([payload.from_account_id, payload.to_account_id])
    locked_accounts = list(
        db.scalars(
            select(Account)
            .where(Account.id.in_(account_ids))
            .order_by(Account.id)
            .with_for_update()
        ).all()
    )
    accounts_by_id = {acc.id: acc for acc in locked_accounts}

    from_account = accounts_by_id.get(payload.from_account_id)
    to_account = accounts_by_id.get(payload.to_account_id)

    if not from_account or not to_account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or both accounts not found",
        )
    if from_account.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not own the source account",
        )
    if from_account.balance < payload.amount:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Insufficient funds",
        )

    # 3. Convert currency using Decimal math
    fx_rate, rate_source = get_fx_rate(from_account.currency, to_account.currency)
    credited_amount = (payload.amount * fx_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    # 4. Update balances and write immutable double-entry ledger rows atomically
    try:
        from_account.balance -= payload.amount
        to_account.balance += credited_amount

        db.add_all(
            [
                LedgerEntry(
                    account_id=from_account.id,
                    amount=payload.amount,
                    entry_type="DEBIT",
                    idempotency_key=idempotency_key,
                    reference=payload.reference,
                ),
                LedgerEntry(
                    account_id=to_account.id,
                    amount=credited_amount,
                    entry_type="CREDIT",
                    idempotency_key=idempotency_key,
                    reference=payload.reference,
                ),
            ]
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return TransferOut(
        idempotency_key=idempotency_key,
        from_account_id=from_account.id,
        to_account_id=to_account.id,
        source_currency=from_account.currency,
        target_currency=to_account.currency,
        debited_amount=payload.amount,
        credited_amount=credited_amount,
        fx_rate=fx_rate,
        rate_source=rate_source,
        idempotent_replay=False,
    )