from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import BaseModel, EmailStr, Field, PlainSerializer, ConfigDict

Money = Annotated[Decimal, Field(max_digits=14, decimal_places=2, allow_inf_nan=False),
                  PlainSerializer(lambda value: format(value, ".2f"), return_type=str)]
PositiveId = Annotated[int, Field(gt=0)]
Decision = Literal["APPROVE", "REVIEW", "ROLLBACK"]

class CustomerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    kyc_status: Literal["PENDING", "VERIFIED", "REJECTED"] = "PENDING"

class CustomerResponse(CustomerCreate):
    customer_id: int
    created_at: datetime

class AccountCreate(BaseModel):
    customer_id: PositiveId
    account_type: Literal["SAVINGS", "CURRENT", "WALLET"]
    initial_balance: Money = Field(default=Decimal("0.00"), ge=0)

class AccountResponse(BaseModel):
    account_id: int
    customer_id: int
    account_type: str
    balance: Money
    status: str
    created_at: datetime

class TransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_account_id: PositiveId
    destination_account_id: PositiveId
    amount: Money = Field(gt=0)
    device_id: PositiveId | None = None
    merchant_id: PositiveId | None = None
    isolation_level: Literal["READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE"] = "READ COMMITTED"

class LedgerEntryResponse(BaseModel):
    entry_id: int
    txn_id: int
    account_id: int
    direction: str
    amount: Money
    created_at: datetime

class TransferResponse(BaseModel):
    txn_id: int
    status: Literal["COMMITTED", "ROLLED_BACK"]
    message: str
    risk_score: int
    decision: Decision
    model_version: str
    amount: Money
    source_balance: Money
    destination_balance: Money

class AnalystReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analyst_id: PositiveId
    decision: Literal["CONFIRM_FRAUD", "FALSE_POSITIVE", "ESCALATE"]
    notes: str = Field(default="", max_length=4000)

class AnalystReviewResponse(AnalystReviewCreate):
    review_id: int
    alert_id: int
    reviewed_at: datetime

class AnalystResponse(BaseModel):
    analyst_id: int
    name: str
    role: str | None = None