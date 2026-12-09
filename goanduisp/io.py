"""
This module contains functions to manage user input/output.

Methods
-------
    get_file_name: ask for a file and return its path or exit if no file is selected
    import_df: import a DataFrame from a GasX, CSV or xlsx file
    print_info: print the info string
    print_counts: print the number of present and subscribed athletes
    save_top_rankings: save the YOUNG CHALLENGE individual rankings, one file for each ranking
    save_estimate_pdf: save the estimate of the heats and of the duration of a program as a PDF
    to_dbmeeting_subs: save the subscriptions in the DBMeeting format
"""

import sys

import pandas as pd
from fpdf import FPDF
from fpdf.fonts import FontFace

from .core import TOP_350, TOP_ALL_IN, get_counts
from .gasx import format_duration, is_gasx, read_results
from .version import __version_core__, __version_io__

TOP_FILE_NAMES = {TOP_ALL_IN: "top_all_in.csv", TOP_350: "top_350.csv"}
ESTIMATE_FILE_NAME = "stima_serie.pdf"
# Columns of the table of the estimate: title, relative width and alignment. "Categoria" and
# "Sesso" are written only if the estimate has them.
ESTIMATE_PDF_COLUMNS = {
    "Gara": ("Gara", 30, "L"),
    "Categoria": ("Categoria", 18, "C"),
    "Sesso": ("Sesso", 12, "C"),
    "Iscritti": ("Iscritti", 15, "R"),
    "SenzaTempo": ("Senza tempo", 20, "R"),
    "Serie": ("Serie", 12, "R"),
    "Inizio": ("Inizio", 18, "R"),
    "Durata": ("Durata", 18, "R"),
}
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


class _EstimatePdf(FPDF):
    """A PDF with the number of the page at the bottom of each one."""

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.set_text_color(110)
        self.cell(0, 5, f"Pagina {self.page_no()} di {{nb}}", align="C")


def _pdf_text(value) -> str:
    """
    The text of a value for the fonts built in a PDF, which have the Western European letters
    only: any other character becomes a question mark. A missing value is empty.
    """
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    return str(value).encode("latin-1", "replace").decode("latin-1")


def save_estimate_pdf(
    estimate: pd.DataFrame,
    file_name: str = ESTIMATE_FILE_NAME,
    title: str = "Stima delle serie e dei tempi",
    subtitle: str = "",
    notes: list | None = None,
) -> str:
    """
    Save the estimate of the heats and of the duration of a program as a PDF: for each session,
    the total and a table with a row for each group of entries which swim together.

    Parameters
    ----------
    estimate : pd.DataFrame
        The estimate computed by goanduisp.gasx.estimate_heats.
    file_name : str, optional
        The path of the file to write. Default is "stima_serie.pdf" in the current folder.
    title : str, optional
        The title of the document.
    subtitle : str, optional
        A line written under the title, as the settings of the estimate.
    notes : list of str, optional
        The paragraphs written after the tables.

    Returns
    -------
    str
        The path of the file.
    """
    pdf = _EstimatePdf(format="A4")
    pdf.set_title(_pdf_text(title))
    pdf.set_margins(15, 15)
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_page()

    pdf.set_font("Helvetica", style="B", size=16)
    pdf.multi_cell(0, 8, _pdf_text(title), new_x="LMARGIN", new_y="NEXT")
    if subtitle:
        pdf.set_font("Helvetica", size=10)
        pdf.set_text_color(90)
        pdf.multi_cell(0, 5, _pdf_text(subtitle), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0)

    columns = [column for column in ESTIMATE_PDF_COLUMNS if column in estimate.columns]
    aligns = [ESTIMATE_PDF_COLUMNS[column][2] for column in columns]
    bold = FontFace(emphasis="BOLD")
    for _, session in estimate.groupby("EventSessionId", sort=False, dropna=False):
        heats = int(session["Serie"].sum())
        duration = format_duration(session["Durata"].sum())
        pdf.ln(6)
        pdf.set_font("Helvetica", style="B", size=12)
        pdf.multi_cell(
            0,
            6,
            _pdf_text(session["Tappa"].iloc[0]) or "Programma",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.set_font("Helvetica", size=11)
        pdf.multi_cell(
            0,
            6,
            f"{heats} serie, durata stimata {duration}",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.ln(2)

        pdf.set_font("Helvetica", size=9)
        with pdf.table(
            col_widths=[ESTIMATE_PDF_COLUMNS[column][1] for column in columns],
            borders_layout="HORIZONTAL_LINES",
            cell_fill_color=(242, 242, 242),
            cell_fill_mode="ROWS",
            line_height=5.5,
            headings_style=bold,
        ) as table:
            row = table.row()
            for column, align in zip(columns, aligns):
                row.cell(ESTIMATE_PDF_COLUMNS[column][0], align=align)
            for values in session[columns].itertuples(index=False):
                row = table.row()
                for column, value, align in zip(columns, values, aligns):
                    if column in ("Inizio", "Durata"):
                        value = format_duration(value)
                    row.cell(_pdf_text(value), align=align)
            totals = {
                "Gara": "Totale",
                "Iscritti": int(session["Iscritti"].sum()),
                "SenzaTempo": int(session["SenzaTempo"].sum()),
                "Serie": heats,
                "Durata": duration,
            }
            row = table.row()
            for column, align in zip(columns, aligns):
                row.cell(str(totals.get(column, "")), align=align, style=bold)

    if notes:
        pdf.ln(6)
        pdf.set_font("Helvetica", size=9)
        pdf.set_text_color(60)
        for note in notes:
            pdf.multi_cell(0, 4.5, _pdf_text(note), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1.5)
    pdf.output(str(file_name))
    return str(file_name)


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
