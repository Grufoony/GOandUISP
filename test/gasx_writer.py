"""
Helper to write a GoAndSwim file (``.GasX``, a SQLite database) for testing purposes, starting
from a table of results in the format of the GoAndSwim results export.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

EVENT_ID = "event"
SEASON_ID = "season"
DEFAULT_SESSION = "Sessione 1"

# Tables read by goanduisp.gasx, as created by GoAndSwim (DbVersion 16)
SCHEMA = """
CREATE TABLE Setting (
    SettingId VARCHAR(50) not null, SettingValue VARCHAR(100) null,
    CONSTRAINT Setting_PK PRIMARY KEY (SettingId));
CREATE TABLE Event (
    EventId VARCHAR(32) not null, StartDate datetime null, EndDate datetime null,
    Location VARCHAR(32) null, EventDescription VARCHAR(250) null,
    ExtraDescription VARCHAR(250) null, SeriesTournment CHAR(1) null,
    Committee VARCHAR(150) null, Abbreviation VARCHAR(50) null, DefaultPoolsize int null,
    DefaultLane int null, Annotations VARCHAR(500) null, GroupId VARCHAR(50) null,
    RegionId VARCHAR(50) null, Timing CHAR(1) null, LastUpdateDate datetime null,
    SwimSeasonId VARCHAR(32) null, PointRuleId VARCHAR(32) null,
    CONSTRAINT Event_PK PRIMARY KEY (EventId));
CREATE TABLE Pool (
    PoolId VARCHAR(32) not null, PoolDescription VARCHAR(100) null, PoolSize int null,
    NrOfLanes int null, Location VARCHAR(50) null,
    CONSTRAINT Pool_PK PRIMARY KEY (PoolId));
CREATE TABLE EventSession (
    EventSessionId VARCHAR(32) not null, EventId VARCHAR(32) not null, PrgNr int null,
    SessionName VARCHAR(200) null, SessionDate datetime null, Notes VARCHAR(200) null,
    PoolId VARCHAR(32) null,
    CONSTRAINT EventSession_PK PRIMARY KEY (EventSessionId),
    FOREIGN KEY (PoolId) REFERENCES Pool(PoolId));
CREATE TABLE Club (
    ClubId VARCHAR(32) not null, ClubName VARCHAR(100) null, AlternativeCode1 VARCHAR(32) null,
    AlternativeCode2 VARCHAR(32) null, AlternativeCode3 VARCHAR(32) null,
    DistrictId VARCHAR(100) null, RegionId VARCHAR(32) null, Address VARCHAR(200) null,
    ZipCode VARCHAR(100) null, Town VARCHAR(100) null, Phone VARCHAR(100) null,
    Fax VARCHAR(100) null, Email VARCHAR(250) null, Annotations VARCHAR(500) null,
    LastUpdateDate datetime null,
    CONSTRAINT ClubId_PK PRIMARY KEY (ClubId));
CREATE TABLE Athlete (
    AthleteId VARCHAR(32) not null, Surname VARCHAR(100) null, Name VARCHAR(100) null,
    Fullname VARCHAR(200) null, TaxCode VARCHAR(50) null, FINCode VARCHAR(50) null,
    BirthYear int null, Sex CHAR(1) null, Address VARCHAR(100) null, ZipCode VARCHAR(100) null,
    Town VARCHAR(100) null, DistrictId VARCHAR(100) null, Phone VARCHAR(100) null,
    Email VARCHAR(150) null, Annotations VARCHAR(500) null, UispCode VARCHAR(50) null,
    PrgNr int null, Nation VARCHAR(20) null, FiscalCode VARCHAR(25) null,
    CONSTRAINT Athlete_PK PRIMARY KEY (AthleteId));
CREATE TABLE ClubMember (
    ClubMemberId VARCHAR(32) not null, SwimSeasonId VARCHAR(32) null, ClubId VARCHAR(32) null,
    AthleteId VARCHAR(32) null, CategoryId VARCHAR(32) null, LastUpdateDate datetime null,
    LastMedicalCheck datetime null,
    CONSTRAINT ClubMember_PK PRIMARY KEY (ClubMemberId),
    FOREIGN KEY (AthleteId) REFERENCES Athlete(AthleteId),
    FOREIGN KEY (ClubId) REFERENCES Club(ClubId));
