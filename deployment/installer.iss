#ifndef Payload
  #error Payload must point to the extracted staging bundle
#endif
#ifndef UpgradeArchive
  #error UpgradeArchive must point to the verified staging ZIP
#endif
#ifndef ReleaseVersion
  #error ReleaseVersion must be supplied by the release builder
#endif
[Setup]
AppId={code:SelectedAppId}
AppName=Church City Kids
AppVersion={#ReleaseVersion}
AppPublisher=Church City Arapiraca
DefaultDirName={code:SelectedAppDir}
DefaultGroupName=Church City Kids
DisableDirPage=yes
DisableProgramGroupPage=yes
UsePreviousAppDir=no
UsePreviousLanguage=no
UsePreviousTasks=no
UsePreviousGroup=no
PrivilegesRequired=admin
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.22000
CloseApplications=no
RestartApplications=no
Compression=lzma2
SolidCompression=yes
ArchiveExtraction=full
UninstallLogMode=append
WizardStyle=modern
LicenseFile={#Payload}\licenses\ChurchCityKids-LICENSE.txt
OutputBaseFilename=ChurchCityKids-Setup-{#ReleaseVersion}
UninstallDisplayName={code:SelectedDisplayName}
SetupLogging=yes

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "autostart"; Description: "Iniciar o servidor automaticamente com o Windows"; Check: IsProductionSetup
Name: "desktopicon"; Description: "Criar um atalho na Área de Trabalho"

[Files]
Source: "{#UpgradeArchive}"; Flags: dontcopy noencryption
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Check: CopyFreshFiles

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\frontend"
Type: filesandordirs; Name: "{app}\licenses"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\tools"
Type: files; Name: "{app}\README.md"
Type: files; Name: "{app}\INSTALLER.md"
Type: files; Name: "{app}\build.json"
Type: filesandordirs; Name: "{autopf}\ChurchCityKids-upgrade"; Check: IsProductionUninstall
Type: files; Name: "{commonprograms}\Church City Kids\Backup e restauracao.lnk"; Check: IsProductionUninstall
Type: files; Name: "{commonprograms}\Church City Kids\Configurar rede.lnk"; Check: IsProductionUninstall
Type: files; Name: "{app}\network-settings.json"
Type: filesandordirs; Name: "{app}\network-public"
Type: files; Name: "{commonprograms}\Church City Kids\Church City Kids.lnk"; Check: IsProductionUninstall
Type: files; Name: "{commondesktop}\Church City Kids.lnk"; Check: IsProductionUninstall
Type: dirifempty; Name: "{commonprograms}\Church City Kids"; Check: IsProductionUninstall

[Icons]
Name: "{commonprograms}\Church City Kids Demonstracao\Abrir demonstracao"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\tools\windows_demo.py"" launch"; WorkingDir: "{app}"; Check: IsDemoSetup
Name: "{commonprograms}\Church City Kids Demonstracao\Encerrar demonstracao"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\tools\windows_demo.py"" stop"; WorkingDir: "{app}"; Check: IsDemoSetup
Name: "{commonprograms}\Church City Kids Demonstracao\Reiniciar dados de demonstracao"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\tools\windows_demo.py"" reset"; WorkingDir: "{app}"; Check: IsDemoSetup
Name: "{commondesktop}\Church City Kids Demonstracao"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\tools\windows_demo.py"" launch"; WorkingDir: "{app}"; Tasks: desktopicon; Check: IsDemoSetup

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\tools\windows_runtime.py"" network-config --data-dir ""{commonappdata}\ChurchCityKids"""; WorkingDir: "{app}"; Description: "Configurar acesso por rede privada (opcional)"; Flags: postinstall unchecked skipifsilent runascurrentuser; Check: FreshSetupSucceeded
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\tools\windows_runtime.py"" launch --data-dir ""{commonappdata}\ChurchCityKids"""; WorkingDir: "{app}"; Description: "Abrir Church City Kids"; Flags: postinstall nowait skipifsilent runasoriginaluser; Check: SetupSucceeded

[Code]
var
  SetupOK: Boolean;
  UpgradeMode: Boolean;
  FailureMessage: String;
  DemoMode: Boolean;
  DemoMutexCreated: Boolean;

function IsDemoSetup: Boolean;
begin
  Result := DemoMode or (CompareText(ExpandConstant('{param:MODE|}'), 'demo') = 0);
end;

function IsProductionSetup: Boolean;
begin
  Result := not IsDemoSetup;
end;

function SelectedAppId(Param: String): String;
begin
  if IsDemoSetup then
    Result := '{C1B4AECD-08D9-41D6-B15F-6C1EA2B32C89}'
  else
    Result := '{E6D2FD1B-46F6-4ECE-A562-9AC016C5B4DF}';
end;

function SelectedAppDir(Param: String): String;
begin
  if IsDemoSetup then
    Result := ExpandConstant('{autopf}\ChurchCityKidsDemo')
  else
    Result := ExpandConstant('{autopf}\ChurchCityKids');
end;

function SelectedDisplayName(Param: String): String;
begin
  if IsDemoSetup then Result := 'Church City Kids - Demonstracao'
  else Result := 'Church City Kids';
end;

function IsProductionUninstall: Boolean;
begin
  Result := CompareText(ExpandConstant('{app}'), ExpandConstant('{autopf}\ChurchCityKids')) = 0;
end;

function InitializeSetup: Boolean;
var
  Mode: String;
  Choice: Integer;
begin
  Result := False;
  Mode := Lowercase(ExpandConstant('{param:MODE|}'));
  if Mode = 'demo' then DemoMode := True
  else if Mode = 'production' then DemoMode := False
  else if Mode <> '' then
  begin
    SuppressibleMsgBox('Modo de instalação inválido.', mbError, MB_OK, IDOK);
    Exit;
  end
  else if not WizardSilent then
  begin
    Choice := MsgBox('Escolha o ambiente:' + #13#10 + #13#10 +
      'Sim: Produção (uso real da recepção, recomendado).' + #13#10 +
      'Não: Demonstração (dados fictícios, ambiente separado).' + #13#10 +
      'Cancelar: sair do instalador.', mbConfirmation, MB_YESNOCANCEL);
    if Choice = IDCANCEL then Exit;
    DemoMode := Choice = IDNO;
  end;
  Result := True;
end;

function AcquireDemoMaintenance: Boolean;
begin
  if not DemoMutexCreated then
  begin
    CreateMutex('Global\ChurchCityKidsDemoInstalling');
    DemoMutexCreated := True;
  end;
  Result := not CheckForMutexes('Global\ChurchCityKidsDemoRunning');
end;

function SetupSucceeded: Boolean;
begin
  Result := SetupOK and not IsDemoSetup;
end;

function CopyFreshFiles: Boolean;
begin
  Result := not UpgradeMode;
end;

function FreshSetupSucceeded: Boolean;
begin
  Result := SetupOK and not UpgradeMode and not IsDemoSetup;
end;

function PendingUpgrade: Boolean;
begin
  Result := FileExists(ExpandConstant('{autopf}\ChurchCityKids-upgrade\pending.json'));
end;

function DataDir: String;
begin
  Result := ExpandConstant('{commonappdata}\ChurchCityKids');
end;

function RuntimeExe: String;
begin
  Result := ExpandConstant('{app}\runtime\python.exe');
end;

function RuntimeArgs(Action: String): String;
begin
  Result := '-B "' + ExpandConstant('{app}\tools\windows_runtime.py') +
    '" ' + Action + ' --data-dir "' + DataDir + '"';
end;

function RunRuntime(Action, Extra: String): Integer;
begin
  if not Exec(RuntimeExe, RuntimeArgs(Action) + Extra, ExpandConstant('{app}'),
    SW_HIDE, ewWaitUntilTerminated, Result) then
    Result := -1;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := not IsDemoSetup and (PageID = wpSelectTasks) and
    DirExists(ExpandConstant('{autopf}\ChurchCityKids'));
end;

procedure InitializeUpgrade; forward;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if IsDemoSetup then
  begin
    if CompareText(ExpandConstant('{app}'), SelectedAppDir('')) <> 0 then
      Result := 'A demonstração deve usar o diretório padrão.'
    else if not AcquireDemoMaintenance then
      Result := 'Encerre a demonstração em todas as sessões do Windows e tente novamente.'
    else if DirExists(ExpandConstant('{app}')) and
      not FileExists(ExpandConstant('{app}\unins000.exe')) then
      Result := 'Instalação anterior incompleta. Preserve os dados e solicite suporte.';
    Exit;
  end;
  if CompareText(ExpandConstant('{app}'), ExpandConstant('{autopf}\ChurchCityKids')) <> 0 then
    Result := 'A instalação deve usar o diretório padrão.'
  else if DirExists(ExpandConstant('{app}')) then
  begin
    if not FileExists(ExpandConstant('{app}\unins000.exe')) then
      Result := 'Instalação anterior incompleta. Preserve os dados e solicite suporte.'
    else if not FileExists(DataDir + '\church_city_kids.db') then
      Result := 'O banco anterior não foi localizado. Preserve os arquivos e solicite suporte.'
    else
    begin
      UpgradeMode := True;
      if not SetupOK then
      begin
        if not WizardSilent then
          if MsgBox('A atualização vai interromper temporariamente a recepção. Faça isso fora do culto. Continuar?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
          begin
            Result := 'Atualização cancelada.';
            Exit;
          end;
        try
          InitializeUpgrade;
        except
          FailureMessage := FailureMessage + ' ' + GetExceptionMessage;
          Log(FailureMessage);
          SetupOK := False;
        end;
        if not SetupOK then Result := FailureMessage;
      end;
    end;
  end
  else if PendingUpgrade then
    Result := 'Existe uma atualização interrompida. Preserve os arquivos e solicite suporte.';

end;

function HexUTF16(Value: String): String;
var
  I: Integer;
  N: Integer;
  Digits: String;
begin
  Result := '';
  Digits := '0123456789ABCDEF';
  for I := 1 to Length(Value) do
  begin
    N := Ord(Value[I]);
    Result := Result +
      Digits[((N div 16) mod 16) + 1] +
      Digits[(N mod 16) + 1] +
      Digits[((N div 4096) mod 16) + 1] +
      Digits[((N div 256) mod 16) + 1];
  end;
end;

function SendCredentials(UserName, Password: String): Boolean;
var
  Shell, Child: Variant;
  I: Integer;
begin
  Result := False;
  try
    Shell := CreateOleObject('WScript.Shell');
    Child := Shell.Exec('"' + RuntimeExe + '" ' + RuntimeArgs('bootstrap-stdin'));
    Child.StdIn.WriteLine(HexUTF16(UserName));
    Child.StdIn.WriteLine(HexUTF16(Password));
    Child.StdIn.Close;
    I := 0;
    while (Child.Status = 0) and (I < 600) do
    begin
      Sleep(100);
      I := I + 1;
    end;
    if Child.Status = 0 then
      Child.Terminate
    else
      Result := Child.ExitCode = 0;
  except
    Result := False;
  end;
  Password := '';
end;

procedure AddLabel(Form: TSetupForm; Msg: String; Top: Integer);
var
  LabelControl: TNewStaticText;
begin
  LabelControl := TNewStaticText.Create(Form);
  LabelControl.Parent := Form;
  LabelControl.Caption := Msg;
  LabelControl.Left := ScaleX(16);
  LabelControl.Top := ScaleY(Top);
end;

function AddEdit(Form: TSetupForm; Top, Limit: Integer; Secret: Boolean): TNewEdit;
begin
  Result := TNewEdit.Create(Form);
  Result.Parent := Form;
  Result.Left := ScaleX(16);
  Result.Top := ScaleY(Top);
  Result.Width := Form.ClientWidth - ScaleX(32);
  Result.MaxLength := Limit;
  if Secret then Result.PasswordChar := '*';
end;

function AskAdministrator: Boolean;
var
  Form: TSetupForm;
  UserEdit, PassEdit, ConfirmEdit: TNewEdit;
  OKButton, CancelButton: TNewButton;
begin
  Result := False;
  PassEdit := nil;
  ConfirmEdit := nil;
  Form := CreateCustomForm(360, 235, False, False);
  try
    Form.Caption := 'Configurar administrador do Ministério Kids';
    Form.Position := poScreenCenter;
    AddLabel(Form, 'Crie o usuário que administrará o sistema.', 12);
    AddLabel(Form, 'Usuário', 38);
    UserEdit := AddEdit(Form, 55, 100, False);
    UserEdit.Text := 'admin';
    AddLabel(Form, 'Senha (mínimo de 12 caracteres)', 85);
    PassEdit := AddEdit(Form, 102, 256, True);
    AddLabel(Form, 'Confirme a senha', 132);
    ConfirmEdit := AddEdit(Form, 149, 256, True);
    OKButton := TNewButton.Create(Form);
    OKButton.Parent := Form;
    OKButton.Caption := 'Criar administrador';
    OKButton.Left := Form.ClientWidth - ScaleX(230);
    OKButton.Top := ScaleY(190);
    OKButton.Width := ScaleX(130);
    OKButton.Default := True;
    OKButton.ModalResult := mrOk;
    CancelButton := TNewButton.Create(Form);
    CancelButton.Parent := Form;
    CancelButton.Caption := 'Cancelar';
    CancelButton.Left := Form.ClientWidth - ScaleX(90);
    CancelButton.Top := OKButton.Top;
    CancelButton.Width := ScaleX(75);
    CancelButton.Cancel := True;
    CancelButton.ModalResult := mrCancel;
    repeat
      if Form.ShowModal <> mrOk then Exit;
      if (Trim(UserEdit.Text) = '') or (Length(PassEdit.Text) < 12) or
        (Trim(PassEdit.Text) = '') then
        MsgBox('Informe um usuário e uma senha de pelo menos 12 caracteres.', mbError, MB_OK)
      else if PassEdit.Text <> ConfirmEdit.Text then
        MsgBox('As senhas não coincidem.', mbError, MB_OK)
      else
      begin
        Result := SendCredentials(Trim(UserEdit.Text), PassEdit.Text);
        if not Result then
          MsgBox('Não foi possível criar o administrador. Confira o usuário e tente novamente.', mbError, MB_OK);
      end;
      PassEdit.Text := '';
      ConfirmEdit.Text := '';
    until Result;
  finally
    if PassEdit <> nil then PassEdit.Text := '';
    if ConfirmEdit <> nil then ConfirmEdit.Text := '';
    Form.Free;
  end;
end;

procedure CreateAppShortcuts;
var
  MenuDir, Target: String;
begin
  MenuDir := ExpandConstant('{commonprograms}\Church City Kids');
  if not ForceDirectories(MenuDir) then RaiseException('Falha ao criar atalhos.');
  Target := ExpandConstant('{app}\runtime\pythonw.exe');
  CreateShellLink(MenuDir + '\Church City Kids.lnk',
    'Abrir Church City Kids', Target, RuntimeArgs('launch'),
    ExpandConstant('{app}'), '', 0, SW_SHOWNORMAL);
  CreateShellLink(MenuDir + '\Configurar rede.lnk',
    'Configurar acesso por rede privada', Target, RuntimeArgs('network-launch'),
    ExpandConstant('{app}'), '', 0, SW_SHOWNORMAL);
  CreateShellLink(MenuDir + '\Backup e restauracao.lnk',
    'Criar, exportar e restaurar backups', Target, RuntimeArgs('backup-launch'),
    ExpandConstant('{app}'), '', 0, SW_SHOWNORMAL);
  if not UpgradeMode and WizardIsTaskSelected('desktopicon') then
    CreateShellLink(ExpandConstant('{commondesktop}\Church City Kids.lnk'),
      'Abrir Church City Kids', Target, RuntimeArgs('launch'),
      ExpandConstant('{app}'), '', 0, SW_SHOWNORMAL);
end;

procedure InitializeRuntime;
var
  Status: Integer;
  Extra: String;
begin
  FailureMessage := 'Não foi possível preparar a instalação. Verifique o diretório de dados, a porta 8000 e a versão do banco.';
  if RunRuntime('prepare', '') <> 0 then Exit;
  Status := RunRuntime('inspect', '');
  if Status = 10 then
  begin
    FailureMessage := 'O administrador inicial precisa ser configurado. Não há senha padrão.';
    if WizardSilent then Exit;
    if not AskAdministrator then Exit;
  end
  else if Status <> 0 then
  begin
    FailureMessage := 'Não foi possível localizar um administrador ativo. Os dados anteriores foram preservados.';
    Exit;
  end;
  FailureMessage := 'Não foi possível iniciar o servidor. Consulte o administrador e os logs em ' + DataDir + '\logs.';
  Extra := '';
  if WizardIsTaskSelected('autostart') then Extra := ' --autostart';
  if RunRuntime('configure-task', Extra) <> 0 then Exit;
  FailureMessage := 'O servidor iniciou, mas não foi possível criar os atalhos. Solicite suporte.';
  CreateAppShortcuts;
  FailureMessage := '';
  SetupOK := True;
end;

procedure InitializeUpgrade;
var
  StageDir, Args: String;
  Status: Integer;
begin
  FailureMessage := 'A atualização não foi concluída. Consulte os logs em ' + DataDir + '\logs\upgrade.log. Não desinstale para tentar corrigir.';
  StageDir := ExpandConstant('{tmp}\upgrade-payload');
  Log('Upgrade: extracting embedded ZIP');
  ExtractTemporaryFile('ChurchCityKids-Windows-x64.zip');
  if not ForceDirectories(StageDir) then Exit;
  Log('Upgrade: extracting payload to ' + StageDir);
  ExtractArchive(ExpandConstant('{tmp}\ChurchCityKids-Windows-x64.zip'), StageDir, '', True, nil);
  Args := '-B "' + StageDir + '\tools\windows_upgrade.py" --app-dir "' +
    ExpandConstant('{app}') + '" --data-dir "' + DataDir + '"';
  WizardForm.StatusLabel.Caption := 'Preparando backup e atualização. Aguarde...';
  Log('Upgrade: starting Python transaction');
  if not Exec(StageDir + '\runtime\python.exe', Args, StageDir,
    SW_HIDE, ewWaitUntilTerminated, Status) then Exit;
  Log('Upgrade: Python exit code ' + IntToStr(Status));
  if Status = 2 then
  begin
    FailureMessage := 'A instalação anterior foi recuperada. Execute novamente este instalador para atualizar.';
    Exit;
  end;
  if Status <> 0 then Exit;
  FailureMessage := '';
  SetupOK := True;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    try
      if IsDemoSetup then
      begin
        SetupOK := FileExists(ExpandConstant('{app}\tools\windows_demo.py')) and
          FileExists(ExpandConstant('{app}\runtime\pythonw.exe')) and
          FileExists(ExpandConstant('{app}\frontend\index.html'));
        if not SetupOK then FailureMessage := 'Instalação de demonstração incompleta.';
      end
      else if UpgradeMode then
      begin
        FailureMessage := 'O aplicativo foi atualizado, mas não foi possível criar os atalhos. Solicite suporte.';
        CreateAppShortcuts;
        FailureMessage := '';
      end
      else InitializeRuntime;
    except
      SetupOK := False;
      if FailureMessage = '' then
        FailureMessage := 'A inicialização do sistema falhou. Os dados não foram apagados.';
    end;
    if not SetupOK then
      SuppressibleMsgBox(FailureMessage, mbError, MB_OK, IDOK);
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpFinished) and SetupOK and IsDemoSetup then
  begin
    WizardForm.FinishedLabel.Caption :=
      'Abra o atalho Church City Kids Demonstracao. Na primeira abertura serão criados dados fictícios e acessos de demonstração.';
    WizardForm.RunList.Visible := False;
  end
  else if (CurPageID = wpFinished) and not SetupOK then
  begin
    WizardForm.FinishedHeadingLabel.Caption := 'Instalação incompleta';
    if UpgradeMode then
      WizardForm.FinishedLabel.Caption := FailureMessage + #13#10 + 'Preserve os dados e os backups.'
    else
      WizardForm.FinishedLabel.Caption := FailureMessage + #13#10 + 'Preserve os dados; solicite suporte antes de tentar novamente.';
    WizardForm.RunList.Visible := False;
  end;
end;

function GetCustomSetupExitCode: Integer;
begin
  if SetupOK then Result := 0 else Result := 20;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    if CompareText(ExpandConstant('{app}'), ExpandConstant('{autopf}\ChurchCityKidsDemo')) = 0 then
    begin
      if not AcquireDemoMaintenance then
      begin
        SuppressibleMsgBox('Encerre a demonstração antes de desinstalar.', mbError, MB_OK, IDOK);
        Abort;
      end;
      Exit;
    end;
    if not IsProductionUninstall then Abort;
    if PendingUpgrade then
    begin
      SuppressibleMsgBox('Atualização interrompida. Execute o instalador para recuperar a instalação antes de desinstalar.', mbError, MB_OK, IDOK);
      Abort;
    end;
    if RunRuntime('stop-task', '') <> 0 then
    begin
      SuppressibleMsgBox('Não foi possível parar o servidor. A desinstalação foi cancelada para proteger os dados.', mbError, MB_OK, IDOK);
      Abort;
    end;
  end;
end;
