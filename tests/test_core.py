from datetime import date, timedelta
from io import BytesIO

from unittest import TestCase

from data_pipeline.csv_import import read_csv_files
from demo_data.sample import demo
from forecasting.evaluation import backtest, metrics
from inventory.stock import Lot, advance


class CoreTests(TestCase):
    def test_fefo_excludes_expired_lots(self):
        today = date(2026, 12, 7)
        early = Lot("early", 4, today + timedelta(days=1), 1)
        late = Lot("late", 10, today + timedelta(days=7), 1)
        expired = Lot("expired", 9, today, 1)
        stock, waste, short = advance([late, expired, early], today, 6)
        assert [(lot.code, lot.quantity) for lot in stock] == [("late", 8)]
        assert waste == [expired]
        assert short == 0


    def test_csv_import_rejects_duplicate_week(self):
        history = BytesIO(b"week,item,demand\n2026-01-05,A,2\n2026-01-05,A,3\n")
        lots = BytesIO(b"item,lot,quantity,expiry,unit_cost\n")
        with self.assertRaisesRegex(ValueError, "tuần trùng"):
            read_csv_files(history, lots)


    def test_latest_actual_does_not_change_its_forecast(self):
        weeks, demand, _ = demo()
        series = demand["VT01"]
        actual = backtest(series, weeks, 1)
        changed = backtest([*series[:-1], series[-1] + 1000], weeks, 1)
        assert actual[0]["Random Forest"] == changed[0]["Random Forest"]
        assert metrics(changed)[-1]["Bias"] < metrics(actual)[-1]["Bias"]
