import tkinter as tk
from tkinter import messagebox, filedialog
import pathlib

import pandas as pd

from goanduisp.core import (
    shrink,
    rank_teams,
    merge_relay_clubs,
    top_rankings,
    multiple_jolly,
    groupdata,
    fill_categories,
    assign_points_by_time,
    get_counts,
    time_to_int,
    int_to_time,
)
from goanduisp.gasx import is_gasx, read_results, read_sessions
from goanduisp.io import import_df, save_top_rankings, CSV_FILETYPES, RESULT_FILETYPES
from goanduisp.portal import (
    INDIVIDUAL_FILE,
    ambiguous_names,
    convert_resoconto,
    output_prefix,
    read_resoconto,
    save_dbmeeting,
    split_name,
)

__version__ = "2026.12.6"
__author__ = "Gregorio Berselli"


def ask_sessions(sessions: pd.DataFrame) -> list:
    """
    Ask which sessions (tappe) of a GoAndSwim file have to be considered.
    Returns the list of the selected EventSessionId, empty if the window is closed.
    """
    dialog = tk.Toplevel()
    dialog.title("Seleziona le tappe")
    tk.Label(
        dialog,
        text="Il file contiene più tappe.\nSeleziona quelle da considerare:",
        font=("Arial", 12),
    ).pack(padx=20, pady=(20, 10))
    listbox = tk.Listbox(
        dialog,
        selectmode=tk.MULTIPLE,
        exportselection=False,
        font=("Arial", 12),
        width=50,
        height=min(len(sessions), 15),
    )
    for row in sessions.itertuples():
        listbox.insert(tk.END, row.SessionName or f"Sessione {row.PrgNr}")
    listbox.select_set(0, tk.END)
    listbox.pack(padx=20)

    selected = []

    def confirm():
        selected.extend(
            sessions["EventSessionId"].iloc[list(listbox.curselection())].tolist()
        )
        dialog.destroy()

    tk.Button(dialog, text="OK", command=confirm, font=("Arial", 12), width=10).pack(
        pady=20
    )
    dialog.grab_set()
    dialog.wait_window()
    return selected


def load_results(title: str = "Seleziona il file contenente i risultati"):
    """
    Ask for the file containing the results (a GoAndSwim file or a table exported from it) and
    import it. If a GoAndSwim file contains more than one session, ask which ones to consider.
    Returns None if nothing is selected or if the file cannot be read.
    """
    file_path = filedialog.askopenfilename(title=title, filetypes=RESULT_FILETYPES)
    if not file_path:
        return None
    try:
        if not is_gasx(file_path):
            return import_df(file_path)
        sessions = read_sessions(file_path)
        if len(sessions) <= 1:
            return read_results(file_path)
        selected = ask_sessions(sessions)
        if not selected:
            return None
        return read_results(file_path, sessions=selected)
    except Exception as e:
        messagebox.showerror("Errore", f"Errore durante la lettura del file: {e}")
        return None


def rank_teams_gui():
    df = load_results()
    if df is None:
        return

    df = shrink(df)
    # relay teams are stored as separate clubs: give their points to the club of the athletes
    df = merge_relay_clubs(df)

    use_jolly = messagebox.askyesno("Jolly", "Vuoi considerare i jolly?")
    try:
        df = rank_teams(df, use_jolly=use_jolly)
    except Exception as e:
        messagebox.showerror(
            "Errore", f"Errore durante il calcolo della classifica: {e}"
        )
        return

    file_name = f"team_ranking{'_jolly' if use_jolly else ''}.csv"
    df.to_csv(file_name, index=True, sep=";")
    messagebox.showinfo("Successo", f"Classifica squadre salvata in '{file_name}'")


def counts():
    df = load_results()
    if df is None:
        return

    try:
        df = get_counts(df)
    except Exception as e:
        messagebox.showerror("Errore", f"Errore durante il calcolo dei conteggi: {e}")
        return

    file_name = "conteggi.csv"
    df.to_csv(file_name, index=True, sep=";")
    messagebox.showinfo("Successo", f"Conteggi salvati in '{file_name}'")


