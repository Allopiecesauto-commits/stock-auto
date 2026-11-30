from datetime import datetime
import json
import pandas as pd
from PIL import Image
import requests
import streamlit as st
from google import genai
from google.genai import types

st.set_page_config(page_title="Stock Auto", layout="wide")
G = "goo" + "gle.com"
WEB_APP_URL = f"https://script.{G}/macros/s/AKfycbzH7w2yTxxslMP0lAD45LslEJTZkcbSbXVyoPONJEeO8kWiS1rhZWSS6ORVzBAEM33BJQ/exec"
SHEET_ID = "1H4GYOMMqA6lGpbXhbQ-HrzFJAeoBjj7TdFcq_62nirg"

def load_data_from_sheets():
    cols_p = ["Référence", "Désignation", "Catégorie", "Prix Achat", "Prix Vente", "Quantité", "Alerte Min"]
    try:
        url_p = f"https://docs.{G}/spreadsheets/d/{SHEET_ID}/export?format=csv"
        df_p = pd.read_csv(url_p, decimal=",")
    except Exception:
        df_p = pd.DataFrame()
    if df_p.empty or not all(c in df_p.columns for c in cols_p):
        df_p = pd.DataFrame(columns=cols_p)
    else:
        df_p = df_p[cols_p].dropna(how="all").reset_index(drop=True)

    cols_v = ["Date", "Référence", "Désignation", "Quantité", "Total Vente", "Tiers", "Paiement"]
    try:
        url_v = f"https://docs.{G}/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet=Ventes"
        df_v = pd.read_csv(url_v, decimal=",")
    except Exception:
        df_v = pd.DataFrame()
    if df_v.empty or not all(c in df_v.columns for c in cols_v):
        df_v = pd.DataFrame(columns=cols_v)
    else:
        df_v = df_v[cols_v].dropna(how="all").reset_index(drop=True)

    return df_p, df_v

def save_pieces(df_p):
    st.session_state["df_p"] = df_p.reset_index(drop=True)
    try:
        requests.post(WEB_APP_URL, json={"sheet": "Pieces", "rows": st.session_state["df_p"].fillna("").to_dict(orient="records")}, timeout=12)
    except Exception as e:
        st.error(f"Erreur sauvegarde pièces : {e}")

def save_ventes(df_v):
    st.session_state["df_v"] = df_v.reset_index(drop=True)
    try:
        requests.post(WEB_APP_URL, json={"sheet": "Ventes", "rows": st.session_state["df_v"].fillna("").to_dict(orient="records")}, timeout=12)
    except Exception as e:
        st.error(f"Erreur sauvegarde ventes : {e}")

