# -*- coding: utf-8 -*-
import time
import re
from datetime import datetime, timedelta
from collections import OrderedDict
from io import BytesIO

import pandas as pd
import streamlit as st
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By

# ---------- CONFIGURAÇÃO DE BUSCA ----------
OPERADORAS_OPCOES = ["Claro Brasil", "Vivo", "TIM", "Oi"]

# Termos base (serão formatados com cada operadora)
TERMO_BASES = [
    "{op} reclamação",
    "{op} insatisfação",
    "{op} péssimo atendimento",
    "{op} internet caiu",
    "{op} telefone não funciona",
    "{op} sinal ruim",
    "{op} cobrança indevida",
    "{op} cancelar plano",
    "{op} internet lenta",
    "{op} internet travando"
]

# Filtros de marca por operadora (evitam falsos positivos)
MARCA_FILTROS = {
    "Claro Brasil": [
        "claro brasil", "claro net", "minha claro", "app claro",
        "claro fibra", "claro tv", "claro móvel", "claro celular",
        "operadora claro"
    ],
    "Vivo": [
        "meu vivo", "app vivo", "vivo fibra", "vivo tv",
        "vivo celular", "vivo móvel", "operadora vivo"
    ],
    "TIM": [
        "meu tim", "tim beta", "tim live", "tim fibra",
        "tim celular", "operadora tim"
    ],
    "Oi": [
        "minha oi", "app oi", "oi fibra", "oi tv",
        "oi celular", "operadora oi"
    ]
}

# Exclusões que costumam dar falso positivo por linguagem
EXCLUSOES_GERAIS = [
    "claro que", "claro!", "tá claro", "deixa claro",  # 'claro' não-brand
    "vivo a", "estou vivo", "vivo de",                  # 'vivo' não-brand
    "timing", "otimismo", "tim-tam",                    # 'tim' como parte de outra palavra
    "oi gente", "oi bom dia"                            # 'oi' como cumprimento
]

# Keywords de reclamação (score inicial)
KEYWORDS_RECLAMACAO = [
    "reclamação", "reclamacao", "insatisfa", "péssimo", "pessimo",
    "ruim", "horrível", "horrivel", "não funciona", "nao funciona",
    "caiu", "travando", "lento", "problema", "bloqueio", "multado",
    "cancelar", "cancelamento", "cobrança", "multa", "sem sinal",
    "queda de sinal", "oscilação", "instável", "derrubando"
]

NEGACOES_COMUNS = [
    "sem reclamação", "nenhuma reclamação", "não tive problemas",
    "tudo certo", "ótimo atendimento", "parabéns"
]

AUTORES_INSTITUCIONAIS = ["Claro", "Claro Brasil", "Vivo", "TIM", "Oi"]

# Mapeamento de produtos citados
CATEGORIAS_PRODUTO = {
    "internet": "Internet",
    "wifi": "Internet",
    "fibra": "Internet",
    "1gb": "Internet",
    "velocidade": "Internet",
    "queda de sinal": "Internet",
    "oscilação": "Internet",
    "instável": "Internet",
    "tv": "TV",
    "claro tv": "TV",
    "vivo tv": "TV",
    "streaming": "TV",
    "fixo": "Telefone Fixo",
    "telefone": "Telefone Fixo",
    "celular": "Celular",
    "chip": "Celular",
    "linha": "Celular",
    "móvel": "Celular",
    "todos os produtos": "Combo",
    "todos": "Combo",
    "combo": "Combo",
    "pacote completo": "Combo"
}

# ---------- FUNÇÕES AUXILIARES ----------
def normaliza_txt(txt: str) -> str:
    return (txt or "").strip().lower()

def converter_data_relativa_para_real(texto):
    hoje = datetime.today()
    t = normaliza_txt(texto)
    def extrair_num():
        m = re.search(r'\d+', t)
        return int(m.group()) if m else 0
    if "minuto" in t: return (hoje - timedelta(minutes=extrair_num())).date()
    if "hora" in t: return (hoje - timedelta(hours=extrair_num())).date()
    if "dia" in t: return (hoje - timedelta(days=extrair_num())).date()
    if "semana" in t: return (hoje - timedelta(weeks=extrair_num())).date()
    if "mês" in t or "mes" in t: return (hoje - timedelta(days=30 * (extrair_num() or 1))).date()
    if "ano" in t: return (hoje - timedelta(days=365 * (extrair_num() or 1))).date()
    return hoje.date()

