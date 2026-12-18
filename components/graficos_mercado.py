"""Graficos do mercado com unidades e cenarios explicitamente separados."""

from html import escape
from math import gcd

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from components.identidade import style_plotly_figure
from components.paleta_mercado import CORES, FASES, MERCADOS, POTENCIAS, PRECOS, TRACOS
from utils.mercado import coluna_valor, rotulo_intervalo


LEGENDA_MAPA_LOCACIONAL = (
    "Linhas: barras e fases observadas. Colunas: intervalos comerciais. "
    "Azul = valor negativo · branco = zero · laranja = valor positivo · área cinza = sem dado. "
    "Passe o mouse sobre uma célula preenchida para ver a barra, o horário e o valor."
)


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


def _colunas_mapa_locacional(indices, periodo):
    """Uma célula por intervalo observado, uma lacuna por trecho sem dados."""
    indices = [int(t) for t in indices]
    inicio, fim = periodo if periodo is not None else (indices[0], indices[-1])
    edges, samples = [int(inicio)], []
    for t in indices:
        if t > edges[-1]:
            samples.append(None)
            edges.append(t)
        samples.append(t)
        edges.append(t + 1)
    if fim + 1 > edges[-1]:
        samples.append(None)
        edges.append(int(fim) + 1)
    return edges, samples


def _marcas_mapa_locacional(start, stop, minutos):
    seconds = max(1, round(minutos * 60))
    hour_step = 3600 // gcd(seconds, 3600)
    first_hour = -(-start // hour_step) * hour_step
    count = max(0, (stop - 1 - first_hour) // hour_step + 1)
    major = list(range(first_hour, stop, hour_step * max(1, (count + 23) // 24)))
    ticks = major[::max(1, (len(major) + 7) // 8)] if len(major) >= 2 else list(
        range(start, stop, max(1, (stop - start + 7) // 8))
    )
    return major, ticks


def _mapa_locacional(df, column, minutos, title, measure, unit, periodo):
    phased = "fase" in df
    keys = ["node", "fase"] if phased else ["node"]
    data = df.pivot(index=keys, columns="t", values=column).sort_index().sort_index(axis=1)
    rows = list(data.index)
    nodes = [row[0] for row in rows] if phased else rows
    labels = [f"{escape(str(node))} · Fase {escape(str(phase))}" for node, phase in rows] if phased else [
        escape(str(node)) for node in rows
    ]
    edges, samples = _colunas_mapa_locacional(data.columns, periodo)
    # A geometria explícita impede o Plotly de esticar uma amostra para
    # cobrir um intervalo perdido. Lacunas seguem como NaN, nunca zero.
    z = data.reindex(columns=samples).to_numpy(dtype=float)
    values = z[np.isfinite(z)]
    bound = max(abs(values.min()), abs(values.max())) if len(values) else 0
    tick_values = [-bound, -bound / 2, 0, bound / 2, bound] if bound else [0]
    time_text = {t: f"{rotulo_intervalo(t, minutos)} · t = {t}" for t in samples if t is not None}
    suffix = f" {unit}" if unit == "EUR/MWh" else ""
    hover = [
        [f"Barra {label}<br>Horário: {time_text[t]}<br>{measure}: {str(value).replace('.', ',')}{suffix}"
         if t is not None and np.isfinite(value) else None for t, value in zip(samples, row)]
        for label, row in zip(labels, z)
    ]
    fig = go.Figure(go.Heatmap(
        z=z, x=edges, y=list(range(len(rows))), text=hover, zsmooth=False, connectgaps=False,
        colorscale=[[0, CORES[0]], [.5, "#FFFFFF"], [1, CORES[1]]], zmid=0, zauto=False,
        zmin=-(bound or 1), zmax=bound or 1, showscale=bool(bound),
        colorbar={"title": unit, "thickness": 14, "tickvals": tick_values, "tickformat": ".4~g"},
        xgap=1 if edges[-1] - edges[0] <= 144 else 0, ygap=1 if len(rows) <= 100 else 0,
        hovertemplate="%{text}<extra></extra>", hoverongaps=False,
    ))
    fig = layout_mercado(fig, title, "Barra / fase" if phased else "Barra", max(400, min(1550, len(rows) * 22 + 150)))
    fig.update_layout(plot_bgcolor="#DCE3E8", separators=",.", hovermode="closest")
    major, ticks = _marcas_mapa_locacional(edges[0], edges[-1], minutos)
    fig.update_xaxes(title="Horário de início do intervalo", range=[edges[0], edges[-1]],
                     tickmode="array", tickvals=ticks, ticktext=[rotulo_intervalo(t, minutos) for t in ticks],
                     showgrid=False, zeroline=False)
    fig.update_yaxes(range=[len(rows) - .5, -.5], tickmode="array",
                     tickvals=list(range(len(rows))), ticktext=labels, showgrid=False, zeroline=False)
    for i in range(1, len(rows)):
        if phased and nodes[i - 1] != nodes[i]:
            fig.add_shape(type="line", xref="paper", x0=0, x1=1, yref="y", y0=i - .5, y1=i - .5,
                          line={"color": "#64796D", "width": 1.5})
    for t in major:
        if edges[0] < t < edges[-1]:
            fig.add_shape(type="line", xref="x", x0=t, x1=t, yref="paper", y0=0, y1=1,
                          line={"color": "rgba(50, 75, 61, .30)", "width": 1})
    return fig


def figura_dlmp(df, minutos, periodo=None):
    column, unit = coluna_valor(df, "dlmp")
    title = "Preço locacional<br><sup>EUR/MWh</sup>" if unit == "EUR/MWh" else "Sinal locacional<br><sup>Não monetário</sup>"
    scale = unit if unit == "EUR/MWh" else "Sinal<br>não monetário"
    return _mapa_locacional(df, column, minutos, title, "DLMP", scale, periodo)


def figura_sinal_porta(df, minutos):
    column, unit = coluna_valor(df, "dlmp")
    fig = go.Figure(go.Scatter(x=df.t, y=df[column], mode="lines+markers", name="DLMP", line_color=CORES[0]))
    return eixo_intervalos(layout_mercado(fig, "Evolução locacional", unit), df.t, minutos)


def figura_multiplicador(df, minutos, periodo=None):
    return _mapa_locacional(df, "lambda_raw", minutos, "Multiplicador bruto λ<br><sup>separado do DLMP</sup>",
                            "Multiplicador λ", "λ", periodo)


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
