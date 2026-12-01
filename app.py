from datetime import datetime
import base64
from io import BytesIO
import json
import time
import pandas as pd
from PIL import Image
import requests
import streamlit as st
from google import genai
from google.genai import types

st.set_page_config(page_title="Stock Auto Pro", layout="wide")
G = "goo" + "gle.com"
WEB_APP_URL = f"https://script.{G}/macros/s/AKfycbzH7w2yTxxslMP0lAD45LslEJTZkcbSbXVyoPONJEeO8kWiS1rhZWSS6ORVzBAEM33BJQ/exec"
SHEET_ID = "1H4GYOMMqA6lGpbXhbQ-HrzFJAeoBjj7TdFcq_62nirg"
TVA = 1.20

def clean_numeric_cols(df, cols):
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c].astype(str).str.replace(",", "."), errors="coerce").fillna(0.0).astype(float)
    return df

def load_data():
    cols_p = ["Référence", "Désignation", "Catégorie", "Prix Achat", "Prix Vente", "Quantité", "Alerte Min"]
    try:
        df_p = pd.read_csv(f"https://docs.{G}/spreadsheets/d/{SHEET_ID}/export?format=csv", decimal=",")
        df_p = df_p[cols_p].dropna(how="all").reset_index(drop=True)
    except Exception:
        df_p = pd.DataFrame(columns=cols_p)
    df_p = clean_numeric_cols(df_p, ["Prix Achat", "Prix Vente", "Quantité", "Alerte Min"])

    cols_v = ["Date", "Référence", "Désignation", "Quantité", "Total Vente", "Tiers", "Paiement"]
    try:
        df_v = pd.read_csv(f"https://docs.{G}/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet=Ventes", decimal=",")
        df_v = df_v[cols_v].dropna(how="all").reset_index(drop=True)
    except Exception:
        df_v = pd.DataFrame(columns=cols_v)
    df_v = clean_numeric_cols(df_v, ["Quantité", "Total Vente"])

    return df_p, df_v

def save_pieces(df_p):
    df_p = clean_numeric_cols(df_p, ["Prix Achat", "Prix Vente", "Quantité", "Alerte Min"]).reset_index(drop=True)
    st.session_state["df_p"] = df_p
    try:
        requests.post(WEB_APP_URL, json={"sheet": "Pieces", "rows": df_p.fillna("").to_dict(orient="records")}, timeout=12)
    except Exception as e:
        st.error(f"Erreur sauvegarde pièces : {e}")

def save_ventes(df_v):
    df_v = clean_numeric_cols(df_v, ["Quantité", "Total Vente"]).reset_index(drop=True)
    st.session_state["df_v"] = df_v
    try:
        requests.post(WEB_APP_URL, json={"sheet": "Ventes", "rows": df_v.fillna("").to_dict(orient="records")}, timeout=12)
    except Exception as e:
        st.error(f"Erreur sauvegarde ventes : {e}")

@st.cache_data(ttl=3600)
def get_groq_models(groq_key):
    base_groq = "https://api.gr" + "oq.c" + "om/openai/v1"
    m_txt = ""
    m_vis = ""
    try:
        rm = requests.get(f"{base_groq}/models", headers={"Authorization": f"Bearer {groq_key}"}, timeout=8)
        if rm.status_code == 200:
            ids = [m.get("id", "") for m in rm.json().get("data", []) if "whisper" not in m.get("id", "").lower() and "guard" not in m.get("id", "").lower() and "tts" not in m.get("id", "").lower()]
            vis = [x for x in ids if "vision" in x.lower() or "scout" in x.lower() or "maverick" in x.lower() or "vl" in x.lower() or "llava" in x.lower()]
            if vis:
                m_vis = next(iter(vis))
            if ids:
                m_txt = next((x for x in ids if "70b" in x.lower() or "llama" in x.lower() or "qwen" in x.lower() or "gpt" in x.lower()), next(iter(ids)))
    except Exception:
        pass
    return m_txt, m_vis
