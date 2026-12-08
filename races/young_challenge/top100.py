"""
Questo programma è stato creato per la manifestazione "YOUNG CHALLENGE": calcola le classifiche
individuali TOP ALL IN e TOP 350 di ogni tappa, per categoria e sesso.
"""

from goanduisp.core import multiple_jolly, top_rankings
from goanduisp.io import (
    get_file_name,
    import_df,
    print_counts,
    print_info,
    save_top_rankings,
)

__version__ = "2026.12.6"
__author__ = "Gregorio Berselli"

if __name__ == "__main__":
    print_info("YoungChallenge", __author__, __version__)
    print(__doc__)
    # ask for jolly count
    use_jolly = input("Vuoi considerare i jolly? [s/n] ").lower().strip() == "s"
    df = import_df(get_file_name())
    print_counts(df)
    ranking = top_rankings(df, use_jolly=use_jolly)
    doubles = multiple_jolly(df)
    if use_jolly and not doubles.empty:
        print(
            "ATTENZIONE: i seguenti atleti hanno più di un jolly nella stessa tappa, "
            "è stato considerato solo il primo."
        )
        print(doubles.to_string(index=False))
    # print the first 5 athletes of each ranking, category and sex
    print(ranking[ranking["Posizione"] <= 5].to_string(index=False))
    for file_name, athletes in save_top_rankings(ranking).items():
        print(f"Classifica salvata in {file_name} ({athletes} atleti)")
