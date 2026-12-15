"""Graficos do mercado com unidades e cenarios explicitamente separados."""

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from components.identidade import style_plotly_figure
from components.paleta_mercado import CORES, FASES, MERCADOS, POTENCIAS, PRECOS, TRACOS
from utils.mercado import coluna_valor, rotulo_intervalo


def layout_mercado(fig, title, ylabel="", height=380):
    # Reserve a fixed header row for Plotly controls, including on touch screens.
    fig.update_layout(template="plotly_white", title={"text": title, "font": {"size": 16},
                      "y": 1 - 42/height, "yanchor": "top", "yref": "container"},
                      height=height, margin={"l": 35, "r": 20, "t": 100, "b": 90},
                      colorway=CORES, yaxis_title=ylabel, legend={"orientation": "h", "y": -.26})
    return style_plotly_figure(fig)


def mostrar_figura(fig, key):
    st.plotly_chart(fig, key=key, theme=None, use_container_width=True)


def eixo_intervalos(fig, indices, minutos):
    times = sorted(set(indices))
    ticks = times[::max(1, int(np.ceil(len(times)/7)))]
    fig.update_xaxes(title="Horário", tickvals=ticks, ticktext=[rotulo_intervalo(t, minutos) for t in ticks])
    return fig


def figura_potencias(series, minutos):
    totals = series.groupby("t")[["bilateral_kw", "spot_kw"]].sum(min_count=1)
    count = series.groupby("t").node.nunique()
    totals.loc[count < series.node.nunique()] = np.nan
    fig = go.Figure()
    for column, label in zip(totals.columns, ("Bilateral", "Spot")):
        color = MERCADOS[label.lower()]
        fig.add_trace(go.Bar(x=totals.index, y=totals[column], name=label, marker_color=color))
    fig.update_layout(barmode="group")
    return eixo_intervalos(layout_mercado(fig, "Potências contratadas", "Potência (kW)"), totals.index, minutos)


def figura_precos(series, minutos):
    fig = go.Figure()
    for column, label, color in (("spot_eur_mwh", "Spot", PRECOS["Spot"]), ("bilateral_eur_mwh", "Bilateral", PRECOS["Bilateral"])):
        groups = [(label, series.drop_duplicates("t"))] if series.groupby("t")[column].nunique().le(1).all() else [(f"{label} · {node}", group) for node, group in series.groupby("node")]
        for name, data in groups:
            data = data.sort_values("t")
            fig.add_trace(go.Scatter(x=data.t, y=data[column], name=name, mode="lines", line={"color": color, "dash": "dash" if label == "Bilateral" else "solid"}))
    return eixo_intervalos(layout_mercado(fig, "Preços dos contratos", "Preço (EUR/MWh)"), series.t, minutos)


def figura_energia(resumo):
    totals = resumo.groupby("node")[["compras_kwh", "vendas_kwh"]].sum()
    fig = go.Figure()
    fig.add_trace(go.Bar(x=totals.index, y=totals.compras_kwh, name="Compra", marker_color=CORES[0]))
    fig.add_trace(go.Bar(x=totals.index, y=-totals.vendas_kwh, name="Venda", marker_color=CORES[1]))
    fig.update_layout(barmode="relative", xaxis_type="category")
    return layout_mercado(fig, "Compras e vendas por participante", "Energia (kWh)")


def figura_custos(resumo):
    fig = px.bar(resumo, x="node", y="cost_eur", color="market", barmode="group",
                 color_discrete_map=MERCADOS, labels={"node": "Participante", "market": "Mercado", "cost_eur": "Custo líquido (EUR)"})
    fig.update_xaxes(type="category")
    return layout_mercado(fig, "Custos líquidos por mercado", "Custo líquido (EUR)")


def rotulos_portas(df):
    return df.node + (" · " + df.fase if "fase" in df else "")


def figura_dlmp(df, minutos):
    column, unit = coluna_valor(df, "dlmp")
    data = df.assign(Porta=rotulos_portas(df)).pivot(index="Porta", columns="t", values=column)
    fig = go.Figure(go.Heatmap(z=data.to_numpy(), x=data.columns, y=data.index,
                             colorscale=[[0, CORES[0]], [.5, "#FFFFFF"], [1, CORES[1]]], zmid=0,
                             colorbar={"title": "EUR/MWh" if unit == "EUR/MWh" else "Sinal", "thickness": 12},
                             hovertemplate="%{y}<br>Intervalo %{x}<br>%{z:.5g}<extra></extra>", hoverongaps=False))
    title = "Preço locacional<br><sup>EUR/MWh</sup>" if unit == "EUR/MWh" else "Sinal locacional<br><sup>Não monetário</sup>"
    fig = layout_mercado(fig, title, "Barra / fase", max(380, min(900, len(data)*23+140)))
    return eixo_intervalos(fig, data.columns, minutos)


