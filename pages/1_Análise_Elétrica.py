import streamlit as st

from components.analise_eletrica_dataset import render_analise_eletrica_dataset
from components.identidade import BASE_DIR, apply_brand_style, render_page_header
from components.uploader import render_upload
from utils.leitura import ler_dados


st.set_page_config(
    page_title="Análise Elétrica | ARGOS",
    page_icon=str(BASE_DIR / "imagens" / "logo.png"),
    layout="wide"
)

apply_brand_style(workspace=True)
render_page_header(
    "Análise Elétrica",
    "GRANDEZAS E QUALIDADE",
    "Grandezas elétricas, séries temporais e indicadores de qualidade da energia.",
)

uploaded_file = render_upload(session_key="arquivo_eletrico", label="Carregue o arquivo CSV ou HDF5",
                              file_types=["csv", "h5", "hdf5"])
if uploaded_file is None:
    st.info("Carregue um arquivo CSV ou HDF5 para iniciar a análise elétrica.")
else:
    try:
        df = ler_dados(uploaded_file)
    except Exception as erro:
        st.error(f"Erro ao ler o arquivo: {erro}")
        st.stop()
    render_analise_eletrica_dataset(df, key="eletrica_avulsa")
