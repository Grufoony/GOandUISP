"""
Script per produrre la classifica squadre per una manifestazione.
"""

from goanduisp.core import merge_relay_clubs, rank_teams, shrink
from goanduisp.io import get_file_name, import_df, print_info

__version__ = "2026.12.6"
__author__ = "Gregorio Berselli"


if __name__ == "__main__":
    print_info("Rank Teams", __author__, __version__)
    print(__doc__)
    print("Seleziona il file contenente i risultati")
    df = import_df(get_file_name())
    df = shrink(df)
    # relay teams are stored as separate clubs: give their points to the club of the athletes
    df = merge_relay_clubs(df)
    use_jolly = input("Vuoi considerare i jolly? [s/n] ").lower().strip() == "s"
    df = rank_teams(df, use_jolly=use_jolly)
    file_name = f"team_ranking{'_jolly' if use_jolly else ''}.csv"
    df.to_csv(file_name, index=True, sep=";")
    print(f"Classifica squadre salvata in '{file_name}'")