def appel_ia(contents, prompt):
    groq_key = str(st.secrets.get("GROQ_API_KEY", "")).strip()
    if groq_key:
        m_txt, m_vis = get_groq_models(groq_key)
        modele_choisi = m_vis if contents else m_txt
        if modele_choisi:
            try:
                msg_content = [{"type": "text", "text": prompt}]
                for img_item in contents:
                    buf = BytesIO()
                    img_item.save(buf, format="JPEG", quality=92)
                    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
                    msg_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
                url_groq = "https://api.gr" + "oq.c" + "om/openai/v1/chat/completions"
                r = requests.post(
                    url_groq,
                    headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                    json={"model": modele_choisi, "messages": [{"role": "user", "content": msg_content}], "response_format": {"type": "json_object"}, "temperature": 0.1},
                    timeout=25,
                )
                if r.status_code == 200:
                    txt = next(iter(r.json().get("choices", [])), {}).get("message", {}).get("content", "")
                    data = json.loads(txt)
                    if isinstance(data, dict) and len(data) == 1:
                        val = next(iter(data.values()))
                        if isinstance(val, list):
                            return val
                    return data
            except Exception as eg:
                st.warning(f"Info Groq : {eg}")

    or_key = str(st.secrets.get("OPENROUTER_API_KEY", "")).strip()
    if or_key and contents:
        msg_or = [{"type": "text", "text": prompt}]
        for img_item in contents:
            buf = BytesIO()
            img_item.save(buf, format="JPEG", quality=92)
            b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
            msg_or.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
        base_or = "https://open" + "ro" + "uter.a" + "i/api/v1"
        liste_vis = ["qwen/qwen2.5-vl-72b-instruct:free", "google/gemma-3-27b-it:free", "meta-llama/llama-3.2-11b-vision-instruct:free"]
        rm_or = requests.get(f"{base_or}/models", timeout=8)
        if rm_or.status_code == 200:
            for m in rm_or.json().get("data", []):
                mid = m.get("id", "")
                if ":free" in mid and "image" in str(m.get("architecture", {}).get("input_modalities", [])) and mid not in liste_vis:
                    liste_vis.append(mid)
        dernier_or = ""
        for mod_or in liste_vis:
            ro = requests.post(
                f"{base_or}/chat/completions",
                headers={"Authorization": f"Bearer {or_key}", "Content-Type": "application/json"},
                json={"model": mod_or, "messages": [{"role": "user", "content": msg_or}], "temperature": 0.1},
                timeout=30,
            )
            if ro.status_code == 200:
                txt = next(iter(ro.json().get("choices", [])), {}).get("message", {}).get("content", "")
                txt = txt.replace("```json", "").replace("```", "").strip()
                data = json.loads(txt)
                if isinstance(data, dict) and len(data) == 1:
                    val = next(iter(data.values()))
                    if isinstance(val, list):
                        return val
                return data
            dernier_or = f"{mod_or} ({ro.status_code})"
        st.warning(f"OpenRouter saturé temporairement : {dernier_or}")

    api_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    if not api_key:
        st.error("Clé GROQ_API_KEY, OPENROUTER_API_KEY ou GEMINI_API_KEY manquante.")
        return None
    client = genai.Client(api_key=api_key)
    dernier_err = ""
    for modele in ["gemini-3.8-flash-lite", "gemini-3.8-flash"]:
        for essai in range(2):
            try:
                res = client.models.generate_content(
                    model=modele,
                    contents=contents + [prompt],
                    config=types.GenerateContentConfig(response_mime_type="application/json"),
                )
                return json.loads(res.text)
            except Exception as err:
                dernier_err = f"{modele} : {err}"
                if "503" in str(err) or "429" in str(err):
                    time.sleep(2)
                    continue
                break
    st.error(f"Détail erreur IA : {dernier_err}")
    return None
def estimer_une_piece_ia(ref, nom, cat, pa_ht=0.0):
    prompt = f"""Expert tarification pièces automobiles en France. Calcule pour cette pièce :
1) "Prix Achat HT" : prix d'achat grossiste/fournisseur Hors Taxe (HT) réaliste en euros en France (si Prix Achat actuel > 0, garde-le ou ajuste-le légèrement).
2) "Prix Vente HT" : prix de vente Hors Taxe (HT) en euros qui assure un bon bénéfice (+35% à +55% sur le Prix Achat HT) tout en restant compétitif face aux concurrents français pour que le client achète chez nous.
Pièce : Référence {ref} | Désignation {nom} | Catégorie {cat} | Prix Achat HT actuel : {pa_ht} €
Réponds UNIQUEMENT en JSON strict : {{"Prix Achat HT": 10.0, "Prix Vente HT": 15.0}}"""
    res = appel_ia([], prompt)
    if isinstance(res, dict):
        pa_est = round(float(res.get("Prix Achat HT", 0) or 0), 2)
        pv_est = round(float(res.get("Prix Vente HT", 0) or 0), 2)
        return pa_est, pv_est
    return 0.0, 0.0

