import itertools
import math
import pandas as pd
import streamlit as st
import requests

st.set_page_config(page_title="Fantacalcio AI", page_icon="⚽", layout="wide")

st.title("⚽ Fantacalcio AI — Serie A Classic")
st.caption("Dashboard iniziale: inserisci manualmente la rosa e le stime per la prossima giornata.")
# StrikerAPI connection test
with st.expander("🔌 Test connessione StrikerAPI"):
    if st.button("Verifica connessione API"):
        try:
            api_key = st.secrets["STRIKERAPI_KEY"]

            response = requests.post(
                "https://mcp.strikerapi.com/v1/get_data_status",
                headers={
                    "x-api-key": api_key,
                    "Content-Type": "application/json"
                },
                json={},
                timeout=20
            )

            if response.status_code == 200:
                st.success("Connessione StrikerAPI riuscita!")
                st.json(response.json())
                remaining = response.headers.get("x-credits-remaining")
                if remaining:
                    st.write(f"Crediti API rimanenti: {remaining}")
            else:
                st.error(f"API error: {response.status_code}")
                st.write(response.text[:500])

        except KeyError:
            st.error("Chiave STRIKERAPI_KEY non trovata nei Secrets.")
        except Exception as e:
            st.error(f"Errore di connessione: {e}")
# Serie A player database
st.subheader("⚽ Database giocatori Serie A")

if st.button("Scarica giocatori Serie A"):
    try:
        api_key = st.secrets["STRIKERAPI_KEY"]

        response = requests.post(
            "https://mcp.strikerapi.com/v1/get_squad",
            headers={
                "x-api-key": api_key,
                "Content-Type": "application/json"
            },
            json={"league": "seriea"},
            timeout=60
        )

        response.raise_for_status()
        result = response.json().get("data", {})

        players = []

        if isinstance(result, dict):
            if "players" in result:
                players = result["players"]
            else:
                for team_data in result.values():
                    if isinstance(team_data, dict):
                        players.extend(team_data.get("players", []))
                    elif isinstance(team_data, list):
                        players.extend(team_data)

        elif isinstance(result, list):
            for team_data in result:
                if isinstance(team_data, dict):
                    players.extend(team_data.get("players", []))

        if players:
            df_players = pd.DataFrame(players)
            st.session_state["seriea_players"] = df_players
            st.success(f"Scaricati {len(df_players)} giocatori!")
        else:
            st.warning("Nessun giocatore trovato. Controlliamo il formato della risposta.")

    except Exception as e:
        st.error(f"Errore nel download: {e}")

if "seriea_players" in st.session_state:
    st.dataframe(
        st.session_state["seriea_players"],
        use_container_width=True
    )

st.info(
    "Il modello usa probabilità e stime inserite dall'utente. Non scarica ancora automaticamente "
    "statistiche o probabili formazioni: questa prima versione serve a costruire e testare il motore "
    "di ottimizzazione. Le probabilità di gol/assist/malus vanno inserite come probabilità per la "
    "partita (non per 90 minuti)."
)

POSITIONS = ["P", "D", "C", "A"]
FORMATIONS = [(3,4,3), (3,5,2), (4,3,3), (4,4,2), (4,5,1), (5,3,2), (5,4,1)]

def starter_xfp(row):
    p_vote = max(0.0, min(1.0, float(row["Prob. voto (%)"]) / 100))
    # Probabilità evento per la partita: bonus/malus attesi non vengono moltiplicati
    # di nuovo per la probabilità di voto.
    return (
        p_vote * float(row["Voto previsto"])
        + 3.0 * float(row["Prob. gol (%)"]) / 100
        + 1.0 * float(row["Prob. assist (%)"]) / 100
        - 0.5 * float(row["Prob. giallo (%)"]) / 100
        - 1.0 * float(row["Prob. rosso (%)"]) / 100
    )

