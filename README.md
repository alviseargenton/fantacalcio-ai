# Fantacalcio AI — dashboard iniziale

## Avvio
1. Installa Python 3.10 o superiore.
2. Apri un terminale nella cartella del progetto.
3. Esegui:
   ```bash
   pip install -r requirements.txt
   streamlit run app.py
   ```
4. Si aprirà la dashboard nel browser.

## Inserimento manuale
Inserisci un giocatore per riga con ruolo Classic P/D/C/A. Per ogni giocatore indica:
- voto previsto;
- probabilità di prendere voto;
- probabilità di gol, assist, ammonizione ed espulsione per la partita.

Le probabilità di gol/assist/cartellini sono percentuali per l'intera partita, non per 90 minuti.

## Limiti della versione 0.1
Questa versione ottimizza la formazione a partire dalle stime inserite dall'utente. Non recupera ancora dati in automatico e non include modificatore difesa, imbattibilità del portiere, rigori, autogol, gol subiti e altri bonus/malus. Prima di usarla come supporto decisionale, verifica che le regole della tua lega coincidano con quelle configurate.