def analyser_lot_ia(image_files, consigne, df_stock):
    try:
        imgs = []
        for f in image_files:
            img = Image.open(f).convert("RGB")
            img.thumbnail((1280, 1280))
            imgs.append(img)
        refs_ex = ""
        if not df_stock.empty:
            lignes = [f"{r['Référence']} ({r['Désignation']} - PA:{r['Prix Achat']}€ - PV HT:{r['Prix Vente']}€)" for _, r in df_stock.head(150).iterrows()]
            refs_ex = "Stock existant : " + ", ".join(lignes)

        prompt = f"""Magasinier expert pièces auto en France. Analyse avec une extrême précision cette ou ces photos (1 ou plusieurs pièces).
Consigne : "{consigne if consigne else 'Lis EXACTEMENT chaque référence imprimée sur les boîtes/pièces sans inventer.'}"
{refs_ex}
Règles strictes anti-erreur :
1) Lis D'ABORD caractère par caractère la référence exacte inscrite sur l'étiquette ou la pièce. Ne devine jamais si c'est illisible.
2) Applique l'équivalence demandée dans la consigne (ex: Knecht, Mann, Bosch, Valeo) UNIQUEMENT si elle est certaine à 100%, sinon garde la référence exacte lue.
3) Compte la quantité exacte visible et estime un "Prix Achat" grossiste HT réaliste ainsi qu'un "Prix Vente" HT compétitif en France (ou reprends nos prix si déjà en stock).
Réponds UNIQUEMENT en JSON au format : {{"pieces": [{{"Référence": "REF", "Désignation": "Nom + Marque", "Catégorie": "Catégorie", "Prix Achat": 10.0, "Prix Vente": 15.0, "Quantité": 1, "Alerte Min": 1}}]}}"""

        res = appel_ia(imgs, prompt)
        if not res:
            return []
        liste = res.get("pieces", res) if isinstance(res, dict) else res
        if not isinstance(liste, list):
            liste = [liste]
        if not df_stock.empty:
            for item in liste:
                ref_u = str(item.get("Référence", "")).strip().upper()
                match = df_stock[df_stock["Référence"].astype(str).str.upper() == ref_u]
                if not match.empty:
                    item["Désignation"] = next(iter(match["Désignation"]))
                    item["Catégorie"] = next(iter(match["Catégorie"]))
                    pa_ex = float(next(iter(match["Prix Achat"])) or 0)
                    if pa_ex > 0:
                        item["Prix Achat"] = pa_ex
                    pv_ex = float(next(iter(match["Prix Vente"])) or 0)
                    if pv_ex > 0:
                        item["Prix Vente"] = pv_ex
                    item["Alerte Min"] = int(float(next(iter(match["Alerte Min"])) or 1))
        return liste
    except Exception as e:
        st.error(f"Erreur IA : {e}")
        return []

def estimer_prix_stock_ia(df_stock):
    if df_stock.empty:
        return df_stock
    try:
        total_maj = 0
        for start in range(0, len(df_stock), 80):
            lot = df_stock.iloc[start:start+80]
            liste_txt = "\n".join([f"- ID {i} | Réf {r['Référence']} : {r['Désignation']} ({r['Catégorie']}) | Prix Achat HT : {r['Prix Achat']}€" for i, r in lot.iterrows()])
            prompt = f"""Expert tarification pièces auto en France. Calcule pour chaque pièce :
1) "Prix Achat" : prix d'achat fournisseur Hors Taxe (HT) réaliste en France (si Prix Achat HT actuel > 0, garde-le).
2) "Prix Vente" : prix de vente Hors Taxe (HT) assurant un bon bénéfice (+35% à +55% sur le Prix Achat) tout en restant compétitif face aux concurrents français.
{liste_txt}
Réponds UNIQUEMENT en JSON strict : {{"tarifs": [{{"id": 0, "Prix Achat": 10.0, "Prix Vente": 15.0}}]}}"""
            res = appel_ia([], prompt)
            items = res.get("tarifs", res) if isinstance(res, dict) else res
            if isinstance(items, list):
                for item in items:
                    idx_ligne = int(item.get("id", -1))
                    pa = float(item.get("Prix Achat", 0) or 0)
                    pv = float(item.get("Prix Vente", 0) or 0)
                    if idx_ligne in df_stock.index and pv > 0:
                        if pa > 0 and float(df_stock.at[idx_ligne, "Prix Achat"] or 0) <= 0:
                            df_stock.at[idx_ligne, "Prix Achat"] = round(pa, 2)
                        df_stock.at[idx_ligne, "Prix Vente"] = round(pv, 2)
                        total_maj += 1
            time.sleep(1)
        save_pieces(df_stock)
        st.success(f"Prix Achat & Vente HT mis à jour pour {total_maj} pièce(s) !")
    except Exception as e:
        st.error(f"Erreur estimation : {e}")
    return df_stock