def analyser_lot_ia(image_file, consigne, df_stock):
    api_key = st.secrets.get("GEMINI_API_KEY", "")
    if not api_key:
        st.error("Clé GEMINI_API_KEY manquante dans les Secrets Streamlit.")
        return []
    try:
        client = genai.Client(api_key=api_key)
        img = Image.open(image_file)
        img.thumbnail((768, 768))
        refs_existantes = ""
        if not df_stock.empty:
            lignes_ref = [f"{r['Référence']} ({r['Désignation']} - PV:{r['Prix Vente']}€)" for _, r in df_stock.head(150).iterrows()]
            refs_existantes = "Références déjà en stock : " + ", ".join(lignes_ref)

        prompt = f"""Tu es un magasinier expert en pièces automobiles en France. Analyse cette photo contenant UNE ou PLUSIEURS pièces.
Consigne utilisateur : "{consigne if consigne else 'Garde les références visibles ou associe aux équivalents en stock.'}"
{refs_existantes}
Règles :
1. Identifie CHAQUE référence distincte sur l'image (nouvelle pièce ou déjà en stock).
2. Compte précisément le nombre d'exemplaires (quantité) pour chaque référence.
3. Si une marque d'équivalence est demandée (ex: Knecht, Mann, Bosch, Valeo) ou existe déjà dans notre stock, utilise cette référence.
4. Indique un "Prix Vente" réaliste TTC en euros en France (ou reprends notre prix de vente si déjà en stock).
5. Réponds UNIQUEMENT avec une liste JSON strict :
[{{"Référence": "REF_MAJUSCULE", "Désignation": "Nom précis et marque", "Catégorie": "Catégorie", "Prix Achat": 0.0, "Prix Vente": 15.0, "Quantité": 1, "Alerte Min": 1}}]"""

        response = None
        for modele in ["gemini-3.8-flash", "gemini-3-flash-preview", "gemini-2.5-pro"]:
            try:
                response = client.models.generate_content(
                    model=modele,
                    contents=[img, prompt],
                    config=types.GenerateContentConfig(response_mime_type="application/json", thinking_config=types.ThinkingConfig(thinking_budget=0)),
                )
                break
            except Exception as err_m:
                if "503" in str(err_m) or "404" in str(err_m):
                    continue
                raise err_m
        if response is None:
            st.error("Serveurs IA saturés, réessayez dans 10 secondes.")
            return []

        res = json.loads(response.text)
        liste = res if isinstance(res, list) else [res]
        if not df_stock.empty:
            for item in liste:
                ref_u = str(item.get("Référence", "")).strip().upper()
                match = df_stock[df_stock["Référence"].astype(str).str.upper() == ref_u]
                if not match.empty:
                    item["Désignation"] = match["Désignation"].iat[0]
                    item["Catégorie"] = match["Catégorie"].iat[0]
                    item["Prix Achat"] = float(match["Prix Achat"].iat[0] or 0)
                    if float(match["Prix Vente"].iat[0] or 0) > 0:
                        item["Prix Vente"] = float(match["Prix Vente"].iat[0])
                    item["Alerte Min"] = int(float(match["Alerte Min"].iat[0] or 1))
        return liste
    except Exception as e:
        st.error(f"Erreur IA : {e}")
        return []

if "df_p" not in st.session_state or "df_v" not in st.session_state:
    st.session_state["df_p"], st.session_state["df_v"] = load_data_from_sheets()

df_p = st.session_state["df_p"]
df_v = st.session_state["df_v"]

if "show_alertes" not in st.session_state:
    st.session_state["show_alertes"] = False
if "lot_ia" not in st.session_state:
    st.session_state["lot_ia"] = pd.DataFrame()

col_t1, col_t2 = st.columns([4, 1])
col_t1.title("🚗 Gestion de Stock Auto")
if col_t2.button("🔄 Actualiser"):
    st.session_state["df_p"], st.session_state["df_v"] = load_data_from_sheets()
    st.rerun()

