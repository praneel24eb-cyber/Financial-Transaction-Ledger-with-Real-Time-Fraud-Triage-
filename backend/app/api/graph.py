"""Analyst-only, read-only account network views."""
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from backend.app.api.security import require_analyst_or_admin
from backend.app.services import graph_service as graph

router = APIRouter(prefix="/graph", tags=["Transaction network"],
                   dependencies=[Depends(require_analyst_or_admin)])


class Filters:
    def __init__(
        self, date_from: date | None = None, date_to: date | None = Query(None, lt=date.max),
        minimum: Decimal = Query(Decimal(0), ge=0, max_digits=14, decimal_places=2),
        maximum: Decimal | None = Query(None, ge=0, max_digits=14, decimal_places=2),
        decision: Literal['APPROVE', 'REVIEW', 'ROLLBACK'] | None = None,
        declined: bool = False, example: bool = False,
        through: int | None = Query(None, gt=0, le=2**63-1),
    ):
        if date_from and date_to and date_from > date_to:
            raise HTTPException(422, "Start date must precede the end date.")
        if maximum is not None and minimum > maximum:
            raise HTTPException(422, "Minimum amount exceeds maximum.")
        self.date_from, self.date_to = date_from, date_to
        self.minimum, self.maximum = minimum, maximum
        self.decision, self.declined = decision, declined or decision == 'ROLLBACK'
        self.example, self.through = example, through


@router.get("/network")
def network(filters: Filters = Depends()):
    return graph.network(filters)


def account_view(data, account_id):
    item = next((n for n in data['nodes'] if n['id'] == account_id), None)
    if item is None:
        raise HTTPException(404, "Account has no matching transfers.")
    return item


@router.get("/account/{account_id}")
def account(account_id: int = Path(gt=0), data: dict = Depends(network)):
    key = str(account_id)
    return dict(account=account_view(data, key),
                edges=[e for e in data['edges'] if key in (e['source'], e['target'])])


@router.get("/trace/{account_id}")
def trace(account_id: int = Path(gt=0), data: dict = Depends(network)):
    account_view(data, str(account_id))
    return graph.trace(data, str(account_id))


@router.get("/patterns")
def patterns(data: dict = Depends(network)):
    return graph.patterns(data)
