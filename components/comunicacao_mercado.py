"""Painel de comunicação integrado; a página independente não é alterada."""

import hashlib

import streamlit as st

from components.dados_comunicacao_mercado import render_dados_comunicacao, render_resumo_comunicacao
from components.investigacao_comunicacao_mercado import render_investigacao_comunicacao
from utils.mercado_comunicacao import INTERVALOS, SEGUNDOS, preparar_comunicacao_mercado
from utils.mercado_tempo import tempos_comunicacao_compativeis
from utils.mercado_zip import COMUNICACAO


@st.cache_data(show_spinner=False, max_entries=2)
def carregar_comunicacao(files, referencia, minutos):
    return preparar_comunicacao_mercado(files, referencia, minutos)


def _entrada_comunicacao(prefix):
    uploads = st.file_uploader("Resultados e metadados de comunicação", type=["csv", "json"],
                               accept_multiple_files=True, key=prefix+"arquivos")
    files = {}
    for upload in uploads:
        name = upload.name.casefold()
        if name not in COMUNICACAO or name in files:
            st.error(f"{upload.name}: nome desconhecido ou repetido na comunicação.")
            continue
        files[name] = upload.getvalue()
    digest = hashlib.sha256()
    for name, content in sorted(files.items()):
        digest.update(name.encode())
        digest.update(content)
    return files, prefix + digest.hexdigest()[:12] + "_"


def render_comunicacao_mercado(files, contexto, referencia=None, *, nome_execucao=None):
    prefix = contexto + "_com_"
    if files is None:
        files, prefix = _entrada_comunicacao(prefix)
    has_main = "results_comunicacao.csv" in files
    if not has_main:
        st.info("Sem results_comunicacao.csv: indicadores globais e análises de mensagens indisponíveis.")
    if not files:
        return

    modes = ["Visão geral", "Investigar", "Dados e metodologia"] if has_main else ["Investigar", "Dados e metodologia"]
    mode = st.radio("Visualização da comunicação", modes, horizontal=True, key=prefix+"modo")
    if nome_execucao:
        st.text(f"Execução declarada no pacote: {nome_execucao}")
    else:
        st.caption("Nome da execução não declarado para esta entrada.")
    st.caption("Escopo: resultados de comunicação da execução. Os filtros comerciais e elétricos não se aplicam aqui.")

    investigation_key = prefix+"inv_"
    # Retenha apenas widgets que não serão criados neste modo, evitando
    # disputar o valor padrão com a API de estado ao renderizar o controle.
    if mode != "Investigar":
        for key in list(st.session_state):
            if key.startswith(investigation_key):
                st.session_state[key] = st.session_state[key]

    data, warnings = None, []
    reference = SEGUNDOS if referencia is not None and referencia.comunicacao_segundos else "Não informada"
    minutes, advanced = 15, None
    if has_main and mode == "Investigar":
        advanced = st.expander("Filtros adicionais e referência temporal", expanded=reference == "Não informada")
        with advanced:
            reference = st.radio("Referência de Tempo", ["Não informada", SEGUNDOS, INTERVALOS],
                                 index=1 if reference == SEGUNDOS else 0, horizontal=True,
                                 key=investigation_key+"referencia")
            if reference == INTERVALOS:
                minutes = st.number_input("Duração do intervalo da comunicação (min)", min_value=1,
                                          max_value=1440, value=15, step=1, key=investigation_key+"duracao")
                st.caption(f"Tempo de agregação = índice × {minutes} × 60 segundos; o CSV não é alterado.")
            elif reference == SEGUNDOS and referencia is not None and referencia.comunicacao_segundos:
                st.caption("Segundos declarados no metadados.json. A seleção pode ser alterada.")
    if has_main:
        # O rastreio e os pares de rádio só são carregados quando escolhidos.
        core = {name: content for name, content in files.items() if name not in {"msg_trace.csv", "tscc_links.csv"}}
        try:
            data = carregar_comunicacao(core, INTERVALOS if reference == INTERVALOS else SEGUNDOS, minutes)
        except (ValueError, UnicodeError) as error:
            st.error(f"Não foi possível analisar a comunicação: {error}")
        else:
            warnings.extend(data.avisos)
            if reference == SEGUNDOS and referencia is not None and referencia.comunicacao_segundos:
                if not tempos_comunicacao_compativeis(referencia, data.temporal.Tempo.unique()):
                    warning = ("Os instantes de comunicação divergem do passo ou horizonte declarado. "
                               "A comunicação permanece independente dos recortes comercial e elétrico.")
                    warnings.append(warning)
                    if mode != "Dados e metodologia":
                        st.warning(warning)
                elif mode == "Investigar" and referencia.inicio_operacao_t is not None:
                    st.caption(f"Início da operação declarado: t = {referencia.inicio_operacao_t}. "
                               "Negociação em Tempo 0 não é operação.")

    if mode == "Visão geral":
        if data is not None:
            render_resumo_comunicacao(data)
        else:
            st.info("Consulte os arquivos carregados em Dados e metodologia ou os rastreios em Investigar.")
    elif mode == "Investigar":
        render_investigacao_comunicacao(files, data, reference, minutes, investigation_key, advanced)
    else:
        render_dados_comunicacao(files, data, warnings, prefix+"dados_")