t1, t2, t3 = st.tabs(["📦 Stock & Ventes", "➕ Ajouter une pièce", "📈 Historique & Bilan Mensuel"])
with t1:
    st.subheader("📋 Liste du stock et Actions en direct")
    if not df_p.empty:
        df_p_alert = df_p.copy()
        df_p_alert["Qte_Num"] = pd.to_numeric(df_p_alert["Quantité"], errors="coerce").fillna(0)
        df_p_alert["Seuil_Num"] = pd.to_numeric(df_p_alert["Alerte Min"], errors="coerce").fillna(0)
        alertes = df_p_alert[df_p_alert["Qte_Num"] <= df_p_alert["Seuil_Num"]]

        nb_alertes = len(alertes)
        label_btn = f"🙈 Masquer les alertes ({nb_alertes})" if st.session_state["show_alertes"] else f"🚨 Afficher les alertes de stock ({nb_alertes})"
        if st.button(label_btn):
            st.session_state["show_alertes"] = not st.session_state["show_alertes"]
            st.rerun()

        if st.session_state["show_alertes"]:
            if not alertes.empty:
                st.warning(f"⚠️ Attention : {nb_alertes} pièce(s) ont atteint ou sont sous leur seuil d'alerte minimal !")
                alertes = alertes.sort_values(by=["Catégorie", "Référence"], ascending=[True, True])
                for _, a_row in alertes.iterrows():
                    cat_txt = f"[{a_row['Catégorie']}] " if str(a_row["Catégorie"]).strip() else ""
                    st.markdown(f"- 🔴 {cat_txt}**{a_row['Référence']}** ({a_row['Désignation']}) : Stock actuel = **{a_row['Quantité']}** (Seuil : {a_row['Alerte Min']})")
            else:
                st.success("✅ Aucune pièce en alerte de stock !")
            st.write("---")

        df_affichage = df_p.copy()
        df_affichage["Catégorie"] = df_affichage["Catégorie"].fillna("Sans catégorie").astype(str)
        df_affichage.loc[df_affichage["Catégorie"].str.strip() == "", "Catégorie"] = "Sans catégorie"
        df_affichage["Référence"] = df_affichage["Référence"].fillna("").astype(str)
        df_affichage = df_affichage.sort_values(by=["Catégorie", "Référence"], key=lambda col: col.str.lower(), ascending=[True, True])

        col_f1, col_f2 = st.columns(2)
        with col_f1:
            req = st.text_input("Rechercher (Réf ou Nom) :", key="search_bar").strip().upper()
        with col_f2:
            liste_cats = ["Toutes les catégories"] + sorted(df_affichage["Catégorie"].unique().tolist(), key=str.lower)
            cat_choisie = st.selectbox("Filtrer par catégorie :", liste_cats)

        if req:
            df_affichage = df_affichage[df_affichage["Référence"].str.upper().str.contains(req, na=False) | df_affichage["Désignation"].astype(str).str.upper().str.contains(req, na=False)]
        if cat_choisie != "Toutes les catégories":
            df_affichage = df_affichage[df_affichage["Catégorie"] == cat_choisie]

        st.write("---")
        categorie_courante = None

        for idx, row in df_affichage.iterrows():
            cat_ligne = row["Catégorie"]
            if cat_ligne != categorie_courante:
                categorie_courante = cat_ligne
                st.markdown(f"### 📁 {categorie_courante.upper()}")

            ref_id = str(row["Référence"])
            unique_key = f"{ref_id}_{idx}"
            qte_actuelle = float(row["Quantité"]) if pd.notna(row["Quantité"]) and str(row["Quantité"]).strip() != "" else 0.0

            if f"pop_act_{unique_key}" not in st.session_state:
                st.session_state[f"pop_act_{unique_key}"] = False

            col_r1, col_r2, col_r3, col_r4, col_r5, col_r6 = st.columns([1.5, 2.5, 1.2, 1.2, 1.2, 2])
            col_r1.write(f"**{ref_id}**")
            col_r2.write(row["Désignation"])
            col_r3.write(f"{row['Prix Vente']} €")
            col_r4.write(f"{int(qte_actuelle)} pcs")

            if col_r6.button("🛠️ Gérer / Vendre", key=f"btn_act_{unique_key}", use_container_width=True):
                st.session_state[f"pop_act_{unique_key}"] = not st.session_state[f"pop_act_{unique_key}"]

            if st.session_state.get(f"pop_act_{unique_key}", False):
                st.write("")
                st.markdown(f"⚙️ **CONFIGURATION DE LA PIÈCE : {ref_id}**")
                c_p1, c_p2 = st.columns(2)

                with c_p1:
                    st.markdown("### 💸 Enregistrer une Vente")
                    q_client = st.text_input("Client :", value="Client comptoir", key=f"qc_{unique_key}")
                    q_vendu = st.number_input("Quantité vendue :", min_value=1, max_value=int(qte_actuelle) if int(qte_actuelle) > 0 else 1, step=1, key=f"qv_{unique_key}")
                    q_paye = st.radio("Paiement :", ["💵 Espèces", "💳 Carte Bancaire"], horizontal=True, key=f"qp_{unique_key}")

                    if st.button("Confirmer la vente", key=f"conf_v_{unique_key}", type="primary"):
                        if qte_actuelle < q_vendu:
                            st.error("Stock insuffisant !")
                        else:
                            df_p.at[idx, "Quantité"] = qte_actuelle - q_vendu
                            save_pieces(df_p)
                            tot_v = float(row["Prix Vente"] or 0) * float(q_vendu)
                            nouvel_hist = pd.DataFrame([[datetime.now().strftime("%Y-%m-%d"), ref_id, row["Désignation"], int(q_vendu), float(tot_v), str(q_client), str(q_paye)]], columns=df_v.columns)
                            df_v = pd.concat([df_v, nouvel_hist], ignore_index=True)
                            save_ventes(df_v)
                            st.session_state[f"pop_act_{unique_key}"] = False
                            st.success("Vente enregistrée !")
                            st.rerun()

                with c_p2:
                    st.markdown("### ✏️ Modifier la fiche & Stock")
                    edit_ref = st.text_input("Référence :", value=str(row["Référence"]), key=f"edit_ref_{unique_key}")
                    edit_nom = st.text_input("Désignation :", value=str(row["Désignation"]), key=f"edit_nom_{unique_key}")
                    val_cat = "" if row["Catégorie"] == "Sans catégorie" else str(row["Catégorie"])
                    edit_cat = st.text_input("Catégorie :", value=val_cat, key=f"edit_cat_{unique_key}")

                    col_pa, col_pv = st.columns(2)
                    with col_pa:
                        edit_pa = st.number_input("Prix Achat (€) :", min_value=0.0, value=float(row["Prix Achat"]) if pd.notna(row["Prix Achat"]) and str(row["Prix Achat"]).strip() != "" else 0.0, step=0.5, key=f"edit_pa_{unique_key}")
                    with col_pv:
                        edit_pv = st.number_input("Prix Vente (€) :", min_value=0.0, value=float(row["Prix Vente"]) if pd.notna(row["Prix Vente"]) and str(row["Prix Vente"]).strip() != "" else 0.0, step=0.5, key=f"edit_pv_{unique_key}")

                    col_q, col_s = st.columns(2)
                    with col_q:
                        edit_qte = st.number_input("Quantité :", min_value=0, value=int(qte_actuelle), step=1, key=f"edit_qte_{unique_key}")
                    with col_s:
                        edit_seuil = st.number_input("Seuil alerte :", min_value=0, value=int(float(row["Alerte Min"])) if pd.notna(row["Alerte Min"]) and str(row["Alerte Min"]).strip() != "" else 0, step=1, key=f"edit_seuil_{unique_key}")

                    if st.button("💾 Enregistrer les modifications", key=f"save_all_{unique_key}", type="primary"):
                        df_p.at[idx, "Référence"] = edit_ref.strip().upper()
                        df_p.at[idx, "Désignation"] = edit_nom.strip()
                        df_p.at[idx, "Catégorie"] = edit_cat.strip()
                        df_p.at[idx, "Prix Achat"] = edit_pa
                        df_p.at[idx, "Prix Vente"] = edit_pv
                        df_p.at[idx, "Quantité"] = edit_qte
                        df_p.at[idx, "Alerte Min"] = edit_seuil
                        save_pieces(df_p)
                        st.session_state[f"pop_act_{unique_key}"] = False
                        st.success("Fiche mise à jour avec succès !")
                        st.rerun()

                    if st.button("🗑️ Supprimer la pièce", key=f"del_{unique_key}", type="secondary"):
                        df_p = df_p[df_p.index != idx]
                        save_pieces(df_p)
                        st.session_state[f"pop_act_{unique_key}"] = False
                        st.success("Pièce supprimée.")
                        st.rerun()
                st.write("---")
            st.write("---")
    else:
        st.info("Aucun article dans la base. Utilisez l'onglet 'Ajouter une pièce'.")
