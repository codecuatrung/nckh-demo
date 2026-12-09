from datetime import date, timedelta
from math import sin
from random import Random

from config import WEEK
from inventory.stock import Lot

ITEMS = {"VT01": "Bơm tiêm 5 ml", "VT02": "Kim tiêm", "VT03": "Dây truyền dịch", "VT04": "Găng khám"}


def demo():
    rng = Random(42)
    end = date(2026, 11, 30)
    weeks = [end - (103-i)*WEEK for i in range(104)]
    demand = {}
    lots = {}
    for index, item in enumerate(ITEMS):
        base = 40 + index*15
        demand[item] = [max(0, round(base + .28*i + 14*sin(i/8) + rng.gauss(0, 8)))
                        if index != 2 or rng.random() > .30 else 0 for i in range(104)]
        lots[item] = [Lot(f"{item}-A", base*3, end+2*WEEK+timedelta(days=1), 1800+500*index),
                      Lot(f"{item}-B", base*2, end+10*WEEK, 1800+500*index)]
    return weeks, demand, lots
