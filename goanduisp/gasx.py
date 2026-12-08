"""
This module reads the results stored in a GoAndSwim ``.GasX`` file.

A ``.GasX`` file is a SQLite database. The functions below flatten it into the same table that
GoAndSwim used to export (one row for each result, with the athlete, club and race columns next
to it), so that the functions in `goanduisp.core` work on it unchanged.

The file is always opened in read-only mode: nothing in this module can modify it.

Methods
-------
    is_gasx: tell whether a file name has the GasX extension
    read_sessions: list the sessions (tappe) stored in a GasX file
    read_results: read the results stored in a GasX file
"""

import pathlib
import sqlite3
import urllib.parse
from contextlib import closing

import pandas as pd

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


def _read_only_uri(path: pathlib.Path) -> str:
    """Return the SQLite URI that opens the given file in read-only mode."""
    posix = path.resolve().as_posix()
    if not posix.startswith("/"):
        # Windows drive letter: file:///C:/...
        posix = "/" + posix
    # A Windows network share (//server/share/...) keeps its two slashes: file:////server/...
    return "file://" + urllib.parse.quote(posix, safe="/:") + "?mode=ro"


def _read_query(file_name, query: str) -> pd.DataFrame:
    """Run a query on a GasX file opened in read-only mode."""
    path = pathlib.Path(file_name)
    if not path.is_file():
        raise FileNotFoundError(f"File non trovato: {file_name}")
    try:
        with closing(sqlite3.connect(_read_only_uri(path), uri=True)) as connection:
            return pd.read_sql_query(query, connection)
    except (sqlite3.DatabaseError, pd.errors.DatabaseError) as error:
        # pandas wraps the SQLite error in a message that contains the whole query
        reason = error.__cause__ or error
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