if "df_p" not in st.session_state or "df_v" not in st.session_state:
    st.session_state["df_p"], st.session_state["df_v"] = load_data()

df_p = st.session_state["df_p"]
df_v = st.session_state["df_v"]

if "show_alertes" not in st.session_state:
    st.session_state["show_alertes"] = False
if "lot_ia" not in st.session_state:
    st.session_state["lot_ia"] = pd.DataFrame()

col_h1, col_h2 = st.columns(2)
col_h1.title("🚗 Stock Auto Pro")
if col_h2.button("🔄 Actualiser"):
    st.session_state["df_p"], st.session_state["df_v"] = load_data()
    st.rerun()

t1, t2, t3 = st.tabs(["📦 Stock & Ventes", "➕ Ajouter / Scanner", "📈 Bilan & Historique"])

with t1:
    if not df_p.empty:
        qte_s = pd.to_numeric(df_p["Quantité"], errors="coerce").fillna(0)
        pa_s = pd.to_numeric(df_p["Prix Achat"], errors="coerce").fillna(0)
        pv_ht_s = pd.to_numeric(df_p["Prix Vente"], errors="coerce").fillna(0)
        pv_ttc_s = pv_ht_s * TVA
        seuil_s = pd.to_numeric(df_p["Alerte Min"], errors="coerce").fillna(0)

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("📦 Pièces en stock", f"{int(qte_s.sum())} pcs")
        m2.metric("🏷️ Valeur Achat HT", f"{(qte_s * pa_s).sum():.2f} €")
        m3.metric("💵 Valeur Vente HT", f"{(qte_s * pv_ht_s).sum():.2f} €")
        m4.metric("💰 Valeur Vente TTC", f"{(qte_s * pv_ttc_s).sum():.2f} €")

        alertes = df_p[qte_s <= seuil_s]
        nb_alertes = len(alertes)

        c_act1, c_act2 = st.columns(2)
        with c_act1:
            lbl_al = f"🙈 Masquer les alertes ({nb_alertes})" if st.session_state["show_alertes"] else f"🚨 Alertes & Commande ({nb_alertes})"
            if st.button(lbl_al, use_container_width=True):
                st.session_state["show_alertes"] = not st.session_state["show_alertes"]
                st.rerun()
        with c_act2:
            if st.button(f"✨ Réestimer TOUS les prix HT ({len(df_p)})", use_container_width=True):
                with st.spinner("Calcul des prix Achat & Vente HT..."):
                    st.session_state["df_p"] = estimer_prix_stock_ia(df_p)
                    st.rerun()

        if st.session_state["show_alertes"]:
            if not alertes.empty:
                st.warning(f"⚠️ {nb_alertes} pièce(s) à recommander :")
                lignes_cmd = []
                for _, a_row in alertes.sort_values(by=["Catégorie", "Référence"]).iterrows():
                    q_cmd = max(1, int(a_row["Alerte Min"]) - int(a_row["Quantité"]) + 1)
                    st.markdown(f"- 🔴 **[{a_row['Catégorie']}] {a_row['Référence']}** ({a_row['Désignation']}) : **{int(a_row['Quantité'])}** pcs (Seuil : {int(a_row['Alerte Min'])})")
                    lignes_cmd.append(f"{a_row['Référence']} | {a_row['Désignation']} | Qté à commander : {q_cmd}")
                st.text_area("📋 Liste fournisseur prête à copier :", value="\n".join(lignes_cmd), height=110)
            else:
                st.success("✅ Aucune alerte de stock !")
            st.write("---")

        df_aff = df_p.copy()
        df_aff["Catégorie"] = df_aff["Catégorie"].fillna("Sans catégorie").astype(str)
        df_aff.loc[df_aff["Catégorie"].str.strip() == "", "Catégorie"] = "Sans catégorie"
        df_aff["Référence"] = df_aff["Référence"].fillna("").astype(str)
        df_aff = df_aff.sort_values(by=["Catégorie", "Référence"], key=lambda col: col.str.lower())

        col_f1, col_f2, col_f3 = st.columns([2, 2, 1.3])
        with col_f1:
            req = st.text_input("🔍 Rechercher (Réf ou Nom) :", key="search_bar").strip().upper()
        with col_f2:
            liste_cats = ["Toutes les catégories"] + sorted(df_aff["Catégorie"].unique().tolist(), key=str.lower)
            cat_choisie = st.selectbox("📁 Catégorie :", liste_cats)
        with col_f3:
            st.write("")
            uniquement_bas = st.checkbox("🚨 Stock bas uniquement")

        if req:
            df_aff = df_aff[df_aff["Référence"].str.upper().str.contains(req, na=False) | df_aff["Désignation"].astype(str).str.upper().str.contains(req, na=False)]
        if cat_choisie != "Toutes les catégories":
            df_aff = df_aff[df_aff["Catégorie"] == cat_choisie]
        if uniquement_bas:
            df_aff = df_aff[pd.to_numeric(df_aff["Quantité"], errors="coerce").fillna(0) <= pd.to_numeric(df_aff["Alerte Min"], errors="coerce").fillna(0)]

        st.write("---")
        cat_courante = None

        for idx, row in df_aff.iterrows():
            if row["Catégorie"] != cat_courante:
                cat_courante = row["Catégorie"]
                st.markdown(f"### 📁 {cat_courante.upper()}")
                h1, h2, h3, h4, h5, h6, h7 = st.columns([1.3, 2.3, 1.1, 1.1, 1.1, 1.0, 1.4])
                h1.caption("Réf")
                h2.caption("Désignation")
                h3.caption("Achat HT")
                h4.caption("Vente HT")
                h5.caption("Vente TTC")
                h6.caption("Stock")
                h7.caption("Actions")

            ref_id = str(row["Référence"])
            ukey = f"{ref_id}_{idx}"
            qte_act = float(row["Quantité"] or 0.0)
            pa_act = float(row["Prix Achat"] or 0.0)
            pv_ht = float(row["Prix Vente"] or 0.0)
            pv_ttc = round(pv_ht * TVA, 2)

            if f"pop_{ukey}" not in st.session_state:
                st.session_state[f"pop_{ukey}"] = False

            c1, c2, c3, c4, c5, c6, c7 = st.columns([1.3, 2.3, 1.1, 1.1, 1.1, 1.0, 1.4])
            c1.write(f"**{ref_id}**")
            c2.write(row["Désignation"])
            c3.write(f"{pa_act:.2f} €")
            c4.write(f"{pv_ht:.2f} €")
            c5.write(f"**{pv_ttc:.2f} €**")
            c6.write(f"{int(qte_act)} pcs")

            b_col1, b_col2 = c7.columns(2)
            if b_col1.button("-1", key=f"q1_{ukey}", help="Vente rapide 1 pièce TTC"):
                if qte_act >= 1:
                    df_p.at[idx, "Quantité"] = qte_act - 1.0
                    save_pieces(df_p)
                    nh = pd.DataFrame([[datetime.now().strftime("%Y-%m-%d"), ref_id, row["Désignation"], 1.0, pv_ttc, "Client comptoir", "💵 Espèces"]], columns=df_v.columns)
                    df_v = pd.concat([df_v, nh], ignore_index=True)
                    save_ventes(df_v)
                    st.rerun()
                else:
                    st.error("Stock épuisé !")

            if b_col2.button("🛠️", key=f"btn_{ukey}", help="Gérer / Estimer / Vendre"):
                st.session_state[f"pop_{ukey}"] = not st.session_state[f"pop_{ukey}"]
            if st.session_state.get(f"pop_{ukey}", False):
                st.write("")
                cp1, cp2 = st.columns(2)
                with cp1:
                    st.markdown("#### 💸 Vente détaillée (facturée TTC)")
                    q_cli = st.text_input("Client :", value="Client comptoir", key=f"qc_{ukey}")
                    q_ven = st.number_input("Quantité :", min_value=1, max_value=max(1, int(qte_act)), step=1, key=f"qv_{ukey}")
                    q_pay = st.radio("Paiement :", ["💵 Espèces", "💳 Carte Bancaire"], horizontal=True, key=f"qp_{ukey}")
                    st.caption(f"Total encaissé TTC : **{pv_ttc * float(q_ven):.2f} €** (soit {pv_ht * float(q_ven):.2f} € HT)")
                    if st.button("Confirmer la vente", key=f"cv_{ukey}", type="primary"):
                        if qte_act < q_ven:
                            st.error("Stock insuffisant !")
                        else:
                            df_p.at[idx, "Quantité"] = float(qte_act - q_ven)
                            save_pieces(df_p)
                            nh = pd.DataFrame([[datetime.now().strftime("%Y-%m-%d"), ref_id, row["Désignation"], float(q_ven), round(pv_ttc * float(q_ven), 2), str(q_cli), str(q_pay)]], columns=df_v.columns)
                            df_v = pd.concat([df_v, nh], ignore_index=True)
                            save_ventes(df_v)
                            st.session_state[f"pop_{ukey}"] = False
                            st.rerun()

                with cp2:
                    st.markdown("#### ✏️ Modifier & Estimer la fiche (HT)")
                    if st.button("✨ Estimer Achat & Vente HT (IA)", key=f"est1_{ukey}", use_container_width=True):
                        with st.spinner("Calcul des prix Achat & Vente HT..."):
                            pa_est, pv_est = estimer_une_piece_ia(ref_id, str(row["Désignation"]), str(row["Catégorie"]), pa_act)
                            if pv_est > 0:
                                if pa_est > 0:
                                    df_p.at[idx, "Prix Achat"] = float(pa_est)
                                df_p.at[idx, "Prix Vente"] = float(pv_est)
                                save_pieces(df_p)
                                st.success(f"Achat : {pa_est:.2f} € HT | Vente : {pv_est:.2f} € HT ({pv_est * TVA:.2f} € TTC)")
                                st.rerun()

                    e_ref = st.text_input("Référence :", value=ref_id, key=f"er_{ukey}")
                    e_nom = st.text_input("Désignation :", value=str(row["Désignation"]), key=f"en_{ukey}")
                    e_cat = st.text_input("Catégorie :", value="" if row["Catégorie"] == "Sans catégorie" else str(row["Catégorie"]), key=f"ec_{ukey}")
                    cpa, cpv = st.columns(2)
                    e_pa = cpa.number_input("Prix Achat HT (€) :", min_value=0.0, value=float(pa_act), step=0.5, key=f"epa_{ukey}")
                    e_pv = cpv.number_input("Prix Vente HT (€) :", min_value=0.0, value=float(pv_ht), step=0.5, key=f"epv_{ukey}")
                    marge_u = e_pv - e_pa
                    taux_m = (marge_u / e_pa * 100.0) if e_pa > 0 else 100.0
                    st.caption(f"TTC (TVA 20 %) : **{e_pv * TVA:.2f} €** | Marge nette HT : **{marge_u:.2f} €** ({taux_m:.0f} %)")
                    cq, cs = st.columns(2)
                    e_qte = cq.number_input("Quantité :", min_value=0, value=int(qte_act), step=1, key=f"eq_{ukey}")
                    e_seuil = cs.number_input("Seuil alerte :", min_value=0, value=int(float(row["Alerte Min"] or 0)), step=1, key=f"es_{ukey}")

                    if st.button("💾 Enregistrer", key=f"sa_{ukey}", type="primary"):
                        df_p.at[idx, "Référence"] = e_ref.strip().upper()
                        df_p.at[idx, "Désignation"] = e_nom.strip()
                        df_p.at[idx, "Catégorie"] = e_cat.strip()
                        df_p.at[idx, "Prix Achat"] = float(e_pa)
                        df_p.at[idx, "Prix Vente"] = float(e_pv)
                        df_p.at[idx, "Quantité"] = float(e_qte)
                        df_p.at[idx, "Alerte Min"] = float(e_seuil)
                        save_pieces(df_p)
                        st.session_state[f"pop_{ukey}"] = False
                        st.rerun()

                    if st.button("🗑️ Supprimer", key=f"dl_{ukey}"):
                        df_p = df_p[df_p.index != idx]
                        save_pieces(df_p)
                        st.session_state[f"pop_{ukey}"] = False
                        st.rerun()
            st.write("---")
    else:
        st.info("Aucun article dans le stock.")