with t2:
    st.subheader("📸 Scanner le stock (1 ou plusieurs pièces)")
    img_input = st.file_uploader("📷 Appuyez sur Upload puis choisissez Appareil photo ou Galerie", type=["jpg", "jpeg", "png", "webp"])
    consigne_ia = st.text_input("Consigne pour l'IA (optionnel) :", placeholder="Ex : Mets toutes les références en Knecht / Convertis en Valeo...")

    if st.button("✨ Analyser et compter les pièces", type="secondary"):
        if img_input is not None:
            with st.spinner("Analyse rapide en cours..."):
                liste_detectee = analyser_lot_ia(img_input, consigne_ia, df_p)
                if liste_detectee:
                    df_detect = pd.DataFrame(liste_detectee)
                    for col in df_p.columns:
                        if col not in df_detect.columns:
                            df_detect[col] = 0 if col in ["Prix Achat", "Prix Vente", "Quantité", "Alerte Min"] else ""
                    st.session_state["lot_ia"] = df_detect[df_p.columns]
                    st.success(f"{len(df_detect)} référence(s) détectée(s) ! Vérifiez le tableau ci-dessous avant d'enregistrer.")
        else:
            st.warning("Veuillez d'abord prendre ou importer une photo.")

    if not st.session_state["lot_ia"].empty:
        st.markdown("### ✏️ Vérifier le lot détecté (modifiable)")
        df_edite = st.data_editor(st.session_state["lot_ia"], num_rows="dynamic", use_container_width=True, key="editor_lot")
        col_b1, col_b2 = st.columns(2)
        with col_b1:
            if st.button("➕ Tout enregistrer dans le stock", type="primary", use_container_width=True):
                for _, new_r in df_edite.iterrows():
                    ref_clean = str(new_r["Référence"]).strip().upper()
                    if not ref_clean:
                        continue
                    qte_ajout = int(float(new_r["Quantité"])) if str(new_r["Quantité"]).strip() != "" else 1
                    existant = df_p[df_p["Référence"].astype(str).str.upper() == ref_clean]
                    if not existant.empty:
                        idx_ex = existant.index[0]
                        df_p.at[idx_ex, "Quantité"] = int(float(df_p.at[idx_ex, "Quantité"] or 0)) + qte_ajout
                        if float(new_r["Prix Achat"] or 0) > 0:
                            df_p.at[idx_ex, "Prix Achat"] = float(new_r["Prix Achat"])
                        if float(new_r["Prix Vente"] or 0) > 0:
                            df_p.at[idx_ex, "Prix Vente"] = float(new_r["Prix Vente"])
                    else:
                        ligne = pd.DataFrame([[ref_clean, str(new_r["Désignation"]).strip(), str(new_r["Catégorie"]).strip(), float(new_r["Prix Achat"] or 0), float(new_r["Prix Vente"] or 0), qte_ajout, int(float(new_r["Alerte Min"] or 1))]], columns=df_p.columns)
                        df_p = pd.concat([df_p, ligne], ignore_index=True)
                save_pieces(df_p)
                st.session_state["lot_ia"] = pd.DataFrame()
                st.success("Stock mis à jour avec succès !")
                st.rerun()
        with col_b2:
            if st.button("🗑️ Annuler ce lot", use_container_width=True):
                st.session_state["lot_ia"] = pd.DataFrame()
                st.rerun()

    st.write("---")
    with st.expander("📝 Ou ajouter une seule pièce manuellement"):
        r_add = st.text_input("Référence :").strip().upper()
        n_add = st.text_input("Désignation :").strip()
        c_add = st.text_input("Catégorie :").strip()
        pa_add = st.number_input("Prix d'achat (€) :", min_value=0.0, step=0.5)
        pv_add = st.number_input("Prix de vente (€) :", min_value=0.0, step=0.5)
        stock_add = st.number_input("Quantité initiale :", min_value=0, step=1)
        seuil_add = st.number_input("Seuil d'alerte :", min_value=0, step=1)

        if st.button("➕ Enregistrer manuellement", type="primary"):
            if r_add and n_add:
                nouvelle_ligne = pd.DataFrame([[r_add, n_add, c_add, pa_add, pv_add, stock_add, seuil_add]], columns=df_p.columns)
                df_p = pd.concat([df_p, nouvelle_ligne], ignore_index=True)
                save_pieces(df_p)
                st.success("Pièce ajoutée avec succès !")
                st.rerun()
            else:
                st.error("La référence et la désignation sont obligatoires.")

