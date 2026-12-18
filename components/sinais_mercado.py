"""Multiplicador bruto separado da apresentacao do DLMP."""

import streamlit as st

from components.graficos_mercado import LEGENDA_MAPA_LOCACIONAL, figura_multiplicador, mostrar_figura
from utils.mercado_sinais import reconstruir_multiplicador


def render_multiplicador(values, minutos, contexto, periodo=None):
    with st.expander("Multiplicador λ"):
        if "lambda_raw" in values:
            data = values
            st.caption("Multiplicador bruto lido de lambda_raw. Não equivale ao sinal DLMP nem ao preço locacional.")
        else:
            confirmed = st.checkbox("Confirmar a conversão TTESO para reconstruir λ", key=contexto+"_lambda_confirmado")
            a, b = st.columns(2)
            duration = a.number_input("Intervalo usado na exportação (min)", min_value=.001, value=15.,
                                       key=contexto+"_lambda_intervalo")
            coefficient = b.number_input("Coeficiente Ck usado na exportação", min_value=.000001, value=1.,
                                          format="%.6f", key=contexto+"_lambda_ck")
            st.caption("λ = adicional × intervalo em horas / (1000 × Ck). Reconstrução condicionada à fórmula e aos parâmetros "
                       "da exportação TTESO; não usa o DLMP completo. Não é uma receita ou remuneração.")
            if not confirmed:
                return
            try:
                data = reconstruir_multiplicador(values, duration, coefficient)
            except ValueError as error:
                st.warning(str(error))
                return
        st.caption(LEGENDA_MAPA_LOCACIONAL)
        mostrar_figura(figura_multiplicador(data, minutos, periodo=periodo), contexto+"_lambda_mapa")
        columns = [column for column in ("node", "fase", "t", "lambda_raw") if column in data]
        st.dataframe(data[columns], hide_index=True, use_container_width=True)
