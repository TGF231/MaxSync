# PyInstaller: dois executáveis numa pasta só (dist/MaxSync), dividindo o Python e as bibliotecas.
# Rodar por `python ferramentas/empacotar.py`, que gera a chave do build antes e junta os presets depois.
from pathlib import Path

PROJETO = Path(SPECPATH).parent
ICONE = str(PROJETO / 'build' / 'maxsync.ico')   # gerado por empacotar.py
FONTES = str(PROJETO / 'sincronizador' / 'painel' / 'megui' / 'fontes')
# regras.py dos presets é carregado do disco e importa estes módulos por conta própria
OCULTOS = ['sincronizador._chave_build', 'sincronizador.motor.ciclo', 'sincronizador.motor.contexto',
           'sincronizador.motor.valores', 'uuid', 'unicodedata', 'decimal', 'win32timezone']

painel = Analysis([str(PROJETO / 'sincronizador' / 'painel' / '__main__.py')], pathex=[str(PROJETO)],
                  datas=[(FONTES, 'sincronizador/painel/megui/fontes')], hiddenimports=OCULTOS)
servico = Analysis([str(PROJETO / 'sincronizador' / 'servico' / '__main__.py')], pathex=[str(PROJETO)],
                   hiddenimports=OCULTOS, excludes=['PySide6'])

# o painel lê C:\MaxSync\perfis, que só Administradores e SYSTEM abrem: roda elevado
exe_painel = EXE(PYZ(painel.pure), painel.scripts, [], exclude_binaries=True, name='MaxSync', console=False,
                 uac_admin=True, icon=ICONE)
exe_servico = EXE(PYZ(servico.pure), servico.scripts, [], exclude_binaries=True, name='MaxSyncServico',
                  console=True, icon=ICONE)

COLLECT(exe_painel, painel.binaries, painel.datas, exe_servico, servico.binaries, servico.datas, name='MaxSync')
