from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.ledger import Account, Invoice, User
from app.schemas.invoice import InvoiceCreate, InvoiceOut
from app.services.invoices import calculate_vat_totals, generate_invoice_pdf

router = APIRouter(prefix="/invoices", tags=["Invoices"])


@router.post("", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(
    payload: InvoiceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    account = db.scalar(
        select(Account).where(Account.id == payload.account_id, Account.user_id == current_user.id)
    )
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")

    vat_amount, total = calculate_vat_totals(payload.subtotal)
    invoice = Invoice(
        account_id=account.id,
        client_name=payload.client_name,
        subtotal=payload.subtotal,
        vat_amount=vat_amount,
        total=total,
        status="DRAFT",
    )
    db.add(invoice)
    db.commit()
    db.refresh(invoice)
    return invoice


@router.get("", response_model=list[InvoiceOut])
def list_invoices(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    stmt = (
        select(Invoice)
        .join(Account)
        .where(Account.user_id == current_user.id)
        .order_by(Invoice.id)
    )
    return list(db.scalars(stmt).all())


@router.get("/{invoice_id}/pdf")
def download_invoice_pdf(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    invoice = db.scalar(
        select(Invoice)
        .join(Account)
        .where(Invoice.id == invoice_id, Account.user_id == current_user.id)
    )
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    pdf_buffer = generate_invoice_pdf(invoice, invoice.account)
    return StreamingResponse(
        pdf_buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="invoice-{invoice.id}.pdf"'},
    )