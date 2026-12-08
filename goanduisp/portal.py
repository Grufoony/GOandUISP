"""
This module converts the entries exported by the UISP portal ("Resoconto delle iscrizioni", one
row per entry) into the two files imported by GoAndSwim: the individual entries (one row per
athlete, `*-riepilogo-dbmeeting.csv`) and the relays (one row per team,
`*-riepilogo-staffette.csv`).

The resoconto does not contain the sex of the athletes, the tax code of the clubs and their
region. The sex is deduced from the race numbers, the other two are left empty.

Functions
---------
read_resoconto(file_name)
    Read a resoconto exported by the portal.
ambiguous_names(df)
    List the athletes whose surname cannot be told from the name.
split_name(athlete, surname=None)
    Split "Cognome Nome" into surname and name.
convert_resoconto(df, surnames=None)
    Build the individual and relay entries from a resoconto.
output_prefix(file_name)
    Prefix of the files to write, taken from the name of the resoconto.
save_dbmeeting(individual, relays, prefix, folder=".")
    Write the two files.
"""

import io
import pathlib
import re

import pandas as pd

from .core import STYLES

CLUB = "Società"
SECTION = "Sezione"
RACE_NUMBER = "N° gara"
RACE = "Gara o specialità"
CATEGORY = "Categoria"
TEAM = "Squadra"
ROLE = "Ruolo"
ATHLETE = "Atleta"
YEAR = "Anno"
TIME = "Tempo d'iscrizione"
STATUS = "Stato"
RESOCONTO_COLUMNS = [
    CLUB,
    SECTION,
    RACE_NUMBER,
    RACE,
    CATEGORY,
    TEAM,
    ROLE,
    ATHLETE,
    YEAR,
    TIME,
    STATUS,
]

CONFIRMED = "confermata"
NO_TIME = "0 0 0"
MIXED = "X"
# The dbmeeting file has five races per athlete, the relay one six athletes per team
MIN_RACES = 5
MIN_RELAY_ATHLETES = 6
INDIVIDUAL_FILE = "riepilogo-dbmeeting.csv"
RELAY_FILE = "riepilogo-staffette.csv"

INDIVIDUAL_STYLES = {
    "stile libero": STYLES["S"],
    "stile": STYLES["S"],
    "sl": STYLES["S"],
    "dorso": STYLES["D"],
    "rana": STYLES["R"],
    "farfalla": STYLES["F"],
    "delfino": STYLES["F"],
    "misti": STYLES["M"],
    "misto": STYLES["M"],
    "mista": STYLES["M"],
    "m": STYLES["M"],
}
RELAY_STYLES = {
    "stile libero": "Stile",
    "stile": "Stile",
    "sl": "Stile",
    "misti": "Misti",
    "misto": "Misti",
    "mista": "Misti",
    "m": "Misti",
}
# Words which begin a surname made of more words ("Degli Esposti", "De Luca")
SURNAME_PARTICLES = {
    "d'",
    "da",
    "dal",
    "dall'",
    "dalla",
    "dalle",
    "de",
    "degli",
    "dei",
    "del",
    "dell'",
    "della",
    "delle",
    "dello",
    "di",
    "la",
    "le",
    "li",
    "lo",
    "van",
    "von",
}
# How many names are written in a warning before cutting the list
MAX_LISTED = 10


def _listed(values) -> str:
    """Join the values of a warning, cutting the list when it is too long."""
    values = list(dict.fromkeys(values))
    text = ", ".join(values[:MAX_LISTED])
    if len(values) > MAX_LISTED:
        text += f" e altri {len(values) - MAX_LISTED}"
    return text


def _is_header(line: str) -> bool:
    """True if the line is the header of the table of a resoconto."""
    fields = {field.strip().strip('"') for field in line.split(";")}
    return {ATHLETE, RACE} <= fields