def categorie_staffette():
    relay_file_path = filedialog.askopenfilename(
        title="Selezionare il file (portale) delle iscrizioni delle staffette."
    )
    if not relay_file_path:
        return
    individual_file_path = filedialog.askopenfilename(
        title="Selezionare il file (portale) delle iscrizioni individuali."
    )
    if not individual_file_path:
        return

    df_relay = import_df(relay_file_path)
    df_individual = import_df(individual_file_path)

    try:
        df_relay, missing_athletes = fill_categories(df_relay, df_individual)
        if missing_athletes:
            messagebox.showwarning(
                "Atleti mancanti",
                f"Non sono state trovate le seguenti iscrizioni individuali:\n{'\n'.join([f'\n{team}:\n  ' + '\n  '.join(athletes) for team, athletes in missing_athletes.items()])}",
            )
    except Exception as e:
        messagebox.showerror(
            "Errore", f"Errore durante il calcolo delle categorie: {e}"
        )
        return

    file_name = "iscrizioni-staffette.csv"
    df_relay.to_csv(file_name, index=False, sep=";")
    messagebox.showinfo("Successo", f"Iscrizioni staffette salvate in '{file_name}'")


def top_rankings_gui():
    df = load_results()
    if df is None:
        return

    use_jolly = messagebox.askyesno("Jolly", "Vuoi considerare i jolly?")
    try:
        ranking = top_rankings(df, use_jolly=use_jolly)
        doubles = multiple_jolly(df)
        saved = save_top_rankings(ranking)
    except Exception as e:
        messagebox.showerror(
            "Errore", f"Errore durante il calcolo delle classifiche: {e}"
        )
        return

    if use_jolly and not doubles.empty:
        athletes = "\n".join(
            f"{row.Cognome} {row.Nome} ({row.Societa})" for row in doubles.itertuples()
        )
        messagebox.showwarning(
            "Jolly",
            "I seguenti atleti hanno più di un jolly nella stessa tappa, "
            f"è stato considerato solo il primo:\n{athletes}",
        )
    files = "\n".join(
        f"'{file_name}' ({athletes} atleti)" for file_name, athletes in saved.items()
    )
    messagebox.showinfo("Successo", f"Classifiche salvate in:\n{files}")


def sono_pronto():
    df = load_results()
    if df is None:
        return

    df = shrink(df=df, keep_valid_times=True)
    if "RelayTeamId" in df.columns:
        # points are assigned by time to individual races only
        df = df[df["RelayTeamId"].isna()]
    dir_path = filedialog.askdirectory(
        title="Seleziona la cartella contenente le tabelle tempi/punteggi"
    )
    try:
        df = assign_points_by_time(df, dir_path)
    except Exception as e:
        messagebox.showerror("Errore", f"Errore durante l'assegnazione dei punti: {e}")
        return

    file_name = "points.csv"
    df.to_csv(file_name, index=False, header=True, sep=";")
    messagebox.showinfo("Successo", f"File punteggi salvato in '{file_name}'")


def combinata():
    dir_path = filedialog.askdirectory(
        title="Seleziona la cartella contenente i risultati della combinata"
    )
    if not dir_path:
        return
    # Concat all dataframes in the directory
    df = pd.DataFrame()
    for file_path in pathlib.Path(dir_path).iterdir():
        if file_path.suffix.lower() in (".csv", ".gasx"):
            temp_df = import_df(file_path.as_posix())
            df = pd.concat([df, temp_df], ignore_index=True)
    try:
        df = groupdata(df, filterRace=" C")
        df = df[df["GareDisputate"] >= 5]
        file_name = "accumulo"
        # Check that the time in TempoFiltro is 2* the time of other Tempoi columns
        for _, row in df.iterrows():
            # sum all the times with Tempo in the column name
            sum_time = sum(
                [
                    time_to_int(row[col])
                    for col in df.columns
                    if "Tempo" in col and "Filtro" not in col
                ]
            )
            # check if the sum is equal to the time in TempoFiltro
            if sum_time != time_to_int(row["TempoFiltro"]) * 2:
                print(
                    f"Errore: {row['Nome']} {row['Cognome']} {row['Societa']} {abs(sum_time - time_to_int(row['TempoFiltro']) * 2)}"
                )
                # Replace the time in TempoFiltro with the sum of the other times
                df.at[_, "TempoFiltro"] = int_to_time(
                    sum_time
                    - max(
                        [
                            time_to_int(row[col])
                            for col in df.columns
                            if "Tempo" in col and "Filtro" not in col
                        ]
                    )
                )
        df_subs = df.copy()
        # Set Gara1 as 100 M
        df_subs["Gara1"] = "100 M"
        df_subs["Tempo1"] = df_subs["TempoFiltro"]
        df_subs.insert(0, "CodSocieta", "")
        df_subs["Regione"] = ""
        # Keep only the columns needed
        df_subs = df_subs[
            [
                "CodSocieta",
                "Cognome",
                "Nome",
                "Anno",
                "Sesso",
                "Gara1",
                "Tempo1",
                "Societa",
                "Regione",
            ]
        ]

    except Exception as e:
        messagebox.showerror(
            "Errore", f"Errore durante il calcolo della combinata: {e}"
        )
        return
    df.to_csv("accumulo.csv", index=False, sep=";")
    df_subs.to_csv("iscrizioni-combinata.csv", index=False, sep=";")
    messagebox.showinfo(
        "Successo", f"Classifica combinata salvata in '{file_name}.csv'"
    )


