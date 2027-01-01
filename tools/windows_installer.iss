; The Windows installer (beta, untested), compiled by windows_installer.py with Inno Setup. For one user, without administrator rights.
; It replaces the program only: the data lies in AppData\Local\foliowarden, the key in the Credential Manager, and both always stay.

#define Label AppName + " (Beta, untested)"

[Setup]
AppId={{25B8DAE0-DE0C-4330-AAC4-8B7924B18823}
AppName={#Label}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion} (Beta, untested)
AppPublisher={#AppName}
AppPublisherURL=https://github.com/migl06/foliowarden
AppSupportURL=https://github.com/migl06/foliowarden/issues
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#Label} Setup
OutputBaseFilename={#AppName}-{#AppVersion}-windows-x64-beta-untested-setup
DefaultDirName={localappdata}\Programs\{#AppName}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
DisableWelcomePage=no
DisableProgramGroupPage=yes
ShowLanguageDialog=auto
WizardStyle=modern
SetupIconFile={#Payload}\backend\app.ico
UninstallDisplayIcon={app}\backend\app.ico
UninstallDisplayName={#Label}
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=no
SetupLogging=yes
#ifdef Quick
Compression=none
#else
Compression=lzma2/max
SolidCompression=yes
#endif

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Messages]
BeveledLabel=Beta, untested
en.WelcomeLabel2=Beta, untested: nobody has tried this installer on a real PC yet, and it is not signed. Expect errors, and keep your recovery code outside this computer.%n%nThis installs [name/ver] for you only, without administrator rights. Python and Node are not needed.%n%nAn update replaces the program and keeps your data.
de.WelcomeLabel2=Beta, ungetestet: Diesen Installer hat noch niemand auf einem echten PC ausprobiert, und er ist nicht signiert. Rechne mit Fehlern und bewahre deinen Wiederherstellungscode außerhalb dieses Computers auf.%n%nInstalliert wird [name/ver], nur für dich und ohne Administratorrechte. Python und Node sind nicht nötig.%n%nEin Update ersetzt das Programm und behält deine Daten.
es.WelcomeLabel2=Beta, sin probar: nadie ha probado todavía este instalador en un PC real y no está firmado. Puede haber errores; guarde su código de recuperación fuera de este ordenador.%n%nSe instalará [name/ver] solo para usted, sin derechos de administrador. No se necesitan Python ni Node.%n%nUna actualización sustituye el programa y conserva sus datos.
fr.WelcomeLabel2=Bêta, non testé : personne n’a encore essayé cet installateur sur un vrai PC, et il n’est pas signé. Attendez-vous à des erreurs et gardez votre code de récupération en dehors de cet ordinateur.%n%n[name/ver] sera installé pour vous seul, sans droits d’administrateur. Python et Node ne sont pas nécessaires.%n%nUne mise à jour remplace le programme et conserve vos données.
en.ConfirmUninstall=Remove %1? Your data in AppData\Local\foliowarden and its key in the Windows Credential Manager stay.
de.ConfirmUninstall=%1 entfernen? Deine Daten in AppData\Local\foliowarden und ihr Schlüssel in der Windows-Anmeldeinformationsverwaltung bleiben.
es.ConfirmUninstall=¿Eliminar %1? Sus datos en AppData\Local\foliowarden y su clave en el Administrador de credenciales de Windows se conservan.
fr.ConfirmUninstall=Supprimer %1 ? Vos données dans AppData\Local\foliowarden et leur clé dans le Gestionnaire d’identification de Windows sont conservées.

[CustomMessages]
en.PluginBrowser=Download the browser that broker plugins need (several hundred MB)
de.PluginBrowser=Den Browser laden, den Broker-Plugins brauchen (mehrere hundert MB)
es.PluginBrowser=Descargar el navegador que necesitan los plugins de bróker (varios cientos de MB)
fr.PluginBrowser=Télécharger le navigateur nécessaire aux plugins de courtier (plusieurs centaines de Mo)
en.PluginBrowserRuns=Downloading the browser for broker plugins …
de.PluginBrowserRuns=Der Browser für Broker-Plugins wird geladen …
es.PluginBrowserRuns=Descargando el navegador para los plugins de bróker …
fr.PluginBrowserRuns=Téléchargement du navigateur pour les plugins de courtier …
en.OtherFolder=This folder holds something else. Choose an empty or a new folder:
de.OtherFolder=In diesem Ordner liegt etwas anderes. Wähle einen leeren oder neuen Ordner:
es.OtherFolder=Esta carpeta contiene otra cosa. Elija una carpeta vacía o nueva:
fr.OtherFolder=Ce dossier contient autre chose. Choisissez un dossier vide ou nouveau :
en.StillRuns=The app did not stop. Close its windows, wait a minute and try again.
de.StillRuns=Die App wurde nicht beendet. Schließe ihre Fenster, warte eine Minute und versuche es noch einmal.
es.StillRuns=La aplicación no se ha detenido. Cierre sus ventanas, espere un minuto e inténtelo de nuevo.
fr.StillRuns=L’application ne s’est pas arrêtée. Fermez ses fenêtres, attendez une minute et réessayez.

[Tasks]
Name: "pluginbrowser"; Description: "{cm:PluginBrowser}"; Flags: unchecked

[InstallDelete]
; what an older version brought and the new one does not must not stay behind
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\frontend"
Type: filesandordirs; Name: "{app}\tax-profiles"
Type: filesandordirs; Name: "{app}\third_party"

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\{#Label}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\backend\windows.py"" open"; WorkingDir: "{app}"; IconFilename: "{app}\backend\app.ico"

[Registry]
; name and icon of the notifications, as register_app in backend\system.py
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\foliowarden"; ValueType: string; ValueName: "DisplayName"; ValueData: "{#AppName}"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\foliowarden"; ValueType: string; ValueName: "IconUri"; ValueData: "{app}\fastlane\metadata\android\en-US\images\icon.png"

[Run]
Filename: "{app}\python\python.exe"; Parameters: "-m playwright install chromium"; StatusMsg: "{cm:PluginBrowserRuns}"; Tasks: pluginbrowser; Flags: runhidden
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\backend\windows.py"" open"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; what Python wrote there; never the whole folder, somebody may have put a file of their own into it
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\python"

[Code]
function OwnPython: String;
begin
  Result := ExpandConstant('{app}\python\python.exe');
end;

function IsEmpty(Folder: String): Boolean;
var
  Found: TFindRec;
begin
  Result := True;
  if FindFirst(AddBackslash(Folder) + '*', Found) then
  try
    repeat
      if (Found.Name <> '.') and (Found.Name <> '..') then
        Result := False;
    until not Result or not FindNext(Found);
  finally
    FindClose(Found);
  end;
end;

{ Ends the server of this copy in order. Windows can neither replace nor delete a program that runs. }
function Stopped: Boolean;
var
  Code: Integer;
  Script: String;
begin
  Result := True;
  Script := ExpandConstant('{app}\backend\windows.py');
  if FileExists(OwnPython) and FileExists(Script) then
  begin
    if not Exec(OwnPython, '"' + Script + '" stop', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) then
      Log('stop could not be started: ' + SysErrorMessage(Code))
    else begin
      Log('stop ended with ' + IntToStr(Code));
      Result := Code = 0;
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not FileExists(OwnPython) and not IsEmpty(ExpandConstant('{app}')) then
    Result := CustomMessage('OtherFolder') + #13#10 + ExpandConstant('{app}')
  else if not Stopped then
    Result := CustomMessage('StillRuns');
end;

function InitializeUninstall: Boolean;
begin
  Result := Stopped;
  if not Result then
    SuppressibleMsgBox(CustomMessage('StillRuns'), mbError, MB_OK, IDOK);
end;
