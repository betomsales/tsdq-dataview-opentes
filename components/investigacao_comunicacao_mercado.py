"""Uma análise de comunicação por vez, com escopo e amostras explícitos."""

import streamlit as st

from components.analises_comunicacao_mercado import (
    figura_ciclos, figura_desfechos_ciclo, figura_distribuicao, figura_pares_radio, figura_volume,
)
from components.dados_comunicacao_mercado import render_tabela_sob_demanda
from components.graficos_comunicacao import (
    _format, configurar_hover_comunicacao, criar_detalhe, criar_entrega, criar_jitter, criar_latencia, criar_mapa,
    criar_payload, render_figura,
)
from components.paleta_mercado import aplicar_cores_comunicacao, cor_tecnologia, cores_categorias
from utils.analises_comunicacao_mercado import preparar_pares_radio, resumo_ciclos_rastreio
from utils.comunicacao import tabela_comparativa
from utils.mercado_comunicacao import ler_tabela_comunicacao


@st.cache_data(show_spinner=False, max_entries=4)
def carregar_adicional(content):
    return ler_tabela_comunicacao(content)


def _mostrar_figura(fig, key):
    render_figura(configurar_hover_comunicacao(fig).update_layout(separators=",."), key)


def _periodo_texto(interval):
    if interval is None:
        return "período não identificado"
    start, end = (_format(value, decimals=0 if float(value).is_integer() else 3) for value in interval)
    return f"tempo de agregação: {start} a {end} s" if start != end else f"tempo de agregação: {start} s"


def _filtros(data, reference, minutes, prefix, advanced):
    messages = data.mensagens
    stages = sorted(messages.Etapa.unique())
    times = sorted(data.temporal.Tempo.unique())
    a, b = st.columns(2)
    interval = (times[0], times[-1]) if reference != "Não informada" and times else None
    with a:
        if reference != "Não informada" and len(times) > 1:
            interval = st.select_slider("Período da comunicação (s)", times, value=(times[0], times[-1]),
                                        key=prefix+f"periodo_{reference}_{minutes}")
        elif reference == "Não informada":
            st.caption("Sem recorte temporal. Declare a unidade de Tempo em Filtros adicionais.")
    with b:
        selected_stages = st.multiselect("Etapas declaradas", stages, default=stages, key=prefix+"etapas")
    with advanced:
        receivers = sorted(data.temporal.NodeId.unique())
        all_nodes = st.toggle("Todos os nós receptores da comunicação", value=True, key=prefix+"todos")
        nodes = receivers if all_nodes else st.multiselect("Nós receptores da comunicação", receivers, key=prefix+"nos")
        technologies = sorted(messages.Tecnologia.unique())
        chosen = st.multiselect("Tecnologias da comunicação", technologies, default=technologies, key=prefix+"tecnologias")
        cycles = sorted(messages.Ciclo.unique())
        selected_cycles = st.multiselect("Ciclos declarados", cycles, default=cycles, key=prefix+"ciclos")
    keep = (messages.NodeId.isin(nodes) & messages.Tecnologia.isin(chosen)
            & messages.Etapa.isin(selected_stages) & messages.Ciclo.isin(selected_cycles))
    if interval is not None:
        keep &= messages.Tempo.between(*interval)
    return messages[keep], nodes, interval


def _agrupamento(data, prefix, extra=False):
    groups = {"Nó receptor": "NodeId", "Remetente": "Agente"}
    if data.metadados.links:
        groups["Tecnologia do enlace / último salto estimado"] = "Tecnologia"
    if data.metadados.posicoes:
        groups["Camada declarada"] = "Camada"
    if extra:
        groups.update({"Etapa": "Etapa", "Ciclo": "Ciclo"})
    label = st.selectbox("Comparar comunicação por", list(groups), key=prefix+("grupo_tabela" if extra else "grupo"))
    return label, groups[label]


