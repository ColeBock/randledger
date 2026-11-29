from decimal import Decimal

from pydantic import BaseModel, Field


class TransferCreate(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: Decimal = Field(gt=Decimal("0"), max_digits=12, decimal_places=2)
    reference: str | None = Field(default=None, max_length=255)


class TransferOut(BaseModel):
    idempotency_key: str
    from_account_id: int
    to_account_id: int
    source_currency: str
    target_currency: str
    debited_amount: Decimal
    credited_amount: Decimal
    fx_rate: Decimal
    rate_source: str
    idempotent_replay: bool = False