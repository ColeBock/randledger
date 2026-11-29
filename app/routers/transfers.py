from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.ledger import User
from app.schemas.transfer import TransferCreate, TransferOut
from app.services.transfers import execute_transfer

router = APIRouter(prefix="/transfers", tags=["Transfers"])


@router.post("", response_model=TransferOut, status_code=status.HTTP_201_CREATED)
def create_transfer(
    payload: TransferCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return execute_transfer(
        db=db,
        current_user=current_user,
        payload=payload,
        idempotency_key=idempotency_key,
    )