def render_investigacao_comunicacao(files, data, reference, minutes, prefix, advanced):
    st.subheader("Investigar a comunicação")
    has_clock = reference != "Não informada"
    choices = {}
    if data is not None:
        choices.update({
            "temporal": "Latência ao longo da execução",
            "distribuicao": "Distribuição e frequência acumulada",
            "jitter": "Jitter por grupo",
            "payload": "Tamanho das mensagens por grupo",
            "volume": "Volume de mensagens no tempo",
            "ciclos": "Latência por ciclo",
            "amostras": "Latência por mensagem",
            "comparativo": "Comparativo entre grupos",
            "mensagens": "Mensagens do recorte",
            "entrega": "Entrega e descarte · execução completa",
        })
        if data.metadados.posicoes:
            choices["mapa"] = "Mapa da comunicação"
    if "tscc_links.csv" in files:
        choices["radio"] = "Pares de rádio · PER e distância"
    if "msg_trace.csv" in files:
        choices["rastreio"] = "Entrega e descarte por ciclo · rastreio completo"
    if not choices:
        st.info("Nenhuma análise disponível com os arquivos carregados.")
        return
    default = 1 if data is not None and not has_clock else 0
    view = st.selectbox("Análise de comunicação", list(choices), index=default, format_func=choices.get,
                        key=prefix+"analise")
    if view in {"radio", "rastreio", "entrega"}:
        # As análises globais e de rádio não usam o recorte das mensagens.
        # Mantenha esses filtros para quando o usuário voltar à investigação.
        filter_keys = ("periodo_", "etapas", "todos", "nos", "tecnologias", "ciclos")
        for key in list(st.session_state):
            if key.startswith(prefix) and key[len(prefix):].startswith(filter_keys):
                st.session_state[key] = st.session_state[key]
    if view in {"radio", "rastreio"}:
        _render_adicional(view, files, prefix)
        return
    if view == "entrega":
        st.caption("Execução completa, a partir dos contadores acumulados. Verde: entregues · "
                   "vermelho: descartados · cinza: sem desfecho registrado. Não usa os filtros de mensagens.")
        _mostrar_figura(aplicar_cores_comunicacao(criar_entrega(data.indicadores), {}, entrega=True), prefix+"entrega")
        return

    filtered, nodes, interval = _filtros(data, reference, minutes, prefix, advanced)
    st.caption(f"{_format(len(filtered), decimals=0)} mensagens recebidas no recorte · {_periodo_texto(interval)}. "
               "Os indicadores da visão geral continuam referentes à execução completa.")
    if view in {"temporal", "volume", "ciclos", "amostras"} and not has_clock:
        st.info("Selecione a unidade de Tempo para habilitar esta análise temporal.")
        return
    if filtered.empty and view != "mapa":
        st.info("Nenhuma mensagem recebida no recorte selecionado.")
        return
    if view == "comparativo":
        label, group = _agrupamento(data, prefix, extra=True)
        st.caption("Compara as mensagens recebidas, sem calcular taxa de entrega por grupo. "
                   "A coluna de amostras indica a base válida para a latência.")
        if group == "Tecnologia":
            st.caption("A categoria usa o enlace direto declarado ou a tecnologia estimada do último salto, não uma rota medida.")
        st.dataframe(tabela_comparativa(filtered, group).rename(columns={group: label}),
                     hide_index=True, use_container_width=True)
        return
    if view == "mensagens":
        st.caption("Registros derivados das mensagens recebidas; o arquivo original está em Dados e metodologia.")
        render_tabela_sob_demanda(filtered if has_clock else filtered.drop(columns="Tempo"),
                                  prefix+"mensagens_", "mensagens_do_recorte.csv")
        return

    column, group = "Latencia", None
    if view == "distribuicao":
        labels = {"Latencia": "Latência", "Jitter": "Jitter", "Tamanho do pacote": "Tamanho da mensagem"}
        column = st.selectbox("Distribuição da comunicação", list(labels), format_func=labels.get,
                              key=prefix+"distribuicao")
        st.caption("As barras contam amostras por faixa. A curva mostra a fração de amostras até cada valor.")
        fig = figura_distribuicao(filtered, column) if filtered[column].notna().any() else None
    elif view == "volume":
        bins = st.number_input("Janelas da distribuição temporal", min_value=1, max_value=96, value=24,
                               key=prefix+"janelas")
        st.caption("Conta mensagens recebidas por janela de agregação e acumula a contagem, sem estimar tráfego perdido.")
        column = None
        fig = figura_volume(filtered, bins)
    elif view == "ciclos":
        st.caption("Ciclo e etapa vêm do conteúdo declarado da mensagem; não são inferidos pelo relógio.")
        if not filtered.Ciclo.ne("Não declarado").any():
            st.info("Nenhum ciclo declarado no recorte.")
            return
        fig = figura_ciclos(filtered)
    elif view == "amostras":
        st.caption("Cada ponto é o atraso de uma mensagem. O eixo de tempo é o da agregação, não o da recepção individual.")
        group = "NodeId"
        fig = criar_detalhe(filtered, column)
    elif view == "mapa":
        st.caption("Linhas: tecnologia de cada enlace declarado. Nós: latência média fim a fim no recorte (ms). "
                   "Cinza significa sem amostra, não atraso zero. A escala de cor não indica conformidade "
                   "e os enlaces desenhados não representam rotas medidas.")
        fig = criar_mapa(filtered, data.metadados, nodes, cor_enlace=cor_tecnologia)
    else:
        _, group = _agrupamento(data, prefix)
        if view == "temporal":
            st.caption("A linha mostra a média de atraso fim a fim; a faixa mostra o mínimo e o máximo em cada instante.")
            fig = criar_latencia(filtered, group)
        elif view == "jitter":
            column = "Jitter"
            st.caption("Compara a variação do atraso entre mensagens consecutivas do mesmo par, sem preencher ausências.")
            fig = criar_jitter(filtered, group)
        else:
            column = "Tamanho do pacote"
            st.caption("Compara o tamanho médio, em bytes, das mensagens recebidas por grupo.")
            fig = criar_payload(filtered, group)
    if column is not None:
        st.caption(f"{_format(filtered[column].count(), decimals=0)} amostras válidas de "
                   f"{_format(len(filtered), decimals=0)} mensagens no recorte.")
    if fig is not None:
        if group == "Tecnologia":
            st.caption("As cores representam a tecnologia, usando o enlace direto declarado ou o último salto estimado.")
        if group is not None:
            aplicar_cores_comunicacao(fig, cores_categorias(data.mensagens, group))
        if view in {"temporal", "amostras"}:
            fig.update_xaxes(title_text="Tempo de agregação (s)")
        _mostrar_figura(fig, prefix+"figura_"+view)
    else:
        st.info("Sem amostras válidas para esta análise.")


