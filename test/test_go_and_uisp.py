"""
This file contains the tests for the go_and_uisp.py module.
"""

import hashlib
import sqlite3
import warnings
from contextlib import closing
from datetime import datetime

import pandas as pd
import pytest
from pypdf import PdfReader

from gasx_writer import EVENT_ID, SCHEMA, write_gasx
from goanduisp import gasx
from goanduisp.core import (
    TOP_350,
    TOP_ALL_IN,
    get_category,
    get_counts,
    groupdata,
    is_jolly,
    is_valid,
    merge_relay_clubs,
    multiple_jolly,
    rank_teams,
    shrink,
    time_to_int,
    top_rankings,
)
from goanduisp.gasx import (
    ENTRY_COLUMNS,
    RACE_COLUMNS,
    RESULT_COLUMNS,
    estimate_heats,
    format_duration,
    is_gasx,
    race_order,
    read_entries,
    read_races,
    read_results,
    read_sessions,
    reorder_races,
    sort_races,
)
from goanduisp.io import import_df, save_estimate_pdf
from goanduisp.portal import (
    RESOCONTO_COLUMNS,
    ambiguous_names,
    convert_resoconto,
    output_prefix,
    read_resoconto,
    save_dbmeeting,
    split_name,
)

NOW = datetime.now()
if NOW.month > 9:
    NOW = NOW.replace(year=NOW.year + 1)
CSV_FILE = "./test/synthetic_race_data.csv"
GASX_FILE = "./test/synthetic_race_data.GasX"
# The number of columns of the GoAndSwim results export
N_EXPORT_COLUMNS = 30


@pytest.fixture(params=[CSV_FILE, GASX_FILE], ids=["csv", "gasx"])
def input_dataset(request):
    """The same synthetic results, read from the CSV export and from the GoAndSwim file."""
    return import_df(request.param)


def _result(member_id: str, session: str, club: str, **values) -> dict:
    """A result in the format of the GoAndSwim results export, individual by default."""
    row = {
        "EventRaceMemberId": member_id,
        "ClubName": club,
        "AthleteId": None,
        "Fullname": None,
        "Sex": None,
        "BirthYear": None,
        "RelayTeamId": None,
        "RelayTeamName": None,
        "CategoryId": "R",
        "Description": "50 FARFALLA RAGAZZI MASCHI",
        "StyleId": "F",
        "Length": 50,
        "PoolSize": 25,
        "RaceId": "race-50F-" + session,
        "RaceLevel": "D",
        "InternalGroupNr": "001",
        "LaneNr": 4,
        "OfficialTime": "00'40\"00",
        "RaceTime": "00'33\"50",
        "FinalPosition": 1,
        "CalculationFlag": None,
        "RaceStatus": "T",
        "Point": 50,
        "Point2": 0,
        "RelayTeamSubtitle": None,
        "RelayTeamMemberCount": None,
        "AthleteCategoryId": None,
        "Name": None,
        "Surname": None,
        "FiscalCode": None,
        "SessionName": session,
    }
    row.update(values)
    return row


def _athlete(athlete_id: str, surname: str, name: str) -> dict:
    """The athlete columns of an individual result."""
    return {
        "AthleteId": athlete_id,
        "Fullname": f"{surname} {name}",
        "Surname": surname,
        "Name": name,
        "Sex": "M",
        "BirthYear": 2012,
        "AthleteCategoryId": "R",
    }


def _relay(team_id: str, club: str) -> dict:
    """The relay columns of a relay result."""
    return {
        "RelayTeamId": team_id,
        "RelayTeamName": club,
        "RelayTeamSubtitle": "ROSSI MARIO - BIANCHI LUCA - VERDI ANNA - NERI SARA",
        "RelayTeamMemberCount": 4,
        "Description": "4X50 STILE LIBERO RAGAZZI X-STAFFETTE MISTE",
        "StyleId": "S",
        "RaceTime": "02'10\"05",
        "OfficialTime": "02'15\"00",
    }


ROSSI = _athlete("rossi", "ROSSI", "MARIO")
BIANCHI = _athlete("bianchi", "BIANCHI", "LUCA")
VERDI = _athlete("verdi", "VERDI", "PIETRO")
TAPPA_1 = "1a TAPPA"
TAPPA_2 = "2a TAPPA"
# Two sessions, three real clubs ("CLUB Y A" is a club whose own name ends with a letter) and
# the two relay teams of "CLUB X", stored by GoAndSwim as the clubs "CLUB X A" and "CLUB X B".
RESULTS = pd.DataFrame(
    [
        _result("m01", TAPPA_1, "CLUB X", **ROSSI),
        _result("m02", TAPPA_1, "CLUB X", **BIANCHI, RaceTime="00'35\"01", Point=45),
        _result("m03", TAPPA_1, "CLUB Y A", **VERDI, RaceTime="00'36\"20", Point=40),
        _result(
            "m04",
            TAPPA_1,
            "CLUB X A",
            **_relay("teamA", "CLUB X A"),
            RaceId="race-relay",
            Point=12,
        ),
        _result(
            "m05",
            TAPPA_1,
            "CLUB X B",
            **_relay("teamB", "CLUB X B"),
            RaceId="race-relay",
            Point=10,
        ),
        _result("m06", TAPPA_2, "CLUB X", **ROSSI, RaceTime="00'33\"10", Point=50),
        # disqualified
        _result("m07", TAPPA_2, "CLUB X", **BIANCHI, RaceStatus="S", Point=None),
        # absent
        _result(
            "m08",
            TAPPA_2,
            "CLUB Y A",
            **VERDI,
            RaceStatus=None,
            CalculationFlag="A",
            RaceTime=None,
            LaneNr=None,
            Point=None,
        ),
    ]
)


@pytest.fixture(name="gasx_file")
def fixture_gasx_file(tmp_path):
    """A GoAndSwim file containing RESULTS, with a name that needs escaping in a URI."""
    path = tmp_path / "Young Challenge #1 100% ok?.GasX"
    write_gasx(RESULTS, path)
    return path


def test_get_category_male():
    """
    This function tests the get_category function for male athletes.
    GIVEN a male athlete's sex and year of birth
    WHEN the function is called
    THEN it returns the correct category.
    """
    current_year = NOW.year
    assert get_category("M", current_year - 20) == "A"
    assert get_category("M", current_year - 18) == "J"
    assert get_category("M", current_year - 16) == "R"
    assert get_category("M", current_year - 14) == "R"
    assert get_category("M", current_year - 12) == "EA1"
    assert get_category("M", current_year - 10) == "EB1"
    assert get_category("M", current_year - 9) == "EC"
    assert get_category("M", current_year - 8) == "G"
    assert get_category("M", current_year - 4) == "nan"


def test_get_category_female():
    """
    This function tests the get_category function for female athletes.
    GIVEN a female athlete's sex and year of birth
    WHEN the function is called
    THEN it returns the correct category.
    """
    current_year = NOW.year
    assert get_category("F", current_year - 20) == "A"
    assert get_category("F", current_year - 18) == "A"
    assert get_category("F", current_year - 16) == "J"
    assert get_category("F", current_year - 14) == "R"
    assert get_category("F", current_year - 12) == "EA2"
    assert get_category("F", current_year - 9) == "EB1"
    assert get_category("F", current_year - 8) == "EC"
    assert get_category("F", current_year - 7) == "G"
    assert get_category("F", current_year - 3) == "nan"


def test_shrink(input_dataset):
    """
    GIVEN: a dataframe
    WHEN: the shrink function is called
    THEN: it returns a dataframe with only valid rows (RaceStatus == T)
        and without rows with CalculationFlag == A
    """
    df = shrink(input_dataset)
    assert df["RaceStatus"].unique() == ["T"]
    assert "A" not in df["CalculationFlag"].unique()


def test_get_counts(input_dataset):
    """
    GIVEN: a dataframe
    WHEN: the get_counts function is called
    THEN: it returns a dataframe with the correct counts of athletes for each team
        both present and total.
    """
    df_counts = get_counts(input_dataset)
    assert df_counts["Presenti"].tolist() == [9, 9, 7]
    assert df_counts["Iscritti"].tolist() == [11, 10, 9]
    assert df_counts["Iscritti"].sum() == 30


def test_gasx_matches_csv():
    """
    GIVEN: the same results as a CSV export and as a GoAndSwim file
    WHEN: both files are imported
    THEN: the GoAndSwim file gives the columns of the export, in the same order and with the
        same values, followed by the columns of the session.
    """
    df_csv = import_df(CSV_FILE)
    df_gasx = import_df(GASX_FILE)
    assert list(df_gasx.columns) == RESULT_COLUMNS
    assert list(df_gasx.columns[:N_EXPORT_COLUMNS]) == list(df_csv.columns)
    assert len(df_gasx) == len(df_csv)
    # Point2 is written with the decimal comma in the export
    df_csv["Point2"] = df_csv["Point2"].str.replace(",", ".").astype(float)
    df_csv = df_csv.sort_values("EventRaceMemberId").reset_index(drop=True)
    df_gasx = df_gasx.sort_values("EventRaceMemberId").reset_index(drop=True)
    for column in df_csv.columns:
        assert (
            df_gasx[column].astype("string").equals(df_csv[column].astype("string"))
        ), column


