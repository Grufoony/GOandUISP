"""
This module contains functions to manage user input/output.

Methods
-------
    get_file_name: ask for a file and return its path or exit if no file is selected
    import_df: import a DataFrame from a GasX, CSV or xlsx file
    print_info: print the info string
    print_counts: print the number of present and subscribed athletes
    save_top_rankings: save the YOUNG CHALLENGE individual rankings, one file for each ranking
    to_dbmeeting_subs: save the subscriptions in the DBMeeting format
"""

import sys

import pandas as pd

from .core import TOP_350, TOP_ALL_IN, get_counts
from .gasx import is_gasx, read_results
from .version import __version_core__, __version_io__

TOP_FILE_NAMES = {TOP_ALL_IN: "top_all_in.csv", TOP_350: "top_350.csv"}
GASX_FILETYPES = [("GoAndSwim", ("*.GasX", "*.gasx", "*.GASX"))]
CSV_FILETYPES = [("CSV", "*.csv")]
# file types accepted as results: the GoAndSwim file itself or a table exported from it
RESULT_FILETYPES = GASX_FILETYPES + [
    ("CSV / Excel", ("*.csv", "*.xlsx")),
    ("Tutti i file", "*.*"),
]


def get_file_name(force_csv: bool = False) -> str:
    """
    Ask for a file and return its path or exit if no file is selected.

    Parameters
    ----------
    force_csv : bool, optional
        If True only CSV files can be selected, otherwise GoAndSwim (GasX) files are proposed
        first, followed by CSV and xlsx ones. By default False

    Returns
    -------
    str
        The path of the selected file.
    """
    # imported here so that this module can be used where no graphical interface is available
    from tkinter import filedialog

    if force_csv:
        title = "Seleziona il file CSV da cui leggere i dati"
        filetypes = CSV_FILETYPES
    else:
        title = "Seleziona il file da cui leggere i dati"
        filetypes = RESULT_FILETYPES
    file_name = filedialog.askopenfilename(title=title, filetypes=filetypes)
    if not file_name:
        print("Nessun file selezionato, esco.")
        input("Premi un tasto qualsiasi per chiudere...")
        sys.exit(0)
    return file_name


def import_df(file_name: str, header=0, sep=";") -> pd.DataFrame:
    """
    Import a DataFrame from a GoAndSwim (GasX), CSV or xslx file.

    Parameters
    ----------
    file_name : str
        The path of the file to import.
    header : int, optional
        The row containing the column names (CSV and xlsx files only), by default 0
    sep : str, optional
        The column separator (CSV files only), by default ";"

    Returns
    -------
    pd.DataFrame
        The imported DataFrame. For a GasX file it contains the results of all its sessions,
        see goanduisp.gasx.read_results.
    """
    if is_gasx(file_name):
        return read_results(file_name)
    if file_name.endswith(".xlsx"):
        return pd.read_excel(file_name, header=header)
    else:
        return pd.read_csv(file_name, header=header, sep=sep)


def print_info(script: str, author: str, version: str) -> None:
    """
    Print the info string.

    Parameters
    ----------
    script : str
        The name of the script.
    author : str
        The name of the author.
    version : str
        The version of the script.

    Returns
    -------
    None
    """
    print(f"{script} by {author}, aggiornato al {version}")
    print(f"Basato su GOandUISP: core v{__version_core__} - io v{__version_io__}")


def print_counts(df: pd.DataFrame) -> None:
    """
    Print the the number of present athletes and the total number of athletes.
    Then, print the DataFrame with the counts of present and total athletes for each team.

    Parameters
    ----------
    df : pd.DataFrame
        The DataFrame with the athletes data.

    Returns
    -------
    None
    """
    count_df = get_counts(df)
    print(f"Totale iscritti: {count_df['Iscritti'].sum()}")
    print(f"Totale presenti: {count_df['Presenti'].sum()}")
    print(count_df)


def save_top_rankings(ranking: pd.DataFrame) -> dict:
    """
    Save the YOUNG CHALLENGE individual rankings in the current folder, one CSV file for each
    ranking: "top_all_in.csv" and "top_350.csv".

    Parameters
    ----------
    ranking : pd.DataFrame
        The rankings computed by goanduisp.core.top_rankings.

    Returns
    -------
    dict
        The number of athletes saved in each file, with the file names as keys.
    """
    saved = {}
    for name, file_name in TOP_FILE_NAMES.items():
        df = ranking[ranking["Classifica"] == name].drop(columns="Classifica")
        df.to_csv(file_name, index=False, sep=";")
        saved[file_name] = len(df)
    return saved


def to_dbmeeting_subs(df: pd.DataFrame, file_name: str) -> None:
    """
    Save the DataFrame with the subscriptions to the DBMeeting format.

    Parameters
    ----------
    df : pd.DataFrame
        The DataFrame with the subscriptions data.
    file_name : str
        The name of the file to save.

    Returns
    -------
    None
    """
    df.to_csv(file_name, index=False, sep=";")
