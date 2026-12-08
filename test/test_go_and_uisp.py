"""
This file contains the tests for the go_and_uisp.py module.
"""

import hashlib
import warnings
from datetime import datetime

import pandas as pd
import pytest
from gasx_writer import write_gasx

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
from goanduisp.gasx import RESULT_COLUMNS, is_gasx, read_results, read_sessions
from goanduisp.io import import_df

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
