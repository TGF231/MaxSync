"""python -m sincronizador.servico install|start|stop|remove|debug [--uma-vez]  (MaxSyncServico.exe no instalador)."""
import sys

import servicemanager
import win32event
import win32security
import win32serviceutil

from sincronizador.raiz import raiz
from sincronizador.servico.windows import ServicoMaxSync, rodar


def conceder_logon_de_servico(conta: str) -> None:
    """A conta escolhida no instalador precisa do direito "Fazer logon como serviço" (o services.msc dá sozinho;
    a instalação por linha de comando, não)."""
    sid = win32security.LookupAccountName(None, conta.removeprefix('.\\'))[0]
    politica = win32security.LsaOpenPolicy(None, win32security.POLICY_ALL_ACCESS)
    try:
        win32security.LsaAddAccountRights(politica, sid, ['SeServiceLogonRight'])
    finally:
        win32security.LsaClose(politica)


def main(argv: list[str]) -> None:
    if argv[1:2] == ['debug']:  # no console, sem registrar: Ctrl+C para
        rodar(raiz(), win32event.CreateEvent(None, 0, 0, None), uma_vez='--uma-vez' in argv)
    elif len(argv) == 1 and getattr(sys, 'frozen', False):  # executável chamado pelo gerenciador de serviços
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(ServicoMaxSync)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        if 'install' in argv and '--username' in argv:
            conceder_logon_de_servico(argv[argv.index('--username') + 1])
        win32serviceutil.HandleCommandLine(ServicoMaxSync, argv=argv)


if __name__ == '__main__':
    main(sys.argv)