def read_resoconto(file_name: str) -> pd.DataFrame:
    """
    Read a "Resoconto delle iscrizioni" exported by the UISP portal.
    The lines before the header of the table (name and status of the event) are skipped.

    Parameters
    ----------
    file_name : str
        The path of the file.

    Returns
    -------
    pd.DataFrame
        One row per entry, every column as text with empty strings for the missing values.

    Raises
    ------
    ValueError
        If the file is not a resoconto.
    """
    raw = pathlib.Path(file_name).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # the file was saved again by a spreadsheet on Windows
        text = raw.decode("cp1252")
    lines = text.splitlines()
    header = next((i for i, line in enumerate(lines) if _is_header(line)), None)
    if header is None:
        raise ValueError(
            "Il file non è un resoconto delle iscrizioni del portale UISP: "
            f"non contiene le colonne '{ATHLETE}' e '{RACE}'."
        )
    df = pd.read_csv(
        io.StringIO("\n".join(lines[header:])),
        sep=";",
        dtype=str,
        keep_default_na=False,
    )
    df.columns = [str(column).strip() for column in df.columns]
    missing = [column for column in RESOCONTO_COLUMNS if column not in df.columns]
    if missing:
        raise ValueError(
            "Il file non è un resoconto delle iscrizioni del portale UISP: "
            f"mancano le colonne {', '.join(missing)}."
        )
    # strip the values and the repeated spaces inside them
    df = df.apply(lambda column: column.str.split().str.join(" "))
    return df[(df != "").any(axis=1)].reset_index(drop=True)


def ambiguous_names(df: pd.DataFrame) -> list:
    """
    List the athletes entered in individual races whose name has more than two words: the
    resoconto has surname and name in one cell, so there is no way to know where the surname ends
    ("Degli Esposti Martina", "Rossi Maria Vittoria").

    Parameters
    ----------
    df : pd.DataFrame
        The resoconto, as returned by `read_resoconto`.

    Returns
    -------
    list
        The names, as written in the resoconto, in alphabetical order.
    """
    names = df.loc[~_is_relay(df), ATHLETE]
    return sorted({name for name in names if len(name.split()) > 2})


def split_name(athlete: str, surname: str | None = None) -> tuple:
    """
    Split "Cognome Nome" into surname and name.

    Parameters
    ----------
    athlete : str
        Surname and name, in this order.
    surname : str, optional
        The surname, when it is known. By default the surname is the first word, or the first two
        when the first one is a particle ("De", "Degli", "La"...).

    Returns
    -------
    tuple
        Surname and name.

    Raises
    ------
    ValueError
        If the athlete does not begin with the given surname.
    """
    words = athlete.split()
    if surname is not None:
        size = len(surname.split())
        if [word.casefold() for word in words[:size]] != surname.casefold().split():
            raise ValueError(
                f"Il cognome '{surname}' non corrisponde all'atleta '{athlete}'."
            )
    else:
        size = 2 if len(words) > 2 and words[0].lower() in SURNAME_PARTICLES else 1
    return " ".join(words[:size]), " ".join(words[size:])


def _is_relay(df: pd.DataFrame) -> pd.Series:
    """Flag the rows of the resoconto which are legs of a relay."""
    return df[SECTION].str.contains("staffett", case=False) | df[RACE].str.match(
        r"\d+\s*[xX]\s*\d+"
    )


def _race_sex(df: pd.DataFrame, relay: pd.Series) -> pd.Series:
    """
    Deduce the sex of each entry from the number of its race: the portal lists every race twice,
    first the women's one and then the men's one. A "Mistaffetta" is a mixed relay.
    The entries of the races which are not listed twice are left empty.
    """
    numbers = pd.to_numeric(df[RACE_NUMBER], errors="coerce")
    sex = pd.Series("", index=df.index)
    for (_, race), rows in df.groupby([relay, df[RACE].str.casefold()]):
        if "mistaffetta" in race:
            sex[rows.index] = MIXED
            continue
        found = sorted(numbers[rows.index].dropna().unique())
        if len(found) == 2:
            sex[rows.index] = numbers[rows.index].map({found[0]: "F", found[1]: "M"})
    return sex.fillna("")


