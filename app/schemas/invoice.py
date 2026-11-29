from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class InvoiceCreate(BaseModel):
    account_id: int
    client_name: str = Field(min_length=1, max_length=255)
    subtotal: Decimal = Field(gt=Decimal("0"), max_digits=12, decimal_places=2)


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    client_name: str
    subtotal: Decimal
    vat_amount: Decimal
    total: Decimal
    status: str
    created_at: datetime