def _render_adicional(view, files, prefix):
    name = "tscc_links.csv" if view == "radio" else "msg_trace.csv"
    try:
        table = carregar_adicional(files[name])
        if view == "radio":
            pairs = preparar_pares_radio(table)
            limit = st.number_input("Distância máxima dos pares (m)", min_value=0., value=1000., key=prefix+"distancia")
            adjacent = st.checkbox("Somente pares adjacentes", key=prefix+"adjacentes")
            selected = pairs[pairs.distance_m.le(limit) & (pairs.adjacent.eq(1) if adjacent else True)]
            st.caption("PER é a taxa de erro de pacotes declarada pelo modelo de rádio; não é a taxa de descarte da execução. "
                       "Este recorte não depende dos filtros de mensagens.")
            if selected.empty:
                st.info("Nenhum par de rádio no recorte.")
                return
            _mostrar_figura(figura_pares_radio(selected), prefix+"per")
            render_tabela_sob_demanda(selected, prefix+"pares_", "pares_de_radio.csv")
        else:
            summary = resumo_ciclos_rastreio(table)
            st.caption("Execução completa: dropped=0 é contado como entregue conforme o contrato do rastreio. "
                       "Esses registros não são somados novamente aos indicadores globais.")
            _mostrar_figura(figura_desfechos_ciclo(summary), prefix+"desfechos_ciclo")
            render_tabela_sob_demanda(summary, prefix+"desfechos_", "desfechos_por_ciclo.csv")
    except (ValueError, UnicodeError) as error:
        st.warning(f"{name}: {error}")
