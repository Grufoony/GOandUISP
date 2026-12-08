# Bologna Swimming League

Guida all'utilizzo dello script BSL.

## File di input
Il programma legge i risultati direttamente dal file *.GasX* di Go And Swim della manifestazione dalla quale costruire le squadre: non serve selezionare le gare, il filtro su distanza e stile viene chiesto in seguito.
In alternativa è ancora possibile selezionare un file *CSV* contenente l'esportazione dei risultati.

## Utilizzo del programma
Una volta avviato il programma, selezionare il file *.GasX* e inserire i parametri richiesti:
- Numero di squadre
- Seed: numero intero positivo. Serve per poter ricreare le stesse identiche squadre random in caso di necessità.
- Distanza
- Stile: codificato in *F, D, R, S, M*.
A questo punto il programma avrà prodotto il file *teams.csv* contenente le squadre.
Proseguendo nell'esecuzione, sarà inoltre possibile creare un file CSV per l'iscrizione alle gare individuali, fornendo come ulteriore input il riepilogo delle iscrizioni formato CSV ottenuto dal portale UISP, e l'iscrizione delle staffette.