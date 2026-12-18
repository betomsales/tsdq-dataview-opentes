"""Entrada exclusiva do mercado: pacote ZIP ou arquivos avulsos."""

import hashlib
from dataclasses import dataclass, field

import streamlit as st

from utils.mercado_zip import PacoteMercado, ler_pacote_mercado
from utils.mercado import ARQUIVOS


MODO_ZIP = "Pacote de resultados (.zip)"
MODO_AVULSO = "Arquivos avulsos"


@st.cache_data(show_spinner=False, max_entries=2)
def carregar_pacote(content):
    return ler_pacote_mercado(content)


@dataclass
class EntradaResultados:
    contexto: str
    pacote: PacoteMercado | None = None
    avulso: bool = False
    comerciais: list = field(default_factory=list)


def render_entrada_mercado():
    mode = st.radio("Entrada da simulação", [MODO_ZIP, MODO_AVULSO], horizontal=True, key="mercado_modo_entrada")
    if mode == MODO_AVULSO:
        uploads = st.file_uploader("Resultados do mercado (CSV)", type=["csv"], accept_multiple_files=True, key="mercado_arquivos")
        files = [(file.name, file.getvalue()) for file in uploads]
        digest = hashlib.sha256()
        for name, content in files:
            digest.update(name.encode()); digest.update(content)
        return EntradaResultados("mercado_avulso_" + digest.hexdigest()[:12], avulso=True, comerciais=files)

    uploaded = st.file_uploader("Pacote de resultados da simulação (ZIP)", type=["zip"], key="mercado_pacote_zip")
    if uploaded is None:
        st.info("Nenhum pacote de resultados carregado.")
        return EntradaResultados("mercado_zip_vazio")
    content = uploaded.getvalue()
    identity = "mercado_zip_" + hashlib.sha256(content).hexdigest()[:12]
    try:
        with st.spinner("Validando pacote de resultados…"):
            package = carregar_pacote(content)
    except ValueError as error:
        st.error(str(error))
        return EntradaResultados(identity)
    return EntradaResultados(identity, pacote=package)


def render_arquivos_do_pacote(package, identity):
    incomplete = (len(package.comerciais) < len(ARQUIVOS) or not package.eletricos
                  or any(set(pair) != {"csv", "json"} for pair in package.eletricos.values()))
    with st.expander("Arquivos identificados no pacote", expanded=incomplete):
        st.dataframe(package.inventario, hide_index=True, use_container_width=True)
        for warning in package.avisos:
            st.warning(warning)
        st.caption("Os pares elétricos são verificados por SHA-256 em Sistema elétrico. O ZIP não comprova que os CSVs comerciais pertençam à mesma execução.")
    if package.documentos:
        with st.expander("Documentação da execução"):
            st.caption("Textos originais do pacote. Somente as declarações temporais reconhecidas do JSON são usadas nos controles.")
            name = st.selectbox("Documento", sorted(package.documentos), key=identity+"_documento")
            st.code(package.documentos[name], language="json" if name.endswith(".json") else None)
