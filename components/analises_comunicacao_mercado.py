"""Figuras adicionais exclusivas da comunicacao no mercado."""

import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from components.graficos_mercado import layout_mercado
from components.paleta_mercado import CORES, ESTADOS
from utils.analises_comunicacao_mercado import distribuicao_empirica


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


def figura_ciclos(messages):
    fig = px.scatter(messages.assign(Latência=messages.Latencia * 1000), x="Tempo", y="Latência",
                     color="Ciclo", color_discrete_map=CORES_CICLOS,
                     hover_data=["Etapa", "Agente", "NodeId", "Ato"],
                     labels={"Tempo": "Tempo de agregação (s)", "Latência": "Latência (ms)"})
    return layout_mercado(fig, "Mensagens recebidas por ciclo", "Latência (ms)")


def figura_desfechos_ciclo(summary):
    fig = go.Figure()
    for column, color in (("Entregues", ESTADOS["Entregues"]), ("Descartadas", ESTADOS["Descartados"])):
        fig.add_trace(go.Bar(x=summary.Ciclo, y=summary[column], name=column, marker_color=color))
    fig.update_layout(barmode="stack")
    return layout_mercado(fig, "Desfechos registrados por ciclo", "Mensagens")
