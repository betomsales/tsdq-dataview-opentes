"""Controles exclusivos da comparacao de cenarios eletricos do mercado."""

from math import isclose

import pandas as pd
import streamlit as st

from components.analise_eletrica_dataset import render_analise_eletrica_dataset
from components.graficos_mercado import (
    figura_potencia_eletrica, figura_taps, figura_tensoes, mostrar_figura,
    figura_composicao_eletrica, figura_perfil_rede, figura_distribuicao_tensoes,
)
from utils.mercado_eletrico import comparar_tensoes, compor_potencias, diagnosticar_comparacao, ler_caso_eletrico, resumo_tensoes
from utils.mercado_tempo import cadencia_eletrica_compativel


@st.cache_data(show_spinner=False, max_entries=4)
def carregar_caso(csv_content, json_content):
    return ler_caso_eletrico(csv_content, json_content)


def _analisar_cenario(casos, contexto):
    label = st.selectbox("Cenário elétrico", list(casos), key=contexto+"_cenario_explorado")
    case = casos[label]
    st.caption(f"{label} · CSV do cenário validado · {len(case.dados)} instantes. "
               "Os indicadores descrevem amostras simuladas; não representam uma campanha de medição "
               "nem certificam conformidade. Grandezas ausentes não são reconstruídas.")
    render_analise_eletrica_dataset(case.dados, key=f"{contexto}_analise_{label}")


def render_impacto_mercado(arquivos=None, contexto="mercado_avulso", referencia=None,
                           periodo_comercial=None, minutos_comerciais=None):
    cases = {}
    title = "Cenários elétricos do pacote" if arquivos is not None else "Cenários elétricos · CSV e topologia vinculados"
    with st.expander(title, expanded=True):
        for column, label in zip(st.columns(2), ("Baseline", "Negociado")):
            with column:
                st.markdown(f"**{label}**")
                if arquivos is None:
                    csv = st.file_uploader(f"Resultados · {label}", type=["csv"], key=f"mercado_eletrico_{label}_csv")
                    topology = st.file_uploader(f"Topologia · {label}", type=["json"], key=f"mercado_eletrico_{label}_json")
                    csv_content = csv.getvalue() if csv is not None else None
                    topology_content = topology.getvalue() if topology is not None else None
                else:
                    pair = arquivos.get(label, {})
                    csv_content, topology_content = pair.get("csv"), pair.get("json")
                    if not pair:
                        st.caption("Cenário ausente do pacote.")
                if csv_content is not None and topology_content is not None:
                    try:
                        cases[label] = carregar_caso(csv_content, topology_content)
                        if arquivos is not None:
                            st.caption("CSV e topologia vinculados por SHA-256 válido.")
                    except (ValueError, UnicodeError, KeyError, TypeError) as error:
                        st.error(f"{label}: {error}")
                elif csv_content is not None or topology_content is not None:
                    st.info(f"{label}: par CSV/JSON incompleto.")
    if not cases:
        st.info("Nenhum cenário elétrico validado.")
        return
    if len(cases) == 1:
        st.caption("A comparação requer dois cenários válidos; o cenário disponível pode ser explorado.")
        _analisar_cenario(cases, contexto)
        return
    mode = st.radio("Visualização do sistema elétrico",
                    ["Análise Elétrica", "Comparar cenários"], horizontal=True,
                    key=contexto+"_modo_eletrico")
    if mode == "Análise Elétrica":
        _analisar_cenario(cases, contexto)
        return
    _comparar_cenarios(cases, contexto, referencia, periodo_comercial, minutos_comerciais)