def figura_sinal_porta(df, minutos):
    column, unit = coluna_valor(df, "dlmp")
    fig = go.Figure(go.Scatter(x=df.t, y=df[column], mode="lines+markers", name="DLMP", line_color=CORES[0]))
    return eixo_intervalos(layout_mercado(fig, "Evolução locacional", unit), df.t, minutos)


def figura_multiplicador(df, minutos):
    data = df.assign(Porta=rotulos_portas(df)).pivot(index="Porta", columns="t", values="lambda_raw")
    fig = go.Figure(go.Heatmap(z=data.to_numpy(), x=data.columns, y=data.index, zmid=0,
                             colorscale=[[0, CORES[0]], [.5, "#FFFFFF"], [1, CORES[1]]],
                             colorbar={"title": "λ"}, hoverongaps=False))
    return eixo_intervalos(layout_mercado(fig, "Multiplicador bruto λ<br><sup>separado do DLMP</sup>", "Barra / fase",
                                          max(380, min(900, len(data)*23+140))), data.columns, minutos)


def figura_flexibilidade(df):
    fig = go.Figure()
    labels = rotulos_portas(df)
    for column, title, color in (("energy_shifted_kwh", "Deslocamento absoluto", CORES[0]), ("net_shift_kwh", "Deslocamento líquido", CORES[1])):
        fig.add_trace(go.Bar(x=df[column], y=labels, orientation="h", name=title, marker_color=color))
    fig.update_layout(barmode="group", xaxis_title="Energia (kWh)")
    return layout_mercado(fig, "Flexibilidade energética", "Barra / fase", max(380, min(1000, len(df)*35+150)))


def figura_tensoes(df, minimo, maximo):
    fig = go.Figure()
    for (scenario, phase), data in df.groupby(["Cenário", "fase"]):
        fig.add_trace(go.Scatter(x=data.Tempo, y=data.pu, name=f"{scenario} · {phase}", mode="lines",
                                 connectgaps=False, line={"color": FASES[phase], "dash": TRACOS[scenario]}))
    for value in (minimo, maximo):
        fig.add_hline(y=value, line_dash="dash", line_color="#899396", line_width=1)
    return layout_mercado(fig, "Tensões por fase", "Tensão (pu)", 420)


def figura_potencia_eletrica(df, tipo):
    fig = go.Figure()
    for scenario, data in df.groupby("Cenário"):
        pivot = data.pivot(index="Tempo", columns="elemento", values="kW")
        # A missing phase/sample is not a zero contribution to the total.
        total = pivot.sum(axis=1, min_count=len(pivot.columns))
        fig.add_trace(go.Scatter(x=total.index, y=total, name=scenario, mode="lines", connectgaps=False,
                                 line={"color": POTENCIAS.get(tipo, CORES[0]), "dash": TRACOS[scenario]}))
    return layout_mercado(fig, tipo, "Potência (kW)")


def figura_taps(df):
    fig = go.Figure()
    regulators = {name: CORES[i % len(CORES)] for i, name in enumerate(sorted(df.regulador.unique()))}
    for (scenario, regulator), data in df.groupby(["Cenário", "regulador"]):
        fig.add_trace(go.Scatter(x=data.Tempo, y=data.tap, name=f"{scenario} · {regulator}", mode="lines",
                                 line={"color": regulators[regulator], "dash": TRACOS[scenario], "shape": "hv"}))
    return layout_mercado(fig, "Posição dos reguladores", "Tap")


def figura_composicao_eletrica(df):
    fig = go.Figure()
    for column, color in (("Demanda líquida", POTENCIAS["Demanda líquida"]),
                           ("Armazenamento", POTENCIAS["Armazenamento"]), ("Total operacional", "#22342D")):
        if column in df and df[column].notna().any():
            fig.add_trace(go.Scatter(x=df.Tempo, y=df[column], name=column, mode="lines",
                                     connectgaps=False, line={"color": color}))
    return layout_mercado(fig, "Composição da potência operacional", "Potência (kW)")


def figura_perfil_rede(df, minimo, maximo):
    fig = px.scatter(df.sort_values("node"), x="node", y="pu", color="fase", symbol="Cenário",
                  color_discrete_map=FASES, symbol_map={"Baseline": "circle-open", "Negociado": "square"},
                  labels={"node": "Barra", "pu": "Tensão (pu)", "fase": "Fase"})
    fig.update_xaxes(type="category")
    for value in (minimo, maximo):
        fig.add_hline(y=value, line_dash="dash", line_color="#899396")
    return layout_mercado(fig, "Perfil de tensão<br><sup>Instante selecionado</sup>", "Tensão (pu)")


def figura_distribuicao_tensoes(df):
    fig = px.histogram(df, x="pu", color="Cenário", nbins=40, barmode="overlay", opacity=.65,
                       color_discrete_map={"Baseline": CORES[0], "Negociado": CORES[1]},
                       labels={"pu": "Tensão (pu)"})
    fig.update_xaxes(title="Tensão (pu)")
    return layout_mercado(fig, "Distribuição de tensões<br><sup>Rede e período selecionados</sup>", "Amostras")
