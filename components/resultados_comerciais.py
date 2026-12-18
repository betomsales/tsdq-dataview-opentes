"""Resultados comerciais exportados, independentes dos outros ramos do ZIP."""

import pandas as pd
import streamlit as st

from components.sinais_mercado import render_multiplicador
from components.graficos_mercado import (
    LEGENDA_MAPA_LOCACIONAL, figura_custos, figura_dlmp, figura_energia, figura_flexibilidade, figura_potencias,
    figura_precos, figura_sinal_porta, mostrar_figura, rotulos_portas,
)
from utils.mercado import (
    ARQUIVOS, coluna_valor, diagnosticar_mercado, filtrar_mercado, ler_csv_mercado,
    resumo_contratos, rotulo_intervalo,
)
from utils.mercado_tempo import indices_compativeis


@st.cache_data(show_spinner=False, max_entries=12)
def carregar_tabela(content, name):
    return ler_csv_mercado(content, name)


def numero(value, decimals=2):
    if pd.isna(value):
        return "N/D"
    return f"{value:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def tabela_contratos(df):
    return df.rename(columns={"node": "Participante", "market": "Mercado", "energy_kwh": "Saldo energético (kWh)",
                              "compras_kwh": "Compras (kWh)", "vendas_kwh": "Vendas (kWh)",
                              "cost_eur": "Custo líquido (EUR)", "price_eur_mwh": "Preço de referência (EUR/MWh)"})


def ler_tabelas_comerciais(files):
    tables, errors = {}, []
    for original_name, content in files:
        name = original_name.lower()
        if name not in ARQUIVOS:
            errors.append(f"{original_name}: nome não reconhecido. Arquivos aceitos: " + ", ".join(ARQUIVOS))
            continue
        if name in tables:
            errors.append(f"{original_name}: arquivo repetido; remova a duplicata.")
            continue
        try:
            tables[name] = carregar_tabela(content, name)
        except (ValueError, UnicodeError) as error:
            errors.append(f"{original_name}: {error}")
    return tables, errors


def _parametros_comerciais(tables, reference):
    indices = sorted({int(t) for table in tables.values() if "t" in table for t in table.t})
    ok = indices_compativeis(reference, indices)
    return indices, ok, reference.minutos if reference.minutos is not None and ok else 15


def recorte_comercial_salvo(files, key, reference):
    """Recupera somente a escala e o período para a comparação elétrica."""
    tables, _ = ler_tabelas_comerciais(files)
    indices, ok, default = _parametros_comerciais(tables, reference)
    duration_key = "duracao_fracionaria" if default % 1 else "duracao"
    minutes = st.session_state.get(key+duration_key, default)
    if not indices or not ok:
        return None, minutes
    full = (indices[0], indices[-1])
    period = st.session_state.get(key+"periodo", full)
    return (period if len(indices) > 1 and all(t in indices for t in period) else full), minutes


