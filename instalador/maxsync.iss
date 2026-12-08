; Instalador do MaxSync. Compilar por `python ferramentas/empacotar.py`, que passa /DVersao e /DDist.
#ifndef Versao
  #define Versao "0.0.0"
#endif
#ifndef Dist
  #define Dist "..\dist"
#endif

[Setup]
AppName=MaxSync
AppVersion={#Versao}
AppPublisher=MaxSync
DefaultDirName=C:\MaxSync
DisableDirPage=yes
DisableProgramGroupPage=yes
DefaultGroupName=MaxSync
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputBaseFilename=MaxSync-{#Versao}-instalador
UninstallDisplayIcon={app}\MaxSync.exe
SetupIconFile=..\build\maxsync.ico
CloseApplications=yes
WizardStyle=modern

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Dirs]
Name: "{app}\perfis"; Flags: uninsneveruninstall
Name: "{app}\logs"; Flags: uninsneveruninstall

[Files]
Source: "{#Dist}\MaxSync\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\MaxSync"; Filename: "{app}\MaxSync.exe"; Parameters: "--abrir"

[Run]
; serviço como SYSTEM (LocalSystem): nenhuma conta nem senha do Windows a informar.
; perfis: só Administradores e SYSTEM (sem herança)
Filename: "{sys}\icacls.exe"; Parameters: """{app}\perfis"" /inheritance:r /grant:r *S-1-5-32-544:(OI)(CI)F *S-1-5-18:(OI)(CI)F"; Flags: runhidden waituntilterminated; StatusMsg: "Protegendo a pasta dos perfis..."
Filename: "{app}\MaxSyncServico.exe"; Parameters: "stop"; Flags: runhidden waituntilterminated skipifdoesntexist
Filename: "{app}\MaxSyncServico.exe"; Parameters: "remove"; Flags: runhidden waituntilterminated skipifdoesntexist
Filename: "{app}\MaxSyncServico.exe"; Parameters: "--startup auto install"; Flags: runhidden waituntilterminated; StatusMsg: "Instalando o serviço MaxSync..."
Filename: "{app}\MaxSyncServico.exe"; Parameters: "start"; Flags: runhidden waituntilterminated; StatusMsg: "Iniciando o serviço MaxSync..."
; o painel roda elevado (perfis só para Administradores) e a pasta Inicializar não abre programa elevado:
; tarefa no logon com o privilégio mais alto
Filename: "{sys}\schtasks.exe"; Parameters: "/create /f /tn ""MaxSync"" /sc onlogon /rl highest /tr ""'{app}\MaxSync.exe'"""; Flags: runhidden waituntilterminated; StatusMsg: "Programando o painel no logon..."
Filename: "{app}\MaxSync.exe"; Description: "Abrir o painel do MaxSync"; Flags: postinstall nowait skipifsilent shellexec; Parameters: "--abrir"

[UninstallRun]
Filename: "{sys}\schtasks.exe"; Parameters: "/delete /f /tn ""MaxSync"""; Flags: runhidden waituntilterminated; RunOnceId: "RemoverTarefa"
Filename: "{app}\MaxSyncServico.exe"; Parameters: "stop"; Flags: runhidden waituntilterminated; RunOnceId: "PararServico"
Filename: "{app}\MaxSyncServico.exe"; Parameters: "remove"; Flags: runhidden waituntilterminated; RunOnceId: "RemoverServico"