with t3:
    st.subheader("📊 Bilan Financier et Historique des Ventes")
    if not df_v.empty:
        df_v_calc = df_v.copy()
        df_v_calc["Date"] = pd.to_datetime(df_v_calc["Date"], errors="coerce")
        df_v_calc["Mois"] = df_v_calc["Date"].dt.strftime("%Y-%m")

        if not df_p.empty and "Prix Achat" in df_p.columns:
            df_v_merged = df_v_calc.merge(df_p[["Référence", "Prix Achat"]], on="Référence", how="left")
        else:
            df_v_merged = df_v_calc.copy()
            df_v_merged["Prix Achat"] = 0.0

        df_v_merged["Prix Achat"] = pd.to_numeric(df_v_merged["Prix Achat"], errors="coerce").fillna(0)
        df_v_merged["Quantité"] = pd.to_numeric(df_v_merged["Quantité"], errors="coerce").fillna(0)
        df_v_merged["Coût Achat"] = df_v_merged["Quantité"] * df_v_merged["Prix Achat"]
        df_v_merged["Total Vente"] = pd.to_numeric(df_v_merged["Total Vente"], errors="coerce").fillna(0)

        bilan_mensuel = df_v_merged.groupby("Mois").agg(Ventes_CA=("Total Vente", "sum"), Depenses_Achats=("Coût Achat", "sum"), Nombre_Ventes=("Référence", "count")).reset_index()
        bilan_mensuel["Benefice"] = bilan_mensuel["Ventes_CA"] - bilan_mensuel["Depenses_Achats"]
        bilan_mensuel = bilan_mensuel.sort_values(by="Mois", ascending=False)

        bilans_affiche = bilan_mensuel.rename(columns={"Mois": "Mois", "Ventes_CA": "Chiffre d'Affaires (€)", "Depenses_Achats": "Coût des Achats (€)", "Nombre_Ventes": "Nb Ventes", "Benefice": "Bénéfice Net (€)"})
        st.dataframe(bilans_affiche, use_container_width=True, hide_index=True)

        st.write("---")
        ca_total = pd.to_numeric(df_v["Total Vente"], errors="coerce").fillna(0).sum()
        m1, m2 = st.columns(2)
        m1.metric("💰 Chiffre d'Affaires Total", f"{ca_total:.2f} €")
        m2.metric("🧾 Nombre Total de Ventes", len(df_v))

        st.write("---")
        st.subheader("Historique détaillé")
        for idx, row in df_v.iloc[::-1].iterrows():
            col_h1, col_h2, col_h3, col_h4 = st.columns([1.5, 2.5, 1.5, 1.5])
            col_h1.write(str(row["Date"]))
            col_h2.write(f"{row['Référence']} - {row['Désignation']}")
            col_h3.write(f"{row['Total Vente']} €")
            if col_h4.button("↩️ Annuler", key=f"cancel_v_{idx}"):
                ref_annul = str(row["Référence"])
                qte_annul = int(float(row["Quantité"]))
                for i, p_row in df_p.iterrows():
                    if str(p_row["Référence"]) == ref_annul:
                        df_p.at[i, "Quantité"] = int(float(p_row["Quantité"] or 0)) + qte_annul
                        break
                save_pieces(df_p)
                df_v = df_v.drop(idx)
                save_ventes(df_v)
                st.success("Vente annulée et stock remis à jour !")
                st.rerun()
            st.write("---")
    else:
        st.info("Aucune vente enregistrée pour le moment.")
