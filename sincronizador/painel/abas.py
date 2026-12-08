"""Registro das abas prontas: rótulo → classe (recebe a janela)."""
from sincronizador.painel.aba_conexao import AbaConexao
from sincronizador.painel.aba_historico import AbaHistorico
from sincronizador.painel.aba_sincronizacao import AbaSincronizacao

FABRICAS: dict = {'Sincronização': AbaSincronizacao, 'Histórico': AbaHistorico, 'Conexão': AbaConexao}
