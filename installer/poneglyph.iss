; Compilado por build.bat, que informa a versão: ISCC /DAppVersion=X.Y.Z installer\poneglyph.iss
#ifndef AppVersion
  #error Informe /DAppVersion=X.Y.Z
#endif

[Setup]
; O mesmo AppId das versões 2.x: a instalação atualiza no lugar e preserva a configuração.
AppId={{7F3A92D1-E4B8-4C6F-A1D0-8E5B3C7F9A12}
AppName=Poneglyph Backup
AppVersion={#AppVersion}
AppPublisher=Marcos Otilio
AppPublisherURL=https://github.com/MarcosOtilio/Poneglyph-Backup
DefaultDirName={autopf}\Poneglyph Backup
DefaultGroupName=Poneglyph Backup
DisableProgramGroupPage=yes
DisableDirPage=auto
LicenseFile=..\LICENSE
PrivilegesRequired=admin
MinVersion=6.1sp1
CloseApplications=no
OutputDir=Output
OutputBaseFilename=PoneglyphBackup_Setup
SetupIconFile=..\src\assets\poneglyph-logo.ico
UninstallDisplayIcon={app}\PoneglyphBackup.exe
VersionInfoVersion={#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\PoneglyphBackup\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD-PARTY-NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Poneglyph Backup"; Filename: "{app}\PoneglyphBackup.exe"
Name: "{autodesktop}\Poneglyph Backup"; Filename: "{app}\PoneglyphBackup.exe"; Tasks: desktopicon

[Run]
; Na atualização automática (silenciosa) quem reabre o app é o próprio atualizador.
Filename: "{app}\PoneglyphBackup.exe"; Description: "{cm:LaunchProgram,Poneglyph Backup}"; Flags: postinstall nowait skipifsilent shellexec

[UninstallRun]
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /TN PoneglyphBackupAutoStart /F"; Flags: runhidden; RunOnceId: "AutoStartTask"

[UninstallDelete]
; Configuração, histórico, cópias de segurança e backups ficam: só o que o app recria é apagado.
Type: filesandordirs; Name: "{app}\updates"
Type: filesandordirs; Name: "{app}\work\tmp"
Type: files; Name: "{userstartup}\PoneglyphBackup.lnk"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "PoneglyphBackup"; ValueType: none; Flags: uninsdeletevalue dontcreatekey

[Code]
const
  AppMutexes = 'Local\PoneglyphBackupUniqueInstanceMutex,Global\PoneglyphBackupUniqueInstanceMutex';

{ O app segura estes nomes enquanto está aberto. Trocar os arquivos com um backup em andamento o perderia. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Waited: Integer;
begin
  Result := '';
  Waited := 0;
  while CheckForMutexes(AppMutexes) do
  begin
    if WizardSilent then
    begin
      if Waited >= 60 then
      begin
        Result := 'O Poneglyph Backup continua aberto.';
        Exit;
      end;
      Sleep(1000);
      Waited := Waited + 1;
    end
    else if MsgBox('O Poneglyph Backup está aberto. Clique com o botão direito no ícone ao lado do relógio, ' +
      'escolha Sair e depois clique em Repetir.', mbError, MB_RETRYCANCEL) = IDCANCEL then
    begin
      Result := 'Feche o Poneglyph Backup e execute o instalador de novo.';
      Exit;
    end;
  end;
end;

function InitializeUninstall(): Boolean;
begin
  Result := True;
  while Result and CheckForMutexes(AppMutexes) do
    Result := MsgBox('O Poneglyph Backup está aberto. Escolha Sair no ícone ao lado do relógio e clique em Repetir.',
      mbError, MB_RETRYCANCEL) = IDRETRY;
end;