def optimize(df):
    available = df[df["Disponibile"]].copy()
    if available.empty:
        return None, None, "Inserisci almeno un giocatore disponibile."

    available["xFP"] = available.apply(starter_xfp, axis=1)
    keepers = available[available["Ruolo"] == "P"]
    if len(keepers) < 1:
        return None, available, "Serve almeno un portiere disponibile."

    best = None
    for d, c, a in FORMATIONS:
        pools = {
            "P": keepers,
            "D": available[available["Ruolo"] == "D"],
            "C": available[available["Ruolo"] == "C"],
            "A": available[available["Ruolo"] == "A"],
        }
        if len(pools["D"]) < d or len(pools["C"]) < c or len(pools["A"]) < a:
            continue
        # Il portiere titolare è quello con xFP più alto.
        p_idx = pools["P"].nlargest(1, "xFP").index.tolist()
        best_d = pools["D"].nlargest(d, "xFP").index.tolist()
        best_c = pools["C"].nlargest(c, "xFP").index.tolist()
        best_a = pools["A"].nlargest(a, "xFP").index.tolist()
        chosen = p_idx + best_d + best_c + best_a
        score = float(available.loc[chosen, "xFP"].sum())
        if best is None or score > best["score"]:
            best = {"formation": f"{d}-{c}-{a}", "score": score, "indices": chosen}
    if best is None:
        return None, available, "Rosa insufficiente per comporre uno dei moduli Classic supportati."
    starters = available.loc[best["indices"]].copy()
    starters["Ordine ruolo"] = starters["Ruolo"].map({"P":0, "D":1, "C":2, "A":3})
    starters = starters.sort_values(["Ordine ruolo", "xFP"], ascending=[True, False])
    bench = available.drop(index=best["indices"]).sort_values("xFP", ascending=False)
    return (best, starters, bench), available, None

def blank_roster():
    return pd.DataFrame([
        {"Giocatore":"", "Squadra":"", "Ruolo":"P", "Disponibile":True,
         "Voto previsto":6.0, "Prob. voto (%)":90.0, "Prob. gol (%)":0.0,
         "Prob. assist (%)":0.0, "Prob. giallo (%)":5.0, "Prob. rosso (%)":0.5},
    ])

if "roster" not in st.session_state:
    st.session_state.roster = blank_roster()

st.subheader("1. Inserimento rosa")
st.write("Aggiungi una riga per ogni calciatore. Usa il ruolo Fantacalcio Classic: P, D, C oppure A.")
edited = st.data_editor(
    st.session_state.roster,
    num_rows="dynamic",
    use_container_width=True,
    hide_index=True,
    column_config={
        "Ruolo": st.column_config.SelectboxColumn("Ruolo", options=POSITIONS, required=True),
        "Disponibile": st.column_config.CheckboxColumn("Disponibile", default=True),
        "Voto previsto": st.column_config.NumberColumn("Voto previsto", min_value=0.0, max_value=10.0, step=0.1, format="%.1f"),
        "Prob. voto (%)": st.column_config.NumberColumn("Prob. voto (%)", min_value=0.0, max_value=100.0, step=1.0),
        "Prob. gol (%)": st.column_config.NumberColumn("Prob. gol (%)", min_value=0.0, max_value=100.0, step=1.0),
        "Prob. assist (%)": st.column_config.NumberColumn("Prob. assist (%)", min_value=0.0, max_value=100.0, step=1.0),
        "Prob. giallo (%)": st.column_config.NumberColumn("Prob. giallo (%)", min_value=0.0, max_value=100.0, step=1.0),
        "Prob. rosso (%)": st.column_config.NumberColumn("Prob. rosso (%)", min_value=0.0, max_value=100.0, step=0.5),
    },
    key="roster_editor",
)
st.session_state.roster = edited

col1, col2 = st.columns([1, 1])
with col1:
    if st.button("➕ Aggiungi riga giocatore"):
        st.session_state.roster = pd.concat([edited, blank_roster()], ignore_index=True)
        st.rerun()
with col2:
    uploaded = st.file_uploader("Oppure importa la rosa da CSV", type=["csv"])
    if uploaded is not None:
        try:
            st.session_state.roster = pd.read_csv(uploaded)
            st.success("CSV caricato. Controlla che le colonne corrispondano alla tabella.")
            st.rerun()
        except Exception as exc:
            st.error(f"Impossibile leggere il CSV: {exc}")

st.caption(
    "Colonne richieste: Giocatore, Squadra, Ruolo, Disponibile, Voto previsto, "
    "Prob. voto (%), Prob. gol (%), Prob. assist (%), Prob. giallo (%), Prob. rosso (%)."
)

