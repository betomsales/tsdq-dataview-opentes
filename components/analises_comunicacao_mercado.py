"""Figuras adicionais exclusivas da comunicacao no mercado."""

import numpy as np
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from components.graficos_mercado import layout_mercado, mostrar_figura
from components.paleta_mercado import CORES, ESTADOS
from utils.analises_comunicacao_mercado import (
    distribuicao_empirica, preparar_pares_radio, resumo_ciclos_rastreio,
)
from utils.comunicacao import tabela_comparativa


CORES_CICLOS = {"ciclo1_AC_AP": "#D81F1F", "ciclo2_AD_AC": "#1F4FD8", "ciclo3_AM_AC_AD": "#00B878",
                "Não declarado": "#899396"}


def figura_distribuicao(messages, column):
    factor, unit = {"Latencia": (1000, "ms"), "Jitter": (1e6, "µs"),
                    "Tamanho do pacote": (1, "bytes")}[column]
    label = "Latência" if column == "Latencia" else column
    samples, probability = distribuicao_empirica(messages[column] * factor)
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Histogram(x=samples, nbinsx=24, marker_color=CORES[0], name="Histograma"), secondary_y=False)
    fig.add_trace(go.Scatter(x=samples, y=probability, mode="lines", line={"color": CORES[2], "shape": "hv"},
                             name="Fração acumulada"), secondary_y=True)
    fig.update_xaxes(title_text=f"{label} ({unit})")
    fig.update_yaxes(title_text="Amostras", secondary_y=False)
    fig.update_yaxes(title_text="Fração acumulada", range=[0, 1], secondary_y=True)
    return layout_mercado(fig, f"Distribuição de {label.lower()}", "Amostras", height=420)


def figura_volume(messages, bins=24):
    counts, edges = np.histogram(messages.Tempo.to_numpy(), bins=bins)
    centers = (edges[:-1] + edges[1:]) / 2
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Bar(x=centers, y=counts, width=np.diff(edges), name="Mensagens por janela",
                         marker_color=CORES[0]), secondary_y=False)
    fig.add_trace(go.Scatter(x=edges[1:], y=np.cumsum(counts), mode="lines", name="Contagem acumulada",
                             line={"color": CORES[2], "shape": "hv"}), secondary_y=True)
    fig.update_xaxes(title_text="Tempo de agregação (s)")
    fig.update_yaxes(title_text="Mensagens por janela", secondary_y=False)
    fig.update_yaxes(title_text="Mensagens acumuladas", secondary_y=True)
    return layout_mercado(fig, "Distribuição temporal<br><sup>Mensagens recebidas</sup>", "Mensagens por janela")


def figura_pares_radio(table):
    fig = px.scatter(table, x="distance_m", y="per", color="Enlace",
                     color_discrete_map={"Adjacente": CORES[2], "Somente avaliado": CORES[0]},
                     hover_data=["name_i", "name_j"], labels={"distance_m": "Distância (m)", "per": "PER"})
    fig.update_yaxes(range=[0, 1], tickformat=".0%")
    return layout_mercado(fig, "PER por distância · pares de rádio", "PER")


def render_analises_mensagens(messages, referencia_temporal, prefix):
    if messages.empty:
        return
    with st.expander("Distribuições, etapas e ciclos", expanded=False):
        variable = st.selectbox("Distribuição da comunicação", ["Latencia", "Jitter", "Tamanho do pacote"],
                                 format_func=lambda value: {"Latencia": "Latência", "Jitter": "Jitter",
                                                           "Tamanho do pacote": "Payload"}[value], key=prefix+"distribuicao")
        if messages[variable].notna().any():
            mostrar_figura(figura_distribuicao(messages, variable), prefix+"hist_cdf")
        else:
            st.info("Sem amostras válidas para essa distribuição.")
        if referencia_temporal:
            bins = st.number_input("Janelas da distribuição temporal", min_value=1, max_value=96, value=24,
                                    key=prefix+"janelas")
            mostrar_figura(figura_volume(messages, bins), prefix+"volume")
            if messages.Ciclo.ne("Não declarado").any():
                fig = px.scatter(messages.assign(Latência=messages.Latencia * 1000), x="Tempo", y="Latência",
                                 color="Ciclo", color_discrete_map=CORES_CICLOS,
                                 hover_data=["Etapa", "Agente", "NodeId", "Ato"],
                                 labels={"Tempo": "Tempo de agregação (s)", "Latência": "Latência (ms)"})
                mostrar_figura(layout_mercado(fig, "Mensagens recebidas por ciclo", "Latência (ms)"), prefix+"grafico_ciclos")
        st.dataframe(tabela_comparativa(messages, "Etapa"), hide_index=True, use_container_width=True)
        st.dataframe(tabela_comparativa(messages, "Ciclo"), hide_index=True, use_container_width=True)
        st.caption("Etapa e ciclo são os campos fase e ciclo do JSON de cada mensagem recebida. "
                   "Sem declaração, não se deduz negociação pelo Tempo zero. O relógio indica a agregação, não o envio ou a recepção individual.")


def render_radio_rastreio(tables, prefix):
    if "tscc_links.csv" in tables:
        with st.expander("Pares de rádio · PER e distância"):
            try:
                pairs = preparar_pares_radio(tables["tscc_links.csv"])
                limit = st.number_input("Distância máxima dos pares (m)", min_value=0., value=1000., key=prefix+"distancia")
                adjacent = st.checkbox("Somente pares adjacentes", key=prefix+"adjacentes")
                selected = pairs[pairs.distance_m.le(limit) & (pairs.adjacent.eq(1) if adjacent else True)]
                if not selected.empty:
                    mostrar_figura(figura_pares_radio(selected), prefix+"per")
                    st.dataframe(selected, hide_index=True, use_container_width=True)
                else:
                    st.info("Nenhum par de rádio no recorte.")
                st.caption("PER declarado no modelo de rádio; não equivale à taxa global de descarte de mensagens. "
                           "Pares somente avaliados não são enlaces ativos. Este recorte é independente dos filtros de mensagens.")
            except ValueError as error:
                st.warning(str(error))
    if "msg_trace.csv" in tables:
        with st.expander("Entrega e descarte por ciclo · rastreio completo"):
            try:
                summary = resumo_ciclos_rastreio(tables["msg_trace.csv"])
                fig = go.Figure()
                for column in ("Entregues", "Descartadas"):
                    fig.add_trace(go.Bar(x=summary.Ciclo, y=summary[column], name=column,
                                         marker_color=ESTADOS["Entregues" if column == "Entregues" else "Descartados"]))
                fig.update_layout(barmode="stack")
                mostrar_figura(layout_mercado(fig, "Desfechos registrados por ciclo", "Mensagens"), prefix+"desfechos_ciclo")
                st.dataframe(summary, hide_index=True, use_container_width=True)
                st.caption("Rastreio completo de msg_trace.csv, independente do recorte das mensagens recebidas. "
                           "dropped=0 é contabilizado como entregue conforme o contrato do rastreio. Não soma novamente aos indicadores globais.")
            except ValueError as error:
                st.warning(str(error))
