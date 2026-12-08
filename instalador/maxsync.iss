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
Name: "{commonstartup}\MaxSync"; Filename: "{app}\MaxSync.exe"

[Run]
; perfis: só Administradores e SYSTEM (sem herança)
Filename: "{sys}\icacls.exe"; Parameters: """{app}\perfis"" /inheritance:r /grant:r *S-1-5-32-544:(OI)(CI)F *S-1-5-18:(OI)(CI)F"; Flags: runhidden waituntilterminated; StatusMsg: "Protegendo a pasta dos perfis..."
Filename: "{app}\MaxSyncServico.exe"; Parameters: "stop"; Flags: runhidden waituntilterminated skipifdoesntexist
Filename: "{app}\MaxSyncServico.exe"; Parameters: "remove"; Flags: runhidden waituntilterminated skipifdoesntexist
Filename: "{app}\MaxSyncServico.exe"; Parameters: "{code:ParametrosServico}"; Flags: runhidden waituntilterminated; StatusMsg: "Instalando o serviço MaxSync..."
Filename: "{app}\MaxSyncServico.exe"; Parameters: "start"; Flags: runhidden waituntilterminated; StatusMsg: "Iniciando o serviço MaxSync..."
Filename: "{app}\MaxSync.exe"; Description: "Abrir o painel do MaxSync"; Flags: postinstall nowait skipifsilent; Parameters: "--abrir"

[UninstallRun]
Filename: "{app}\MaxSyncServico.exe"; Parameters: "stop"; Flags: runhidden waituntilterminated; RunOnceId: "PararServico"
Filename: "{app}\MaxSyncServico.exe"; Parameters: "remove"; Flags: runhidden waituntilterminated; RunOnceId: "RemoverServico"

[Code]
var
  PaginaConta: TInputQueryWizardPage;

procedure InitializeWizard;
begin
  PaginaConta := CreateInputQueryPage(wpSelectTasks, 'Conta do serviço',
    'O serviço MaxSync roda com esta conta, mesmo sem ninguém logado.',
    'Informe uma conta administradora desta máquina e a senha dela.');
  PaginaConta.Add('Conta:', False);
  PaginaConta.Add('Senha:', True);
  PaginaConta.Values[0] := GetUserNameString;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = PaginaConta.ID) and ((Trim(PaginaConta.Values[0]) = '') or (PaginaConta.Values[1] = '')) then
  begin
    MsgBox('Informe a conta e a senha do serviço.', mbError, MB_OK);
    Result := False;
  end;
end;

function Conta: String;
begin
  Result := Trim(PaginaConta.Values[0]);
  if Pos('\', Result) = 0 then
    Result := '.\' + Result;
end;

function ParametrosServico(Param: String): String;
begin
  Result := '--startup auto --username "' + Conta + '" --password "' + PaginaConta.Values[1] + '" install';
end;