st.subheader("2. Calcolo formazione")
if st.button("🎯 Calcola formazione ottimale", type="primary", use_container_width=True):
    try:
        required = ["Giocatore", "Squadra", "Ruolo", "Disponibile", "Voto previsto",
                    "Prob. voto (%)", "Prob. gol (%)", "Prob. assist (%)",
                    "Prob. giallo (%)", "Prob. rosso (%)"]
        missing = [c for c in required if c not in edited.columns]
        if missing:
            st.error("Mancano queste colonne: " + ", ".join(missing))
        elif edited.empty or (edited["Giocatore"].fillna("").astype(str).str.strip() == "").all():
            st.warning("Inserisci almeno un giocatore.")
        else:
            clean = edited.copy()
            clean = clean[clean["Giocatore"].fillna("").astype(str).str.strip() != ""]
            for col in required[4:]:
                clean[col] = pd.to_numeric(clean[col], errors="coerce").fillna(0)
            clean["Ruolo"] = clean["Ruolo"].fillna("").astype(str).str.upper()
            clean["Disponibile"] = clean["Disponibile"].fillna(False).astype(bool)
            if not clean["Ruolo"].isin(POSITIONS).all():
                st.error("Ruoli non validi: usa P, D, C, A.")
            elif ((clean[["Prob. voto (%)", "Prob. gol (%)", "Prob. assist (%)",
                          "Prob. giallo (%)", "Prob. rosso (%)"]] < 0) |
                  (clean[["Prob. voto (%)", "Prob. gol (%)", "Prob. assist (%)",
                          "Prob. giallo (%)", "Prob. rosso (%)"]] > 100)).any().any():
                st.error("Le probabilità devono essere comprese tra 0 e 100.")
            else:
                result, pool, error = optimize(clean)
                if error:
                    st.error(error)
                else:
                    best, starters, bench = result
                    st.success(f"Modulo consigliato: {best['formation']} — xFP titolari: {best['score']:.2f}")
                    st.subheader("Undici consigliato")
                    display = starters[["Ruolo", "Giocatore", "Squadra", "Voto previsto",
                                         "Prob. voto (%)", "xFP"]].copy()
                    display["xFP"] = display["xFP"].map(lambda x: f"{x:.2f}")
                    st.dataframe(display, hide_index=True, use_container_width=True)
                    st.subheader("Panchina — ordinata per xFP")
                    if bench.empty:
                        st.write("Nessun altro giocatore disponibile.")
                    else:
                        bdisplay = bench[["Ruolo", "Giocatore", "Squadra", "Prob. voto (%)", "xFP"]].copy()
                        bdisplay["xFP"] = bdisplay["xFP"].map(lambda x: f"{x:.2f}")
                        st.dataframe(bdisplay, hide_index=True, use_container_width=True)
                    st.download_button(
                        "⬇️ Scarica formazione consigliata (CSV)",
                        starters.to_csv(index=False).encode("utf-8-sig"),
                        file_name="formazione_consigliata.csv",
                        mime="text/csv",
                    )
                    st.caption(
                        "Nota: l'ottimizzatore massimizza gli xFP dei titolari tra i moduli supportati. "
                        "Non applica ancora modificatore difesa, bonus portiere, imbattibilità, rigori, "
                        "autogol, gol subiti o regole personalizzate."
                    )
    except Exception as exc:
        st.exception(exc)

with st.expander("Come interpretare il punteggio"):
    st.markdown(
        """
        **Formula attuale (versione 0.1):**

        `xFP = P(voto) × voto previsto + 3 × P(gol) + P(assist) − 0,5 × P(giallo) − P(rosso)`

        Le probabilità di gol, assist e cartellini sono inserite come probabilità per l'intera partita.
        La formula è una prima approssimazione: per una versione predittiva vera dovremo stimare
        automaticamente queste probabilità da xG/xA, minuti attesi, titolarità, avversario e dati storici.
        """
    )

st.subheader("3. Prossimo sviluppo")
st.markdown(
    """
    - Importazione automatica di calendario, statistiche e probabili formazioni.
    - Modello separato per portieri, difensori, centrocampisti e attaccanti.
    - Calcolo dei bonus/malus previsti secondo il regolamento completo della lega.
    - Backtesting sulle giornate precedenti e calibrazione delle probabilità.
    """
)

# Personal Fantacalcio squad builder
st.subheader("👥 La mia rosa")

POSITION_MAP = {
    "Goalkeeper": "P",
    "Defender": "D",
    "Midfielder": "C",
    "Forward": "A"
}

SQUAD_LIMITS = {"P": 3, "D": 8, "C": 8, "A": 6}

if "seriea_players" not in st.session_state:
    st.info("Scarica prima il database giocatori Serie A.")

