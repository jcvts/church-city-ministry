#ifndef Payload
  #error Payload must point to the extracted staging bundle
#endif
[Setup]
AppId={{E6D2FD1B-46F6-4ECE-A562-9AC016C5B4DF}
AppName=Church City Kids
AppVersion=0.1.0
AppPublisher=Church City Arapiraca
DefaultDirName={autopf}\ChurchCityKids
DefaultGroupName=Church City Kids
DisableDirPage=yes
DisableProgramGroupPage=yes
UsePreviousAppDir=no
PrivilegesRequired=admin
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.22000
CloseApplications=no
RestartApplications=no
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile={#Payload}\licenses\ChurchCityKids-LICENSE.txt
OutputBaseFilename=ChurchCityKids-Setup-0.1.0
UninstallDisplayName=Church City Kids
SetupLogging=yes

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "autostart"; Description: "Iniciar o servidor automaticamente com o Windows"
Name: "desktopicon"; Description: "Criar um atalho na Área de Trabalho"

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[UninstallDelete]
Type: files; Name: "{commonprograms}\Church City Kids\Backup e restauracao.lnk"
Type: files; Name: "{commonprograms}\Church City Kids\Configurar rede.lnk"
Type: files; Name: "{app}\network-settings.json"
Type: filesandordirs; Name: "{app}\network-public"
Type: files; Name: "{commonprograms}\Church City Kids\Church City Kids.lnk"
Type: files; Name: "{commondesktop}\Church City Kids.lnk"
Type: dirifempty; Name: "{commonprograms}\Church City Kids"

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\tools\windows_runtime.py"" network-config --data-dir ""{commonappdata}\ChurchCityKids"""; WorkingDir: "{app}"; Description: "Configurar acesso por rede privada (opcional)"; Flags: postinstall unchecked skipifsilent runascurrentuser; Check: SetupSucceeded
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\tools\windows_runtime.py"" launch --data-dir ""{commonappdata}\ChurchCityKids"""; WorkingDir: "{app}"; Description: "Abrir Church City Kids"; Flags: postinstall nowait skipifsilent runasoriginaluser; Check: SetupSucceeded

[Code]
var
  SetupOK: Boolean;
  FailureMessage: String;

function SetupSucceeded: Boolean;
begin
  Result := SetupOK;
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

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if CompareText(ExpandConstant('{app}'), ExpandConstant('{autopf}\ChurchCityKids')) <> 0 then
    Result := 'A instalação deve usar o diretório padrão.'
  else if DirExists(ExpandConstant('{app}')) then
    Result := 'Já existe uma instalação ou uma tentativa anterior. Desinstale a versão anterior antes de continuar. Os dados devem ser preservados.';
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
  if WizardIsTaskSelected('desktopicon') then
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

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    try
      InitializeRuntime;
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
  if (CurPageID = wpFinished) and not SetupOK then
  begin
    WizardForm.FinishedHeadingLabel.Caption := 'Instalação incompleta';
    WizardForm.FinishedLabel.Caption := FailureMessage + #13#10 + 'Desinstale antes de tentar novamente. Preserve os dados.';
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
    if RunRuntime('stop-task', '') <> 0 then
    begin
      SuppressibleMsgBox('Não foi possível parar o servidor. A desinstalação foi cancelada para proteger os dados.', mbError, MB_OK, IDOK);
      Abort;
    end;
  end;
end;
