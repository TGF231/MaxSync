"""python -m sincronizador.servico install|start|stop|remove|debug [--uma-vez]  (MaxSyncServico.exe no instalador)."""
import sys

import servicemanager
import win32event
import win32serviceutil

from sincronizador.raiz import raiz
from sincronizador.servico.windows import ServicoMaxSync, rodar


def main(argv: list[str]) -> None:
    if argv[1:2] == ['debug']:  # no console, sem registrar: Ctrl+C para
        rodar(raiz(), win32event.CreateEvent(None, 0, 0, None), uma_vez='--uma-vez' in argv)
    elif len(argv) == 1 and getattr(sys, 'frozen', False):  # executável chamado pelo gerenciador de serviços
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(ServicoMaxSync)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        win32serviceutil.HandleCommandLine(ServicoMaxSync, argv=argv)


if __name__ == '__main__':
    main(sys.argv)
