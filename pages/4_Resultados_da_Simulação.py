"""Entrada única e navegação por área da co-simulação."""

import pandas as pd
import streamlit as st

from components.comunicacao_mercado import render_comunicacao_mercado
from components.entrada_mercado import render_entrada_mercado, render_arquivos_do_pacote
from components.figuras_mercado import render_figuras_mercado
from components.identidade import BASE_DIR, apply_brand_style, render_page_header
from components.impacto_mercado import render_impacto_mercado
from components.resultados_comerciais import recorte_comercial_salvo, render_resultados_comerciais
from utils.mercado_tempo import ler_referencia_temporal
from utils.mercado_zip import nome_execucao_declarado


st.set_page_config(page_title="Resultados da Simulação | ARGOS",
                   page_icon=str(BASE_DIR / "imagens" / "logo.png"), layout="wide")
apply_brand_style(workspace=True)
render_page_header("Resultados da Simulação", "RESULTADOS DA CO-SIMULAÇÃO",
                   "Carregue um ZIP e explore o sistema elétrico, o mercado transativo ou a comunicação.")

entrada = render_entrada_mercado()
pacote, contexto = entrada.pacote, entrada.contexto
if pacote is None and not entrada.avulso:
    st.stop()

metadata = pacote.documentos.get("metadados.json") if pacote else None
execucao = nome_execucao_declarado(metadata)
reference, warnings = ler_referencia_temporal(metadata)
if execucao:
    st.text(f"Execução: {execucao}")
if reference.grade_declarada:
    try:
        fim = reference.inicio + pd.Timedelta(seconds=reference.passo_s * reference.intervalos)
    except (ValueError, OverflowError):
        st.warning("O horizonte declarado no metadados.json não permite exibir uma data de fim válida.")
    else:
        st.caption(f"Período declarado: {reference.inicio} a {fim} (fim exclusivo) · "
                   f"{reference.intervalos} intervalos de {reference.passo_s} s.")
for warning in warnings:
    st.warning(warning)

areas = ["Sistema elétrico", "Mercado transativo", "Comunicação"]
default = 1
if pacote:
    pares = [case for case, pair in pacote.eletricos.items() if {"csv", "json"} <= pair.keys()]
    st.caption(f"{len(pares)} par(es) elétrico(s) CSV/JSON · {len(pacote.comerciais)} CSV(s) de mercado · "
               f"{len(pacote.comunicacao)} arquivo(s) de comunicação.")
    default = 0 if pares else 1 if pacote.comerciais else 2 if pacote.comunicacao else 0

area = st.radio("O que você quer analisar?", areas, index=default, horizontal=True, key=contexto+"_area")
mercado_key = contexto+"_contratos_"
eletrico_key = contexto+"_sistema_"
scopes = dict(zip(areas, (eletrico_key, mercado_key, contexto+"_com_")))
if pacote:
    # Em ZIP, só o ramo ativo é construído. Retenha os controles dos outros
    # ramos, sem tentar atribuir estado a widgets de upload.
    inactive = tuple(prefix for label, prefix in scopes.items() if label != area)
    for name in list(st.session_state):
        if name.startswith(inactive):
            st.session_state[name] = st.session_state[name]

st.caption("O ZIP permanece carregado ao trocar de área. Cada ramo tem seus próprios filtros.")
if pacote and st.toggle("Consultar arquivos, documentação e figuras da execução", key=contexto+"_apoio"):
    render_arquivos_do_pacote(pacote, contexto)
    render_figuras_mercado(pacote.figuras, contexto)

if area == "Sistema elétrico":
    periodo, minutos = recorte_comercial_salvo(pacote.comerciais.items(), mercado_key, reference) if (
        pacote and pacote.eletricos and reference.grade_declarada
    ) else (None, None)
    render_impacto_mercado(pacote.eletricos if pacote else None, eletrico_key, reference, periodo, minutos)
elif area == "Mercado transativo":
    files = pacote.comerciais.items() if pacote else entrada.comerciais
    render_resultados_comerciais(files, mercado_key, reference)
else:
    render_comunicacao_mercado(pacote.comunicacao if pacote else None, contexto, reference, nome_execucao=execucao)
