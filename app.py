from datetime import datetime
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="Stock Auto", layout="wide")

WEB_APP_URL = "https://google.com"


# --- FONCTIONS DE CHARGEMENT ET SAUVEGARDE AVEC CACHE OPTIMISÉ ---
@st.cache_data(ttl=60)
def load_data():
    try:
        res_p = requests.get(f"{WEB_APP_URL}?sheet=Pieces", timeout=10)
        data_p = res_p.json()
        df_p = pd.DataFrame(data_p) if data_p else pd.DataFrame()
    except Exception:
        df_p = pd.DataFrame()

    if df_p.empty or not all(
        col in df_p.columns
        for col in [
            "Référence",
            "Désignation",
            "Catégorie",
            "Prix Achat",
            "Prix Vente",
            "Quantité",
            "Alerte Min",
        ]
    ):
        df_p = pd.DataFrame(
            columns=[
                "Référence",
                "Désignation",
                "Catégorie",
                "Prix Achat",
                "Prix Vente",
                "Quantité",
                "Alerte Min",
            ]
        )

    try:
        res_v = requests.get(f"{WEB_APP_URL}?sheet=Ventes", timeout=10)
        data_v = res_v.json()
        df_v = pd.DataFrame(data_v) if data_v else pd.DataFrame()
    except Exception:
        df_v = pd.DataFrame()

    if df_v.empty or not all(
        col in df_v.columns
        for col in [
            "Date",
            "Référence",
            "Désignation",
            "Quantité",
            "Total Vente",
            "Tiers",
            "Paiement",
        ]
    ):
        df_v = pd.DataFrame(
            columns=[
                "Date",
                "Référence",
                "Désignation",
                "Quantité",
                "Total Vente",
                "Tiers",
                "Paiement",
            ]
        )

    return df_p, df_v


def save_pieces(df_p):
    try:
        requests.post(
            WEB_APP_URL,
            json={"sheet": "Pieces", "rows": df_p.to_dict(orient="records")},
            timeout=10,
        )
        st.cache_data.clear()
    except Exception as e:
        st.error(f"Erreur lors de la sauvegarde des pièces : {e}")


def save_ventes(df_v):
    try:
        requests.post(
            WEB_APP_URL,
            json={"sheet": "Ventes", "rows": df_v.to_dict(orient="records")},
            timeout=10,
        )
        st.cache_data.clear()
    except Exception as e:
        st.error(f"Erreur lors de la sauvegarde des ventes : {e}")


df_p, df_v = load_data()

# État pour l'affichage des alertes (masqué par défaut)
if "show_alertes" not in st.session_state:
    st.session_state["show_alertes"] = False

st.title("🚗 Gestion de Stock Auto")

t1, t2, t3 = st.tabs(
    [
        "📦 Stock & Ventes",
        "➕ Ajouter une pièce",
        "📈 Historique & Bilan Mensuel",
    ]
)