def test_gasx_groupdata_matches_csv():
    """
    GIVEN: the same results as a CSV export and as a GoAndSwim file
    WHEN: the groupdata function is called on both
    THEN: the accumulated results are the same.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        df_csv = groupdata(import_df(CSV_FILE), by_points=True, filterRace="SL")
        df_gasx = groupdata(import_df(GASX_FILE), by_points=True, filterRace="SL")
    assert not df_gasx.empty
    assert df_gasx.astype("string").equals(df_csv.astype("string"))


def test_is_gasx():
    """
    GIVEN: some file names
    WHEN: the is_gasx function is called
    THEN: it recognizes the GasX extension regardless of the case.
    """
    assert is_gasx("YoungChallenge.GasX")
    assert is_gasx("young challenge.gasx")
    assert is_gasx("/some/folder/GARA.GASX")
    assert not is_gasx("results.csv")
    assert not is_gasx("old.GAS")


def test_read_results(gasx_file):
    """
    GIVEN: a GoAndSwim file with individual and relay results
    WHEN: the read_results function is called
    THEN: it returns one row for each result, with times in the MM'SS"CC format, missing values
        where GoAndSwim stores nothing and integer birth years.
    """
    df = read_results(gasx_file)
    assert list(df.columns) == RESULT_COLUMNS
    assert sorted(df["EventRaceMemberId"]) == sorted(RESULTS["EventRaceMemberId"])
    df = df.set_index("EventRaceMemberId")

    assert df.at["m01", "RaceTime"] == "00'33\"50"
    assert df.at["m01", "OfficialTime"] == "00'40\"00"
    assert time_to_int(df.at["m04", "RaceTime"]) == 13005
    assert pd.isna(df.at["m08", "RaceTime"])
    assert pd.isna(df.at["m08", "RaceStatus"])
    assert df.at["m08", "CalculationFlag"] == "A"
    assert df.at["m07", "RaceStatus"] == "S"

    assert df["BirthYear"].dtype == "Int64"
    assert df.at["m01", "BirthYear"] == 2012
    assert df.at["m01", "Fullname"] == "ROSSI MARIO"
    assert df.at["m01", "AthleteCategoryId"] == "R"
    assert df.at["m01", "PoolSize"] == 25
    assert df.at["m01", "SessionName"] == TAPPA_1
    assert df.at["m06", "SessionName"] == TAPPA_2

    relays = df[df["RelayTeamId"].notna()]
    assert sorted(relays.index) == ["m04", "m05"]
    assert relays["RelayTeamName"].tolist() == relays["ClubName"].tolist()
    assert relays["RelayTeamMemberCount"].tolist() == [4, 4]
    assert relays[["AthleteId", "Fullname", "Sex", "BirthYear"]].isna().all().all()


def test_read_sessions(gasx_file):
    """
    GIVEN: a GoAndSwim file with two sessions
    WHEN: the read_sessions function is called
    THEN: it returns the sessions in program order
        and read_results can be restricted to some of them.
    """
    sessions = read_sessions(gasx_file)
    assert sessions["SessionName"].tolist() == [TAPPA_1, TAPPA_2]
    assert sessions["PrgNr"].tolist() == [1, 2]
    first, second = sessions["EventSessionId"]

    assert sorted(read_results(gasx_file, sessions=first)["EventRaceMemberId"]) == [
        "m01",
        "m02",
        "m03",
        "m04",
        "m05",
    ]
    assert sorted(read_results(gasx_file, sessions=[second])["EventRaceMemberId"]) == [
        "m06",
        "m07",
        "m08",
    ]
    assert len(read_results(gasx_file, sessions=[first, second])) == len(RESULTS)
    assert read_results(gasx_file, sessions=[]).empty


def test_gasx_is_not_modified(gasx_file):
    """
    GIVEN: a GoAndSwim file
    WHEN: it is read
    THEN: the file is left untouched.
    """
    digest = hashlib.sha256(gasx_file.read_bytes()).hexdigest()
    import_df(str(gasx_file))
    read_sessions(gasx_file)
    assert hashlib.sha256(gasx_file.read_bytes()).hexdigest() == digest
    assert [path.name for path in gasx_file.parent.iterdir()] == [gasx_file.name]


def test_import_df_gasx_extension(gasx_file):
    """
    GIVEN: a GoAndSwim file with the extension written in upper case
    WHEN: the import_df function is called
    THEN: the file is read as a GoAndSwim file.
    """
    upper_case_file = gasx_file.with_suffix(".GASX")
    gasx_file.rename(upper_case_file)
    assert len(import_df(str(upper_case_file))) == len(RESULTS)


def test_read_invalid_gasx(tmp_path):
    """
    GIVEN: a file that is not a GoAndSwim file
    WHEN: the read_results function is called
    THEN: it raises an error that names the file, without creating or changing anything.
    """
    not_a_database = tmp_path / "old.GasX"
    not_a_database.write_text("this is not a database", encoding="utf-8")
    with pytest.raises(ValueError, match="old.GasX"):
        read_results(not_a_database)
    assert not_a_database.read_text(encoding="utf-8") == "this is not a database"

    empty_database = tmp_path / "empty.GasX"
    empty_database.touch()
    with pytest.raises(ValueError, match="empty.GasX"):
        read_sessions(empty_database)

    missing_file = tmp_path / "missing.GasX"
    with pytest.raises(FileNotFoundError):
        read_results(missing_file)
    assert not missing_file.exists()


def test_merge_relay_clubs(gasx_file):
    """
    GIVEN: results where the relay teams of a club are stored as separate clubs
    WHEN: the merge_relay_clubs function is called
    THEN: the relay results are assigned to the club of the athletes, the other rows and the
        input dataframe are left untouched and rank_teams sums relay and individual points.
    """
    df = read_results(gasx_file)
    merged = merge_relay_clubs(df)

    assert set(df["ClubName"]) == {"CLUB X", "CLUB X A", "CLUB X B", "CLUB Y A"}
    assert set(merged["ClubName"]) == {"CLUB X", "CLUB Y A"}
    is_relay = merged["RelayTeamId"].notna()
    assert merged.loc[is_relay, "ClubName"].tolist() == ["CLUB X", "CLUB X"]
    assert merged.loc[is_relay, "RelayTeamName"].tolist() == ["CLUB X A", "CLUB X B"]
    assert merged.loc[~is_relay, "ClubName"].equals(df.loc[~is_relay, "ClubName"])

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        ranking = rank_teams(merge_relay_clubs(shrink(df)))
    # CLUB X: 50 + 45 + 50 individual points, 12 + 10 relay points
    assert ranking.to_dict() == {"CLUB X": 167, "CLUB Y A": 40}


def test_merge_relay_clubs_without_relays():
    """
    GIVEN: results without relay information
    WHEN: the merge_relay_clubs function is called
    THEN: the club names are left untouched.
    """
    df = pd.DataFrame({"ClubName": ["CLUB X A", "CLUB Y"], "Point": [1, 2]})
    assert merge_relay_clubs(df).equals(df)
    df["RelayTeamId"] = None
    assert merge_relay_clubs(df)["ClubName"].tolist() == ["CLUB X A", "CLUB Y"]


def _swim(
    athlete: dict, race: str, points, time: str, session: str = TAPPA_1, **values
):
    """An individual result of an athlete of "CLUB X" in a race written as "50F" or "200S"."""
    return _result(
        f"{athlete['AthleteId']}-{race}-{session}",
        session,
        "CLUB X",
        **athlete,
        RaceId=f"{race}-{session}",
        Length=int(race[:-1]),
        StyleId=race[-1],
        Description=race,
        Point=points,
        RaceTime=time,
        **values,
    )


DISQUALIFIED = {"RaceStatus": "S"}
ABSENT = {"RaceStatus": None, "CalculationFlag": "A"}
# the two ways a jolly may be stored
JOLLY_FLAG = {"CalculationFlag": "J"}
JOLLY_STATUS = {"RaceStatus": "J"}

ALFA = _athlete("alfa", "ALFA", "ALDO")
BRAVO = _athlete("bravo", "BRAVO", "BRUNO")
CHARLIE = _athlete("charlie", "CHARLIE", "CARLO")
DELTA = _athlete("delta", "DELTA", "DARIO")
ECHO = _athlete("echo", "ECHO", "ENZO")
FOXTROT = _athlete("foxtrot", "FOXTROT", "FABIO")
GOLF = _athlete("golf", "GOLF", "GINO")
HOTEL = _athlete("hotel", "HOTEL", "UGO")
INDIA = {**_athlete("india", "INDIA", "ANNA"), "Sex": "F"}
JULIET = _athlete("juliet", "JULIET", "LUCA")
KILO = _athlete("kilo", "KILO", "KEVIN")
# 1a TAPPA has five races (50F, 100D, 200S, 50R, 100S), 2a TAPPA has 50F, 100D, 200M, 100S, 200S
TOP_RESULTS = pd.DataFrame(
    [
        # all the races: TOP ALL IN 200, TOP 350 50 + 45 + 40
        _swim(ALFA, "50F", 50, "00'30\"00"),
        _swim(ALFA, "100D", 45, "01'10\"00"),
        _swim(ALFA, "200S", 40, "02'10\"00"),
        _swim(ALFA, "50R", 35, "00'40\"00"),
        _swim(ALFA, "100S", 30, "01'00\"00"),
        # all the races but one disqualification: only TOP 350, 45 + 40 + 50
        _swim(BRAVO, "50F", 45, "00'31\"00"),
        _swim(BRAVO, "100D", None, "01'11\"00", **DISQUALIFIED),
        _swim(BRAVO, "200S", 50, "02'05\"00"),
        _swim(BRAVO, "50R", 40, "00'41\"00"),
        _swim(BRAVO, "100S", 40, "01'01\"00"),
        # a 50, a 100 and a 200 with the jolly on the 100: 30 + 50 x2 + 30
        _swim(CHARLIE, "50F", 30, "00'32\"00"),
        _swim(CHARLIE, "100S", 50, "00'59\"00", **JOLLY_FLAG),
        _swim(CHARLIE, "200S", 30, "02'15\"00"),
        # two 100: the jolly makes the 100D (25 x2) better than the 100S (35)
        _swim(DELTA, "50F", 20, "00'33\"00"),
        _swim(DELTA, "100D", 25, "01'12\"00", **JOLLY_STATUS),
        _swim(DELTA, "200S", 20, "02'20\"00"),
        _swim(DELTA, "100S", 35, "01'02\"00"),
        # no 200: not ranked
        _swim(ECHO, "50F", 50, "00'29\"00"),
        _swim(ECHO, "50R", 50, "00'39\"00"),
        _swim(ECHO, "100S", 50, "00'58\"00"),
        # disqualified in the 200: not ranked
        _swim(FOXTROT, "50F", 50, "00'29\"50"),
        _swim(FOXTROT, "200S", None, "02'00\"00", **DISQUALIFIED),
        _swim(FOXTROT, "100S", 50, "00'58\"50"),
        # two jolly: only the first one is considered, 40 x2 + 30 + 30
        _swim(GOLF, "50F", 40, "00'34\"00", **JOLLY_FLAG),
        _swim(GOLF, "200S", 30, "02'25\"00"),
        _swim(GOLF, "50R", 45, "00'42\"00", **JOLLY_FLAG),
        _swim(GOLF, "100S", 30, "01'03\"00"),
        # the jolly is on a race that is not the best 50: 50 + 20 + 20
        _swim(HOTEL, "50F", 50, "00'28\"00"),
        _swim(HOTEL, "200S", 20, "02'00\"00"),
        _swim(HOTEL, "50R", 10, "00'50\"00", **JOLLY_FLAG),
        _swim(HOTEL, "100S", 20, "01'05\"00"),
        # the only female athlete, with all the races
        _swim(INDIA, "50F", 10, "00'35\"00"),
        _swim(INDIA, "100D", 10, "01'20\"00"),
        _swim(INDIA, "200S", 10, "02'40\"00"),
        _swim(INDIA, "50R", 10, "00'45\"00"),
        _swim(INDIA, "100S", 10, "01'15\"00"),
        # absent in the 50: not ranked
        _swim(JULIET, "50F", None, None, **ABSENT),
        _swim(JULIET, "200S", 50, "02'01\"00"),
        _swim(JULIET, "100S", 50, "00'57\"00"),
        # second session: same points, but KILO has no freestyle time
        _swim(KILO, "50F", 50, "00'27\"00", TAPPA_2),
        _swim(KILO, "100D", 50, "01'05\"00", TAPPA_2),
        _swim(KILO, "200M", 50, "02'30\"00", TAPPA_2),
        _swim(ALFA, "50F", 50, "00'30\"00", TAPPA_2),
        _swim(ALFA, "100S", 50, "01'00\"00", TAPPA_2),
        _swim(ALFA, "200S", 50, "02'10\"00", TAPPA_2),
    ]
)


@pytest.fixture(name="top_results")
def fixture_top_results(tmp_path):
    """TOP_RESULTS, written to a GoAndSwim file and read back."""
    path = tmp_path / "top.GasX"
    write_gasx(TOP_RESULTS, path)
    return read_results(path)


def _ranking(top: pd.DataFrame, tappa: str, name: str, sex: str = "M") -> dict:
    """The surnames of a ranking in order of position, with their points."""
    df = top[
        (top["Tappa"] == tappa) & (top["Classifica"] == name) & (top["Sesso"] == sex)
    ]
    assert df["Posizione"].tolist() == list(range(1, len(df) + 1))
    assert (df["Categoria"] == "R").all()
    return dict(zip(df["Cognome"], df["PuntiTotali"]))


def test_is_jolly_and_is_valid():
    """
    GIVEN: results with the possible combinations of RaceStatus and CalculationFlag
    WHEN: the is_jolly and is_valid functions are called
    THEN: a J in any of the two columns marks a jolly, and a jolly is a valid time unless the
        athlete is disqualified or has no time.
    """
    df = pd.DataFrame(
        [
            ("T", None, "00'30\"00"),
            ("J", None, "00'30\"00"),
            ("T", "J", "00'30\"00"),
            (" t ", " j ", "00'30\"00"),
            (None, "J", "00'30\"00"),
            (None, "J", None),
            ("S", "J", "00'30\"00"),
            ("S", None, "00'30\"00"),
            ("N", None, None),
            (None, "A", None),
        ],
        columns=["RaceStatus", "CalculationFlag", "RaceTime"],
    )
    assert (
        is_jolly(df).tolist()
        == [False, True, True, True, True, True, True] + [False] * 3
    )
    assert is_valid(df).tolist() == [True] * 5 + [False] * 5
    df["Point"] = 10
    assert len(shrink(df)) == 5
    # no flag columns at all
    assert not is_jolly(pd.DataFrame({"Point": [1, 2]})).any()


def test_top_rankings(top_results):
    """
    GIVEN: the results of a tappa
    WHEN: the top_rankings function is called
    THEN: TOP ALL IN ranks the athletes with a valid time in all the races, TOP 350 the ones
        with a valid 50, 100 and 200 using their best races, the jolly counts double and
        athletes with the same points are sorted by their freestyle time.
    """
    top = top_rankings(top_results)

    assert _ranking(top, TAPPA_1, TOP_ALL_IN) == {"ALFA": 200}
    assert _ranking(top, TAPPA_1, TOP_ALL_IN, "F") == {"INDIA": 50}
    assert _ranking(top, TAPPA_1, TOP_350, "F") == {"INDIA": 30}
    # BRAVO precedes ALFA and HOTEL precedes DELTA thanks to a faster 200 SL
    assert list(_ranking(top, TAPPA_1, TOP_350).items()) == [
        ("CHARLIE", 160),
        ("GOLF", 140),
        ("BRAVO", 135),
        ("ALFA", 135),
        ("HOTEL", 90),
        ("DELTA", 90),
    ]

    top_350 = top[(top["Tappa"] == TAPPA_1) & (top["Classifica"] == TOP_350)]
    top_350 = top_350.set_index("Cognome")
    assert top_350["Jolly"].to_dict() == {
        "CHARLIE": "100 SL",
        "GOLF": "50 Delfino",
        "BRAVO": "",
        "ALFA": "",
        "HOTEL": "",
        "DELTA": "100 Dorso",
        "INDIA": "",
    }
    assert (
        top_350.at["DELTA", "Dettaglio"]
        == "50 Delfino 20 | 100 Dorso 25 x2 | 200 SL 20"
    )
    assert top_350.at["BRAVO", "Dettaglio"] == "50 Delfino 45 | 100 SL 40 | 200 SL 50"
    assert top_350.at["BRAVO", "TempoSL"] == "02'05\"00"
    assert top_350.at["ALFA", "Anno"] == 2012
    assert top_350.at["ALFA", "Societa"] == "CLUB X"
    assert top_350.at["ALFA", "Nome"] == "ALDO"


def test_top_rankings_without_jolly(top_results):
    """
    GIVEN: the results of a tappa
    WHEN: the top_rankings function is called without considering the jolly
    THEN: no race counts double.
    """
    top = top_rankings(top_results, use_jolly=False)
    assert _ranking(top, TAPPA_1, TOP_ALL_IN) == {"ALFA": 200}
    assert list(_ranking(top, TAPPA_1, TOP_350).items()) == [
        ("BRAVO", 135),
        ("ALFA", 135),
        ("CHARLIE", 110),
        ("GOLF", 105),
        ("HOTEL", 90),
        ("DELTA", 75),
    ]
    assert (top["Jolly"] == "").all()
    assert not top["Dettaglio"].str.contains("x2").any()


def test_top_rankings_sessions(top_results):
    """
    GIVEN: the results of two sessions
    WHEN: the top_rankings function is called
    THEN: each session has its own rankings, in the order of the sessions, and an athlete
        without a freestyle time is the last among the ones with the same points.
    """
    top = top_rankings(top_results)
    assert top["Tappa"].unique().tolist() == [TAPPA_1, TAPPA_2]
    assert top["Classifica"].unique().tolist() == [TOP_ALL_IN, TOP_350]
    # nobody has all the five races of the second session
    assert _ranking(top, TAPPA_2, TOP_ALL_IN) == {}
    assert list(_ranking(top, TAPPA_2, TOP_350).items()) == [
        ("ALFA", 150),
        ("KILO", 150),
    ]
    assert top.loc[top["Cognome"] == "KILO", "TempoSL"].tolist() == [""]

    # only the second session
    second = top_results[top_results["SessionName"] == TAPPA_2]
    assert (
        top_rankings(second)
        .drop(columns="Posizione")
        .equals(
            top[top["Tappa"] == TAPPA_2]
            .drop(columns="Posizione")
            .reset_index(drop=True)
        )
    )


def test_top_rankings_from_export():
    """
    GIVEN: results in the format of the GoAndSwim export, without the session columns
    WHEN: the top_rankings function is called
    THEN: all the results are ranked as a single tappa.
    """
    first = TOP_RESULTS[TOP_RESULTS["SessionName"] == TAPPA_1]
    top = top_rankings(first.drop(columns="SessionName"))
    assert "Tappa" not in top.columns
    top = top[(top["Classifica"] == TOP_350) & (top["Sesso"] == "M")]
    assert top["Cognome"].tolist() == [
        "CHARLIE",
        "GOLF",
        "BRAVO",
        "ALFA",
        "HOTEL",
        "DELTA",
    ]

    assert top_rankings(first.iloc[0:0]).empty


def test_multiple_jolly(top_results):
    """
    GIVEN: results where an athlete has two jolly races in the same session
    WHEN: the multiple_jolly function is called
    THEN: only that athlete is reported.
    """
    doubles = multiple_jolly(top_results)
    assert doubles.to_dict("records") == [
        {
            "Tappa": TAPPA_1,
            "Cognome": "GOLF",
            "Nome": "GINO",
            "Societa": "CLUB X",
            "Jolly": 2,
        }
    ]
    assert multiple_jolly(read_results(GASX_FILE)).empty


def test_rank_teams_jolly(top_results):
    """
    GIVEN: results with jolly races
    WHEN: the rank_teams function is called
    THEN: the points of the jolly races count double only if requested.
    """
    df = shrink(top_results)
    points = int(df["Point"].sum())
    jolly_points = int(df.loc[is_jolly(df), "Point"].sum())
    assert jolly_points == 50 + 25 + 40 + 45 + 10
    assert rank_teams(df).to_dict() == {"CLUB X": points}
    assert rank_teams(df, use_jolly=True).to_dict() == {"CLUB X": points + jolly_points}


# The entries exported by the UISP portal: every race is listed twice, women first
RESOCONTO_HEADER = [
    "Società",
    "Struttura",
    "Stato dell'iscrizione",
    "Sezione",
    "N° gara",
    "Gara o specialità",
    "Categoria",
    "Ordine di uscita",
    "Squadra",
    "Ruolo",
    "Atleta",
    "Anno",
    "Esercizio 1",
    "Esercizio 2",
    "Esercizio 3",
    "Tempo d'iscrizione",
    "Musica",
    "Fuori gara",
    "Stato",
]
RESOCONTO_PREAMBLE = [
    "Resoconto delle iscrizioni;Trofeo di prova",
    "Stato della manifestazione;Iscrizioni Chiuse;Iscrizioni;2;Scaricato il;01/01/2027 alle 10:00",
    "",
]
MEDLEY_RELAY = "4x50 Mistaffetta Mista"
FREESTYLE_RELAY = "4x50 Stile Libero"


def _entry(club: str, athlete: str, year: int, number: int, race: str, **values) -> str:
    """A line of a resoconto: an individual entry, or a leg of a relay if `Squadra` is given."""
    row = {
        "Società": club,
        "Stato dell'iscrizione": "Confermata",
        "Sezione": "Staffette" if "Squadra" in values else "Gare individuali",
        "N° gara": number,
        "Gara o specialità": race,
        "Categoria": "M30",
        "Atleta": athlete,
        "Anno": year,
        "Tempo d'iscrizione": "",
        "Stato": "Confermata",
    }
    row.update(values)
    return ";".join(str(row.get(column, "")) for column in RESOCONTO_HEADER)


def _team(club: str, number: int, race: str, category: str, time: str, members: list):
    """The lines of a relay team, one per (role, athlete)."""
    return [
        _entry(
            club,
            athlete,
            1990,
            number,
            race,
            Squadra=f"{club} A",
            Ruolo=role,
            Categoria=category,
            **{"Tempo d'iscrizione": time},
        )
        for role, athlete in members
    ]


RESOCONTO_ENTRIES = [
    _entry(
        "NUOTO ALFA",
        "Rossi Anna",
        1990,
        1,
        "50 Stile Libero",
        **{"Tempo d'iscrizione": "31.20"},
    ),
    _entry(
        "NUOTO ALFA",
        "Rossi Anna",
        1990,
        3,
        "100 Dorso",
        **{"Tempo d'iscrizione": "1:15.07"},
    ),
    # a race with women only is listed once: the sex comes from the other races of the athlete
    _entry(
        "NUOTO ALFA",
        "Rossi Anna",
        1990,
        13,
        "400 Stile Libero",
        **{"Tempo d'iscrizione": "5:40.00"},
    ),
    _entry("NUOTO ALFA", "Solo Ugo", 1975, 13, "400 Stile Libero"),
    _entry(
        "NUOTO ALFA",
        "Bianchi Luca",
        1985,
        2,
        "50 Stile Libero",
        **{"Tempo d'iscrizione": "0:28.50"},
    ),
    _entry("NUOTO ALFA", "Bianchi Luca", 1985, 4, "100 Dorso"),
    _entry(
        "NUOTO ALFA",
        "Bianchi Luca",
        1985,
        6,
        "200 Misti",
        **{"Tempo d'iscrizione": "2,35,00"},
    ),
    _entry(
        "NUOTO ALFA",
        "Bianchi Luca",
        1985,
        15,
        "50 Pinne",
        **{"Tempo d'iscrizione": "25.00"},
    ),
    _entry("NUOTO ALFA", "  De Luca   Maria Pia ", 1970, 1, "50 Stile Libero"),
    _entry(
        "NUOTO ALFA", "Verdi Gian Marco", 1980, 2, "50 Stile Libero", Stato="In attesa"
    ),
    _entry(
        "NUOTO ALFA",
        "Neri Costa Paolo",
        1982,
        2,
        "50 Stile Libero",
        **{"Tempo d'iscrizione": "1h02"},
    ),
    *[
        _entry(
            "NUOTO BETA",
            "Gialli Marta",
            1995,
            number,
            race,
            **{"Tempo d'iscrizione": "59.99"},
        )
        for number, race in (
            (1, "50 Stile Libero"),
            (3, "100 Dorso"),
            (5, "200 Misti"),
            (7, "50 Rana"),
            (9, "100 Farfalla"),
            (11, "800 Stile Libero"),
        )
    ],
    _entry(
        "NUOTO BETA",
        "Blu Aldo",
        1960,
        12,
        "800 Stile Libero",
        **{"Tempo d'iscrizione": "12:03.40"},
    ),
    *_team(
        "NUOTO ALFA",
        16,
        MEDLEY_RELAY,
        "CAT. B (120-159)",
        "2:10.00",
        [
            ("riserva", "Solo Ugo"),
            ("3ª frazione", "Bianchi Luca"),
            ("1ª frazione", "Rossi Anna"),
            ("2ª frazione", "De Luca Maria Pia"),
            ("4ª frazione", "Verdi Gian Marco"),
        ],
    ),
    # the same team name in another category is another team
    *_team(
        "NUOTO ALFA",
        16,
        MEDLEY_RELAY,
        "CAT. A (80-119)",
        "",
        [(f"{leg}ª frazione", f"Atleta Numero{leg}") for leg in range(1, 5)],
    ),
    *_team(
        "NUOTO BETA",
        17,
        FREESTYLE_RELAY,
        "Under 20",
        "1:50.30",
        [(f"{leg}ª frazione", f"Atleta Donna{leg}") for leg in range(1, 5)],
    ),
    *_team(
        "NUOTO BETA",
        18,
        FREESTYLE_RELAY,
        "CAT. A (80-119)",
        "1:45.00",
        [(f"{leg}ª frazione", f"Atleta Uomo{leg}") for leg in range(1, 5)],
    ),
]


@pytest.fixture(name="resoconto_file")
def fixture_resoconto_file(tmp_path):
    """A resoconto with invented entries, encoded as the portal does."""
    file_name = tmp_path / "resoconto_iscrizioni_42_20270101_1000.csv"
    lines = [*RESOCONTO_PREAMBLE, ";".join(RESOCONTO_HEADER), *RESOCONTO_ENTRIES]
    file_name.write_bytes("".join(f"{line}\r\n" for line in lines).encode("utf-8-sig"))
    return file_name


def _athlete_row(individual: pd.DataFrame, surname: str) -> dict:
    """The non-empty cells of the row of an athlete in the individual entries."""
    rows = individual[individual["Cognome"] == surname]
    assert len(rows) == 1
    return {column: value for column, value in rows.iloc[0].items() if value != ""}


def test_read_resoconto(resoconto_file, tmp_path):
    """
    GIVEN: the entries exported by the UISP portal
    WHEN: the read_resoconto function is called
    THEN: it skips the lines before the table and returns one row per entry, as clean text.
    """
    df = read_resoconto(resoconto_file)
    assert list(df.columns) == RESOCONTO_HEADER
    assert set(RESOCONTO_COLUMNS) <= set(df.columns)
    assert len(df) == len(RESOCONTO_ENTRIES)
    assert df.iloc[0].to_dict() == dict(
        zip(RESOCONTO_HEADER, RESOCONTO_ENTRIES[0].split(";"))
    )
    assert "De Luca Maria Pia" in set(df["Atleta"])
    assert ambiguous_names(df) == [
        "De Luca Maria Pia",
        "Neri Costa Paolo",
        "Verdi Gian Marco",
    ]

    # the same file saved again by a spreadsheet on Windows
    windows_file = tmp_path / "windows.csv"
    windows_file.write_bytes(
        resoconto_file.read_bytes().decode("utf-8-sig").encode("cp1252")
    )
    pd.testing.assert_frame_equal(read_resoconto(windows_file), df)


def test_read_invalid_resoconto(tmp_path):
    """
    GIVEN: a file that is not a resoconto of the portal
    WHEN: the read_resoconto function is called
    THEN: it raises an error which tells what is missing.
    """
    other_file = tmp_path / "other.csv"
    other_file.write_text("Cognome;Nome\nRossi;Anna\n", encoding="utf-8")
    with pytest.raises(ValueError, match="non è un resoconto"):
        read_resoconto(other_file)

    header = [column for column in RESOCONTO_HEADER if column != "N° gara"]
    other_file.write_text(";".join(header) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="N° gara"):
        read_resoconto(other_file)


def test_split_name():
    """
    GIVEN: surname and name in the same text
    WHEN: the split_name function is called
    THEN: the surname is the first word, two with a particle, or the given one.
    """
    assert split_name("Rossi Anna") == ("Rossi", "Anna")
    assert split_name("Verdi Gian Marco") == ("Verdi", "Gian Marco")
    assert split_name("De Luca Maria Pia") == ("De Luca", "Maria Pia")
    assert split_name("Degli Esposti Sara") == ("Degli Esposti", "Sara")
    assert split_name("La Rosa") == ("La", "Rosa")
    assert split_name("Neri Costa Paolo", "Neri Costa") == ("Neri Costa", "Paolo")
    assert split_name("De Luca Maria Pia", "DE") == ("De", "Luca Maria Pia")
    with pytest.raises(ValueError, match="Costa"):
        split_name("Neri Costa Paolo", "Costa")


def test_convert_resoconto_individual(resoconto_file):
    """
    GIVEN: the entries exported by the UISP portal
    WHEN: the convert_resoconto function is called
    THEN: the individual entries have one row per athlete, with sex, races and times converted.
    """
    df = read_resoconto(resoconto_file)
    individual, _, _ = convert_resoconto(df, {"Neri Costa Paolo": "Neri Costa"})

    columns = ["CodSocietà", "Cognome", "Nome", "Anno", "Sesso"]
    for i in range(1, 7):
        columns += [f"Gara{i}", f"Tempo{i}"]
    assert list(individual.columns) == [*columns, "Societa", "Regione"]
    assert (individual[["CodSocietà", "Regione"]] == "").all().all()
    # sorted by club, surname and name
    assert individual["Cognome"].tolist() == [
        "BIANCHI",
        "DE LUCA",
        "NERI COSTA",
        "ROSSI",
        "SOLO",
        "VERDI",
        "BLU",
        "GIALLI",
    ]

    assert _athlete_row(individual, "ROSSI") == {
        "Cognome": "ROSSI",
        "Nome": "ANNA",
        "Anno": "1990",
        "Sesso": "F",
        "Gara1": "50 SL",
        "Tempo1": "0 31 20",
        "Gara2": "100 Dorso",
        "Tempo2": "1 15 7",
        "Gara3": "400 SL",
        "Tempo3": "5 40 0",
        "Societa": "NUOTO ALFA",
    }
    # no time, a time written with commas and a race which is not a swimming style
    assert _athlete_row(individual, "BIANCHI") == {
        "Cognome": "BIANCHI",
        "Nome": "LUCA",
        "Anno": "1985",
        "Sesso": "M",
        "Gara1": "50 SL",
        "Tempo1": "0 28 50",
        "Gara2": "100 Dorso",
        "Tempo2": "0 0 0",
        "Gara3": "200 M",
        "Tempo3": "2 35 0",
        "Gara4": "50 Pinne",
        "Tempo4": "0 25 0",
        "Societa": "NUOTO ALFA",
    }
    # more races than the five of the portal
    marta = _athlete_row(individual, "GIALLI")
    assert marta["Sesso"] == "F"
    assert [marta[f"Gara{i}"] for i in range(1, 7)] == [
        "50 SL",
        "100 Dorso",
        "200 M",
        "50 Rana",
        "100 Delfino",
        "800 SL",
    ]
    assert {marta[f"Tempo{i}"] for i in range(1, 7)} == {"0 59 99"}
    assert _athlete_row(individual, "BLU")["Tempo1"] == "12 3 40"

    # names of more than two words
    assert _athlete_row(individual, "DE LUCA")["Nome"] == "MARIA PIA"
    assert _athlete_row(individual, "VERDI")["Nome"] == "GIAN MARCO"
    assert _athlete_row(individual, "NERI COSTA")["Nome"] == "PAOLO"
    assert _athlete_row(individual, "NERI COSTA")["Tempo1"] == "0 0 0"
    # the only race of the athlete is listed once: the sex is unknown
    assert "Sesso" not in _athlete_row(individual, "SOLO")


def test_convert_resoconto_relays(resoconto_file):
    """
    GIVEN: the entries exported by the UISP portal
    WHEN: the convert_resoconto function is called
    THEN: the relay entries have one row per team, with the athletes sorted by leg.
    """
    _, relays, _ = convert_resoconto(read_resoconto(resoconto_file))

    assert list(relays.columns) == [
        "Cat",
        "CodSocietà",
        "Societa",
        "Categoria",
        "Sesso",
        "Gara",
        "Tempo",
        *["Atleta"] * 6,
    ]
    assert relays.to_numpy().tolist() == [
        ["A", "", "NUOTO ALFA", "A", "X", "4x50 Misti", "0 0 0"]
        + [f"ATLETA NUMERO{leg}" for leg in range(1, 5)]
        + ["", ""],
        [
            "B",
            "",
            "NUOTO ALFA",
            "B",
            "X",
            "4x50 Misti",
            "2 10 0",
            "ROSSI ANNA",
            "DE LUCA MARIA PIA",
            "BIANCHI LUCA",
            "VERDI GIAN MARCO",
            "SOLO UGO",
            "",
        ],
        ["A", "", "NUOTO BETA", "A", "M", "4x50 Stile", "1 45 0"]
        + [f"ATLETA UOMO{leg}" for leg in range(1, 5)]
        + ["", ""],
        ["Under 20", "", "NUOTO BETA", "Under 20", "F", "4x50 Stile", "1 50 30"]
        + [f"ATLETA DONNA{leg}" for leg in range(1, 5)]
        + ["", ""],
    ]


def test_convert_resoconto_warnings(resoconto_file):
    """
    GIVEN: the entries exported by the UISP portal
    WHEN: the convert_resoconto function is called
    THEN: it reports what could not be converted and what has to be checked.
    """
    df = read_resoconto(resoconto_file)
    _, _, warnings = convert_resoconto(df)
    assert len(warnings) == 6
    text = "\n".join(warnings)
    assert "1 iscrizioni non risultano confermate" in text
    assert "separati in automatico, controllare: De Luca Maria Pia, " in text
    assert "dedurre il sesso di 1 atleti, la colonna Sesso è vuota: Solo Ugo." in text
    assert "1 atleti hanno più di 5 gare" in text and "GIALLI MARTA" in text
    assert "Gare non riconosciute, lasciate come nel resoconto: 50 Pinne." in text
    assert "Tempi non riconosciuti, sostituiti con '0 0 0': 1h02." in text

    # nothing is guessed if the surnames are given
    surnames = {name: split_name(name)[0] for name in ambiguous_names(df)}
    _, _, warnings = convert_resoconto(df, surnames)
    assert len(warnings) == 5
    assert "separati in automatico" not in "\n".join(warnings)

    # a clean resoconto has nothing to report
    clean = df[df["Atleta"].isin(["Rossi Anna", "Bianchi Luca"])]
    clean = clean[clean["N° gara"].astype(int) < 13]
    individual, relays, warnings = convert_resoconto(clean)
    assert warnings == []
    assert len(individual) == 2
    assert relays.empty


def test_save_dbmeeting(resoconto_file, tmp_path):
    """
    GIVEN: the entries converted from a resoconto
    WHEN: the save_dbmeeting function is called
    THEN: it writes the two files as the portal did, named after the event.
    """
    assert output_prefix(resoconto_file) == "42"
    assert output_prefix("iscrizioni master.csv") == "iscrizioni master"

    individual, relays, _ = convert_resoconto(read_resoconto(resoconto_file))
    saved = save_dbmeeting(individual, relays, "42", tmp_path)
    individual_file = tmp_path / "42-riepilogo-dbmeeting.csv"
    relay_file = tmp_path / "42-riepilogo-staffette.csv"
    assert saved == {individual_file.as_posix(): 8, relay_file.as_posix(): 4}

    content = individual_file.read_bytes()
    assert content.startswith(
        "CodSocietà;Cognome;Nome;Anno;Sesso;Gara1;Tempo1;".encode()
    )
    assert content.count(b"\r\n") == content.count(b"\n") == 9
    assert ";BIANCHI;LUCA;1985;M;50 SL;0 28 50;100 Dorso;0 0 0;200 M;2 35 0;" in (
        content.decode("utf-8")
    )
    written = pd.read_csv(individual_file, sep=";", dtype=str, keep_default_na=False)
    pd.testing.assert_frame_equal(written, individual, check_dtype=False)

    content = relay_file.read_bytes()
    header = "Cat;CodSocietà;Societa;Categoria;Sesso;Gara;Tempo" + ";Atleta" * 6
    assert content.startswith(b"\xef\xbb\xbf" + header.encode() + b"\r\n")
    assert content.count(b"\r\n") == content.count(b"\n") == 5
    assert content.endswith(b";ATLETA DONNA4;;\r\n")

    # an empty table is not written
    saved = save_dbmeeting(individual, relays.iloc[:0], "empty", tmp_path)
    assert list(saved) == [(tmp_path / "empty-riepilogo-dbmeeting.csv").as_posix()]
    assert not (tmp_path / "empty-riepilogo-staffette.csv").exists()


# The program of a GoAndSwim file: a race for each category and sex, never ordered
PROGRAM_CATEGORIES = [
    # CategoryId, AgeMFrom, AgeFFrom
    ("Y", 10, 9),
    ("B14", 14, None),
    ("O", 20, 20),
]
PROGRAM_RACES = [
    # EventRaceId, session, PrgNr, RaceLevel, RaceCode, Length, StyleId, RelayTeamNr, category, sex
    ("r1", "s1", 1, "D", "50 SL", 50, "S", 0, "O", "M"),
    ("r2", "s1", 1, "D", "100 DORSO", 100, "D", 0, "O", "M"),
    ("r3", "s1", 1, "D", "50 SL", 50, "S", 0, "Y", "M"),
    ("r4", "s1", 1, "D", "4X50 MISTI", 50, "M", 4, "O", "X"),
    ("r5", "s1", 1, "D", "50 SL", 50, "S", 0, "O", "F"),
    # a category which is not in the file
    ("r6", "s1", 1, "D", "50 SL", 50, "S", 0, "ZZ", "F"),
    ("r7", "s1", 1, "D", "100 DORSO", 100, "D", 0, "Y", "F"),
    # a race without code
    ("r8", "s1", 1, "D", None, 200, "R", 0, "Y", "F"),
    # heats and final of the same race: they keep their order
    ("r9", "s1", 1, "F", "50 SL", 50, "S", 0, "Y", "F"),
    ("r10", "s1", 0, "B", "50 SL", 50, "S", 0, "Y", "F"),
    ("r11", "s1", 1, "D", "50 SL", 50, "S", 0, "B14", "M"),
    # another session
    ("r12", "s2", 7, "D", "50 SL", 50, "S", 0, "O", "M"),
    ("r13", "s2", 3, "D", "100 DORSO", 100, "D", 0, "Y", "F"),
]
PROGRAM_ORDER = ["100 DORSO", "50 SL", "200 RANA", "4X50 MISTI"]


@pytest.fixture(name="program_file")
def fixture_program_file(tmp_path):
    """A GoAndSwim file with the races of two sessions and three entries."""
    file_name = tmp_path / "program.GasX"
    with closing(sqlite3.connect(file_name)) as connection:
        connection.executescript(SCHEMA)
        connection.execute("INSERT INTO Event (EventId) VALUES (?)", (EVENT_ID,))
        connection.executemany(
            "INSERT INTO EventSession (EventSessionId, EventId, PrgNr, SessionName) "
            "VALUES (?, ?, ?, ?)",
            [("s1", EVENT_ID, 1, "Mattina"), ("s2", EVENT_ID, 2, "Pomeriggio")],
        )
        connection.executemany(
            "INSERT INTO Category (CategoryId, CategoryName, AgeMFrom, AgeFFrom) "
            "VALUES (?, ?, ?, ?)",
            [
                (category, category, male, female)
                for category, male, female in PROGRAM_CATEGORIES
            ],
        )
        for (
            race_id,
            session,
            number,
            level,
            code,
            length,
            style,
            relay,
            category,
            sex,
        ) in PROGRAM_RACES:
            # the final and the heats are the same race
            connection.execute(
                "INSERT OR IGNORE INTO Race (RaceId, RaceCode, CategoryId, Sex, Length, "
                "StyleId, RelayTeamNr) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    f"race-{session}-{code}-{category}-{sex}",
                    code,
                    category,
                    sex,
                    length,
                    style,
                    relay,
                ),
            )
            connection.execute(
                "INSERT INTO EventRace (EventRaceId, EventId, RaceId, RaceLevel, PrgNr, "
                "EventSessionId) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    race_id,
                    EVENT_ID,
                    f"race-{session}-{code}-{category}-{sex}",
                    level,
                    number,
                    session,
                ),
            )
        connection.executemany(
            "INSERT INTO EventRaceMember (EventRaceMemberId, EventId, RaceId, RaceLevel, "
            "InternalGroupNr, LaneNr) VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("m1", EVENT_ID, "race-s1-50 SL-O-M", "D", "", 0),
                ("m2", EVENT_ID, "race-s1-50 SL-O-M", "D", None, None),
                ("m3", EVENT_ID, "race-s2-50 SL-O-M", "D", "001", 3),
            ],
        )
        connection.commit()
    return file_name


def _dump(file_name) -> dict:
    """The content of every table of a GoAndSwim file, without the program numbers."""
    with closing(sqlite3.connect(file_name)) as connection:
        tables = [
            name
            for (name,) in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
            )
        ]
        dump = {
            table: pd.read_sql_query(f"SELECT * FROM {table}", connection)
            for table in tables
        }
    dump["EventRace"] = dump["EventRace"].drop(columns="PrgNr")
    return dump


def _program(file_name) -> dict:
    """The program number of each race stored in a GoAndSwim file."""
    with closing(sqlite3.connect(file_name)) as connection:
        return dict(connection.execute("SELECT EventRaceId, PrgNr FROM EventRace"))


def test_read_races(program_file):
    """
    GIVEN: a GoAndSwim file with the races of two sessions
    WHEN: the read_races function is called
    THEN: it returns one row for each race, with the name shared by categories and sexes.
    """
    races = read_races(program_file)
    assert list(races.columns) == RACE_COLUMNS
    assert len(races) == len(PROGRAM_RACES)
    assert set(read_races(program_file, "s2")["EventRaceId"]) == {"r12", "r13"}

    races = read_races(program_file, "s1").set_index("EventRaceId")
    assert len(races) == 11
    # in program order: the heats have the lowest number
    assert races.index[0] == "r10"
    assert races["Race"].to_dict() == {
        race[0]: race[4] or "200 RANA" for race in PROGRAM_RACES[:11]
    }
    assert races.loc[
        "r1", ["CategoryId", "Sex", "CategoryAge", "Members", "InHeats"]
    ].tolist() == [
        "O",
        "M",
        20,
        2,
        0,
    ]
    # the age of the men, or the one of the women if there is none
    assert races.loc["r3", "CategoryAge"] == 10
    assert races.loc["r11", "CategoryAge"] == 14
    assert pd.isna(races.loc["r6", "CategoryAge"])
    assert read_races(program_file, "s2")["InHeats"].tolist() == [0, 1]

    # the heats put "50 SL" first, the other races have the same number: by distance, relays last
    assert race_order(read_races(program_file, "s1")) == [
        "50 SL",
        "100 DORSO",
        "200 RANA",
        "4X50 MISTI",
    ]
    assert race_order(read_races(program_file, "s2")) == ["100 DORSO", "50 SL"]


def test_sort_races(program_file):
    """
    GIVEN: the races of a session and the order they are swum
    WHEN: the sort_races function is called
    THEN: the races are in that order, each one sorted by category and sex, numbered from 10.
    """
    races = read_races(program_file, "s1")
    program = sort_races(races, PROGRAM_ORDER)
    assert program["PrgNr"].tolist() == list(range(10, 120, 10))
    assert set(program["OldPrgNr"]) == {0, 1}
    # category (from the youngest, the unknown one last) and then sex (women, men, mixed)
    assert program["EventRaceId"].tolist() == [
        # 100 DORSO: Y F, O M
        "r7",
        "r2",
        # 50 SL: Y F (heats, final), Y M, B14 M, O F, O M, ZZ F
        "r10",
        "r9",
        "r3",
        "r11",
        "r5",
        "r1",
        "r6",
        # 200 RANA and 4X50 MISTI
        "r8",
        "r4",
    ]
    assert program["Race"].tolist() == (
        ["100 DORSO"] * 2 + ["50 SL"] * 7 + ["200 RANA", "4X50 MISTI"]
    )

    # sex and then category
    program = sort_races(races, PROGRAM_ORDER, by_sex=True, start=1, step=1)
    assert program["PrgNr"].tolist() == list(range(1, 12))
    assert program["EventRaceId"].tolist() == [
        "r7",
        "r2",
        # 50 SL: F (Y heats, Y final, O, ZZ), M (Y, B14, O)
        "r10",
        "r9",
        "r5",
        "r6",
        "r3",
        "r11",
        "r1",
        "r8",
        "r4",
    ]
    # the given races are not changed
    assert set(races["PrgNr"]) == {0, 1}

    with pytest.raises(ValueError, match="mancano 200 RANA, 4X50 MISTI"):
        sort_races(races, ["50 SL", "100 DORSO"])
    with pytest.raises(ValueError, match="non sono in programma 400 SL"):
        sort_races(races, [*PROGRAM_ORDER, "400 SL"])
    with pytest.raises(ValueError, match="sono ripetute 50 SL"):
        sort_races(races, [*PROGRAM_ORDER, "50 SL"])


def test_reorder_races(program_file):
    """
    GIVEN: a GoAndSwim file with the races of two sessions
    WHEN: the reorder_races function is called
    THEN: the races of the session are numbered in the file, a copy of the original is saved
        and nothing else changes.
    """
    original = program_file.read_bytes()
    before = _dump(program_file)

    program, backup = reorder_races(program_file, "s1", PROGRAM_ORDER)
    assert program["PrgNr"].tolist() == list(range(10, 120, 10))
    assert _program(program_file) == {
        **dict(zip(program["EventRaceId"], program["PrgNr"])),
        # the other session is not touched
        "r12": 7,
        "r13": 3,
    }
    assert read_races(program_file, "s1")["EventRaceId"].tolist() == (
        program["EventRaceId"].tolist()
    )

    assert backup.parent == program_file.parent
    assert backup.name.startswith("program_backup_") and backup.suffix == ".GasX"
    assert backup.read_bytes() == original
    after = _dump(program_file)
    assert list(after) == list(before)
    for table, content in before.items():
        pd.testing.assert_frame_equal(after[table], content)

    # the whole file as one program, without a copy
    files = sorted(program_file.parent.iterdir())
    program, backup = reorder_races(program_file, None, PROGRAM_ORDER, backup=False)
    assert backup is None
    assert sorted(program_file.parent.iterdir()) == files
    assert sorted(_program(program_file).values()) == list(range(10, 140, 10))
    assert program["EventRaceId"].tolist()[:3] == ["r13", "r7", "r2"]

    # a second copy never replaces the first one
    _, first = reorder_races(program_file, "s2", ["50 SL", "100 DORSO"])
    _, second = reorder_races(program_file, "s2", ["50 SL", "100 DORSO"])
    assert first != second and first.exists() and second.exists()


def test_reorder_races_failure(program_file, tmp_path, monkeypatch):
    """
    GIVEN: an order which is not valid, or a file which cannot be changed
    WHEN: the reorder_races function is called
    THEN: it raises an error, the file is left as it was and no copy is kept.
    """
    original = program_file.read_bytes()
    files = sorted(tmp_path.iterdir())

    with pytest.raises(ValueError, match="mancano"):
        reorder_races(program_file, "s1", ["50 SL"])
    with pytest.raises(ValueError, match="non contiene gare"):
        reorder_races(program_file, "missing session", [])

    # the file is open in another program, which is changing it: IMMEDIATE lets the others
    # read but not write, EXCLUSIVE does not even let them read
    monkeypatch.setattr(gasx, "LOCK_TIMEOUT", 0.1)
    for lock in ("IMMEDIATE", "EXCLUSIVE"):
        with closing(sqlite3.connect(program_file, isolation_level=None)) as other:
            other.execute(f"BEGIN {lock}")
            with pytest.raises(ValueError, match="chiudere GoAndSwim"):
                reorder_races(program_file, "s1", PROGRAM_ORDER)
            other.execute("ROLLBACK")
        assert sorted(tmp_path.iterdir()) == files

    assert program_file.read_bytes() == original
    assert sorted(tmp_path.iterdir()) == files

    missing_file = tmp_path / "missing.GasX"
    with pytest.raises(FileNotFoundError):
        reorder_races(missing_file, None, PROGRAM_ORDER)
    assert not missing_file.exists()

    not_a_database = tmp_path / "old.GasX"
    not_a_database.write_text("this is not a database", encoding="utf-8")
    with pytest.raises(ValueError, match="old.GasX"):
        reorder_races(not_a_database, None, PROGRAM_ORDER)
    assert not_a_database.read_text(encoding="utf-8") == "this is not a database"
    assert sorted(tmp_path.iterdir()) == sorted([*files, not_a_database])


# The entries of a GoAndSwim file, in a pool with two lanes
ENTRY_RACES = [
    # EventRaceId, session, PrgNr, pool, RaceCode, Length, RelayTeamNr, category, sex, entry times
    ("e1", "s1", 10, None, "50 SL", 50, 0, "Y", "F", ["003000", "999999", "004050"]),
    ("e2", "s1", 20, None, "50 SL", 50, 0, "Y", "M", ["004520", "002800"]),
    ("e3", "s1", 30, None, "50 SL", 50, 0, "O", "F", ["003500"]),
    # a race without any entry time
    ("e4", "s1", 40, None, "100 DORSO", 100, 0, "O", "M", ["", "000000", None]),
    # a race in another pool
    ("e5", "s1", 50, "p4", "4X50 MISTI", 50, 4, "O", "X", ["021000", "999999"]),
    # a session without pool
    ("e6", "s2", 10, None, "50 SL", 50, 0, "O", "M", ["003300"]),
]


@pytest.fixture(name="entries_file")
def fixture_entries_file(tmp_path):
    """A GoAndSwim file with the entries of two sessions."""
    file_name = tmp_path / "entries.GasX"
    with closing(sqlite3.connect(file_name)) as connection:
        connection.executescript(SCHEMA)
        connection.execute("INSERT INTO Event (EventId) VALUES (?)", (EVENT_ID,))
        connection.executemany(
            "INSERT INTO Pool (PoolId, NrOfLanes) VALUES (?, ?)", [("p2", 2), ("p4", 4)]
        )
        connection.executemany(
            "INSERT INTO EventSession (EventSessionId, EventId, PrgNr, SessionName, PoolId) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                ("s1", EVENT_ID, 1, "Mattina", "p2"),
                ("s2", EVENT_ID, 2, "Pomeriggio", None),
            ],
        )
        for (
            race_id,
            session,
            number,
            pool,
            code,
            length,
            relay,
            category,
            sex,
            times,
        ) in ENTRY_RACES:
            connection.execute(
                "INSERT INTO Race (RaceId, RaceCode, CategoryId, Sex, Length, RelayTeamNr) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (race_id, code, category, sex, length, relay),
            )
            connection.execute(
                "INSERT INTO EventRace (EventRaceId, EventId, RaceId, RaceLevel, PrgNr, "
                "PoolId, EventSessionId) VALUES (?, ?, ?, 'D', ?, ?, ?)",
                (race_id, EVENT_ID, race_id, number, pool, session),
            )
            connection.executemany(
                "INSERT INTO EventRaceMember (EventRaceMemberId, EventId, RaceId, RaceLevel, "
                "OfficialTime) VALUES (?, ?, ?, 'D', ?)",
                [
                    (f"{race_id}-{i}", EVENT_ID, race_id, time)
                    for i, time in enumerate(times)
                ],
            )
        connection.commit()
    return file_name


def _estimate(estimate: pd.DataFrame) -> list:
    """The rows of an estimate, without the session."""
    return estimate.drop(columns=["EventSessionId", "Tappa"]).to_numpy().tolist()


def test_read_entries(entries_file):
    """
    GIVEN: a GoAndSwim file with the entries of two sessions
    WHEN: the read_entries function is called
    THEN: it returns one row for each entry, in program order, with the entry time in seconds.
    """
    original = entries_file.read_bytes()
    entries = read_entries(entries_file)
    assert list(entries.columns) == ENTRY_COLUMNS
    assert len(entries) == 12
    assert entries["EventRaceId"].tolist() == (
        ["e1"] * 3 + ["e2"] * 2 + ["e3"] + ["e4"] * 3 + ["e5"] * 2 + ["e6"]
    )
    assert entries["SessionName"].tolist() == ["Mattina"] * 11 + ["Pomeriggio"]
    assert entries.loc[0, ["Race", "CategoryId", "Sex", "PrgNr"]].tolist() == [
        "50 SL",
        "Y",
        "F",
        10,
    ]
    # an empty time, zero and 999999 are missing times
    assert entries["Seconds"].fillna(-1).tolist() == [
        30.0,
        -1,
        40.5,
        45.2,
        28.0,
        35.0,
        -1,
        -1,
        -1,
        130.0,
        -1,
        33.0,
    ]
    # the meters of a relay are the ones of all its legs
    assert entries["Distance"].tolist() == [50] * 6 + [100] * 3 + [200] * 2 + [50]
    # the lanes of the pool of the race, or of the one of the session
    assert entries["Lanes"].fillna(-1).tolist() == [2] * 9 + [4] * 2 + [-1]

    assert len(read_entries(entries_file, "s1")) == 11
    assert read_entries(entries_file, ["s2"])["EventRaceId"].tolist() == ["e6"]
    assert entries_file.read_bytes() == original


def test_estimate_heats(entries_file):
    """
    GIVEN: the entries of a session in a pool with two lanes
    WHEN: the estimate_heats function is called
    THEN: the entries of each race, category and sex fill the heats sorted by time, and a heat
        lasts as its slowest time plus the pause.
    """
    entries = read_entries(entries_file, "s1")
    estimate = estimate_heats(entries)
    assert list(estimate.columns) == [
        "EventSessionId",
        "Tappa",
        "Gara",
        "Categoria",
        "Sesso",
        "Iscritti",
        "SenzaTempo",
        "Serie",
        "Inizio",
        "Durata",
    ]
    assert set(estimate["EventSessionId"]) == {"s1"}
    assert set(estimate["Tappa"]) == {"Mattina"}
    # race, category, sex, entries, without time, heats, start and duration in seconds
    assert _estimate(estimate) == [
        # 30"00 and 40"50, then the entry without time: the slowest 50 SL is 45"20
        ["50 SL", "Y", "F", 3, 1, 2, 0, (41 + 60) + (46 + 60)],
        ["50 SL", "Y", "M", 2, 0, 1, 207, 46 + 60],
        ["50 SL", "O", "F", 1, 0, 1, 313, 35 + 60],
        # no times at all: 2 minutes every 100 meters
        ["100 DORSO", "O", "M", 3, 3, 2, 408, (120 + 60) * 2],
        # the pool of this race has four lanes
        ["4X50 MISTI", "O", "X", 2, 1, 1, 768, 130 + 60],
    ]
    assert estimate["Serie"].sum() == 7
    assert estimate["Durata"].sum() == 958

    # women and men of the same category together
    estimate = estimate_heats(entries, ignore_sex=True)
    assert "Sesso" not in estimate.columns
    assert _estimate(estimate) == [
        ["50 SL", "Y", 5, 1, 3, 0, (30 + 60) + (46 + 60) + (46 + 60)],
        ["50 SL", "O", 1, 0, 1, 302, 95],
        ["100 DORSO", "O", 3, 3, 2, 397, 360],
        ["4X50 MISTI", "O", 2, 1, 1, 757, 190],
    ]

    # the categories of the same sex together
    estimate = estimate_heats(entries, ignore_category=True)
    assert "Categoria" not in estimate.columns
    assert _estimate(estimate) == [
        ["50 SL", "F", 4, 1, 2, 0, (35 + 60) + (46 + 60)],
        ["50 SL", "M", 2, 0, 1, 201, 106],
        ["100 DORSO", "M", 3, 3, 2, 307, 360],
        ["4X50 MISTI", "X", 2, 1, 1, 667, 190],
    ]

    # everyone together
    estimate = estimate_heats(entries, ignore_sex=True, ignore_category=True)
    assert _estimate(estimate) == [
        ["50 SL", 6, 1, 3, 0, (30 + 60) + (41 + 60) + (46 + 60)],
        ["100 DORSO", 3, 3, 2, 297, 360],
        ["4X50 MISTI", 2, 1, 1, 657, 190],
    ]

    # the given lanes replace the ones of the file, the pause can be changed
    estimate = estimate_heats(entries, 8, 0, ignore_sex=True, ignore_category=True)
    assert _estimate(estimate) == [
        ["50 SL", 6, 1, 1, 0, 46],
        ["100 DORSO", 3, 3, 1, 46, 120],
        ["4X50 MISTI", 2, 1, 1, 166, 130],
    ]


def test_estimate_heats_sessions(entries_file):
    """
    GIVEN: the entries of two sessions, one of them without the lanes of the pool
    WHEN: the estimate_heats function is called
    THEN: the lanes have to be given, and each session starts from zero.
    """
    entries = read_entries(entries_file)
    with pytest.raises(ValueError, match="numero di corsie"):
        estimate_heats(entries)
    with pytest.raises(ValueError, match="almeno 1"):
        estimate_heats(entries, lanes=0)
    with pytest.raises(ValueError, match="negativa"):
        estimate_heats(entries, lanes=2, pause=-1)

    estimate = estimate_heats(entries, lanes=2)
    assert estimate["Tappa"].tolist() == ["Mattina"] * 5 + ["Pomeriggio"]
    assert estimate["Inizio"].tolist() == [0, 207, 313, 408, 768, 0]
    assert estimate.iloc[-1].tolist() == [
        "s2",
        "Pomeriggio",
        "50 SL",
        "O",
        "M",
        1,
        0,
        1,
        0,
        93,
    ]
    # the same race in two sessions is never put together
    estimate = estimate_heats(entries, lanes=2, ignore_sex=True, ignore_category=True)
    assert estimate[["EventSessionId", "Gara", "Iscritti"]].to_numpy().tolist() == [
        ["s1", "50 SL", 6],
        ["s1", "100 DORSO", 3],
        ["s1", "4X50 MISTI", 2],
        ["s2", "50 SL", 1],
    ]

    assert estimate_heats(entries.iloc[:0], lanes=2).empty

    assert format_duration(0) == "0:00:00"
    assert format_duration(59.2) == "0:01:00"
    assert format_duration(3725) == "1:02:05"
    assert format_duration(36861) == "10:14:21"


def test_save_estimate_pdf(entries_file, tmp_path):
    """
    GIVEN: the estimate of the heats of two sessions
    WHEN: the save_estimate_pdf function is called
    THEN: it writes a PDF with the total and the table of each session.
    """
    estimate = estimate_heats(read_entries(entries_file), lanes=2)
    file_name = tmp_path / "stima.pdf"
    saved = save_estimate_pdf(
        estimate,
        file_name,
        subtitle="Corsie: 2 - Pausa: 60 secondi",
        notes=["Così è più lento.", "Simboli non latini: 游泳 €"],
    )
    assert saved == str(file_name)
    assert file_name.read_bytes().startswith(b"%PDF-")

    reader = PdfReader(file_name)
    assert len(reader.pages) == 1
    assert reader.pages[0].extract_text().splitlines() == [
        "Stima delle serie e dei tempi",
        "Corsie: 2 - Pausa: 60 secondi",
        "Mattina",
        "7 serie, durata stimata 0:15:58",
        "Gara Categoria Sesso Iscritti Senza tempo Serie Inizio Durata",
        "50 SL Y F 3 1 2 0:00:00 0:03:27",
        "50 SL Y M 2 0 1 0:03:27 0:01:46",
        "50 SL O F 1 0 1 0:05:13 0:01:35",
        "100 DORSO O M 3 3 2 0:06:48 0:06:00",
        "4X50 MISTI O X 2 1 1 0:12:48 0:03:10",
        "Totale 11 5 7 0:15:58",
        "Pomeriggio",
        "1 serie, durata stimata 0:01:33",
        "Gara Categoria Sesso Iscritti Senza tempo Serie Inizio Durata",
        "50 SL O M 1 0 1 0:00:00 0:01:33",
        "Totale 1 0 1 0:01:33",
        "Così è più lento.",
        # the fonts built in a PDF do not have these characters
        "Simboli non latini: ?? ?",
        "Pagina 1 di 1",
    ]

    # without the columns which were ignored, and on as many pages as needed
    estimate = estimate_heats(
        read_entries(entries_file, "s1"), ignore_sex=True, ignore_category=True
    )
    # 40 times a program of 6 heats and 847 seconds
    long_estimate = pd.concat([estimate] * 40, ignore_index=True)
    save_estimate_pdf(long_estimate, file_name, title="Prova")
    reader = PdfReader(file_name)
    assert len(reader.pages) == 3
    header = "Gara Iscritti Senza tempo Serie Inizio Durata"
    for number, page in enumerate(reader.pages, start=1):
        lines = page.extract_text().splitlines()
        # the header of the table is repeated on each page
        assert header in lines
        assert lines[-1] == f"Pagina {number} di 3"
    assert reader.pages[0].extract_text().splitlines()[:3] == [
        "Prova",
        "Mattina",
        "240 serie, durata stimata 9:24:40",
    ]
    assert "Totale 440 200 240 9:24:40" in reader.pages[2].extract_text().splitlines()
