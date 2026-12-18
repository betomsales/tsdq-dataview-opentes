"""Resumo interpretável e acesso sob demanda aos dados da comunicação."""

from io import BytesIO

import pandas as pd
import streamlit as st

from components.graficos_comunicacao import _format, _format_duration, render_cards_comunicacao


LIMITE_PREVIA = 25
FONTES = {
    "results_comunicacao.csv": "Contadores acumulados e telemetria das mensagens recebidas.",
    "msg_trace.csv": "Rastreio por mensagem. wall_time é o relógio do computador, não o da simulação.",
    "tscc_links.csv": "Pares de rádio avaliados. Somente os pares adjacentes são declarados ativos.",
    "config.json": "Configuração e cadastro declarados pelo exportador.",
    "links.json": "Enlaces e tecnologias declarados; não comprova a rota de cada mensagem.",
    "posicoes.json": "Coordenadas declaradas para o mapa de comunicação.",
}


def render_resumo_comunicacao(data):
    kpis = data.indicadores
    st.subheader("Resultado da execução completa")
    if pd.notna(kpis["pdr"]):
        counts = {field: _format(kpis[field], decimals=0) for field in
                  ("pacotes_enviados", "pacotes_recebidos", "pacotes_dropados", "pacotes_em_transito")}
        st.markdown(
            f"Das **{counts['pacotes_enviados']}** mensagens enviadas, "
            f"**{counts['pacotes_recebidos']}** foram entregues e **{counts['pacotes_dropados']}** foram descartadas."
        )
        if kpis["pacotes_em_transito"] > 0:
            st.caption(f"{counts['pacotes_em_transito']} sem desfecho registrado nos contadores.")
    else:
        st.warning("Taxa de entrega indisponível: os contadores não permitem calcular um percentual global válido. "
                   "Os contadores disponíveis e o diagnóstico estão em Dados e metodologia.")
    a, b, c = st.columns(3)
    a.metric("Taxa de entrega (PDR)", _format(kpis["pdr"], "%", decimals=2))
    a.caption("Mensagens recebidas ÷ enviadas, nos contadores da execução.")
    b.metric("Latência P95", _format_duration(kpis["latencia_p95"], "ms"))
    b.caption("Cerca de 95% das amostras válidas de atraso fim a fim ficaram até esse valor.")
    c.metric("Jitter médio", _format_duration(kpis["jitter_medio"], "µs"))
    c.caption("Variação média de atraso entre mensagens consecutivas do mesmo par, quando registrada.")
    latency_count = data.mensagens.Latencia.count()
    jitter_count = data.mensagens.Jitter.count()
    st.caption(f"Base: {_format(kpis['agentes'], decimals=0)} nós com registros · "
               f"{_format(kpis['mensagens'], decimals=0)} mensagens recebidas com registro individual · "
               f"{_format(latency_count, decimals=0)} amostras de latência e "
               f"{_format(jitter_count, decimals=0)} de jitter. Ausência de medição não é zero.")
    st.caption("Resultados da rede simulada. Sem um limite de referência, a tela não classifica "
               "o desempenho como bom ou ruim. Os filtros da investigação não alteram estes indicadores.")
    if data.avisos:
        st.caption(f"{len(data.avisos)} aviso(s) disponível(is) em Dados e metodologia.")


def render_tabela_sob_demanda(table, prefix, nome):
    if st.checkbox("Exibir prévia da tabela", key=prefix+"previa"):
        st.dataframe(table.head(LIMITE_PREVIA), hide_index=True, use_container_width=True)
        st.caption(f"Prévia de até {LIMITE_PREVIA} linhas. O CSV derivado mantém todo o recorte.")
        st.download_button("Baixar tabela derivada (CSV)", table.to_csv(index=False).encode("utf-8"),
                           file_name=nome, mime="text/csv", key=prefix+"baixar")


def render_dados_comunicacao(files, data, warnings, prefix):
    st.subheader("Dados e metodologia")
    st.markdown(
        "- **Entrega e descarte:** calculados sobre os contadores acumulados da execução "
        "(máximo por nó, somado entre nós), não sobre a lista filtrada de mensagens recebidas.\n"
        "- **Latência e jitter:** estatísticas de amostras válidas em segundos na origem; "
        "gráficos e tabelas usam latência em ms, jitter em µs e tamanho em bytes. "
        "Os cartões podem exibir ms, µs ou s para facilitar a leitura.\n"
        "- **Tempo, etapa e ciclo:** Tempo indica agregação, não o instante individual de recepção. "
        "Etapa e ciclo vêm da mensagem; Tempo zero não permite inferir a etapa.\n"
        "- **Rede:** não há vínculo criptográfico com os cenários elétricos. "
        "Tecnologia estimada pelo último salto não é uma rota medida. PER do rádio não é descarte global."
    )
    if warnings:
        st.markdown("**Avisos sobre os dados**")
        for warning in dict.fromkeys(warnings):
            st.warning(warning)
    if not files:
        return
    options = list(sorted(files))
    if data is not None:
        options += ["Indicadores detalhados", "Contadores por nó (derivado)"]
    name = st.selectbox("Fonte ou detalhamento", options, key=prefix+"fonte")
    if name == "Indicadores detalhados":
        render_cards_comunicacao(data.indicadores)
        return
    if name == "Contadores por nó (derivado)":
        counters = data.temporal.groupby(["Origem", "NodeId"], as_index=False)[
            ["packets_sent", "packets_received", "packets_dropped", "packets_forwarded"]
        ].max()
        render_tabela_sob_demanda(counters, prefix+"contadores_", "contadores_por_no.csv")
        return
    st.caption(FONTES[name])
    binary = files[name]
    is_csv = name.endswith(".csv")
    st.download_button("Baixar arquivo original", binary, file_name=name,
                       mime="text/csv" if is_csv else "application/json", key=prefix+"original")
    if not st.checkbox("Exibir prévia do arquivo", key=f"{prefix}previa_{name}"):
        return
    try:
        if is_csv:
            preview = pd.read_csv(BytesIO(binary), nrows=LIMITE_PREVIA, dtype=str, keep_default_na=False, encoding="utf-8-sig")
            st.dataframe(preview, hide_index=True, use_container_width=True)
            st.caption(f"Até {LIMITE_PREVIA} registros; baixe o original para consultar o arquivo completo.")
        else:
            st.code(binary.decode("utf-8-sig")[:8000], language="json")
            st.caption("Até 8.000 caracteres; o download preserva o conteúdo original.")
    except (ValueError, UnicodeError) as error:
        st.warning(f"Não foi possível gerar a prévia. O original continua disponível: {error}")