CREATE TABLE Category (
    CategoryId VARCHAR(32) not null, CategoryName VARCHAR(32) not null,
    CategoryDescription VARCHAR(100) null, CodeM VARCHAR(10) null, CodeF VARCHAR(10) null,
    CodeX VARCHAR(10) null, AgeMFrom int null, AgeMTo int null, AgeFFrom int null,
    AgeFTo int null,
    CONSTRAINT Category_PK PRIMARY KEY (CategoryId));
CREATE TABLE Race (
    RaceId VARCHAR(32) not null, RaceCode VARCHAR(32) null, Description VARCHAR(150) null,
    RaceType CHAR(1) null, CategoryId VARCHAR(32) null, Sex CHAR(1) null, Length int null,
    ShortDescription VARCHAR(150) null, StyleId CHAR(1) null, RelayTeamNr int null,
    CONSTRAINT Race_PK PRIMARY KEY (RaceId));
CREATE TABLE EventRace (
    EventRaceId VARCHAR(32) not null, EventId VARCHAR(32) not null, RaceId VARCHAR(32) not null,
    RaceLevel CHAR(1) null, PrgNr int null, EventRaceDescription VARCHAR(200) null,
    NrOfMembers int null, RaceDate datetime null, PoolId varchar(32) null,
    TimeLimit varchar(10) null, NrOfFinalist int null, NrOfSubstitute int null, Timing char(1),
    PointRuleId varchar(32), EventSessionId varchar(32), RaceStartTime varchar(30),
    SourceId varchar(50),
    CONSTRAINT EventRace_PK PRIMARY KEY (EventRaceId),
    FOREIGN KEY (EventId) REFERENCES Event(EventId),
    FOREIGN KEY (PoolId) REFERENCES Pool(PoolId),
    FOREIGN KEY (RaceId) REFERENCES Race(RaceId),
    FOREIGN KEY (EventSessionId) REFERENCES EventSession(EventSessionId));
CREATE TABLE RelayTeam (
    RelayTeamId VARCHAR(32) not null, RelayTeamName VARCHAR(100) null, ClubId VARCHAR(32) null,
    EventId VARCHAR(32) null, CategoryId VARCHAR(32) null, Sex VARCHAR(8) null,
    RelayTeamSubtitle VARCHAR(200) null, RelayTeamMemberCount int null,
    RelayTeamPrgNr VARCHAR(20) null,
    CONSTRAINT RelayTeam_PK PRIMARY KEY (RelayTeamId),
    FOREIGN KEY (ClubId) REFERENCES Club(ClubId),
    FOREIGN KEY (EventId) REFERENCES Event(EventId));
CREATE TABLE EventRaceMember (
    EventRaceMemberId VARCHAR(32) not null, EventId VARCHAR(32) not null,
    RaceId VARCHAR(32) not null, RaceLevel CHAR(1) null, ClubId VARCHAR(32) null,
    AthleteId VARCHAR(32) null, RelayTeamId VARCHAR(32) null, OfficialTime VARCHAR(8) null,
    CalculationFlag CHAR(1) null, GroupNr VARCHAR(10) null, LaneNr int null,
    InternalGroupNr VARCHAR(8) null, PrgNr int null, RaceTime VARCHAR(8) null, Point int null,
    Rating Numeric(12,4) null, BillingMode CHAR(1) null, FinalPosition int null,
    RaceStatus CHAR(1) null, ChronoHeatNr VARCHAR(32) null, Intermediates NVARCHAR(3800) null,
    HeatPrgNr int null, Point2 Numeric(12,4) null, ExternalId VARCHAR(50) null,
    CustomString VARCHAR(100) null, CustomValue Numeric(12,4) null,
    CONSTRAINT EventRaceMember_PK PRIMARY KEY (EventRaceMemberId),
    FOREIGN KEY (AthleteId) REFERENCES Athlete(AthleteId),
    FOREIGN KEY (ClubId) REFERENCES Club(ClubId),
    FOREIGN KEY (EventId) REFERENCES Event(EventId),
    FOREIGN KEY (RelayTeamId) REFERENCES RelayTeam(RelayTeamId));
"""


def _to_gasx_time(time) -> str:
    """GoAndSwim stores 00'33"50 as 003350 and a missing time as an empty string."""
    if pd.isna(time):
        return ""
    return "".join(char for char in str(time) if char.isdigit())


def _to_number(value) -> float:
    """Convert a number that may be written with the decimal comma."""
    return float(str(value).replace(",", "."))


