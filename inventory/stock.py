from dataclasses import dataclass, replace
from datetime import date

from inventory.native_fefo import allocate_stock

@dataclass
class Lot:
    code: str
    quantity: int
    expiry: date
    cost: float


def advance(lots, week, demand):
    expired = [lot for lot in lots if lot.expiry <= week]
    active = sorted((lot for lot in lots if lot.expiry > week and lot.quantity),
                    key=lambda lot: (lot.expiry, lot.code))
    remaining = allocate_stock(active, demand)
    return [lot for lot in active if lot.quantity], expired, remaining


def project(lots, weeks, demand, inbound=()):
    stock = [replace(lot) for lot in lots]
    expired = []
    short = 0
    for week, amount in zip(weeks, demand):
        stock.extend(replace(lot) for arrival, lot in inbound if arrival == week)
        stock, lost, unfilled = advance(stock, week, round(amount))
        expired.extend(lost)
        short += unfilled
    return expired, short