def _comparar_cenarios(cases, contexto, referencia, periodo_comercial, minutos_comerciais):
    st.caption("Baseline: programação sem o mecanismo de mercado, podendo conter armazenamento ativo. "
               "Negociado: resultado com o mecanismo e a operação. A faixa abaixo é operativa, não uma apuração de DRP/DRC.")
    for warning in diagnosticar_comparacao(cases):
        st.warning(warning)
    a, b = st.columns(2)
    minimo = a.number_input("Limite operativo inferior (pu)", value=.97, min_value=0., max_value=5., step=.01, key=contexto+"_v_min")
    maximo = b.number_input("Limite operativo superior (pu)", value=1.03, min_value=0., max_value=5., step=.01, key=contexto+"_v_max")
    if minimo >= maximo:
        st.error("O limite inferior deve ser menor que o superior.")
        return
    all_voltages = comparar_tensoes(cases)
    times = sorted(all_voltages.Tempo.unique())
    synchronized = False
    if referencia is not None and referencia.grade_declarada:
        mismatches = [label for label, case in cases.items()
                      if not cadencia_eletrica_compativel(referencia, case.tensoes.Tempo)]
        if mismatches:
            st.warning("Datas elétricas incompatíveis com a grade declarada no metadados.json "
                       f"({', '.join(mismatches)}). O filtro elétrico permanece independente.")
        elif periodo_comercial is not None:
            if not isclose(minutos_comerciais, referencia.minutos, rel_tol=0, abs_tol=5e-7):
                st.warning("A duração comercial selecionada difere do passo do pacote. O filtro elétrico permanece independente.")
            else:
                synchronized = st.checkbox("Usar período comercial na comparação elétrica", value=False,
                                           key=contexto+"_sincronizar_periodo")
                first, last = periodo_comercial
                st.caption(f"Correspondência validada nas amostras elétricas: t = {first} → {pd.Timestamp(times[first])}, "
                           f"t = {last} → {pd.Timestamp(times[last])}. A comunicação tem filtro próprio.")
    if synchronized:
        start, end = periodo_comercial
    elif len(times) > 1:
        start, end = st.select_slider("Período elétrico", options=list(range(len(times))), value=(0, len(times)-1),
                                      format_func=lambda i: pd.Timestamp(times[i]).strftime("%d/%m %H:%M"), key=contexto+"_periodo_eletrico")
    else:
        start = end = 0
    period = comparar_tensoes(cases, inicio=times[start], fim=times[end])
    st.subheader("Rede completa · período elétrico selecionado")
    st.dataframe(resumo_tensoes(period, minimo, maximo), hide_index=True, use_container_width=True)
    st.caption("Contagens de amostras por barra, fase e instante; não representam eventos independentes. "
               "Fases inteiramente NaN não entram nas contagens. Zero real é mantido como medição.")
    with st.expander("Distribuição e perfil de tensão da rede"):
        mostrar_figura(figura_distribuicao_tensoes(period), contexto+"_hist_tensoes")
        instant = st.select_slider("Instante do perfil de tensão", options=list(range(start, end+1)), value=start,
                                    format_func=lambda i: pd.Timestamp(times[i]).strftime("%d/%m %H:%M"),
                                    key=contexto+f"_perfil_{start}_{end}")
        mostrar_figura(figura_perfil_rede(period[period.Tempo.eq(times[instant])], minimo, maximo), contexto+"_perfil")
    a, b = st.columns(2)
    node = a.selectbox("Barra elétrica", sorted(all_voltages.node.unique()), key=contexto+"_barra_eletrica")
    available = sorted(all_voltages[all_voltages.node.eq(node)].fase.unique())
    phases = b.multiselect("Fases elétricas", available, default=available, key=contexto+"_fases_eletricas_"+node)
    selected = period[period.node.eq(node) & period.fase.isin(phases)]
    if not selected.empty:
        mostrar_figura(figura_tensoes(selected, minimo, maximo), "mercado_tensoes")
    else:
        st.info("Nenhuma fase elétrica selecionada.")
    powers = []
    taps = []
    for name, case in cases.items():
        powers.append(case.potencias.assign(Cenário=name))
        taps.append(case.taps.assign(Cenário=name))
    all_powers = pd.concat(powers, ignore_index=True)
    p = all_powers
    p = p[p.node.eq(node) & p.Tempo.between(times[start], times[end])]
    st.caption("Potências totais da barra, somando as portas disponíveis; a seleção de fases acima se aplica às curvas de tensão.")
    for column, kind in zip(st.columns(2), ("Demanda líquida", "Armazenamento")):
        with column:
            data = p[p.tipo.eq(kind)]
            if not data.empty:
                mostrar_figura(figura_potencia_eletrica(data, kind), "mercado_potencia_"+kind)
            else:
                st.caption(f"{kind}: sem séries vinculadas à barra selecionada.")
    st.caption("Convenção TTESO: Load_* é demanda líquida (carga menos fotovoltaico); Port_* é armazenamento, "
               "positivo ao carregar e negativo ao descarregar. Esses nomes não alteram a classe OpenDSS do equipamento.")
    with st.expander("Composição operacional · demanda e armazenamento"):
        scenario = st.selectbox("Cenário da composição", list(cases), key=contexto+"_composicao_cenario")
        scope = st.radio("Abrangência da composição", ["Barra selecionada", "Rede completa"], horizontal=True,
                          key=contexto+"_composicao_escopo")
        source = all_powers if scope == "Rede completa" else all_powers[all_powers.node.eq(node)]
        composition = compor_potencias(source[source.Cenário.eq(scenario)], por_barra=False)
        composition = composition[composition.Tempo.between(times[start], times[end])]
        if not composition.empty:
            mostrar_figura(figura_composicao_eletrica(composition), contexto+"_composicao")
            st.dataframe(composition, hide_index=True, use_container_width=True)
        else:
            st.info("Sem demanda ou armazenamento vinculados para essa composição.")
        st.caption("Séries operacionais do CSV: total = demanda líquida + armazenamento. Componente ausente não é substituído por zero. "
                   "Não é a demanda prevista do planejamento; não separa geração fotovoltaica agregada, perdas ou carga bruta. "
                   "Na rede completa, entram somente elementos vinculados às barras.")
    with st.expander("Reguladores e séries elétricas"):
        data = pd.concat(taps, ignore_index=True)
        data = data[data.Tempo.between(times[start], times[end])]
        if not data.empty:
            mostrar_figura(figura_taps(data), "mercado_taps")
        st.dataframe(selected, hide_index=True, use_container_width=True)
