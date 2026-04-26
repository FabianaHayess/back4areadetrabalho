# vip_classifier_labels_v2.py
# Etapa 2: Classificação com labels (CAMPO47) usando similaridade semântica TF-IDF + cosseno

import streamlit as st
import pandas as pd
import numpy as np
import wikipedia
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import re

# ---------------------------
# CONFIGURAÇÃO DA PÁGINA
# ---------------------------
st.set_page_config(page_title="Classificador VIP com Labels", page_icon="🧩", layout="wide")
st.title("🧩 Classificador de Pessoas VIP — Etapa 2 (com Labels)")
st.markdown("Classifica automaticamente a pessoa e sugere uma **label do CAMPO47** com base em similaridade semântica.")

# ---------------------------
# UPLOAD DO ARQUIVO DE LABELS
# ---------------------------
arquivo_labels = st.file_uploader("📘 Carregue o arquivo de labels (CAMPO047)", type=["xlsx"])

if arquivo_labels:
    df_labels = pd.read_excel(arquivo_labels)
    col47 = None
    for c in df_labels.columns:
        if "47" in c or "CAMPO47" in c.upper().replace(" ", ""):
            col47 = c
            break
    if col47 is None:
        st.error("❌ Não encontrei a coluna CAMPO47 no arquivo.")
        st.stop()
    labels_unicas = df_labels[col47].dropna().astype(str).unique().tolist()
    st.success(f"{len(labels_unicas)} labels únicas carregadas do CAMPO47.")
else:
    st.warning("Por favor, carregue o arquivo de labels para continuar.")
    st.stop()

# ---------------------------
# FUNÇÕES AUXILIARES
# ---------------------------

def buscar_resumo(nome):
    wikipedia.set_lang("pt")
    try:
        return wikipedia.summary(nome, sentences=3)
    except:
        try:
            wikipedia.set_lang("en")
            return wikipedia.summary(nome, sentences=3)
        except:
            return "Resumo não encontrado."

def extrair_ocupacao(resumo):
    padroes = [
        r"é um[a]* ([^.,;]*)", r"atua como ([^.,;]*)", r"foi um[a]* ([^.,;]*)",
        r"tornou-se ([^.,;]*)", r"trabalha como ([^.,;]*)"
    ]
    for padrao in padroes:
        m = re.search(padrao, resumo.lower())
        if m:
            return m.group(1).strip()
    return "Ocupação não identificada"

def melhor_label(ocupacao, labels):
    vetor = TfidfVectorizer().fit_transform([ocupacao] + labels)
    similaridades = cosine_similarity(vetor[0:1], vetor[1:]).flatten()
    idx_max = np.argmax(similaridades)
    return labels[idx_max], similaridades[idx_max]

# ---------------------------
# INTERFACE DE CLASSIFICAÇÃO
# ---------------------------

nome = st.text_input("Digite o nome da pessoa:", placeholder="Ex.: Manuela Dias, Oscar Niemeyer, Neymar")
buscar = st.button("Buscar e classificar")

if "resultados" not in st.session_state:
    st.session_state["resultados"] = []

if buscar:
    with st.spinner("Buscando informações..."):
        resumo = buscar_resumo(nome)
        ocupacao = extrair_ocupacao(resumo)
        melhor, score = melhor_label(ocupacao, labels_unicas)

    st.subheader("📘 Resumo encontrado")
    st.write(resumo)

    st.subheader("🧩 Ocupação identificada")
    st.write(f"**{ocupacao}**")

    st.subheader("🏷️ Label sugerida (CAMPO47)")
    st.write(f"**{melhor}**  — Similaridade: {score:.2f}")

    st.subheader("✏️ Ajuste manual (opcional)")
    label_final = st.selectbox("Selecione ou ajuste a label final:", labels_unicas, index=labels_unicas.index(melhor) if melhor in labels_unicas else 0)

    if st.button("Salvar resultado"):
        st.session_state["resultados"].append({
            "Nome": nome,
            "Resumo": resumo,
            "Ocupacao": ocupacao,
            "Label_Sugerida": melhor,
            "Similaridade": round(float(score), 3),
            "Label_Final": label_final
        })
        st.success("✅ Resultado salvo.")

st.subheader("📊 Resultados acumulados")
if st.session_state["resultados"]:
    df = pd.DataFrame(st.session_state["resultados"])
    st.dataframe(df, use_container_width=True)
    st.download_button(
        "⬇️ Baixar CSV final",
        data=df.to_csv(index=False).encode("utf-8"),
        file_name="vip_classificados_com_labels.csv",
        mime="text/csv"
    )

st.markdown("---")
st.caption("Busca automática via Wikipedia • Similaridade TF-IDF + Cosseno • Integração com labels do CAMPO47")