def _individual_race(race: str, unknown: list) -> str:
    """Convert "200 Stile Libero" into "200 SL"."""
    match = re.fullmatch(r"(\d+)\s*(?:m\b\.?)?\s*(.+)", race, flags=re.IGNORECASE)
    if match and match.group(2).lower() in INDIVIDUAL_STYLES:
        return f"{match.group(1)} {INDIVIDUAL_STYLES[match.group(2).lower()]}"
    unknown.append(race)
    return race


def _relay_race(race: str, unknown: list) -> str:
    """Convert "4x50 Mistaffetta Mista" into "4x50 Misti"."""
    match = re.fullmatch(r"(\d+)\s*[xX]\s*(\d+)\s*(.*)", race)
    if match:
        style = re.sub("mistaffetta", "", match.group(3), flags=re.IGNORECASE)
        style = " ".join(style.lower().split())
        if style in RELAY_STYLES:
            return f"{match.group(1)}x{match.group(2)} {RELAY_STYLES[style]}"
    unknown.append(race)
    return race


def _entry_time(time: str, unknown: list) -> str:
    """
    Convert "2:08.00" into "2 8 0" (minutes, seconds and cents). Any separator is accepted, a
    time made of two numbers has no minutes and an empty one becomes "0 0 0".
    """
    if not time:
        return NO_TIME
    parts = re.findall(r"\d+", time)
    if len(parts) not in (2, 3) or re.search(r"[^\d\s:.,;'\"]", time):
        unknown.append(time)
        return NO_TIME
    cents = int(parts[-1].ljust(2, "0")[:2])
    minutes = int(parts[0]) if len(parts) == 3 else 0
    return f"{minutes} {int(parts[-2])} {cents}"


def _relay_category(category: str) -> str:
    """Convert "CAT. B (120-159)" into "B". Any other category is kept."""
    match = re.match(r"cat\.?\s*([a-z])\b", category, flags=re.IGNORECASE)
    return match.group(1).upper() if match else category


def _leg(role: str) -> int:
    """Order of an athlete in a relay: the legs first, then the reserves."""
    match = re.match(r"\d+", role)
    return int(match.group()) if match else 1000


def _individual_entries(df: pd.DataFrame, surnames: dict, warnings: list):
    """Build the individual entries, one row per athlete."""
    no_athlete = df[ATHLETE] == ""
    if no_athlete.any():
        warnings.append(
            f"{no_athlete.sum()} iscrizioni individuali senza atleta sono state ignorate."
        )
    df = df[~no_athlete]

    unknown_races, unknown_times = [], []
    guessed, no_sex, mixed_sex, repeated = [], [], [], []
    athletes = []
    key = [CLUB, df[ATHLETE].str.upper().rename("_athlete"), YEAR]
    for (club, _, year), rows in df.groupby(key, sort=False):
        athlete = rows[ATHLETE].iloc[0]
        if len(athlete.split()) > 2 and athlete not in surnames:
            guessed.append(athlete)
        surname, name = split_name(athlete, surnames.get(athlete))

        sexes = rows.loc[rows["_sex"] != "", "_sex"].value_counts()
        if sexes.empty:
            no_sex.append(athlete)
        elif len(sexes) > 1:
            mixed_sex.append(athlete)
        entry = {
            "CodSocietà": "",
            "Cognome": surname.upper(),
            "Nome": name.upper(),
            "Anno": year,
            "Sesso": "" if sexes.empty else sexes.index[0],
        }

        races = rows.drop_duplicates(RACE_NUMBER)
        if len(races) < len(rows):
            repeated.append(athlete)
        for i, (race, time) in enumerate(zip(races[RACE], races[TIME]), start=1):
            entry[f"Gara{i}"] = _individual_race(race, unknown_races)
            entry[f"Tempo{i}"] = _entry_time(time, unknown_times)
        entry["_races"] = len(races)
        entry["Societa"] = club
        athletes.append(entry)

    n_races = max([MIN_RACES] + [entry["_races"] for entry in athletes])
    columns = ["CodSocietà", "Cognome", "Nome", "Anno", "Sesso"]
    for i in range(1, n_races + 1):
        columns += [f"Gara{i}", f"Tempo{i}"]
    columns += ["Societa", "Regione"]
    individual = pd.DataFrame(
        [[entry.get(column, "") for column in columns] for entry in athletes],
        columns=columns,
        dtype=str,
    )
    individual = individual.sort_values(
        ["Societa", "Cognome", "Nome"], kind="stable"
    ).reset_index(drop=True)

    if guessed:
        warnings.append(
            "Cognome e nome di questi atleti sono stati separati in automatico, "
            f"controllare: {_listed(guessed)}."
        )
    if no_sex:
        warnings.append(
            f"Non è stato possibile dedurre il sesso di {len(no_sex)} atleti, "
            f"la colonna Sesso è vuota: {_listed(no_sex)}."
        )
    if mixed_sex:
        warnings.append(
            "Questi atleti sono iscritti sia a gare femminili che maschili, "
            f"controllare la colonna Sesso: {_listed(mixed_sex)}."
        )
    if repeated:
        warnings.append(
            "Questi atleti sono iscritti più volte alla stessa gara, "
            f"è stata tenuta la prima iscrizione: {_listed(repeated)}."
        )
    if n_races > MIN_RACES:
        many = [
            f"{entry['Cognome']} {entry['Nome']}"
            for entry in athletes
            if entry["_races"] > MIN_RACES
        ]
        warnings.append(
            f"{len(many)} atleti hanno più di {MIN_RACES} gare, sono state aggiunte le "
            f"colonne fino a Gara{n_races}: {_listed(many)}."
        )
    return individual, unknown_races, unknown_times


