"""Proteção de senha com DPAPI (escopo do usuário atual do Windows)."""
import base64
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


def _aplicar(funcao, dados: bytes) -> bytes:
    entrada = _Blob(len(dados), ctypes.cast(ctypes.create_string_buffer(dados, len(dados)),
                                            ctypes.POINTER(ctypes.c_char)))
    saida = _Blob()
    ok = funcao(ctypes.byref(entrada), None, None, None, None, _UI_FORBIDDEN,
                ctypes.byref(saida))
    if not ok:
        raise OSError(ctypes.get_last_error(), 'falha na proteção DPAPI')
    try:
        return ctypes.string_at(saida.pbData, saida.cbData)
    finally:
        _kernel32.LocalFree(ctypes.cast(saida.pbData, wintypes.HLOCAL))


def proteger(texto: str) -> str:
    return base64.b64encode(_aplicar(_crypt32.CryptProtectData, texto.encode('utf-8'))).decode('ascii')


class SenhaIlegivel(RuntimeError):
    """A senha protegida do perfil não abre com o usuário atual do Windows."""


def revelar(protegido: str) -> str:
    try:
        bruto = base64.b64decode(protegido.encode('ascii'))
        return _aplicar(_crypt32.CryptUnprotectData, bruto).decode('utf-8')
    except (OSError, ValueError) as exc:
        raise SenhaIlegivel('Não foi possível abrir a senha guardada no perfil: o perfil foi criado por outro usuário '
                            'do Windows; recrie com perfil criar.') from exc