def calcular_score(texto):
    t = normaliza_txt(texto)
    if any(neg in t for neg in NEGACOES_COMUNS):
        return 0
    pontos = sum(1 for kw in KEYWORDS_RECLAMACAO if kw in t)
    if pontos == 0: return 0
    elif pontos == 1: return 1
    elif pontos == 2: return 2
    else: return 3

def eh_autor_institucional(autor):
    return any(normaliza_txt(autor) == normaliza_txt(inst) for inst in AUTORES_INSTITUCIONAIS)

def iniciar_driver():
    chrome_options = Options()
    chrome_options.add_argument("--disable-blink-features=AutomationControlled")
    chrome_options.add_argument("--start-maximized")
    chrome_options.add_experimental_option("excludeSwitches", ["enable-logging"])
    service = Service()
    return webdriver.Chrome(service=service, options=chrome_options)

def menciona_marca(texto: str, operadora: str) -> bool:
    t = normaliza_txt(texto)
    # Excluir frases comuns que geram falso positivo
    if any(ex in t for ex in EXCLUSOES_GERAIS):
        return False
    filtros = MARCA_FILTROS.get(operadora, [])
    return any(f in t for f in filtros)

def extrair_produto(texto: str) -> str:
    t = normaliza_txt(texto)
    # checa múltiplos para decidir 'Combo'
    hits = set()
    for k, v in CATEGORIAS_PRODUTO.items():
        if k in t:
            hits.add(v)
    if "Combo" in hits or len(hits) >= 2:
        return "Combo"
    return list(hits)[0] if hits else "Não identificado"

def classificar_persona_prototipo(produto: str, texto: str) -> str:
    # Heurística simples inicial; pode ser substituída por tabela/ML depois
    t = normaliza_txt(texto)
    if produto == "Combo" or "todos os produtos" in t or "pacote completo" in t:
        return "Persona: Combo"
    if produto == "Internet":
        if "1gb" in t or "fibra" in t or "streaming" in t:
            return "Persona: Internet (alto uso)"
        return "Persona: Internet"
    if produto == "Celular":
        if "portabilidade" in t or "fatura" in t or "pós" in t or "controle" in t:
            return "Persona: Celular (plano)"
        return "Persona: Celular"
    if produto == "TV":
        if "streaming" in t or "conteúdo" in t:
            return "Persona: TV/Streaming"
        return "Persona: TV"
    if produto == "Telefone Fixo":
        return "Persona: Fixo"
    return "Persona: Indefinida"

def aplicar_mapeamento_personas(texto: str, mapping_df: pd.DataFrame) -> str:
    # Espera CSV com colunas: keyword, persona
    try:
        if {"keyword", "persona"}.issubset(set(c.lower() for c in mapping_df.columns)):
            # normaliza nomes das colunas
            cols = {c: c.lower() for c in mapping_df.columns}
            mdf = mapping_df.rename(columns=cols)
            t = normaliza_txt(texto)
            for _, row in mdf.iterrows():
                kw = normaliza_txt(str(row["keyword"]))
                per = str(row["persona"]).strip()
                if kw and kw in t:
                    return per
    except Exception:
        pass
    return ""

# ---------- SCRAPING ----------
def rodar_scraping(operadoras, limite=50, scrolls=10, espera=8):
    driver = iniciar_driver()
    driver.get("https://www.linkedin.com/login")
    st.warning("👉 Faça login manualmente (40s para logar)...")
    time.sleep(40)

    posts_unicos = OrderedDict()

    for operadora in operadoras:
        termos = [t.format(op=operadora) for t in TERMO_BASES]
        for termo in termos:
            url = f"https://www.linkedin.com/search/results/content/?keywords={termo.replace(' ', '%20')}&sortBy=DATE_POSTED"
            driver.get(url)
            time.sleep(espera)

            for _ in range(scrolls):
                driver.execute_script("window.scrollBy(0, 2200)")
                time.sleep(2)

            posts = driver.find_elements(By.CLASS_NAME, "update-components-update-v2__commentary")

            for post in posts:
                try:
                    texto = post.find_element(By.CLASS_NAME, "break-words").text.strip()
                except:
                    texto = ""
                if not texto:
                    continue

                try:
                    autor = post.find_element(
                        By.XPATH,
                        './/ancestor::div[contains(@class,"feed-shared-update-v2")]'
                        '//span[contains(@class,"update-components-actor__title")]'
                    ).text.strip()
                except:
                    autor = "N/D"

                try:
                    data_txt = post.find_element(
                        By.XPATH,
                        './/ancestor::div[contains(@class,"feed-shared-update-v2")]'
                        '//span[contains(@class,"update-components-actor__sub-description")]'
                    ).text.strip()
                    data_real = converter_data_relativa_para_real(data_txt)
                except:
                    data_txt, data_real = "N/D", None

                try:
                    urn = post.find_element(
                        By.XPATH,
                        './/ancestor::div[contains(@class,"feed-shared-update-v2")]'
                    ).get_attribute("data-urn")
                    url_post = f"https://www.linkedin.com/feed/update/{urn}" if urn else "N/D"
                except:
                    url_post = "N/D"

                # Score e filtros iniciais
                score = calcular_score(texto)
                if eh_autor_institucional(autor): 
                    continue
                if score == 0: 
                    continue
                # Verifica menção à marca da operadora
                if not menciona_marca(texto, operadora):
                    continue

                chave = (autor, texto)
                if chave not in posts_unicos:
                    posts_unicos[chave] = {
                        "Operadora": operadora,
                        "Termo_Pesquisa": termo,
                        "Autor": autor,
                        "Data_textual": data_txt,
                        "Data_real": data_real,
                        "Texto": texto,
                        "Score": score,
                        "URL_Post": url_post
                    }

                if len(posts_unicos) >= limite:
                    break
            if len(posts_unicos) >= limite:
                break

    driver.quit()
    return pd.DataFrame(posts_unicos.values())