def _relay_entries(df: pd.DataFrame, warnings: list):
    """Build the relay entries, one row per team."""
    unknown_races, unknown_times = [], []
    no_sex, many_times, repeated = [], [], []
    teams = []
    for (club, team, category, _), rows in df.groupby(
        [CLUB, TEAM, CATEGORY, RACE_NUMBER], sort=False
    ):
        label = f"{team or club} ({category})"
        rows = rows[rows[ATHLETE] != ""]
        rows = rows.iloc[rows[ROLE].map(_leg).to_numpy().argsort(kind="stable")]
        legs = rows.loc[rows[ROLE].str.match(r"\d"), ROLE]
        if legs.duplicated().any():
            repeated.append(label)
        times = [time for time in dict.fromkeys(rows[TIME]) if time]
        if len(times) > 1:
            many_times.append(label)
        sex = rows["_sex"].iloc[0] if len(rows) else ""
        if not sex:
            no_sex.append(label)
        cat = _relay_category(category)
        teams.append(
            {
                "Cat": cat,
                "CodSocietà": "",
                "Societa": club,
                "Categoria": cat,
                "Sesso": sex,
                "Gara": _relay_race(rows[RACE].iloc[0], unknown_races)
                if len(rows)
                else "",
                "Tempo": _entry_time(times[0] if times else "", unknown_times),
                "_team": team,
                "_athletes": rows[ATHLETE].str.upper().tolist(),
            }
        )

    teams.sort(key=lambda team: (team["Societa"], team["_team"], team["Cat"]))
    n_athletes = max([MIN_RELAY_ATHLETES] + [len(team["_athletes"]) for team in teams])
    columns = ["Cat", "CodSocietà", "Societa", "Categoria", "Sesso", "Gara", "Tempo"]
    relays = pd.DataFrame(
        [
            [team[column] for column in columns]
            + team["_athletes"]
            + [""] * (n_athletes - len(team["_athletes"]))
            for team in teams
        ],
        columns=columns + ["Atleta"] * n_athletes,
    )

    if no_sex:
        warnings.append(
            "Non è stato possibile dedurre il sesso di queste staffette, "
            f"la colonna Sesso è vuota: {_listed(no_sex)}."
        )
    if many_times:
        warnings.append(
            "Queste staffette hanno più tempi d'iscrizione, "
            f"è stato tenuto il primo: {_listed(many_times)}."
        )
    if repeated:
        warnings.append(
            "Queste staffette hanno più atleti nella stessa frazione, "
            f"controllare che non siano squadre diverse: {_listed(repeated)}."
        )
    return relays, unknown_races, unknown_times