with t2:
    st.subheader("📸 Scanner le stock HD (prix calculés en HT)")
    mode_photo = st.radio("Source de la photo :", ["🖼️ Galerie / Fichiers", "📷 Appareil photo direct"], horizontal=True)
    if mode_photo == "📷 Appareil photo direct":
        img_in = st.camera_input("Prendre une photo de la pièce")
    else:
        img_in = st.file_uploader("Choisir une photo dans la galerie")
    consigne = st.text_input("Consigne IA (optionnel) :", placeholder="Ex : Lis les références exactes, ou convertis en Knecht...")

    if st.button("✨ Analyser et compter", type="secondary"):
        if img_in is not None:
            with st.spinner("Lecture haute précision en cours..."):
                det = analyser_lot_ia([img_in], consigne, df_p)
                if det:
                    dfd = pd.DataFrame(det)
                    for col in df_p.columns:
                        if col not in dfd.columns:
                            dfd[col] = 0.0 if col in ["Prix Achat", "Prix Vente", "Quantité", "Alerte Min"] else ""
                    st.session_state["lot_ia"] = dfd[df_p.columns]
                    st.success(f"{len(dfd)} référence(s) détectée(s) ! Vérifiez le tableau ci-dessous avant d'enregistrer.")
        else:
            st.warning("Veuillez d'abord importer ou prendre une photo.")
    

    if not st.session_state["lot_ia"].empty:
        st.markdown("### ✏️ Vérifier le lot détecté (Prix HT)")
        df_ed = st.data_editor(st.session_state["lot_ia"], num_rows="dynamic", use_container_width=True, key="ed_lot")
        cb1, cb2 = st.columns(2)
        if cb1.button("➕ Tout enregistrer dans le stock", type="primary", use_container_width=True):
            for _, nr in df_ed.iterrows():
                rc = str(nr["Référence"]).strip().upper()
                if not rc:
                    continue
                qa = float(nr["Quantité"] or 1.0)
                ex = df_p[df_p["Référence"].astype(str).str.strip().str.upper() == rc]
                if not ex.empty:
                    ix = next(iter(ex.index))
                    df_p.at[ix, "Quantité"] = float(df_p.at[ix, "Quantité"] or 0.0) + qa
                    if float(nr["Prix Achat"] or 0) > 0:
                        df_p.at[ix, "Prix Achat"] = float(nr["Prix Achat"])
                    if float(nr["Prix Vente"] or 0) > 0:
                        df_p.at[ix, "Prix Vente"] = float(nr["Prix Vente"])
                else:
                    nl = pd.DataFrame([[rc, str(nr["Désignation"]).strip(), str(nr["Catégorie"]).strip(), float(nr["Prix Achat"] or 0), float(nr["Prix Vente"] or 0), qa, float(nr["Alerte Min"] or 1)]], columns=df_p.columns)
                    df_p = pd.concat([df_p, nl], ignore_index=True)
            save_pieces(df_p)
            st.session_state["lot_ia"] = pd.DataFrame()
            st.success("Stock mis à jour !")
            st.rerun()
        if cb2.button("🗑️ Annuler ce lot", use_container_width=True):
            st.session_state["lot_ia"] = pd.DataFrame()
            st.rerun()

    st.write("---")
    with st.expander("📝 Ajouter une pièce manuellement (HT)"):
        ra = st.text_input("Référence :").strip().upper()
        na = st.text_input("Désignation :").strip()
        ca = st.text_input("Catégorie :").strip()
        paa = st.number_input("Prix d'achat HT (€) :", min_value=0.0, step=0.5)
        pva = st.number_input("Prix de vente HT (€) :", min_value=0.0, step=0.5)
        sa = st.number_input("Quantité :", min_value=0, step=1)
        sea = st.number_input("Seuil alerte :", min_value=0, step=1)
        if st.button("➕ Enregistrer", type="primary"):
            if ra and na:
                df_p = pd.concat([df_p, pd.DataFrame([[ra, na, ca, float(paa), float(pva), float(sa), float(sea)]], columns=df_p.columns)], ignore_index=True)
                save_pieces(df_p)
                st.success("Pièce ajoutée !")
                st.rerun()
            else:
                st.error("Référence et désignation obligatoires.")

