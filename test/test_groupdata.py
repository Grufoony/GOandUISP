"""Synthetic results for the optional fastest-time mode of groupdata."""

import unittest

import pandas as pd

from goanduisp.core import groupdata


def _result(time, **changes):
    return {
        "Name": "A",
        "Surname": "Swimmer",
        "BirthYear": 2000,
        "Sex": "M",
        "ClubName": "Club 1",
        "CategoryId": "A",
        "Length": 100,
        "StyleId": "S",
        "RaceStatus": "T",
        "RaceTime": time,
        "Point": 10,
        **changes,
    }


class TestGroupData(unittest.TestCase):
    def test_default_keeps_all_valid_attempts(self):
        df = pd.DataFrame([_result("01'02\"00"), _result("00'59\"99")])
        row = groupdata(df).iloc[0]
        self.assertEqual(row["GareDisputate"], 2)
        self.assertEqual(row["Tempo1"], "01'02\"00")
        self.assertEqual(row["Tempo2"], "00'59\"99")

    def test_fastest_preserves_race_order_and_distinguishes_distance_and_style(self):
        df = pd.DataFrame(
            [
                _result("01'00\"01"),
                _result("00'30\"00", Length=50),
                _result("01'10\"00", StyleId="D"),
                _result("00'59\"99"),
                _result("00'55\"00", RaceStatus="D"),
            ],
            index=[0, 1, 2, 0, 1],
        )
        original = df.copy()
        row = groupdata(df, keep_best_time=True).iloc[0]
        self.assertEqual(row["GareDisputate"], 3)
        self.assertEqual(
            [row[f"Gara{i}"] for i in (1, 2, 3)], ["100 SL", "50 SL", "100 Dorso"]
        )
        self.assertEqual(row["Tempo1"], "00'59\"99")
        pd.testing.assert_frame_equal(df, original)

    def test_best_attempt_supplies_time_points_and_jolly_even_with_ties(self):
        df = pd.DataFrame(
            [
                _result("01'00\"00", Point=100),
                _result("00'59\"99", Point=20, RaceStatus="J"),
                _result("00'59\"99", Point=30),
                _result("00'31\"00", Length=50, Point=5),
            ]
        )
        result = groupdata(
            df, by_points=True, use_jolly=True, filterRace="SL", keep_best_time=True
        )
        self.assertEqual(result.iloc[0]["GareDisputate"], 2)
        self.assertEqual(result.iloc[0]["PuntiTotali"], 45)
        self.assertEqual(result.iloc[0]["TempoFiltro"], "00'59\"99")

    def test_independent_athletes_and_clubs_without_a_filter_race(self):
        df = pd.DataFrame(
            [
                _result("01'11\"00", Point=1),
                _result("01'10\"00", Point=2),
                _result("01'09\"00", Point=3, ClubName="Club 2"),
                _result("01'08\"00", Point=4, Name="B"),
            ]
        )
        result = groupdata(df, by_points=True, keep_best_time=True)
        self.assertEqual(result["PuntiTotali"].tolist(), [4, 3, 2])

    def test_zero_does_not_beat_a_positive_time(self):
        df = pd.DataFrame(
            [_result("00'00\"00", Point=99), _result("00'00\"01", Point=7)]
        )
        self.assertEqual(groupdata(df).iloc[0]["GareDisputate"], 2)
        row = groupdata(df, keep_best_time=True).iloc[0]
        self.assertEqual(row["GareDisputate"], 1)
        self.assertEqual(row["Tempo1"], "00'00\"01")

    def test_unusable_times_do_not_interrupt_other_results(self):
        df = pd.DataFrame(
            [
                _result("NT"),
                _result(1234),
                _result("00x01x23"),
                _result("00'01\"23 extra"),
                _result("00'60\"00", Length=50),
                _result("99'99\"99", Name="B"),
                _result("01'08\"03", Point=12),
                _result("01'10\"03", Point=15),
            ]
        )
        self.assertEqual(groupdata(df)["GareDisputate"].sum(), len(df))
        result = groupdata(df, by_points=True, filterRace="SL", keep_best_time=True)
        self.assertEqual(len(result), 1)
        self.assertEqual(result.iloc[0]["GareDisputate"], 1)
        self.assertEqual(result.iloc[0]["PuntiTotali"], 12)
        self.assertEqual(result.iloc[0]["TempoFiltro"], "01'08\"03")

    def test_no_usable_time(self):
        df = pd.DataFrame(
            [_result(None), _result(" "), _result("00'10\"00", RaceStatus="A")]
        )
        for by_points in (False, True):
            with self.subTest(by_points=by_points):
                result = groupdata(df, by_points=by_points, keep_best_time=True)
                self.assertTrue(result.empty)
                self.assertIn("GareDisputate", result)