else:
    df_players = st.session_state["seriea_players"].copy()

    def find_column(df, possible_names):
        for col in df.columns:
            normalized = str(col).lower().replace("_", " ").strip()
            if normalized in possible_names:
                return col
        return None

    id_col = find_column(df_players, {"player id", "id"})
    name_col = find_column(df_players, {"name", "player name"})
    team_col = find_column(df_players, {"team", "team name"})
    position_col = find_column(df_players, {"position"})

    if not all([id_col, name_col, position_col]):
        st.error("Colonne giocatore non riconosciute.")

    else:
        df_players[id_col] = df_players[id_col].astype(str)
        df_players["Fantacalcio"] = df_players[position_col].map(POSITION_MAP)
        df_players = df_players.dropna(subset=["Fantacalcio"])

        player_labels = {}
        for _, player in df_players.iterrows():
            pid = str(player[id_col])
            name = str(player[name_col])
            team = str(player[team_col]) if team_col else ""
            role = player["Fantacalcio"]
            player_labels[pid] = f"{name} | {team} | {role}"

        # Connect to Supabase
        try:
            supabase_url = st.secrets["SUPABASE_URL"].rstrip("/")
            supabase_key = st.secrets["SUPABASE_KEY"]

            db_headers = {
                "apikey": supabase_key,
                "Authorization": f"Bearer {supabase_key}",
                "Content-Type": "application/json"
            }

            # Load saved squad once per session
            if "squad_loaded" not in st.session_state:
                saved_response = requests.get(
                    f"{supabase_url}/rest/v1/my_squad",
                    headers=db_headers,
                    params={"select": "player_id"},
                    timeout=20
                )
                saved_response.raise_for_status()

                saved_ids = [
                    str(row["player_id"])
                    for row in saved_response.json()
                ]

                st.session_state["my_squad_ids"] = [
                    pid for pid in saved_ids if pid in player_labels
                ]
                st.session_state["squad_loaded"] = True

            if "my_squad_ids" not in st.session_state:
                st.session_state["my_squad_ids"] = []

            selected_ids = st.multiselect(
                "Cerca e seleziona i giocatori della tua rosa",
                options=list(player_labels.keys()),
                format_func=lambda x: player_labels[x],
                default=[
                    x for x in st.session_state["my_squad_ids"]
                    if x in player_labels
                ]
            )

            st.session_state["my_squad_ids"] = selected_ids

            my_squad = df_players[
                df_players[id_col].isin(selected_ids)
            ].copy()

            st.write(f"Giocatori selezionati: {len(my_squad)} / 25")

            valid_squad = len(my_squad) <= 25

            for role, limit in SQUAD_LIMITS.items():
                count = int((my_squad["Fantacalcio"] == role).sum())
                st.write(f"**{role}:** {count} / {limit}")

                if count > limit:
                    valid_squad = False
                    st.warning(f"Limite superato per il ruolo {role}.")

            if not my_squad.empty:
                st.dataframe(my_squad, use_container_width=True)
                
            # Test automatic statistics for one selected player
            if selected_ids:
                test_player_id = st.selectbox(
                    "Choose a player to test statistics",
                    options=selected_ids,
                    format_func=lambda x: player_labels[x]
                )

                if st.button("📊 Fetch player statistics"):
                    try:
                        striker_key = st.secrets["STRIKERAPI_KEY"]

                        stats_response = requests.post(
                            "https://mcp.strikerapi.com/v1/get_player",
                            headers={
                                "x-api-key": striker_key,
                                "Content-Type": "application/json"
                            },
                            json={
                                "player_id": str(test_player_id),
                                "league": "seriea"
                            },
                            timeout=30
                        )

                        stats_response.raise_for_status()
                        
                        stats_result = stats_response.json()
                        stats_data = stats_result.get("data", stats_result)
                        seasons = stats_data.get("seasons", [])

                        if seasons:
                            stats_df = pd.DataFrame(seasons)

                            def get_stat(row, possible_names):
                                for col in stats_df.columns:
                                    normalized = (
                                        str(col).lower()
                                        .replace("_", "")
                                        .replace(" ", "")
                                        .replace("-", "")
                                    )
                                    if normalized in possible_names:
                                        try:
                                            return float(
                                                str(row[col]).replace(",", ".")
                                            )
                                        except (ValueError, TypeError):
                                            return 0.0
                                return 0.0

                            player_role = df_players.loc[
                                df_players[id_col] == str(test_player_id),
                                "Fantacalcio"
                            ].iloc[0]

                            actual_points = []
                            expected_points = []
                            points_per_appearance = []
                            expected_per_appearance = []

                            for _, row in stats_df.iterrows():
                                goals = get_stat(row, {"goals", "goal"})
                                assists = get_stat(row, {"assists", "assist"})
                                own_goals = get_stat(row, {"owngoals", "owngoal"})
                                xg = get_stat(row, {"xg"})
                                xa = get_stat(row, {"xa"})
                                yellow = get_stat(
                                    row, {"yellowcard", "yellowcards"}
                                )
                                red = get_stat(
                                    row, {"redcard", "redcards"}
                                )
                                clean_sheets = get_stat(
                                    row, {"cleansheet", "cleansheets"}
                                )
                                appearances = get_stat(
                                    row, {"appearances", "apps"}
                                )

                                goalkeeper_bonus = (
                                    clean_sheets if player_role == "P" else 0
                                )

                                actual = (
                                    goals * 3
                                    + assists
                                    - yellow * 0.5
                                    - red
                                    + goalkeeper_bonus
                                    - own_goals * 2
                                )

                                expected = (
                                    xg * 3
                                    + xa
                                    - yellow * 0.5
                                    - red
                                    + goalkeeper_bonus
                                    - own_goals * 2
                                )

                                actual_points.append(round(actual, 2))
                                expected_points.append(round(expected, 2))

                                points_per_appearance.append(
                                    round(actual / appearances, 2)
                                    if appearances else 0
                                )

                                expected_per_appearance.append(
                                    round(expected / appearances, 2)
                                    if appearances else 0
                                )

                            stats_df["Actual fantasy points"] = actual_points
                            stats_df["Expected fantasy points"] = expected_points
                            stats_df["Actual points / appearance"] = (
                                points_per_appearance
                            )
                            stats_df["Expected points / appearance"] = (
                                expected_per_appearance
                            )

                            st.success("Statistics and fantasy points calculated!")

                            st.dataframe(
                                stats_df,
                                use_container_width=True
                            )

                        else:
                            st.info("No season statistics were returned.")
                            st.json(stats_data)



                    except Exception as e:
                        st.error(f"Statistics error: {e}")


            
            if st.button("🧤 Test goalkeeper match log"):
                try:
                    striker_key = st.secrets["STRIKERAPI_KEY"]

                    games_response = requests.post(
                        "https://mcp.strikerapi.com/v1/get_player_games",
                        headers={
                            "x-api-key": striker_key,
                            "Content-Type": "application/json"
                        },
                        json={
                            "player_id": str(test_player_id),
                            "league": "seriea",
                            "limit": 20
                        },
                        timeout=30
                    )

                    games_response.raise_for_status()
                    games_result = games_response.json()
                    games_data = games_result.get("data", games_result)
                    games = games_data.get("games", [])

                    if games:
                        games_df = pd.DataFrame(games)
                        st.success("Match log retrieved!")
                        st.write("Available statistics:")
                        st.write(list(games_df.columns))
                        st.dataframe(games_df, use_container_width=True)
                    else:
                        st.info("No match data returned.")
                        st.json(games_data)

                except Exception as e:
                    st.error(f"Match log error: {e}")

            if st.button("💾 Save my squad"):
                if not valid_squad:
                    st.error("Correggi i limiti della rosa prima di salvare.")

                else:
                    records = []

                    for _, player in my_squad.iterrows():
                        records.append({
                            "player_id": str(player[id_col]),
                            "player_name": str(player[name_col]),
                            "team": str(player[team_col]) if team_col else "",
                            "position": str(player["Fantacalcio"])
                        })

                    try:
                        # Add or update selected players
                        if records:
                            save_response = requests.post(
                                f"{supabase_url}/rest/v1/my_squad",
                                headers={
                                    **db_headers,
                                    "Prefer": "resolution=merge-duplicates,return=minimal"
                                },
                                json=records,
                                timeout=20
                            )
                            save_response.raise_for_status()

                        # Remove players no longer selected
                        if selected_ids:
                            quoted_ids = ",".join(
                                '"' + pid.replace('"', '\\"') + '"'
                                for pid in selected_ids
                            )
                            delete_filter = f"not.in.({quoted_ids})"
                        else:
                            delete_filter = "not.is.null"

                        delete_response = requests.delete(
                            f"{supabase_url}/rest/v1/my_squad",
                            headers=db_headers,
                            params={"player_id": delete_filter},
                            timeout=20
                        )
                        delete_response.raise_for_status()

                        st.success("Rosa salvata correttamente su Supabase!")

                    except Exception as e:
                        st.error(f"Errore durante il salvataggio: {e}")

        except Exception as e:
            st.error(f"Errore di connessione a Supabase: {e}")
