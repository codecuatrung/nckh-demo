from math import ceil

from config import WEEK
from inventory.stock import Lot, project


def _apply_moq(order: int, pack: int, moq: int) -> int:
    if order <= 0 or moq <= 0:
        return order
    min_packs = ceil(moq / pack) * pack
    return max(order, min_packs)


def purchase(policy, lots, pending, week, predictions, mean, lead, pack, reserve, shelf, target, cost, moq=0):
    window = lead + 1
    need = mean * window if policy == "A" else sum(predictions[:window])
    available = sum(lot.quantity for lot in lots if lot.expiry > week)
    available += sum(lot.quantity for _, lot in pending)
    order = _apply_moq(max(0, ceil((need + reserve - available) / pack)) * pack, pack, moq)
    if policy != "C":
        return order
    dates = [week + i * WEEK for i in range(len(predictions))]
    arrival = week + lead * WEEK
    limit = max(order, _apply_moq(ceil((sum(predictions[:window]) + reserve) / pack) * pack, pack, moq))
    demand = sum(round(value) for value in predictions[:window])

    def filled(packs):
        qty = packs * pack
        inbound = [*pending, (arrival, Lot("Mới", qty, arrival + shelf * WEEK, cost))] if qty > 0 else list(pending)
        _, short = project(lots, dates[:window], predictions[:window], inbound)
        return demand - short

    # With fixed FEFO priority, extra units cannot lower projected expiry cost.
    # Find the smallest pack count that reaches the target or maximum attainable fill.
    low, high = 0, limit // pack
    goal = min(ceil(target * demand), filled(high))
    while low < high:
        middle = (low + high) // 2
        if filled(middle) >= goal:
            high = middle
        else:
            low = middle + 1
    chosen = low * pack
    return _apply_moq(chosen, pack, moq)