def ask_surnames(names: list):
    """
    Ask where the surname ends for the athletes whose name has more than two words: the resoconto
    of the portal has surname and name in the same cell.
    Returns the surname of each athlete, None if the window is closed.
    """
    dialog = tk.Toplevel()
    dialog.title("Cognome e nome")
    tk.Label(
        dialog,
        text="Il resoconto non separa il cognome dal nome.\n"
        "Scegli il cognome di questi atleti:",
        font=("Arial", 12),
    ).pack(padx=20, pady=(20, 10))

    # the list scrolls when the athletes do not fit in the window
    container = tk.Frame(dialog)
    container.pack(padx=20, fill="both", expand=True)
    canvas = tk.Canvas(container, highlightthickness=0)
    scrollbar = tk.Scrollbar(container, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=scrollbar.set)
    rows = tk.Frame(canvas)
    canvas.create_window((0, 0), window=rows, anchor="nw")

    choices = {}
    for i, athlete in enumerate(names):
        words = athlete.split()
        choices[athlete] = tk.StringVar(dialog, value=split_name(athlete)[0])
        tk.Label(rows, text=athlete, font=("Arial", 12), anchor="w").grid(
            row=i, column=0, sticky="w", padx=(0, 20)
        )
        for size in range(1, len(words)):
            surname = " ".join(words[:size])
            tk.Radiobutton(
                rows,
                text=surname,
                value=surname,
                variable=choices[athlete],
                font=("Arial", 12),
            ).grid(row=i, column=size, sticky="w")

    rows.update_idletasks()
    max_height = 400
    canvas.configure(
        width=rows.winfo_reqwidth(),
        height=min(rows.winfo_reqheight(), max_height),
        scrollregion=(0, 0, rows.winfo_reqwidth(), rows.winfo_reqheight()),
    )
    canvas.pack(side="left", fill="both", expand=True)
    if rows.winfo_reqheight() > max_height:
        scrollbar.pack(side="right", fill="y")

    surnames = {}

    def confirm():
        surnames.update({athlete: choice.get() for athlete, choice in choices.items()})
        dialog.destroy()

    tk.Button(dialog, text="OK", command=confirm, font=("Arial", 12), width=10).pack(
        pady=20
    )
    dialog.grab_set()
    dialog.wait_window()
    return surnames or None


def converti_resoconto():
    file_path = filedialog.askopenfilename(
        title="Seleziona il resoconto delle iscrizioni scaricato dal portale",
        filetypes=CSV_FILETYPES + [("Tutti i file", "*.*")],
    )
    if not file_path:
        return
    try:
        df = read_resoconto(file_path)
        names = ambiguous_names(df)
    except Exception as e:
        messagebox.showerror("Errore", f"Errore durante la lettura del file: {e}")
        return

    surnames = {}
    if names:
        surnames = ask_surnames(names)
        if surnames is None:
            return

    try:
        individual, relays, warnings = convert_resoconto(df, surnames=surnames)
        saved = save_dbmeeting(individual, relays, output_prefix(file_path))
    except Exception as e:
        messagebox.showerror(
            "Errore", f"Errore durante la conversione delle iscrizioni: {e}"
        )
        return

    if not saved:
        messagebox.showwarning("Attenzione", "Il resoconto non contiene iscrizioni.")
        return
    if warnings:
        messagebox.showwarning("Attenzione", "\n\n".join(warnings))
    files = "\n".join(
        f"'{file_name}' "
        f"({rows} {'atleti' if file_name.endswith(INDIVIDUAL_FILE) else 'staffette'})"
        for file_name, rows in saved.items()
    )
    messagebox.showinfo("Successo", f"Iscrizioni salvate in:\n{files}")