def convert_resoconto(df: pd.DataFrame, surnames: dict | None = None) -> tuple:
    """
    Build the individual and relay entries in the format imported by GoAndSwim from a resoconto.

    The rules applied are:
    - sex: the portal lists every race twice, women first. A race name with two numbers gives F
      to the lower one and M to the higher one; an athlete of a race listed once takes the sex of
      their other races. A "Mistaffetta" is mixed (X);
    - `CodSocietà` and `Regione` are empty, as the resoconto does not contain them;
    - races: "200 Stile Libero" becomes "200 SL", "4x50 Mistaffetta Mista" becomes "4x50 Misti";
    - times: "2:08.00" becomes "2 8 0", a missing time "0 0 0";
    - the athletes of a relay are sorted by leg, the reserves follow.

    Parameters
    ----------
    df : pd.DataFrame
        The resoconto, as returned by `read_resoconto`.
    surnames : dict, optional
        The surname of the athletes returned by `ambiguous_names`, by name as written in the
        resoconto. The ones which are missing are split by `split_name` and reported.

    Returns
    -------
    pd.DataFrame
        The individual entries, one row per athlete.
    pd.DataFrame
        The relay entries, one row per team.
    list
        The messages (in Italian) about what has to be checked by hand.
    """
    warnings = []
    df = df.copy()
    relay = _is_relay(df)
    df["_sex"] = _race_sex(df, relay)

    not_confirmed = (df[STATUS].str.lower() != CONFIRMED).sum()
    if not_confirmed:
        warnings.append(
            f"{not_confirmed} iscrizioni non risultano confermate: "
            "sono state convertite comunque."
        )

    individual, races, times = _individual_entries(df[~relay], surnames or {}, warnings)
    relays, relay_races, relay_times = _relay_entries(df[relay], warnings)
    races += relay_races
    times += relay_times
    if races:
        warnings.append(
            f"Gare non riconosciute, lasciate come nel resoconto: {_listed(races)}."
        )
    if times:
        warnings.append(
            f"Tempi non riconosciuti, sostituiti con '{NO_TIME}': {_listed(times)}."
        )
    return individual, relays, warnings


def output_prefix(file_name: str) -> str:
    """
    Prefix of the files to write: the number of the event in the name of the resoconto
    ("resoconto_iscrizioni_86_20261208_0210.csv" gives "86"), or the name itself if there is none.
    """
    stem = pathlib.Path(file_name).stem
    match = re.match(r"resoconto_iscrizioni_(\d+)", stem, flags=re.IGNORECASE)
    return match.group(1) if match else stem


def save_dbmeeting(
    individual: pd.DataFrame, relays: pd.DataFrame, prefix: str, folder: str = "."
) -> dict:
    """
    Write the individual entries in `<prefix>-riepilogo-dbmeeting.csv` and the relays in
    `<prefix>-riepilogo-staffette.csv`, with the same encoding of the files of the portal.
    An empty table is not written.

    Parameters
    ----------
    individual : pd.DataFrame
        The individual entries.
    relays : pd.DataFrame
        The relay entries.
    prefix : str
        The prefix of the names of the files.
    folder : str, optional
        The folder where the files are written. Default is the current one.

    Returns
    -------
    dict
        The number of rows written, by path of the file.
    """
    saved = {}
    for df, name, encoding in (
        (individual, INDIVIDUAL_FILE, "utf-8"),
        (relays, RELAY_FILE, "utf-8-sig"),
    ):
        if df.empty:
            continue
        path = pathlib.Path(folder) / f"{prefix}-{name}"
        df.to_csv(path, index=False, sep=";", encoding=encoding, lineterminator="\r\n")
        saved[path.as_posix()] = len(df)
    return saved
