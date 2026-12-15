"""Consulta das figuras exportadas; nao as confunde com analises recalculadas."""

import streamlit as st


PLANEJAMENTO = {
    "armazenamento_rede.png", "composicao_no_671.png", "demanda_sem_armazenamento.png",
    "demanda_negociada.png", "tensao_sem_armazenamento.png", "tensao_negociada.png",
    "tensao_dois_horarios.png", "negociacao_no_671.png", "negociacao_no_675.png", "convergencia.png",
}


def render_figuras_mercado(figuras, contexto):
    if not figuras:
        st.info("Nenhuma figura PNG disponível em figuras/ no pacote.")
        return
    names = sorted(figuras)
    selected = st.multiselect("Figuras da execução", names, default=names[:1], key=contexto+"_figuras")
    st.caption(f"{len(names)} figuras exportadas. Imagens originais, sem recálculo ou aplicação dos filtros das outras abas.")
    columns = st.columns(2) if len(selected) > 1 else [st.container()]
    for index, name in enumerate(selected):
        with columns[index % len(columns)]:
            st.image(figuras[name], caption=name, use_container_width=True)
            if name.casefold() in PLANEJAMENTO:
                st.caption("Planejamento ou histórico de negociação exportado. Não é reconstruído a partir dos CSVs operacionais.")
            st.download_button("Baixar figura", data=figuras[name], file_name=name, mime="image/png",
                               key=contexto+"_baixar_"+name)
