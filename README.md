# GOandUISP
Script Python per l'elaborazione dei risultati di GoAndSwim (letti direttamente dal file _.GasX_ della manifestazione) e per la creazione di file di input per il portale online UISP.

***

## File gare
Nella sottocartella *races* sono presenti cartelle per varie manifestazioni contenenti file utili per esse.

***

## Ottenere l'eseguibile
L'applicazione per Windows si scarica dalla pagina delle [release](https://github.com/Grufoony/GOandUISP/releases/latest): il file *goanduisp-windows.zip* contiene l'eseguibile *goanduisp.exe*, che non richiede installazione.

Per qualsiasi problema [scrivimi una mail](mailto:gregorio.berselli@studio.unibo.it).

***

## Sviluppo
Il progetto usa [uv](https://docs.astral.sh/uv/) per gestire Python e le dipendenze (definite in *pyproject.toml*, versioni bloccate in *uv.lock*).

```bash
uv sync                                  # crea .venv con libreria e strumenti di sviluppo
uv run python app/app.py                 # avvia l'applicazione
uv run python test/generate_dataset.py   # genera i dati sintetici per i test
uv run pytest                            # esegue i test
uv run ruff check . && uv run ruff format --check .
uv add <pacchetto>                       # aggiunge una dipendenza
```

Per creare l'eseguibile Windows eseguire *build.bat*: richiede un Python installato da python.org, perché con i Python scaricati da uv PyInstaller non include Tcl/Tk e l'eseguibile non si avvia.

***

## File di input

### File GoAndSwim (_.GasX_)
I risultati vengono letti direttamente dal file _.GasX_ della manifestazione, lo stesso che si apre con GoAndSwim: quando il programma chiede il file contenente i risultati basta selezionarlo, senza passare da Excel.

- Il file viene aperto in sola lettura: il programma non lo modifica in alcun modo.
- Vengono letti i risultati di tutte le gare, sia individuali che staffette.
- Se il file contiene più sessioni (ad esempio le tappe di un circuito), l'applicazione chiede quali considerare: di default sono tutte selezionate, così da ottenere l'accumulo dell'intero circuito.
- Nella classifica squadre i punti delle staffette vengono sommati a quelli della società di appartenenza: GoAndSwim registra ogni staffetta come una società a parte, con lo stesso nome seguito dalla lettera della squadra (es. _ROSSI NUOTO A_ e _ROSSI NUOTO B_ per le staffette di _ROSSI NUOTO_).

Lo stesso vale per chi utilizza la libreria da Python:

```python
from goanduisp.io import import_df
from goanduisp.gasx import read_sessions, read_results

df = import_df("manifestazione.GasX")  # tutti i risultati
tappe = read_sessions("manifestazione.GasX")  # elenco delle sessioni
df = read_results(
    "manifestazione.GasX", sessions=tappe["EventSessionId"].iloc[0]
)  # una sola sessione
```

Per tenere solo il miglior tempo valido di ciascun atleta per distanza e stile, anche su più tappe, si può usare `groupdata(df, keep_best_time=True)`. Questa opzione scarta anche i tempi nulli, mancanti o non leggibili, ad esempio `00'00"00` e `NT`. In caso di parità vale il primo risultato. I punti e l'eventuale jolly sono quelli della prova selezionata. Senza questa opzione si contano tutte le prove con stato valido.

```python
from goanduisp.core import groupdata

risultati = groupdata(df, keep_best_time=True)
```

### File CSV o Excel
Rimane possibile selezionare un file _.csv_ (separatore `;`) o _.xlsx_ contenente l'esportazione dei risultati di GoAndSwim, con la riga di intestazione. Le colonne sono le stesse che si ottengono leggendo il file _.GasX_ (`ClubName`, `Fullname`, `BirthYear`, `Sex`, `CategoryId`, `StyleId`, `Length`, `RaceTime`, `RaceStatus`, `CalculationFlag`, `Point`, `Point2`, ...), con i tempi nel formato `00'45"30`.

***

## YOUNG CHALLENGE: classifiche TOP ALL IN e TOP 350
Il pulsante _Classifiche TOP 350 / ALL IN_ dell'applicazione (o lo script *races/young_challenge/top100.py*) produce i file *top_all_in.csv* e *top_350.csv*, con una classifica per ogni tappa, categoria e sesso. Si considerano le sole gare individuali.

- **TOP ALL IN**: atleti con un tempo valido in tutte le gare individuali della tappa. Una squalifica, un'assenza o una mancata partenza escludono l'atleta da questa classifica. Il punteggio è la somma dei punti di tutte le gare.
- **TOP 350**: atleti con un tempo valido in almeno un 50, un 100 e un 200, indipendentemente da ciò che accade nelle altre gare (gli atleti della TOP ALL IN compaiono quindi anche qui). Il punteggio è la somma dei punti del miglior 50, del miglior 100 e del miglior 200.
- **Jolly**: la gara jolly di un atleta è quella contrassegnata con una `J` su GoAndSwim (nella colonna in cui compaiono la `T` dei tempi validi o la `A` degli assenti) e i suoi punti valgono doppio. Nella TOP 350 il raddoppio conta nella scelta della gara migliore. Se un atleta ha più di un jolly nella stessa tappa viene considerato solo il primo in ordine di programma e il programma lo segnala.
- **Parità**: a parità di punti precede l'atleta con il tempo migliore nella prima gara a stile libero disputata; chi non ha gare a stile libero segue gli altri.

Nei file, la colonna `Dettaglio` riporta le gare conteggiate con i relativi punti (`x2` indica il jolly).

***

## Generare automaticamente le categorie delle staffette
In questo caso serviranno i due file forniti dal portale nazionale UISP, *<nome\>-dbmeeting.csv* e *<nome\>-staffette-dbmeeting.csv*.
Se presenti nella cartella il programma produrrà in output il file *<nome\>-staffette.csv*.

***

## Convertire il resoconto delle iscrizioni del portale
Il portale UISP esporta le iscrizioni in un unico file, *resoconto_iscrizioni_<numero\>_<data\>.csv*, con una riga per ogni iscrizione. Il pulsante _Converti Resoconto Iscrizioni_ dell'applicazione ne ricava i due file importabili su GoAndSwim, salvati nella cartella corrente:

- *<numero\>-riepilogo-dbmeeting.csv*: le iscrizioni individuali, una riga per atleta;
- *<numero\>-riepilogo-staffette.csv*: le staffette, una riga per squadra, con gli atleti in ordine di frazione seguiti dalle riserve.

Il resoconto non contiene tutte le informazioni dei vecchi file, per cui:

- **Sesso**: viene dedotto dal numero di gara. Il portale elenca ogni gara due volte, prima la femminile e poi la maschile: tra i due numeri della stessa gara il minore è assegnato alle femmine e il maggiore ai maschi. Chi è iscritto solo a gare che compaiono con un unico numero resta senza sesso e viene segnalato. Le "Mistaffette" sono indicate come miste (`X`).
- **Cognome e nome**: nel resoconto sono nella stessa cella. Per gli atleti con più di due parole (es. _Degli Esposti Martina_, _Rossi Maria Vittoria_) l'applicazione chiede quale sia il cognome, proponendo una scelta.
- **Codice della società e regione**: non sono presenti nel resoconto, le colonne `CodSocietà` e `Regione` restano vuote.

I tempi sono convertiti nel formato `minuti secondi centesimi` (`2:08.00` diventa `2 8 0`, un tempo mancante `0 0 0`) e le gare nelle sigle di GoAndSwim (`200 Stile Libero` diventa `200 SL`, `4x50 Mistaffetta Mista` diventa `4x50 Misti`). Se un atleta ha più di cinque gare vengono aggiunte le colonne `Gara6`, `Tempo6` e così via. Al termine l'applicazione elenca ciò che non è riuscita a convertire (gare o tempi non riconosciuti, iscrizioni non confermate) e che va controllato a mano.

La stessa conversione è disponibile in Python con le funzioni del modulo `goanduisp.portal`:

```python
from goanduisp.portal import (
    convert_resoconto,
    output_prefix,
    read_resoconto,
    save_dbmeeting,
)

file_name = "resoconto_iscrizioni_86_20261208_0210.csv"
individuali, staffette, avvisi = convert_resoconto(read_resoconto(file_name))
save_dbmeeting(individuali, staffette, output_prefix(file_name))
```

***

## Ordinare le gare di un file GoAndSwim
Dopo l'importazione delle iscrizioni GoAndSwim ha in programma una gara per ogni categoria e sesso, tutte con lo stesso numero d'ordine. Il pulsante _Ordina Gare (GoAndSwim)_ dell'applicazione le numera 10, 20, 30... direttamente nel file _.GasX_:

1. si sceglie il file (e la tappa, se il file ne contiene più di una: ogni tappa è numerata a partire da 10);
2. si mettono le gare (es. _800 SL_, _50 SL_, _50 RANA_...) nell'ordine in cui si disputano, con i pulsanti _Su_ e _Giù_;
3. si sceglie come ordinare categorie e sessi all'interno di ogni gara: per categoria e poi per sesso (_M20 F_, _M20 M_, _M25 F_...) oppure per sesso e poi per categoria (tutte le femmine, poi tutti i maschi). Le categorie vanno dalla più giovane alla più anziana, i sessi nell'ordine femmine, maschi, misti.

**GoAndSwim deve essere chiuso** mentre si esegue l'operazione. Prima di modificare il file il programma ne salva una copia nella stessa cartella (*<nome\>_backup_<data\>_<ora\>.GasX*): per annullare basta usare quella. Viene modificato soltanto il numero d'ordine delle gare della tappa scelta; se le serie erano già state composte andranno rigenerate in GoAndSwim.

In Python:

```python
from goanduisp.gasx import race_order, read_races, reorder_races

gare = race_order(read_races("manifestazione.GasX"))  # le gare, nell'ordine attuale
ordine = ["800 SL", "50 SL", "50 RANA", "100 DORSO", "4X50 MISTI"]
programma, copia = reorder_races("manifestazione.GasX", None, ordine)
```

***

## Stimare le serie e la durata di una manifestazione
Il pulsante _Stima Serie e Tempi_ dell'applicazione legge le iscrizioni e i tempi d'iscrizione da un file _.GasX_ (che non viene modificato) e stima quante serie verranno disputate e quanto dureranno. Nella finestra si indicano:

- **Corsie**: il numero di corsie, proposto in base alla vasca indicata nel file;
- **Pausa tra le serie**: i secondi tra la fine di una serie e la partenza della successiva (60 se non modificati);
- **Ignora il sesso** e **Ignora le categorie**: per far nuotare nelle stesse serie femmine e maschi e/o le diverse categorie.

La stima è calcolata così:

1. gli iscritti alla stessa gara (es. _50 SL_) con la stessa categoria e lo stesso sesso, salvo che questi vengano ignorati, nuotano insieme: vengono ordinati per tempo d'iscrizione e divisi in serie che riempiono le corsie;
2. una serie dura quanto il tempo d'iscrizione più lento che contiene, più la pausa;
3. a chi è iscritto senza tempo viene attribuito il tempo più lento della stessa gara (di qualsiasi categoria e sesso); se nessuno ha un tempo, 2 minuti ogni 100 metri;
4. le gare si susseguono nell'ordine del programma.

Il risultato è salvato nel PDF *stima_serie.pdf*: per ogni tappa il totale di serie e durata, seguito da una tabella con una riga per ogni gruppo che nuota insieme (iscritti, iscritti senza tempo, numero di serie, inizio dall'avvio della tappa e durata). Il messaggio finale riporta serie e durata totali di ogni tappa.

Si tratta di una stima: non tiene conto delle regole con cui GoAndSwim compone le serie (ad esempio il numero minimo di atleti per serie), degli assenti e dei tempi morti tra una gara e l'altra.

In Python:

```python
from goanduisp.gasx import estimate_heats, format_duration, read_entries
from goanduisp.io import save_estimate_pdf

iscrizioni = read_entries("manifestazione.GasX")
stima = estimate_heats(iscrizioni, lanes=8, pause=60, ignore_sex=True)
print(stima["Serie"].sum(), format_duration(stima["Durata"].sum()))
save_estimate_pdf(stima, "stima_serie.pdf")
```

