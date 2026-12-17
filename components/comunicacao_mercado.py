"""Painel de comunicacao integrado, sem alterar a pagina independente."""

import hashlib

import streamlit as st

from components.graficos_comunicacao import (
    criar_detalhe, criar_entrega, criar_jitter, criar_latencia, criar_mapa,
    criar_payload, render_cards_comunicacao, render_figura,
)
from components.paleta_mercado import aplicar_cores_comunicacao, cores_categorias
from components.analises_comunicacao_mercado import render_analises_mensagens, render_radio_rastreio
from utils.comunicacao import tabela_comparativa
from utils.mercado_comunicacao import INTERVALOS, SEGUNDOS, preparar_comunicacao_mercado, ler_adicionais_comunicacao
from utils.mercado_zip import COMUNICACAO
from utils.mercado_tempo import tempos_comunicacao_compativeis


@st.cache_data(show_spinner=False, max_entries=2)
def carregar_comunicacao(files, referencia, minutos):
    return preparar_comunicacao_mercado(files, referencia, minutos)


def render_comunicacao_mercado(files, contexto, referencia=None):
    prefix = contexto + "_com_"
    if files is None:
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
        prefix += digest.hexdigest()[:12] + "_"
    if "results_comunicacao.csv" not in files:
        st.info("Sem results_comunicacao.csv disponível para a análise de comunicação.")
        extras, warnings = ler_adicionais_comunicacao(files)
        for warning in warnings:
            st.warning(warning)
        render_radio_rastreio(extras, prefix)
        return

    st.subheader("Comunicação da execução")
    st.caption("Dados do pacote, sem atribuição automática ao baseline ou ao negociado. "
               "Os filtros comerciais e elétricos não são aplicados à comunicação.")
    declared_seconds = referencia is not None and referencia.comunicacao_segundos
    reference = st.radio("Referência de Tempo", ["Não informada", SEGUNDOS, INTERVALOS],
                         index=1 if declared_seconds else 0, horizontal=True, key=prefix+"referencia")
    minutes = 15
    if reference == INTERVALOS:
        minutes = st.number_input("Duração do intervalo da comunicação (min)", min_value=1,
                                  max_value=1440, value=15, step=1, key=prefix+"duracao")
        st.caption(f"Tempo relativo = índice × {minutes} × 60 segundos. A conversão não altera os arquivos.")
    if reference == "Não informada":
        st.warning("Referência temporal não informada. Gráficos temporais e filtro de período permanecem indisponíveis.")
    else:
        st.caption("Tempo é a referência de agregação. A etapa de negociação ou operação só é identificada quando declarada no JSON da mensagem.")
        if declared_seconds and reference == SEGUNDOS:
            st.caption("Unidade de Tempo (s) declarada no metadados.json; a seleção pode ser alterada.")
    try:
        data = carregar_comunicacao(files, INTERVALOS if reference == INTERVALOS else SEGUNDOS, minutes)
    except (ValueError, UnicodeError) as error:
        st.error(f"Não foi possível analisar a comunicação: {error}")
        extras, warnings = ler_adicionais_comunicacao(files)
        for warning in warnings:
            st.warning(warning)
        render_radio_rastreio(extras, prefix)
        return

    if declared_seconds and reference == SEGUNDOS:
        if not tempos_comunicacao_compativeis(referencia, data.temporal.Tempo.unique()):
            st.warning("Os instantes de comunicação divergem do passo ou horizonte declarado. "
                       "A comunicação permanece independente dos recortes comercial e elétrico.")
        elif referencia.inicio_operacao_t is not None:
            st.caption(f"Início da operação declarado: t = {referencia.inicio_operacao_t}. "
                       "Mensagens de negociação em Tempo 0 continuam classificadas como negociação, não como operação.")

    st.subheader("Indicadores globais da execução")
    render_cards_comunicacao(data.indicadores)
    with st.expander("Diagnóstico da comunicação", expanded=bool(data.avisos)):
        st.caption("Execução completa. Contadores acumulados: máximo por nó, somado entre nós. "
                   "PDR e descarte são globais; filtros abaixo não recalculam esses percentuais. "
                   "Latência em ms, jitter em µs e payload em bytes. "
                   "Não há vínculo criptográfico entre os arquivos de comunicação e os cenários elétricos.")
        for warning in data.avisos:
            st.warning(warning)
        if data.metadados.config:
            st.json(data.metadados.config)

    messages = data.mensagens
    colors = cores_categorias(messages)

    def mostrar(fig, key, entrega=False):
        render_figura(aplicar_cores_comunicacao(fig, colors, entrega), key)

    left, middle, right = st.columns(3)
    with left:
        all_nodes = st.toggle("Todos os nós receptores da comunicação", value=True, key=prefix+"todos")
        receivers = sorted(data.temporal.NodeId.unique())
        nodes = receivers if all_nodes else st.multiselect("Nós receptores da comunicação", receivers, key=prefix+"nos")
    with middle:
        technologies = sorted(messages.Tecnologia.unique())
        chosen = st.multiselect("Tecnologias da comunicação", technologies, default=technologies, key=prefix+"tecnologias")
    with right:
        groups = {"Nó receptor": "NodeId", "Remetente": "Agente"}
        if data.metadados.links:
            groups["Tecnologia do enlace / último salto estimado"] = "Tecnologia"
        if data.metadados.posicoes:
            groups["Camada declarada"] = "Camada"
        group_label = st.selectbox("Comparar comunicação por", list(groups), key=prefix+"grupo")
    filtered = messages[messages.NodeId.isin(nodes) & messages.Tecnologia.isin(chosen)]
    a, b = st.columns(2)
    with a:
        stages = sorted(messages.Etapa.unique())
        selected_stages = st.multiselect("Etapas declaradas", stages, default=stages, key=prefix+"etapas")
    with b:
        cycles = sorted(messages.Ciclo.unique())
        selected_cycles = st.multiselect("Ciclos declarados", cycles, default=cycles, key=prefix+"ciclos")
    filtered = filtered[filtered.Etapa.isin(selected_stages) & filtered.Ciclo.isin(selected_cycles)]
    times = sorted(data.temporal.Tempo.unique())
    if reference != "Não informada" and len(times) > 1:
        start, end = st.select_slider("Período da comunicação (s)", options=times,
                                     value=(times[0], times[-1]), key=prefix+f"periodo_{reference}_{minutes}")
        filtered = filtered[filtered.Tempo.between(start, end)]
    st.caption(f"{len(filtered)} mensagens no recorte · indicadores globais referentes à execução completa")

    a, b = st.columns(2)
    with a:
        if not filtered.empty:
            if reference != "Não informada":
                mostrar(criar_latencia(filtered, groups[group_label]), prefix+"latencia")
            mostrar(criar_jitter(filtered, groups[group_label]), prefix+"jitter")
        else:
            st.info("Nenhuma mensagem recebida no recorte selecionado.")
    with b:
        if not filtered.empty:
            mostrar(criar_payload(filtered, groups[group_label]), prefix+"payload")
        mostrar(criar_entrega(data.indicadores), prefix+"entrega", entrega=True)
    if not filtered.empty:
        st.subheader("Comparativo de desempenho da comunicação")
        st.dataframe(tabela_comparativa(filtered, groups[group_label]).rename(columns={groups[group_label]: group_label}),
                     hide_index=True, use_container_width=True)
        with st.expander("Mensagens recebidas · recorte"):
            if reference != "Não informada":
                mostrar(criar_detalhe(filtered, "Latencia"), prefix+"mensagens_latencia")
            st.dataframe(filtered if reference != "Não informada" else filtered.drop(columns="Tempo"),
                         hide_index=True, use_container_width=True)
    if data.metadados.posicoes:
        mostrar(criar_mapa(filtered, data.metadados, nodes), prefix+"mapa")
    render_analises_mensagens(filtered, reference != "Não informada", prefix)
    render_radio_rastreio(data.adicionais, prefix)
    with st.expander("Contadores e registros originais"):
        counters = data.temporal.groupby(["Origem", "NodeId"], as_index=False)[
            ["packets_sent", "packets_received", "packets_dropped", "packets_forwarded"]].max()
        st.dataframe(counters, hide_index=True, use_container_width=True)
        st.dataframe(data.originais, hide_index=True, use_container_width=True)
    for name, table in data.adicionais.items():
        with st.expander(name + " · dados adicionais"):
            st.caption("Rastreio original, não usado para duplicar os indicadores. wall_time não é o relógio comercial; "
                       "pares em tscc_links.csv não são automaticamente enlaces ativos nem identificam tecnologias.")
            st.dataframe(table, hide_index=True, use_container_width=True)