if __name__ == "__main__":
    root = tk.Tk()
    root.title(f"Go And UISP - App - v{__version__}@BETA")

    frame = tk.Frame(root)
    frame.pack(expand=True)

    btn_counts = tk.Button(
        frame, text="Conteggi", command=counts, font=("Arial", 12), width=20, height=2
    )
    btn_counts.grid(row=0, column=0, columnspan=2, padx=20, pady=20)

    btn_rank = tk.Button(
        frame,
        text="Classifica Squadre",
        command=rank_teams_gui,
        font=("Arial", 12),
        width=20,
        height=2,
    )
    btn_rank.grid(row=1, column=0, padx=20, pady=20)

    btn_categorie_staffette = tk.Button(
        frame,
        text="Assegna Categorie Staffette",
        command=categorie_staffette,
        font=("Arial", 12),
        width=20,
        height=2,
    )
    btn_categorie_staffette.grid(row=1, column=1, padx=20, pady=20)

    # Horizontal line with text
    label_yc = tk.Label(frame, text="Circuito YOUNG CHALLENGE", font=("Arial", 12))
    label_yc.grid(row=2, column=0, sticky="w", padx=20)

    separator = tk.Frame(frame, height=2, width=250, bg="black")
    separator.grid(row=2, column=1, pady=10)

    btn_top = tk.Button(
        frame,
        text="Classifiche TOP 350 / ALL IN",
        command=top_rankings_gui,
        font=("Arial", 12),
        width=25,
        height=2,
    )
    btn_top.grid(row=3, column=0, columnspan=2, padx=20, pady=20)

    # Horizontal line with text
    label_circuito = tk.Label(frame, text="Circuito SONO PRONTO", font=("Arial", 12))
    label_circuito.grid(row=4, column=0, sticky="w", padx=20)

    separator = tk.Frame(frame, height=2, width=250, bg="black")
    separator.grid(row=4, column=1, pady=10)

    # SONO PRONTO button
    btn_sono_pronto = tk.Button(
        frame,
        text="Calcolo Punteggi Individuali",
        command=sono_pronto,
        font=("Arial", 12),
        width=25,
        height=2,
    )
    btn_sono_pronto.grid(row=5, column=0, columnspan=2, padx=20, pady=20)

    # Horizontal line with text
    label_circuito = tk.Label(frame, text="Combinata degli Stili", font=("Arial", 12))
    label_circuito.grid(row=6, column=0, sticky="w", padx=20)

    separator = tk.Frame(frame, height=2, width=250, bg="black")
    separator.grid(row=6, column=1, pady=10)

    # Combinata button
    btn_combinata = tk.Button(
        frame,
        text="Crea iscrizioni finali",
        command=combinata,
        font=("Arial", 12),
        width=25,
        height=2,
    )
    btn_combinata.grid(row=7, column=0, columnspan=2, padx=20, pady=20)

    # Horizontal line with text
    label_portale = tk.Label(frame, text="Portale UISP", font=("Arial", 12))
    label_portale.grid(row=8, column=0, sticky="w", padx=20)

    separator = tk.Frame(frame, height=2, width=250, bg="black")
    separator.grid(row=8, column=1, pady=10)

    # Converter of the entries exported by the portal
    btn_resoconto = tk.Button(
        frame,
        text="Converti Resoconto Iscrizioni",
        command=converti_resoconto,
        font=("Arial", 12),
        width=25,
        height=2,
    )
    btn_resoconto.grid(row=9, column=0, columnspan=2, padx=20, pady=20)

    root.mainloop()
