"""Proteção da senha do banco com DPAPI no escopo da máquina, com a chave do build do instalador como entropia.

Gravada como `m1:<base64>`: abre em qualquer conta desta máquina (o serviço e o painel), mas só com o MaxSync do
mesmo instalador. O formato antigo (sem prefixo, escopo do usuário, da linha de comando) ainda abre, para o perfil
ser convertido ao salvar de novo."""
import base64
import logging
import ctypes
from ctypes import wintypes


class _Blob(ctypes.Structure):
    _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]


_crypt32 = ctypes.WinDLL('crypt32', use_last_error=True)
_kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
_crypt32.CryptProtectData.argtypes = [
    ctypes.POINTER(_Blob), wintypes.LPCWSTR, ctypes.POINTER(_Blob), wintypes.LPVOID,
    wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(_Blob)]
_crypt32.CryptUnprotectData.argtypes = [
    ctypes.POINTER(_Blob), ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(_Blob),
    wintypes.LPVOID, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(_Blob)]
_kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
_kernel32.LocalFree.restype = wintypes.HLOCAL

_UI_FORBIDDEN = 0x1
_LOCAL_MACHINE = 0x4
_PREFIXO = 'm1:'

try:
    from sincronizador._chave_build import CHAVE as CHAVE_BUILD
except ImportError:  # desenvolvimento: sem instalador gerado
    CHAVE_BUILD = b'maxsync-desenvolvimento'
    logging.getLogger(__name__).warning('MaxSync sem chave de build: usando a chave de desenvolvimento.')


def _blob(dados: bytes) -> _Blob:
    return _Blob(len(dados), ctypes.cast(ctypes.create_string_buffer(dados, len(dados)),
                                         ctypes.POINTER(ctypes.c_char)))


def _aplicar(funcao, dados: bytes, entropia: bytes | None = None, flags: int = _UI_FORBIDDEN) -> bytes:
    entrada = _blob(dados)
    extra = ctypes.byref(_blob(entropia)) if entropia else None
    saida = _Blob()
    ok = funcao(ctypes.byref(entrada), None, extra, None, None, flags, ctypes.byref(saida))
    if not ok:
        raise OSError(ctypes.get_last_error(), 'falha na proteção DPAPI')
    try:
        return ctypes.string_at(saida.pbData, saida.cbData)
    finally:
        _kernel32.LocalFree(ctypes.cast(saida.pbData, wintypes.HLOCAL))


def proteger(texto: str) -> str:
    bruto = _aplicar(_crypt32.CryptProtectData, texto.encode('utf-8'), CHAVE_BUILD, _UI_FORBIDDEN | _LOCAL_MACHINE)
    return _PREFIXO + base64.b64encode(bruto).decode('ascii')


def antiga(protegido: str) -> bool:
    """Senha no formato da linha de comando (escopo do usuário): o painel a regrava com `proteger`."""
    return not protegido.startswith(_PREFIXO)


class SenhaIlegivel(RuntimeError):
    """A senha protegida do perfil não abre nesta máquina, com este instalador ou (formato antigo) com este usuário."""


def revelar(protegido: str) -> str:
    try:
        if antiga(protegido):
            bruto = base64.b64decode(protegido.encode('ascii'))
            return _aplicar(_crypt32.CryptUnprotectData, bruto).decode('utf-8')
        bruto = base64.b64decode(protegido[len(_PREFIXO):].encode('ascii'))
        return _aplicar(_crypt32.CryptUnprotectData, bruto, CHAVE_BUILD).decode('utf-8')
    except (OSError, ValueError) as exc:
        raise SenhaIlegivel('Não foi possível abrir a senha guardada no perfil: ela foi gravada noutra máquina, por '
                            'outro instalador do MaxSync ou por outro usuário do Windows; informe a senha de novo '
                            'na aba Conexão do painel ou recrie com perfil criar.') from exc
