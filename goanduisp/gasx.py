"""
This module reads the results stored in a GoAndSwim ``.GasX`` file, and orders its races.

A ``.GasX`` file is a SQLite database. The functions below flatten it into the same table that
GoAndSwim used to export (one row for each result, with the athlete, club and race columns next
to it), so that the functions in `goanduisp.core` work on it unchanged.

The file is opened in read-only mode by every function but `reorder_races`, which changes the
program numbers of the races and nothing else, after saving a copy of the file.

Methods
-------
    is_gasx: tell whether a file name has the GasX extension
    read_sessions: list the sessions (tappe) stored in a GasX file
    read_results: read the results stored in a GasX file
    read_races: list the races in the program of a GasX file
    race_order: list the distinct races of a program, in their current order
    sort_races: put the races of a program in a given order and number them
    reorder_races: write the new order of the races in a GasX file
    read_entries: list the entries of a GasX file, with their entry times
    estimate_heats: estimate the number of heats and the duration of a program
    format_duration: write a number of seconds as hours, minutes and seconds
"""

import math
import pathlib
import shutil
import sqlite3
import urllib.parse
from contextlib import closing
from datetime import datetime

import pandas as pd

from .core import STYLES

EXTENSION = ".gasx"

# Columns of the DataFrame returned by read_results. The first 30 are the columns of the
# GoAndSwim results export, in the same order; the last two identify the session of the result.
RESULT_COLUMNS = [
    "EventRaceMemberId",
    "ClubName",
    "AthleteId",
    "Fullname",
    "Sex",
    "BirthYear",
    "RelayTeamId",
    "RelayTeamName",
    "CategoryId",
    "Description",
    "StyleId",
    "Length",
    "PoolSize",
    "RaceId",
    "RaceLevel",
    "InternalGroupNr",
    "LaneNr",
    "OfficialTime",
    "RaceTime",
    "FinalPosition",
    "CalculationFlag",
    "RaceStatus",
    "Point",
    "Point2",
    "RelayTeamSubtitle",
    "RelayTeamMemberCount",
    "AthleteCategoryId",
    "Name",
    "Surname",
    "FiscalCode",
    "EventSessionId",
    "SessionName",
]
TIME_COLUMNS = ["OfficialTime", "RaceTime"]
INTEGER_COLUMNS = [
    "BirthYear",
    "LaneNr",
    "FinalPosition",
    "Point",
    "RelayTeamMemberCount",
]

# Athlete columns are empty for relay results, relay columns are empty for individual results.
# The athlete category is read with a subquery so that an athlete registered in more than one
# season can never duplicate a result.
RESULTS_QUERY = """
SELECT
    m.EventRaceMemberId,
    c.ClubName,
    m.AthleteId,
    a.Fullname,
    a.Sex,
    a.BirthYear,
    m.RelayTeamId,
    rt.RelayTeamName,
    r.CategoryId,
    r.Description,
    r.StyleId,
    r.Length,
    p.PoolSize,
    m.RaceId,
    m.RaceLevel,
    m.InternalGroupNr,
    m.LaneNr,
    m.OfficialTime,
    m.RaceTime,
    m.FinalPosition,
    m.CalculationFlag,
    m.RaceStatus,
    m.Point,
    m.Point2,
    rt.RelayTeamSubtitle,
    rt.RelayTeamMemberCount,
    COALESCE(
        (
            SELECT cm.CategoryId
            FROM ClubMember cm
            WHERE cm.AthleteId = m.AthleteId
                AND cm.ClubId = m.ClubId
                AND cm.SwimSeasonId = e.SwimSeasonId
            LIMIT 1
        ),
        (
            SELECT cm.CategoryId
            FROM ClubMember cm
            WHERE cm.AthleteId = m.AthleteId AND cm.ClubId = m.ClubId
            LIMIT 1
        )
    ) AS AthleteCategoryId,
    a.Name,
    a.Surname,
    a.FiscalCode,
    er.EventSessionId,
    s.SessionName
FROM EventRaceMember m
JOIN Race r ON r.RaceId = m.RaceId
LEFT JOIN Event e ON e.EventId = m.EventId
LEFT JOIN EventRace er
    ON er.EventId = m.EventId AND er.RaceId = m.RaceId AND er.RaceLevel IS m.RaceLevel
LEFT JOIN EventSession s ON s.EventSessionId = er.EventSessionId
LEFT JOIN Pool p ON p.PoolId = er.PoolId
LEFT JOIN Club c ON c.ClubId = m.ClubId
LEFT JOIN Athlete a ON a.AthleteId = m.AthleteId
LEFT JOIN RelayTeam rt ON rt.RelayTeamId = m.RelayTeamId
ORDER BY s.PrgNr, er.PrgNr, m.FinalPosition, m.EventRaceMemberId
"""