def _ids(values: pd.Series, prefix: str) -> dict:
    """Map each distinct value to an identifier, in order of appearance."""
    return {value: f"{prefix}{i}" for i, value in enumerate(values.dropna().unique())}


def write_gasx(df: pd.DataFrame, path) -> None:
    """
    Write a GoAndSwim file containing the given results.

    Parameters
    ----------
    df : pd.DataFrame
        The results, with the columns of the GoAndSwim results export (one row for each result).
        An optional "SessionName" column assigns each result to a session of the event.
    path : str or pathlib.Path
        The path of the file to write. An existing file is replaced.
    """
    df = df.copy()
    if "SessionName" not in df.columns:
        df["SessionName"] = DEFAULT_SESSION
    clubs = _ids(df["ClubName"], "club")
    sessions = _ids(df["SessionName"], "session")
    pools = _ids(df["PoolSize"], "pool")
    df["ClubId"] = df["ClubName"].map(clubs)
    df["EventSessionId"] = df["SessionName"].map(sessions)
    df["PoolId"] = df["PoolSize"].map(pools)
    df["EventId"] = EVENT_ID
    df["OfficialTime"] = df["OfficialTime"].map(_to_gasx_time)
    df["RaceTime"] = df["RaceTime"].map(_to_gasx_time)
    df["Point2"] = df["Point2"].map(_to_number)

    athletes = df[df["AthleteId"].notna()]
    relays = df[df["RelayTeamId"].notna()]
    races = df.drop_duplicates(subset=["RaceId", "RaceLevel"]).reset_index(drop=True)

    tables = {
        "Setting": pd.DataFrame({"SettingId": ["DbVersion"], "SettingValue": ["16"]}),
        "Event": pd.DataFrame({"EventId": [EVENT_ID], "SwimSeasonId": [SEASON_ID]}),
        "Pool": pd.DataFrame({"PoolId": list(pools.values()), "PoolSize": list(pools)}),
        "EventSession": pd.DataFrame(
            {
                "EventSessionId": list(sessions.values()),
                "EventId": EVENT_ID,
                "PrgNr": range(1, len(sessions) + 1),
                "SessionName": list(sessions),
            }
        ),
        "Club": pd.DataFrame({"ClubId": list(clubs.values()), "ClubName": list(clubs)}),
        "Athlete": athletes.drop_duplicates(subset="AthleteId")[
            [
                "AthleteId",
                "Surname",
                "Name",
                "Fullname",
                "BirthYear",
                "Sex",
                "FiscalCode",
            ]
        ],
        "ClubMember": athletes.drop_duplicates(subset=["AthleteId", "ClubId"]).assign(
            ClubMemberId=lambda x: x["AthleteId"] + x["ClubId"],
            SwimSeasonId=SEASON_ID,
            CategoryId=lambda x: x["AthleteCategoryId"],
        )[["ClubMemberId", "SwimSeasonId", "ClubId", "AthleteId", "CategoryId"]],
        "Race": races.drop_duplicates(subset="RaceId")[
            ["RaceId", "Description", "CategoryId", "Length", "StyleId"]
        ],
        "EventRace": races.assign(
            EventRaceId=lambda x: "eventrace" + x.index.astype(str),
            PrgNr=lambda x: (x.index + 1) * 10,
        )[
            [
                "EventRaceId",
                "EventId",
                "RaceId",
                "RaceLevel",
                "PrgNr",
                "PoolId",
                "EventSessionId",
            ]
        ],
        "RelayTeam": relays.drop_duplicates(subset="RelayTeamId")[
            [
                "RelayTeamId",
                "RelayTeamName",
                "ClubId",
                "EventId",
                "CategoryId",
                "RelayTeamSubtitle",
                "RelayTeamMemberCount",
            ]
        ],
        "EventRaceMember": df[
            [
                "EventRaceMemberId",
                "EventId",
                "RaceId",
                "RaceLevel",
                "ClubId",
                "AthleteId",
                "RelayTeamId",
                "OfficialTime",
                "CalculationFlag",
                "LaneNr",
                "InternalGroupNr",
                "RaceTime",
                "Point",
                "FinalPosition",
                "RaceStatus",
                "Point2",
            ]
        ],
    }

    path = Path(path)
    path.unlink(missing_ok=True)
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(SCHEMA)
        for name, table in tables.items():
            table.to_sql(name, connection, if_exists="append", index=False)
        connection.commit()
