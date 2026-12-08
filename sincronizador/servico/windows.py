"""O núcleo como serviço do Windows (pywin32): nome `MaxSync`, um giro a cada 5 s até pedirem para parar."""
import pywintypes
import win32event
import win32service
import win32serviceutil

from sincronizador.raiz import raiz
from sincronizador.servico.nucleo import Nucleo, log

NOME = 'MaxSync'
INTERVALO_MS = 5000


def rodar(pasta, parar, uma_vez: bool = False) -> None:
    """Laço do serviço: `parar` é um evento do Windows; `uma_vez` dá um giro só (conferência e testes)."""
    nucleo = Nucleo(pasta)
    log.info('Serviço iniciado em %s.', pasta)
    try:
        while True:
            nucleo.passo(esperar=uma_vez)
            if uma_vez or win32event.WaitForSingleObject(parar, INTERVALO_MS) == win32event.WAIT_OBJECT_0:
                break
    finally:
        nucleo.fechar()
        log.info('Serviço parado.')


class ServicoMaxSync(win32serviceutil.ServiceFramework):
    _svc_name_ = NOME
    _svc_display_name_ = 'MaxSync'
    _svc_description_ = 'Sincroniza cadastros entre o sistema de origem e o destino.'

    def __init__(self, args):
        super().__init__(args)
        self._parar = win32event.CreateEvent(None, 0, 0, None)

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        win32event.SetEvent(self._parar)

    def SvcDoRun(self):
        rodar(raiz(), self._parar)


def estado_servico() -> str:
    """`não instalado`, `parado` ou `rodando`."""
    try:
        situacao = win32serviceutil.QueryServiceStatus(NOME)[1]
    except pywintypes.error:
        return 'não instalado'
    return 'rodando' if situacao == win32service.SERVICE_RUNNING else 'parado'


def iniciar() -> None:
    win32serviceutil.StartService(NOME)


def parar() -> None:
    win32serviceutil.StopService(NOME)