# One row for each race of the program: GoAndSwim has a race for each category and sex.
# "InHeats" counts the entries which already have a heat or a lane.
RACES_QUERY = """
SELECT
    er.EventRaceId,
    er.EventSessionId,
    er.PrgNr,
    r.RaceCode,
    r.Length,
    r.StyleId,
    r.RelayTeamNr,
    r.CategoryId,
    r.Sex,
    c.AgeMFrom,
    c.AgeFFrom,
    (
        SELECT COUNT(*)
        FROM EventRaceMember m
        WHERE m.EventId = er.EventId AND m.RaceId = er.RaceId AND m.RaceLevel IS er.RaceLevel
    ) AS Members,
    (
        SELECT COUNT(*)
        FROM EventRaceMember m
        WHERE m.EventId = er.EventId AND m.RaceId = er.RaceId AND m.RaceLevel IS er.RaceLevel
            AND (COALESCE(m.InternalGroupNr, '') <> '' OR COALESCE(m.LaneNr, 0) <> 0)
    ) AS InHeats
FROM EventRace er
LEFT JOIN Race r ON r.RaceId = er.RaceId
LEFT JOIN Category c ON c.CategoryId = r.CategoryId
ORDER BY er.PrgNr, er.rowid
"""
RACE_COLUMNS = [
    "EventRaceId",
    "EventSessionId",
    "PrgNr",
    "Race",
    "CategoryId",
    "Sex",
    "CategoryAge",
    "Members",
    "InHeats",
]
# One row for each entry of the program, with the lanes of the pool of its race or session
ENTRIES_QUERY = """
SELECT
    m.EventRaceMemberId,
    er.EventRaceId,
    er.EventSessionId,
    s.SessionName,
    er.PrgNr,
    r.RaceCode,
    r.Length,
    r.StyleId,
    r.RelayTeamNr,
    r.CategoryId,
    r.Sex,
    m.OfficialTime,
    COALESCE(p.NrOfLanes, ps.NrOfLanes) AS Lanes
FROM EventRaceMember m
JOIN EventRace er
    ON er.EventId = m.EventId AND er.RaceId = m.RaceId AND er.RaceLevel IS m.RaceLevel
LEFT JOIN Race r ON r.RaceId = m.RaceId
LEFT JOIN EventSession s ON s.EventSessionId = er.EventSessionId
LEFT JOIN Pool p ON p.PoolId = er.PoolId
LEFT JOIN Pool ps ON ps.PoolId = s.PoolId
ORDER BY s.PrgNr, er.PrgNr, er.rowid, m.rowid
"""
ENTRY_COLUMNS = [
    "EventRaceMemberId",
    "EventRaceId",
    "EventSessionId",
    "SessionName",
    "PrgNr",
    "Race",
    "CategoryId",
    "Sex",
    "Distance",
    "Seconds",
    "Lanes",
]
ESTIMATE_COLUMNS = [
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
# GoAndSwim stores this entry time when there is none
NO_ENTRY_TIME = "999999"
# Seconds between the end of a heat and the start of the next one
HEAT_PAUSE = 60
# Seconds for each meter of a race without any entry time (2 minutes every 100 meters)
SECONDS_PER_METER = 1.2
# Seconds to wait for a file which is being changed by another program
LOCK_TIMEOUT = 2
# Order of the sexes in the program: women, men, mixed
SEX_ORDER = {"F": 0, "M": 1, "X": 2}
# The program numbers leave room to insert a race by hand
FIRST_PRG_NR = 10
PRG_NR_STEP = 10

SESSIONS_QUERY = """
SELECT EventSessionId, PrgNr, SessionName, SessionDate
FROM EventSession
ORDER BY PrgNr, SessionDate, EventSessionId
"""


def is_gasx(file_name) -> bool:
    """
    Tell whether a file name has the GasX extension (case is ignored).

    Parameters
    ----------
    file_name : str or pathlib.Path
        The name or the path of the file.

    Returns
    -------
    bool
        True if the file name ends with ".GasX".
    """
    return str(file_name).lower().endswith(EXTENSION)


def _uri(path: pathlib.Path, mode: str = "ro") -> str:
    """
    Return the SQLite URI that opens the given file in read-only mode ("ro") or to change it
    ("rw": unlike a plain path, it never creates a file which does not exist).
    """
    posix = path.resolve().as_posix()
    if not posix.startswith("/"):
        # Windows drive letter: file:///C:/...
        posix = "/" + posix
    # A Windows network share (//server/share/...) keeps its two slashes: file:////server/...
    return "file://" + urllib.parse.quote(posix, safe="/:") + f"?mode={mode}"


def _in_use(reason) -> bool:
    """Tell whether SQLite failed because another program is changing the file."""
    return isinstance(reason, sqlite3.OperationalError) and any(
        word in str(reason).lower() for word in ("locked", "busy")
    )


def _in_use_error(path: pathlib.Path) -> ValueError:
    """The error raised when a file is being changed by another program."""
    return ValueError(
        f"Il file '{path.name}' è in uso da un altro programma: "
        "chiudere GoAndSwim e riprovare."
    )


def _read_query(file_name, query: str) -> pd.DataFrame:
    """Run a query on a GasX file opened in read-only mode."""
    path = pathlib.Path(file_name)
    if not path.is_file():
        raise FileNotFoundError(f"File non trovato: {file_name}")
    try:
        with closing(
            sqlite3.connect(_uri(path), uri=True, timeout=LOCK_TIMEOUT)
        ) as connection:
            return pd.read_sql_query(query, connection)
    except (sqlite3.DatabaseError, pd.errors.DatabaseError) as error:
        # pandas wraps the SQLite error in a message that contains the whole query
        reason = error.__cause__ or error
        if _in_use(reason):
            raise _in_use_error(path) from error
        raise ValueError(
            f"Il file '{path.name}' non è un file GasX di GoAndSwim valido ({reason})"
        ) from error


def _format_time(value):
    """
    Convert a time stored as "MMSSCC" into the MM'SS"CC format used by GoAndSwim exports
    and by the UISP portal. An empty time becomes None, any other value is left untouched.
    """
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    if len(value) == 6 and value.isdigit():
        return f"{value[0:2]}'{value[2:4]}\"{value[4:6]}"
    return value


def read_sessions(file_name) -> pd.DataFrame:
    """
    List the sessions (tappe) stored in a GasX file, in program order.

    Parameters
    ----------
    file_name : str or pathlib.Path
        The path of the GasX file.

    Returns
    -------
    pd.DataFrame
        One row for each session, with the columns "EventSessionId", "PrgNr", "SessionName"
        and "SessionDate".
    """
    return _read_query(file_name, SESSIONS_QUERY)


def read_results(file_name, sessions=None) -> pd.DataFrame:
    """
    Read the results stored in a GasX file.

    Parameters
    ----------
    file_name : str or pathlib.Path
        The path of the GasX file.
    sessions : str or list of str, optional
        The EventSessionId (or the list of them) of the sessions to keep, as returned by
        read_sessions. By default the results of all the sessions are returned.

    Returns
    -------
    pd.DataFrame
        One row for each result (both individual and relay ones), with the columns listed in
        RESULT_COLUMNS. Times are in the MM'SS"CC format and are missing when there is no time.
    """
    df = _read_query(file_name, RESULTS_QUERY)
    # a result is stored only once: a duplicate can only come from a join
    df = df.drop_duplicates(subset="EventRaceMemberId")

    if sessions is not None:
        if isinstance(sessions, str):
            sessions = [sessions]
        df = df[df["EventSessionId"].isin(list(sessions))]

    df = df.reset_index(drop=True)
    for column in TIME_COLUMNS:
        df[column] = df[column].map(_format_time)
    for column in INTEGER_COLUMNS:
        # nullable integers: relay results have no birth year, absent athletes have no lane
        df[column] = pd.to_numeric(df[column], errors="coerce").astype("Int64")

    return df[RESULT_COLUMNS]


def _race_name(code, length, style, relay_athletes) -> str:
    """
    The name of a race without category and sex: its code ("50 SL", "4X50 MISTI"), or distance
    and style when the code is missing.
    """
    if isinstance(code, str) and code.strip():
        return " ".join(code.split())
    if pd.isna(length) and pd.isna(style):
        return "?"
    name = "" if pd.isna(length) else f"{int(length)}"
    if not pd.isna(relay_athletes) and relay_athletes > 0:
        name = f"{int(relay_athletes)}X{name}"
    return (
        f"{name} {'' if pd.isna(style) else STYLES.get(style, style)}".strip().upper()
    )


def read_races(file_name, session=None) -> pd.DataFrame:
    """
    List the races in the program of a GasX file. GoAndSwim has a race for each category and
    sex: the "Race" column has the name they share ("50 SL").

    Parameters
    ----------
    file_name : str or pathlib.Path
        The path of the GasX file.
    session : str, optional
        The EventSessionId of the session to keep, as returned by read_sessions. By default the
        races of the whole file are returned.

    Returns
    -------
    pd.DataFrame
        One row for each race, in program order, with the columns listed in RACE_COLUMNS.
        "CategoryAge" is the lowest age of the category, "Members" the number of entries and
        "InHeats" how many of them already have a heat or a lane.
    """
    df = _read_query(file_name, RACES_QUERY)
    if session is not None:
        df = df[df["EventSessionId"] == session]
    df = df.reset_index(drop=True)
    df["Race"] = [
        _race_name(*row)
        for row in zip(df["RaceCode"], df["Length"], df["StyleId"], df["RelayTeamNr"])
    ]
    df["CategoryAge"] = pd.to_numeric(
        df["AgeMFrom"].fillna(df["AgeFFrom"]), errors="coerce"
    )
    return df[RACE_COLUMNS]


def race_order(races: pd.DataFrame) -> list:
    """
    List the distinct races of a program in their current order. The races with the same program
    number (a program which was never ordered) are sorted by distance, the relays last.

    Parameters
    ----------
    races : pd.DataFrame
        The races, as returned by read_races.

    Returns
    -------
    list
        The names of the races ("50 SL", "100 DORSO"...).
    """
    first = races.groupby("Race", sort=False)["PrgNr"].min()

    def key(race: str) -> tuple:
        distance = race.split()[0] if race.split() else ""
        number = first[race]
        return (
            float("inf") if pd.isna(number) else number,
            "X" in distance.upper(),
            int(distance) if distance.isdigit() else 0,
        )

    return sorted(first.index, key=key)


def sort_races(
    races: pd.DataFrame,
    order: list,
    by_sex: bool = False,
    start: int = FIRST_PRG_NR,
    step: int = PRG_NR_STEP,
) -> pd.DataFrame:
    """
    Put the races of a program in the given order and number them. The races with the same name
    are sorted by category, from the youngest, and then by sex (women, men, mixed); or by sex
    first if `by_sex` is set. The races which still tie keep their order.

    Parameters
    ----------
    races : pd.DataFrame
        The races of a session, as returned by read_races.
    order : list
        The names of the races, in the order they are swum. Every race of the program has to be
        there once.
    by_sex : bool, optional
        Sort the races with the same name by sex and then by category. Default is False.
    start : int, optional
        The program number of the first race. Default is 10.
    step : int, optional
        The difference between the program numbers of two races. Default is 10.

    Returns
    -------
    pd.DataFrame
        The races in the new order: "PrgNr" has the new program number, "OldPrgNr" the old one.

    Raises
    ------
    ValueError
        If the order does not have exactly the races of the program.
    """
    order = list(order)
    names = set(races["Race"])
    problems = []
    if missing := sorted(names - set(order)):
        problems.append(f"mancano {', '.join(missing)}")
    if unknown := sorted(set(order) - names):
        problems.append(f"non sono in programma {', '.join(unknown)}")
    if repeated := sorted({race for race in order if order.count(race) > 1}):
        problems.append(f"sono ripetute {', '.join(repeated)}")
    if problems:
        raise ValueError(f"L'ordine delle gare non è valido: {'; '.join(problems)}.")

    keys = pd.DataFrame(
        {
            "race": races["Race"].map({race: i for i, race in enumerate(order)}),
            # the categories which are not in the file follow the others
            "age": races["CategoryAge"].fillna(float("inf")),
            "category": races["CategoryId"].fillna(""),
            "sex": races["Sex"].map(SEX_ORDER).fillna(len(SEX_ORDER)),
        }
    )
    by = (
        ["race", "sex", "age", "category"]
        if by_sex
        else ["race", "age", "category", "sex"]
    )
    program = races.loc[keys.sort_values(by, kind="stable").index]
    program = program.rename(columns={"PrgNr": "OldPrgNr"}).reset_index(drop=True)
    program.insert(2, "PrgNr", [start + step * i for i in range(len(program))])
    return program


def _backup_path(path: pathlib.Path) -> pathlib.Path:
    """The path of the copy of a file saved before changing it: it never replaces a file."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = path.with_name(f"{path.stem}_backup_{stamp}{path.suffix}")
    count = 1
    while backup.exists():
        count += 1
        backup = path.with_name(f"{path.stem}_backup_{stamp}_{count}{path.suffix}")
    return backup


def reorder_races(
    file_name,
    session,
    order: list,
    by_sex: bool = False,
    start: int = FIRST_PRG_NR,
    step: int = PRG_NR_STEP,
    backup: bool = True,
) -> tuple:
    """
    Write a new order of the races in a GasX file: the races of the session are numbered as
    `sort_races` does. Only the program number of these races changes. GoAndSwim has to be closed.

    A copy of the file is saved next to it before writing. The numbers are written all together:
    if anything fails the file is left as it was, and the copy is removed.

    Parameters
    ----------
    file_name : str or pathlib.Path
        The path of the GasX file.
    session : str or None
        The EventSessionId of the session to order, as returned by read_sessions. None orders
        the races of the whole file as one program.
    order : list
        The names of the races, in the order they are swum.
    by_sex : bool, optional
        Sort the races with the same name by sex and then by category. Default is False.
    start : int, optional
        The program number of the first race. Default is 10.
    step : int, optional
        The difference between the program numbers of two races. Default is 10.
    backup : bool, optional
        Save a copy of the file before changing it. Default is True.

    Returns
    -------
    pd.DataFrame
        The races in the new order, as returned by sort_races.
    pathlib.Path
        The path of the copy of the original file, None if it was not requested.

    Raises
    ------
    ValueError
        If the order is not valid, or if the file cannot be changed.
    """
    path = pathlib.Path(file_name)
    program = sort_races(read_races(path, session), order, by_sex, start, step)
    if program.empty:
        raise ValueError(f"Il file '{path.name}' non contiene gare da ordinare.")

    backup_path = None
    if backup:
        backup_path = _backup_path(path)
        shutil.copy2(path, backup_path)
    try:
        # isolation_level=None: the transaction is opened and closed here, not by the module
        with closing(
            sqlite3.connect(
                _uri(path, "rw"),
                uri=True,
                timeout=LOCK_TIMEOUT,
                isolation_level=None,
            )
        ) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                updated = sum(
                    connection.execute(
                        "UPDATE EventRace SET PrgNr = ? WHERE EventRaceId = ?",
                        (int(number), race_id),
                    ).rowcount
                    for number, race_id in zip(program["PrgNr"], program["EventRaceId"])
                )
                if updated != len(program):
                    raise ValueError(
                        f"Il file '{path.name}' è cambiato durante la scrittura: "
                        "non è stato modificato."
                    )
                connection.execute("COMMIT")
            except BaseException:
                connection.execute("ROLLBACK")
                raise
    except (sqlite3.Error, ValueError) as error:
        if backup_path is not None:
            backup_path.unlink(missing_ok=True)
        if isinstance(error, ValueError):
            raise
        if _in_use(error):
            raise _in_use_error(path) from error
        raise ValueError(
            f"Non è stato possibile modificare il file '{path.name}' ({error}): "
            "il file non è stato modificato."
        ) from error
    return program, backup_path


def _entry_seconds(time) -> float:
    """
    Convert an entry time stored as "MMSSCC" into seconds. A missing time (empty, zero or the
    "999999" GoAndSwim uses for it) becomes NaN.
    """
    if time is None or pd.isna(time):
        return math.nan
    digits = str(time).strip()
    if not digits.isdigit() or digits == NO_ENTRY_TIME or int(digits) == 0:
        return math.nan
    digits = digits.zfill(6)
    return int(digits[:-4]) * 60 + int(digits[-4:-2]) + int(digits[-2:]) / 100


def read_entries(file_name, sessions=None) -> pd.DataFrame:
    """
    List the entries stored in a GasX file, both individual and relay ones, in program order.

    Parameters
    ----------
    file_name : str or pathlib.Path
        The path of the GasX file.
    sessions : str or list of str, optional
        The EventSessionId (or the list of them) of the sessions to keep, as returned by
        read_sessions. By default the entries of all the sessions are returned.

    Returns
    -------
    pd.DataFrame
        One row for each entry, with the columns listed in ENTRY_COLUMNS. "Race" is the name of
        the race without category and sex ("50 SL"), "Distance" its meters (all the legs, for a
        relay), "Seconds" the entry time (missing if there is none) and "Lanes" the number of
        lanes of the pool (missing if the file does not have it).
    """
    df = _read_query(file_name, ENTRIES_QUERY)
    # an entry is stored only once: a duplicate can only come from a join
    df = df.drop_duplicates(subset="EventRaceMemberId")
    if sessions is not None:
        if isinstance(sessions, str):
            sessions = [sessions]
        df = df[df["EventSessionId"].isin(list(sessions))]
    df = df.reset_index(drop=True)

    df["Race"] = [
        _race_name(*row)
        for row in zip(df["RaceCode"], df["Length"], df["StyleId"], df["RelayTeamNr"])
    ]
    legs = pd.to_numeric(df["RelayTeamNr"], errors="coerce").fillna(0).clip(lower=1)
    df["Distance"] = pd.to_numeric(df["Length"], errors="coerce") * legs
    df["Seconds"] = df["OfficialTime"].map(_entry_seconds).astype(float)
    df["Lanes"] = pd.to_numeric(df["Lanes"], errors="coerce")
    return df[ENTRY_COLUMNS]


def estimate_heats(
    entries: pd.DataFrame,
    lanes: int | None = None,
    pause: float = HEAT_PAUSE,
    ignore_sex: bool = False,
    ignore_category: bool = False,
) -> pd.DataFrame:
    """
    Estimate the number of heats and the duration of a program from its entries.

    The entries of a race with the same category and sex swim together, sorted by entry time and
    split into heats which fill the lanes. A heat lasts as its slowest entry time (rounded up to
    the second) plus the pause before the next one. An entry without time counts as the slowest
    time of the same race, in any category and sex; 2 minutes every 100 meters if the race has no
    times at all. The races follow the order of the entries, which is the one of the program.

    It is an estimate: the rules GoAndSwim follows to make the heats and the athletes who do not
    show up are not considered.

    Parameters
    ----------
    entries : pd.DataFrame
        The entries, as returned by read_entries.
    lanes : int, optional
        The number of lanes. By default it is the one of the pool stored in the file.
    pause : float, optional
        The seconds between the end of a heat and the start of the next one. Default is 60.
    ignore_sex : bool, optional
        Women and men swim together. Default is False.
    ignore_category : bool, optional
        The categories swim together. Default is False.

    Returns
    -------
    pd.DataFrame
        One row for each group of entries which swim together, in program order, with the
        columns listed in ESTIMATE_COLUMNS (without "Categoria" and "Sesso" if they are ignored).
        "Inizio" has the seconds from the start of the session and "Durata" the seconds the
        heats take.

    Raises
    ------
    ValueError
        If the number of lanes or the pause is not valid, or if the number of lanes is neither
        given nor stored in the file.
    """
    if pause < 0:
        raise ValueError("La pausa tra le serie non può essere negativa.")
    if lanes is not None and lanes < 1:
        raise ValueError("Il numero di corsie deve essere almeno 1.")
    if lanes is None and (entries["Lanes"].isna() | (entries["Lanes"] < 1)).any():
        raise ValueError(
            "Il file non contiene il numero di corsie della vasca: va indicato."
        )

    seconds = entries["Seconds"]
    slowest = seconds.groupby(entries["Race"]).transform("max")
    by_distance = (entries["Distance"] * SECONDS_PER_METER).fillna(
        100 * SECONDS_PER_METER
    )
    entries = entries.assign(
        _seconds=seconds.fillna(slowest).fillna(by_distance),
        _no_time=seconds.isna(),
        _lanes=entries["Lanes"] if lanes is None else lanes,
    )

    keys = ["EventSessionId", "Race"]
    columns = list(ESTIMATE_COLUMNS)
    if ignore_category:
        columns.remove("Categoria")
    else:
        keys.append("CategoryId")
    if ignore_sex:
        columns.remove("Sesso")
    else:
        keys.append("Sex")

    rows = []
    clock = {}
    for _, group in entries.groupby(keys, sort=False, dropna=False):
        first = group.iloc[0]
        size = int(first["_lanes"])
        times = sorted(group["_seconds"])
        duration = sum(
            math.ceil(max(times[i : i + size])) + pause
            for i in range(0, len(times), size)
        )
        session = first["EventSessionId"]
        session = None if pd.isna(session) else session
        start = clock.get(session, 0)
        clock[session] = start + duration
        rows.append(
            {
                "EventSessionId": session,
                "Tappa": first["SessionName"],
                "Gara": first["Race"],
                "Categoria": first["CategoryId"],
                "Sesso": first["Sex"],
                "Iscritti": len(group),
                "SenzaTempo": int(group["_no_time"].sum()),
                "Serie": math.ceil(len(times) / size),
                "Inizio": start,
                "Durata": duration,
            }
        )
    return pd.DataFrame(rows, columns=columns)


def format_duration(seconds: float) -> str:
    """Write a number of seconds as hours, minutes and seconds: 3725 becomes "1:02:05"."""
    seconds = math.ceil(seconds)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