# ---------------------------------------------------------------------
# ONGLET 1 : STOCK & ACTIONS EN DIRECT & MODIFICATION COMPLÈTE
# ---------------------------------------------------------------------
with t1:
    st.subheader("📋 Liste du stock et Actions en direct")

    if not df_p.empty:
        # --- CALCUL DES ALERTES ---
        df_p_alert = df_p.copy()
        df_p_alert["Qte_Num"] = pd.to_numeric(
            df_p_alert["Quantité"], errors="coerce"
        ).fillna(0)
        df_p_alert["Seuil_Num"] = pd.to_numeric(
            df_p_alert["Alerte Min"], errors="coerce"
        ).fillna(0)
        alertes = df_p_alert[df_p_alert["Qte_Num"] <= df_p_alert["Seuil_Num"]]

        # --- BOUTON POUR AFFICHER / MASQUER LES ALERTES ---
        nb_alertes = len(alertes)
        label_btn = (
            f"🙈 Masquer les alertes ({nb_alertes})"
            if st.session_state["show_alertes"]
            else f"🚨 Afficher les alertes de stock ({nb_alertes})"
        )
        if st.button(label_btn):
            st.session_state["show_alertes"] = not st.session_state[
                "show_alertes"
            ]
            st.rerun()

        if st.session_state["show_alertes"]:
            if not alertes.empty:
                st.warning(
                    f"⚠️ Attention : {nb_alertes} pièce(s) ont atteint ou sont"
                    " sous leur seuil d'alerte minimal !"
                )
                alertes = alertes.sort_values(
                    by=["Catégorie", "Référence"], ascending=[True, True]
                )
                for _, a_row in alertes.iterrows():
                    cat_txt = (
                        f"[{a_row['Catégorie']}] "
                        if str(a_row["Catégorie"]).strip()
                        else ""
                    )
                    st.markdown(
                        f"- 🔴 {cat_txt}**{a_row['Référence']}**"
                        f" ({a_row['Désignation']}) : Stock actuel ="
                        f" **{a_row['Quantité']}** (Seuil :"
                        f" {a_row['Alerte Min']})"
                    )
            else:
                st.success("✅ Aucune pièce en alerte de stock !")
            st.write("---")

        # --- FILTRES ET TRI PAR CATÉGORIE ET RÉFÉRENCE ---
        df_affichage = df_p.copy()
        df_affichage["Catégorie"] = (
            df_affichage["Catégorie"].fillna("Sans catégorie").astype(str)
        )
        df_affichage.loc[
            df_affichage["Catégorie"].str.strip() == "", "Catégorie"
        ] = "Sans catégorie"
        df_affichage["Référence"] = (
            df_affichage["Référence"].fillna("").astype(str)
        )

        # Tri principal par Catégorie (A-Z) puis Référence (A-Z)
        df_affichage = df_affichage.sort_values(
            by=["Catégorie", "Référence"],
            key=lambda col: col.str.lower(),
            ascending=[True, True],
        )

        col_f1, col_f2 = st.columns(2)
        with col_f1:
            req = (
                st.text_input("Rechercher (Réf ou Nom) :", key="search_bar")
                .strip()
                .upper()
            )
        with col_f2:
            liste_cats = ["Toutes les catégories"] + sorted(
                df_affichage["Catégorie"].unique().tolist(), key=str.lower
            )
            cat_choisie = st.selectbox("Filtrer par catégorie :", liste_cats)

        if req:
            df_affichage = df_affichage[
                df_affichage["Référence"].str.upper().str.contains(req, na=False)
                | df_affichage["Désignation"]
                .astype(str)
                .str.upper()
                .str.contains(req, na=False)
            ]

        if cat_choisie != "Toutes les catégories":
            df_affichage = df_affichage[
                df_affichage["Catégorie"] == cat_choisie
            ]

        st.write("---")

        # --- AFFICHAGE REGROUPÉ PAR CATÉGORIE ---
        categorie_courante = None

        for idx, row in df_affichage.iterrows():
            cat_ligne = row["Catégorie"]
            if cat_ligne != categorie_courante:
                categorie_courante = cat_ligne
                st.markdown(f"### 📁 {categorie_courante.upper()}")

            ref_id = str(row["Référence"])
            unique_key = f"{ref_id}_{idx}"
            qte_actuelle = (
                float(row["Quantité"])
                if str(row["Quantité"]).strip() != ""
                else 0.0
            )

            if f"pop_act_{unique_key}" not in st.session_state:
                st.session_state[f"pop_act_{unique_key}"] = False

            col_r1, col_r2, col_r3, col_r4, col_r5, col_r6 = st.columns(
                [1.5, 2.5, 1.2, 1.2, 1.2, 2]
            )
            col_r1.write(f"**{ref_id}**")
            col_r2.write(row["Désignation"])
            col_r3.write(f"{row['Prix Vente']} €")
            col_r4.write(f"{row['Quantité']} pcs")

            if col_r6.button(
                "🛠️ Gérer / Vendre",
                key=f"btn_act_{unique_key}",
                use_container_width=True,
            ):
                st.session_state[f"pop_act_{unique_key}"] = not st.session_state[
                    f"pop_act_{unique_key}"
                ]

            if st.session_state.get(f"pop_act_{unique_key}", False):
                st.write("")
                st.markdown(f"⚙️ **CONFIGURATION DE LA PIÈCE : {ref_id}**")
                c_p1, c_p2 = st.columns(2)

                # Colonne 1 : Ventes
                with c_p1:
                    st.markdown("### 💸 Enregistrer une Vente")
                    q_client = st.text_input(
                        "Client :",
                        value="Client comptoir",
                        key=f"qc_{unique_key}",
                    )
                    q_vendu = st.number_input(
                        "Quantité vendue :",
                        min_value=1,
                        max_value=int(qte_actuelle)
                        if int(qte_actuelle) > 0
                        else 1,
                        step=1,
                        key=f"qv_{unique_key}",
                    )
                    q_paye = st.radio(
                        "Paiement :",
                        ["💵 Espèces", "💳 Carte Bancaire"],
                        horizontal=True,
                        key=f"qp_{unique_key}",
                    )

                    if st.button(
                        "Confirmer la vente",
                        key=f"conf_v_{unique_key}",
                        type="primary",
                    ):
                        if qte_actuelle < q_vendu:
                            st.error("Stock insuffisant !")
                        else:
                            for i, p_row in df_p.iterrows():
                                if str(p_row["Référence"]) == ref_id:
                                    df_p.at[i, "Quantité"] = (