# ---------- FILTRO (pós-scraping) ----------
def filtrar_posts(df: pd.DataFrame, operadoras_escolhidas, mapping_df: pd.DataFrame | None = None):
    if df.empty:
        return df.copy()
    # produto
    df2 = df.copy()
    df2["Produto"] = df2["Texto"].apply(extrair_produto)
    # persona por mapeamento (se houver), senão heurística
    if mapping_df is not None:
        df2["Persona_mapeada"] = df2["Texto"].apply(lambda t: aplicar_mapeamento_personas(t, mapping_df))
    else:
        df2["Persona_mapeada"] = ""
    df2["Persona_prototipo"] = df2.apply(lambda r: classificar_persona_prototipo(r["Produto"], r["Texto"]), axis=1)
    # Ordena por data
    df2["Data_real"] = pd.to_datetime(df2["Data_real"], errors="coerce")
    df2 = df2.sort_values(by="Data_real", ascending=False)
    return df2

# ---------- APP STREAMLIT ----------
st.title("📊 Monitor de Reclamações no LinkedIn — Multioperadora")

st.sidebar.header("⚙️ Parâmetros")
operadoras_sel = st.sidebar.multiselect("Operadoras", OPERADORAS_OPCOES, default=["Claro Brasil", "Vivo"])
limite = st.sidebar.slider("Número máximo de posts (total)", 10, 400, 80, step=10)
scrolls = st.sidebar.slider("Scrolls por termo", 5, 30, 12)
espera = st.sidebar.slider("Espera inicial por página (s)", 4, 20, 8)

st.sidebar.markdown("---")
mapping_file = st.sidebar.file_uploader("Mapa de personas (CSV: keyword,persona)", type=["csv"])
mapping_df = None
if mapping_file is not None:
    try:
        mapping_df = pd.read_csv(mapping_file)
        st.sidebar.success(f"Mapa carregado ({len(mapping_df)} linhas).")
    except Exception as e:
        st.sidebar.error(f"Erro ao ler CSV: {e}")

col1, col2 = st.columns(2)
with col1:
    run = st.button("🔍 Rodar Scraping")
with col2:
    filtrar = st.button("⚙️ Filtrar e Classificar")

if run:
    if not operadoras_sel:
        st.warning("Selecione pelo menos uma operadora na barra lateral.")
    else:
        df = rodar_scraping(operadoras_sel, limite=limite, scrolls=scrolls, espera=espera)
        st.session_state["scraping"] = df
        st.success(f"{len(df)} posts capturados.")

if "scraping" in st.session_state and not st.session_state["scraping"].empty:
    st.subheader("🔎 Pré-visualização dos Posts (brutos)")
    st.dataframe(st.session_state["scraping"])

if filtrar and "scraping" in st.session_state:
    df_filtrado = filtrar_posts(st.session_state["scraping"], operadoras_sel, mapping_df)
    st.session_state["filtrado"] = df_filtrado
    st.success(f"Conjunto final: {len(df_filtrado)} linhas.")

if "filtrado" in st.session_state and not st.session_state["filtrado"].empty:
    st.subheader("📌 Resultado (com Produto e Persona)")
    st.dataframe(st.session_state["filtrado"])

    # Download Excel
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        st.session_state["filtrado"].to_excel(writer, index=False, sheet_name="Reclamacoes")
    output.seek(0)

    st.download_button(
        "⬇️ Baixar Excel",
        data=output,
        file_name="linkedin_reclamacoes_classificado.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
