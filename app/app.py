import pathlib
import tkinter as tk
from tkinter import filedialog, messagebox

import pandas as pd

from goanduisp.core import (
    assign_points_by_time,
    fill_categories,
    get_counts,
    groupdata,
    int_to_time,
    merge_relay_clubs,
    multiple_jolly,
    rank_teams,
    shrink,
    time_to_int,
    top_rankings,
)
from goanduisp.gasx import (
    HEAT_PAUSE,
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
from goanduisp.io import (
    CSV_FILETYPES,
    GASX_FILETYPES,
    RESULT_FILETYPES,
    import_df,
    save_estimate_pdf,
    save_top_rankings,
)
from goanduisp.portal import (
    INDIVIDUAL_FILE,
    ambiguous_names,
    convert_resoconto,
    output_prefix,
    read_resoconto,
    save_dbmeeting,
    split_name,
)

__version__ = "2026.12.9"
__author__ = "Gregorio Berselli"


def ask_sessions(sessions: pd.DataFrame, multiple: bool = True) -> list:
    """
    Ask which sessions (tappe) of a GoAndSwim file have to be considered, or which one if
    `multiple` is not set.
    Returns the list of the selected EventSessionId, empty if the window is closed.
    """
    dialog = tk.Toplevel()
    dialog.title("Seleziona le tappe" if multiple else "Seleziona la tappa")
    tk.Label(
        dialog,
        text="Il file contiene più tappe.\n"
        + ("Seleziona quelle da considerare:" if multiple else "Seleziona la tappa:"),
        font=("Arial", 12),
    ).pack(padx=20, pady=(20, 10))
    listbox = tk.Listbox(
        dialog,
        selectmode=tk.MULTIPLE if multiple else tk.BROWSE,
        exportselection=False,
        font=("Arial", 12),
        width=50,
        height=min(len(sessions), 15),
    )
    for row in sessions.itertuples():
        listbox.insert(tk.END, row.SessionName or f"Sessione {row.PrgNr}")
    listbox.select_set(0, tk.END if multiple else 0)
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


def ask_race_order(races: list, counts: dict):
    """
    Ask the order of the races of a session, and how the races with the same name have to be
    sorted. `counts` has how many races (one for each category and sex) share each name.
    Returns the names in the chosen order and True if the sex comes before the category, None if
    the window is closed.
    """
    dialog = tk.Toplevel()
    dialog.title("Ordine delle gare")
    tk.Label(
        dialog,
        text="Metti le gare nell'ordine in cui si disputano:\n"
        "seleziona una gara e spostala con Su e Giù.",
        font=("Arial", 12),
    ).pack(padx=20, pady=(20, 10))

    order = list(races)
    body = tk.Frame(dialog)
    body.pack(padx=20)
    listbox = tk.Listbox(
        body,
        selectmode=tk.BROWSE,
        exportselection=False,
        font=("Arial", 12),
        width=30,
        height=min(max(len(order), 5), 20),
    )
    listbox.grid(row=0, column=0, rowspan=2)

    def show(selected: int):
        listbox.delete(0, tk.END)
        for position, race in enumerate(order, start=1):
            listbox.insert(tk.END, f"{position}. {race}  ({counts[race]})")
        listbox.select_set(selected)
        listbox.see(selected)

    def move(step: int):
        selection = listbox.curselection()
        if not selection:
            return
        source = selection[0]
        target = source + step
        if not 0 <= target < len(order):
            return
        order[source], order[target] = order[target], order[source]
        show(target)

    tk.Button(
        body, text="Su", command=lambda: move(-1), font=("Arial", 12), width=6
    ).grid(row=0, column=1, padx=(10, 0), sticky="s", pady=5)
    tk.Button(
        body, text="Giù", command=lambda: move(1), font=("Arial", 12), width=6
    ).grid(row=1, column=1, padx=(10, 0), sticky="n", pady=5)
    show(0)

    tk.Label(
        dialog,
        text="Tra parentesi il numero di categorie e sessi di ogni gara,\n"
        "che vengono ordinati per:",
        font=("Arial", 12),
    ).pack(padx=20, pady=(15, 5))
    by_sex = tk.BooleanVar(dialog, value=False)
    for text, value in (
        ("categoria, poi sesso (M20 F, M20 M, M25 F, M25 M...)", False),
        ("sesso, poi categoria (M20 F, M25 F... M20 M, M25 M...)", True),
    ):
        tk.Radiobutton(
            dialog, text=text, value=value, variable=by_sex, font=("Arial", 12)
        ).pack(padx=20, anchor="w")

    confirmed = []

    def confirm():
        confirmed.append(True)
        dialog.destroy()

    buttons = tk.Frame(dialog)
    buttons.pack(pady=20)
    tk.Button(buttons, text="OK", command=confirm, font=("Arial", 12), width=10).grid(
        row=0, column=0, padx=10
    )
    tk.Button(
        buttons, text="Annulla", command=dialog.destroy, font=("Arial", 12), width=10
    ).grid(row=0, column=1, padx=10)
    dialog.grab_set()
    dialog.wait_window()
    return (order, by_sex.get()) if confirmed else None


def ordina_gare():
    file_path = filedialog.askopenfilename(
        title="Seleziona il file GoAndSwim della manifestazione",
        filetypes=GASX_FILETYPES,
    )
    if not file_path:
        return
    try:
        sessions = read_sessions(file_path)
        # a file with one session is a single program: None takes all its races
        session = None
        if len(sessions) > 1:
            selected = ask_sessions(sessions, multiple=False)
            if not selected:
                return
            session = selected[0]
        races = read_races(file_path, session)
    except Exception as e:
        messagebox.showerror("Errore", f"Errore durante la lettura del file: {e}")
        return
    if races.empty:
        messagebox.showwarning("Attenzione", "Il file non contiene gare da ordinare.")
        return

    choice = ask_race_order(race_order(races), races["Race"].value_counts().to_dict())
    if choice is None:
        return
    order, by_sex = choice

    try:
        program = sort_races(races, order, by_sex)
    except Exception as e:
        messagebox.showerror("Errore", f"Errore durante l'ordinamento delle gare: {e}")
        return
    message = (
        f"Le {len(program)} gare verranno numerate da {program['PrgNr'].iloc[0]} "
        f"a {program['PrgNr'].iloc[-1]}.\n\n"
        "Chiudere GoAndSwim prima di continuare.\n"
        "Una copia del file originale verrà salvata nella stessa cartella."
    )
    if races["InHeats"].sum() > 0:
        message += (
            "\n\nATTENZIONE: le serie sono già state composte, "
            "dopo il riordino andranno rigenerate in GoAndSwim."
        )
    if not messagebox.askokcancel("Conferma", message):
        return

    try:
        program, backup = reorder_races(file_path, session, order, by_sex)
    except Exception as e:
        messagebox.showerror("Errore", f"Errore durante la scrittura del file: {e}")
        return
    messagebox.showinfo(
        "Successo",
        f"{len(program)} gare numerate da {program['PrgNr'].iloc[0]} "
        f"a {program['PrgNr'].iloc[-1]}.\n"
        f"Copia del file originale: '{backup.name}'",
    )


def ask_estimate_options(lanes):
    """
    Ask how the heats have to be estimated: `lanes` is the number of lanes of the pool stored in
    the file, None if there is none.
    Returns the number of lanes, the seconds between two heats, and whether sexes and categories
    swim together; None if the window is closed.
    """
    dialog = tk.Toplevel()
    dialog.title("Stima delle serie")
    fields = tk.Frame(dialog)
    fields.pack(padx=20, pady=(20, 10))
    values = {}
    for row, (name, text, value) in enumerate(
        (
            ("lanes", "Corsie:", "" if lanes is None else lanes),
            ("pause", "Pausa tra le serie (secondi):", HEAT_PAUSE),
        )
    ):
        tk.Label(fields, text=text, font=("Arial", 12)).grid(
            row=row, column=0, sticky="w", pady=5
        )
        values[name] = tk.StringVar(dialog, value=str(value))
        tk.Entry(fields, textvariable=values[name], font=("Arial", 12), width=6).grid(
            row=row, column=1, padx=(10, 0), pady=5
        )

    ignore_sex = tk.BooleanVar(dialog, value=False)
    ignore_category = tk.BooleanVar(dialog, value=False)
    for text, variable in (
        ("Ignora il sesso (femmine e maschi nelle stesse serie)", ignore_sex),
        ("Ignora le categorie (categorie nelle stesse serie)", ignore_category),
    ):
        tk.Checkbutton(dialog, text=text, variable=variable, font=("Arial", 12)).pack(
            padx=20, anchor="w"
        )

    options = []

    def confirm():
        try:
            chosen = int(values["lanes"].get()), int(values["pause"].get())
        except ValueError:
            chosen = (0, 0)
        if chosen[0] < 1 or chosen[1] < 0:
            messagebox.showerror(
                "Errore",
                "Indicare il numero di corsie (almeno 1) e i secondi di pausa "
                "(0 o più) come numeri interi.",
                parent=dialog,
            )
            return
        options.extend([*chosen, ignore_sex.get(), ignore_category.get()])
        dialog.destroy()

    buttons = tk.Frame(dialog)
    buttons.pack(pady=20)
    tk.Button(buttons, text="OK", command=confirm, font=("Arial", 12), width=10).grid(
        row=0, column=0, padx=10
    )
    tk.Button(
        buttons, text="Annulla", command=dialog.destroy, font=("Arial", 12), width=10
    ).grid(row=0, column=1, padx=10)
    dialog.grab_set()
    dialog.wait_window()
    return tuple(options) or None


def stima_serie():
    file_path = filedialog.askopenfilename(
        title="Seleziona il file GoAndSwim della manifestazione",
        filetypes=GASX_FILETYPES,
    )
    if not file_path:
        return
    try:
        sessions = read_sessions(file_path)
        selected = None
        if len(sessions) > 1:
            selected = ask_sessions(sessions)
            if not selected:
                return
        entries = read_entries(file_path, selected)
    except Exception as e:
        messagebox.showerror("Errore", f"Errore durante la lettura del file: {e}")
        return
    if entries.empty:
        messagebox.showwarning("Attenzione", "Il file non contiene iscrizioni.")
        return

    lanes = entries["Lanes"].dropna()
    options = ask_estimate_options(None if lanes.empty else int(lanes.mode().iloc[0]))
    if options is None:
        return
    lanes, pause, ignore_sex, ignore_category = options
    try:
        estimate = estimate_heats(entries, lanes, pause, ignore_sex, ignore_category)
    except Exception as e:
        messagebox.showerror("Errore", f"Errore durante la stima delle serie: {e}")
        return

    notes = []
    no_time = int(estimate["SenzaTempo"].sum())
    if no_time:
        notes.append(
            f"{no_time} iscrizioni sono senza tempo: è stato usato "
            "il tempo più lento della stessa gara."
        )
    races = entries.drop_duplicates("EventRaceId")
    if races.duplicated(["EventSessionId", "PrgNr"]).any():
        notes.append(
            "Le gare non sono ancora state ordinate: "
            "la colonna Inizio segue l'ordine in cui sono nel file."
        )
    subtitle = (
        f"{pathlib.Path(file_path).name} - Corsie: {lanes} - "
        f"Pausa tra le serie: {pause} secondi - "
        f"Sessi {'insieme' if ignore_sex else 'separati'} - "
        f"Categorie {'insieme' if ignore_category else 'separate'}"
    )
    disclaimer = (
        "Inizio è il tempo trascorso dall'avvio della tappa. La stima si basa sui tempi "
        "d'iscrizione: non considera le regole con cui GoAndSwim compone le serie, gli "
        "assenti e i tempi morti tra una gara e l'altra."
    )
    try:
        file_name = save_estimate_pdf(
            estimate, subtitle=subtitle, notes=[*notes, disclaimer]
        )
    except Exception as e:
        messagebox.showerror(
            "Errore",
            f"Errore durante il salvataggio della stima: {e}\n"
            "Se il file PDF è aperto in un altro programma, chiuderlo e riprovare.",
        )
        return

    totals = estimate.groupby("EventSessionId", sort=False, dropna=False).agg(
        Tappa=("Tappa", "first"), Serie=("Serie", "sum"), Durata=("Durata", "sum")
    )
    summary = "\n".join(
        f"{row.Tappa or 'Tappa'}: {row.Serie} serie, durata {format_duration(row.Durata)}"
        for row in totals.itertuples()
    )
    messagebox.showinfo(
        "Successo",
        "\n\n".join([summary, *notes, f"Dettaglio salvato in '{file_name}'"]),
    )


if __name__ == "__main__":
    root = tk.Tk()
    root.title(f"Go And UISP - App - v{__version__}@BETA")

    frame = tk.Frame(root)
    frame.pack(expand=True)

    btn_counts = tk.Button(
        frame, text="Conteggi", command=counts, font=("Arial", 12), width=20, height=2
    )
    btn_counts.grid(row=0, column=0, columnspan=2, padx=20, pady=10)

    btn_rank = tk.Button(
        frame,
        text="Classifica Squadre",
        command=rank_teams_gui,
        font=("Arial", 12),
        width=20,
        height=2,
    )
    btn_rank.grid(row=1, column=0, padx=20, pady=10)

    btn_categorie_staffette = tk.Button(
        frame,
        text="Assegna Categorie Staffette",
        command=categorie_staffette,
        font=("Arial", 12),
        width=20,
        height=2,
    )
    btn_categorie_staffette.grid(row=1, column=1, padx=20, pady=10)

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
    btn_top.grid(row=3, column=0, columnspan=2, padx=20, pady=10)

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
    btn_sono_pronto.grid(row=5, column=0, columnspan=2, padx=20, pady=10)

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
    btn_combinata.grid(row=7, column=0, columnspan=2, padx=20, pady=10)

    # Horizontal line with text
    label_preparazione = tk.Label(
        frame, text="Preparazione Manifestazione", font=("Arial", 12)
    )
    label_preparazione.grid(row=8, column=0, sticky="w", padx=20)

    separator = tk.Frame(frame, height=2, width=250, bg="black")
    separator.grid(row=8, column=1, pady=10)

    # Converter of the entries exported by the UISP portal
    btn_resoconto = tk.Button(
        frame,
        text="Converti Resoconto Iscrizioni",
        command=converti_resoconto,
        font=("Arial", 12),
        width=24,
        height=2,
    )
    btn_resoconto.grid(row=9, column=0, padx=20, pady=10)

    # Order of the races in the program of a GoAndSwim file
    btn_ordina_gare = tk.Button(
        frame,
        text="Ordina Gare (GoAndSwim)",
        command=ordina_gare,
        font=("Arial", 12),
        width=24,
        height=2,
    )
    btn_ordina_gare.grid(row=9, column=1, padx=20, pady=10)

    # Estimate of the heats and of the duration of a GoAndSwim file
    btn_stima_serie = tk.Button(
        frame,
        text="Stima Serie e Tempi",
        command=stima_serie,
        font=("Arial", 12),
        width=25,
        height=2,
    )
    btn_stima_serie.grid(row=10, column=0, columnspan=2, padx=20, pady=10)

    root.mainloop()