def render_resultados_comerciais(files, key, reference):
    st.subheader("Mercado transativo")
    tables, errors = ler_tabelas_comerciais(files)
    for error in errors:
        st.error(error)

    nodes = sorted({node for table in tables.values() for node in table.node})
    selected_nodes, period = nodes, None
    minutes = 15
    indices, indices_ok, default_minutes = _parametros_comerciais(tables, reference)
    if not indices_ok:
        st.warning("Índices comerciais fora do horizonte declarado; o intervalo do pacote não será aplicado automaticamente nem os recortes vinculados.")
    if tables:
        a, b = st.columns([2, 1])
        with a:
            all_nodes = st.toggle("Todos os participantes", value=True, key=key+"todos")
            if not all_nodes:
                selected_nodes = st.multiselect("Participantes", nodes, key=key+"participantes")
        with b:
            if default_minutes % 1:
                minutes = st.number_input("Duração do intervalo (min)", min_value=1/60, max_value=1440.,
                                          value=default_minutes, step=1/60, format="%.6f", key=key+"duracao_fracionaria")
            else:
                minutes = st.number_input("Duração do intervalo (min)", min_value=1, max_value=1440,
                                          value=int(default_minutes), step=1, key=key+"duracao")
            if reference.passo_s is not None and indices_ok:
                st.caption(f"Passo declarado no pacote: {reference.passo_s} s. A duração selecionada é usada nos cálculos comerciais.")
        if len(indices) > 1:
            period = st.select_slider("Período comercial", options=indices, value=(indices[0], indices[-1]),
                                      format_func=lambda t: rotulo_intervalo(t, minutes), key=key+"periodo")
        elif indices:
            period = (indices[0], indices[0])
        if period:
            st.caption(f"Período comercial: {rotulo_intervalo(period[0], minutes)} a {rotulo_intervalo(period[1]+1, minutes)} "
                       f"(fim exclusivo) · {len(selected_nodes)} participante(s).")
        with st.expander("Proveniência e diagnóstico", expanded=bool(errors)):
            st.caption("Resultados comerciais exportados, não faturamento realizado nem economia comprovada. "
                       "Os CSVs comerciais não possuem vínculo criptográfico entre si. "
                       "O índice t é relativo à execução. O vínculo com datas elétricas é conferido em Sistema elétrico, na comparação de cenários.")
            for warning in diagnosticar_mercado(tables, minutes):
                st.warning(warning)
            st.dataframe(pd.DataFrame([{"Arquivo": name, "Registros": len(df), "Participantes": df.node.nunique()} for name, df in tables.items()]), hide_index=True, use_container_width=True)

    if not tables:
        st.info("Nenhum CSV comercial válido nesta entrada. Os demais ramos permanecem disponíveis.")
        return

    view = st.radio("Resultados comerciais", ["Visão geral", "Contratos e participantes", "Flexibilidade e sinais"],
                    horizontal=True, key=key+"painel")
    series = filtrar_mercado(tables["market_series.csv"], selected_nodes, period) if "market_series.csv" in tables else None
    transactions = filtrar_mercado(tables["transactions.csv"], selected_nodes) if "transactions.csv" in tables else None
    summary = resumo_contratos(series, minutes) if series is not None else transactions

    if view == "Visão geral":
        if summary is None or summary.empty:
            st.info("Sem contratos comerciais disponíveis no recorte.")
        else:
            st.subheader("Contratos · recorte selecionado" if series is not None else "Transações · período completo do arquivo")
            totals = summary.groupby("market").energy_kwh.sum()
            metrics = [("Participantes", numero(summary.node.nunique(), 0)),
                       ("Energia bilateral (kWh)", numero(totals.get("bilateral", float("nan")))),
                       ("Saldo spot (kWh)", numero(totals.get("spot", float("nan")))),
                       ("Custo líquido (EUR)", numero(summary.cost_eur.sum()))]
            for column, (label, value) in zip(st.columns(4), metrics):
                column.metric(label, value)
            st.caption("Compra positiva; venda negativa. Custo líquido conforme os contratos, não economia em relação ao baseline. "
                       + ("Energia e custo recalculados pelas séries e pela duração escolhida." if series is not None else "Totais exportados; sem recorte por horário."))
            if series is not None and not series.empty:
                a, b = st.columns(2)
                with a:
                    mostrar_figura(figura_potencias(series, minutes), "mercado_potencias_globais")
                with b:
                    mostrar_figura(figura_precos(series, minutes), "mercado_precos")
            mostrar_figura(figura_custos(summary), "mercado_custos_globais")

    elif view == "Contratos e participantes":
        if series is not None and not series.empty:
            participant = st.selectbox("Participante comercial", sorted(series.node.unique()), key=key+"detalhe")
            detail = series[series.node.eq(participant)]
            mostrar_figura(figura_potencias(detail, minutes), "mercado_potencia_participante")
            mostrar_figura(figura_energia(summary), "mercado_compras_vendas")
            st.subheader("Contratos recalculados · recorte comercial")
            st.dataframe(tabela_contratos(summary), hide_index=True, use_container_width=True)
            with st.expander("Séries comerciais originais · recorte"):
                st.dataframe(series, hide_index=True, use_container_width=True)
        else:
            st.info("Sem séries por intervalo no recorte comercial.")
        if transactions is not None:
            st.subheader("Transações exportadas · período completo do arquivo")
            st.caption("Sem filtro por horário. No spot, preço de referência é a média exportada; o custo é calculado intervalo a intervalo, não pelo produto dessa média pelo saldo diário.")
            st.dataframe(tabela_contratos(transactions), hide_index=True, use_container_width=True)

    else:
        dlmp = tables.get("dlmp.csv")
        flex = tables.get("flexibility.csv")
        phase_options = sorted({phase for table in (dlmp, flex) if table is not None and "fase" in table for phase in table.fase})
        phases = st.multiselect("Fases dos sinais e da flexibilidade", phase_options, default=phase_options, key=key+"fases") if phase_options else None
        if dlmp is not None:
            values = filtrar_mercado(dlmp, selected_nodes, period, phases)
            if not values.empty:
                column, unit = coluna_valor(values, "dlmp")
                st.subheader("Sinais locacionais" if unit != "EUR/MWh" else "Preços locacionais")
                if unit != "EUR/MWh":
                    st.caption("DLMP e adicional em _signal: sinais de controle não monetários, sem interpretação em EUR ou R$.")
                st.caption(LEGENDA_MAPA_LOCACIONAL)
                mostrar_figura(figura_dlmp(values, minutes, periodo=period), "mercado_dlmp_mapa")
                labels = rotulos_portas(values)
                port = st.selectbox("Barra / fase locacional", sorted(labels.unique()), key=key+"porta")
                mostrar_figura(figura_sinal_porta(values[labels.eq(port)], minutes), "mercado_dlmp_curva")
                render_multiplicador(values, minutes, key, periodo=period)
                with st.expander("Série locacional · recorte comercial"):
                    st.dataframe(values, hide_index=True, use_container_width=True)
            else:
                st.info("Sem sinais locacionais no recorte.")
        if flex is not None:
            data = filtrar_mercado(flex, selected_nodes, fases=phases)
            st.subheader("Flexibilidade · período completo do arquivo")
            st.caption("Valores acumulados, sem filtro por horário. Deslocamento absoluto não é energia economizada; deslocamento líquido preserva o sinal da alteração.")
            if not data.empty:
                a, b = st.columns(2)
                a.metric("Deslocamento absoluto (kWh)", numero(data.energy_shifted_kwh.sum()))
                b.metric("Deslocamento líquido (kWh)", numero(data.net_shift_kwh.sum()))
                mostrar_figura(figura_flexibilidade(data), "mercado_flexibilidade")
                column, unit = coluna_valor(data, "flex")
                suffix = "eur" if unit == "EUR" else "signal"
                price_unit = "EUR/MWh" if unit == "EUR" else "sinal não monetário"
                st.dataframe(data.rename(columns={"node": "Barra", "fase": "Fase", "energy_shifted_kwh": "Deslocamento absoluto (kWh)",
                                                 "net_shift_kwh": "Deslocamento líquido (kWh)", column: f"Valoração ({unit})",
                                                 f"dlmp_mean_{suffix}": f"DLMP médio ({price_unit})",
                                                 f"dlmp_max_{suffix}": f"DLMP máximo ({price_unit})"}), hide_index=True, use_container_width=True)
            else:
                st.info("Sem flexibilidade para os participantes e fases selecionados.")
        if dlmp is None and flex is None:
            st.info("Nenhum arquivo de DLMP ou flexibilidade disponível.")
