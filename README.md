# Comitato breakout

Strumento quotidiano per azioni NYSE e Nasdaq, solo acquisti. Il codice trova i segnali e calcola 75 punti su 100; Claude verifica il catalizzatore (25 punti) e riunisce un comitato di analisti. **Non invia ordini.** Non è consulenza finanziaria.

## Attivazione
1. *Settings → Secrets and variables → Actions → New repository secret*: nome `SEC_USER_AGENT`, valore `Nome Cognome indirizzo@email`. La SEC chiede un contatto a chi scarica i dati; il valore resta nascosto.
2. *Actions → scansione → Run workflow* per la prima esecuzione.
3. Attività pianificate in Claude, secondo `istruzioni/`.

## Segnale: condizioni tutte obbligatorie
| Condizione | Regola |
|---|---|
| Volume | almeno 1,5 volte la media delle 20 sedute precedenti |
| Trend | prezzo > media 50 > media 200 |
| Chiusura | positiva e nel terzo superiore del range |
| Estensione | non oltre 2 ATR(14) sopra la media a 20 giorni |
| Mercato | SPY sopra la media a 200 giorni, altrimenti solo osservazione |

Servono almeno 201 sedute di storico per calcolare la media a 200 giorni: le quotazioni più recenti restano fuori.

## Punteggio
| Componente | Punti | Calcolo |
|---|---|---|
| Forza relativa | 30 | posizione in classifica a 3 mesi; zero se non batte SPY |
| Volume | 25 | 10 punti a 1,5 volte la media, 25 da 4 volte |
| Catalizzatore | 25 | assegnato dal comitato, solo con data e fonte |
| Volatilità | 10 | escursione delle 10 sedute prima del segnale rispetto alle 40 precedenti |
| Fondamentali | 10 | 5 se i ricavi crescono, 5 se debito/capitale è al massimo 150% |

## Piano
Ingresso entro 0,5 ATR dalla chiusura, stop a 2 ATR, uscita sotto la media a 20 giorni o dopo 60 sedute. Rischio 1% del capitale per titolo, quota massima 20%, 5 posizioni, 2 per settore.

## File
- `config.yaml`: tutti i parametri.
- `output/candidati.json`: risultati dell'ultima seduta. `output/grafici.json`: serie dei grafici, da 5 minuti a tutto lo storico. `output/registro.csv`: ogni segnale con i suoi esiti. `output/decisioni.csv`: i giudizi del comitato, senza dati del conto.
- `privato/`: report e dati del conto, esclusi da Git.

## Limiti
- Il metodo **non è stato provato sul passato**: l'unica verifica è il registro.
- Yahoo Finance si usa tramite una libreria non ufficiale che può bloccarsi. Sotto l'80% di copertura non escono segnali.
- Non c'è un filtro di liquidità: possono comparire titoli piccoli, valutati dal risk manager.
- Ricavi e debito vengono dai bilanci SEC; settore e data della trimestrale da Yahoo, che può rifiutare le richieste (il settore passa allora al codice SIC della SEC).
- Per banche e società estere ricavi e debito SEC sono spesso N/D: il comitato li cerca nelle fonti primarie.
- Obbligazioni e privilegiate Nasdaq riconoscibili dalla sigla sono escluse; le altre le verifica il comitato dal nome.
- Il debito/capitale è poco indicativo per banche e assicurazioni.
- GitHub può avviare la scansione con ore di ritardo.
- Il registro contiene rendimenti lordi, senza costi eToro.