with t3:
    st.subheader("📊 Bilan Financier (Achats HT / Ventes HT & TTC)")
    if not df_v.empty:
        dvc = df_v.copy()
        dvc["Date_dt"] = pd.to_datetime(dvc["Date"], errors="coerce")
        dvc["Mois"] = dvc["Date_dt"].dt.strftime("%Y-%m").fillna("Inconnu")
        dvm = dvc.merge(df_p[["Référence", "Prix Achat"]], on="Référence", how="left") if not df_p.empty else dvc.assign(**{"Prix Achat": 0.0})
        dvm["Prix Achat"] = pd.to_numeric(dvm["Prix Achat"], errors="coerce").fillna(0)
        dvm["Quantité"] = pd.to_numeric(dvm["Quantité"], errors="coerce").fillna(0)
        dvm["Coût Achats HT"] = dvm["Quantité"] * dvm["Prix Achat"]
        dvm["Total Vente TTC"] = pd.to_numeric(dvm["Total Vente"], errors="coerce").fillna(0)
        dvm["Total Vente HT"] = dvm["Total Vente TTC"] / TVA

        bm = dvm.groupby("Mois").agg(
            Achats_HT=("Coût Achats HT", "sum"),
            Ventes_HT=("Total Vente HT", "sum"),
            Ventes_TTC=("Total Vente TTC", "sum"),
            Nb=("Référence", "count")
        ).reset_index()
        bm["Bénéfice Net HT (€)"] = (bm["Ventes_HT"] - bm["Achats_HT"]).round(2)
        bm["Achats_HT"] = bm["Achats_HT"].round(2)
        bm["Ventes_HT"] = bm["Ventes_HT"].round(2)
        bm["Ventes_TTC"] = bm["Ventes_TTC"].round(2)

        st.dataframe(bm.sort_values(by="Mois", ascending=False).rename(columns={
            "Achats_HT": "Coût Achats HT (€)",
            "Ventes_HT": "CA Ventes HT (€)",
            "Ventes_TTC": "CA Ventes TTC (€)",
            "Nb": "Nb Ventes"
        }), use_container_width=True, hide_index=True)

        m1, m2, m3 = st.columns(3)
        m1.metric("💵 CA Total HT", f"{dvm['Total Vente HT'].sum():.2f} €")
        m2.metric("💰 CA Total TTC", f"{dvm['Total Vente TTC'].sum():.2f} €")
        m3.metric("📈 Bénéfice Net HT", f"{(dvm['Total Vente HT'].sum() - dvm['Coût Achats HT'].sum()):.2f} €")

        st.write("---")
        mois_dispos = ["Tous les mois"] + sorted(dvc["Mois"].unique().tolist(), reverse=True)
        mois_filtre = st.selectbox("📅 Filtrer l'historique par mois :", mois_dispos)
        df_hist = dvc if mois_filtre == "Tous les mois" else dvc[dvc["Mois"] == mois_filtre]

        for idx, row in df_hist.iloc[::-1].iterrows():
            v_ttc = float(row["Total Vente"] or 0)
            v_ht = v_ttc / TVA
            q_ann = float(row["Quantité"] or 0)
            ref_ann = str(row["Référence"]).strip().upper()
            ch1, ch2, ch3, ch4 = st.columns([1.4, 2.5, 1.8, 1.3])
            ch1.write(str(row["Date"]))
            ch2.write(f"{ref_ann} - {row['Désignation']} ({int(q_ann)} pcs)")
            ch3.write(f"{v_ht:.2f} € HT / **{v_ttc:.2f} € TTC**")
            if ch4.button("↩️ Annuler", key=f"cv_{idx}_{ref_ann}"):
                for i, pr in df_p.iterrows():
                    if str(pr["Référence"]).strip().upper() == ref_ann:
                        df_p.at[i, "Quantité"] = float(pr["Quantité"] or 0.0) + q_ann
                        break
                save_pieces(df_p)
                df_v_new = df_v.drop(index=idx).reset_index(drop=True)
                save_ventes(df_v_new)
                st.success("Vente annulée et stock remis à jour !")
                st.rerun()
            st.write("---")
    else:
        st.info("Aucune vente enregistrée.")
        
