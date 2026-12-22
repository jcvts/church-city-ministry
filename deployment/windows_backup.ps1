param(
    [Parameter(Mandatory=$true)][string]$AppDir,
    [Parameter(Mandatory=$true)][string]$DataDir
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$title = 'Church City Kids - Backup e restauração'

function Show-Info([string]$text) {
    [void][System.Windows.Forms.MessageBox]::Show($form, $text, $title, 'OK', 'Information')
}

function Get-BackupPassword([bool]$confirm) {
    $dialog = New-Object System.Windows.Forms.Form
    $dialog.Text = 'Senha da cópia protegida'
    $dialog.StartPosition = 'CenterParent'
    $dialog.ClientSize = New-Object System.Drawing.Size(400, 220)
    $dialog.FormBorderStyle = 'FixedDialog'
    $dialog.MaximizeBox = $false
    $dialog.MinimizeBox = $false
    $label = New-Object System.Windows.Forms.Label
    $label.SetBounds(14, 12, 372, 50)
    $label.Text = 'Use uma senha própria, com pelo menos 12 caracteres. Sem essa senha não será possível recuperar a cópia.'
    $dialog.Controls.Add($label)
    $first = New-Object System.Windows.Forms.TextBox
    $first.SetBounds(14, 68, 372, 26)
    $first.UseSystemPasswordChar = $true
    $first.MaxLength = 256
    $dialog.Controls.Add($first)
    $second = New-Object System.Windows.Forms.TextBox
    if ($confirm) {
        $prompt = New-Object System.Windows.Forms.Label
        $prompt.SetBounds(14, 109, 372, 18)
        $prompt.Text = 'Repita a senha:'
        $dialog.Controls.Add($prompt)
        $second.SetBounds(14, 132, 372, 26)
        $second.UseSystemPasswordChar = $true
        $second.MaxLength = 256
        $dialog.Controls.Add($second)
    }
    $ok = New-Object System.Windows.Forms.Button
    $ok.SetBounds(206, 180, 88, 28)
    $ok.Text = 'Confirmar'
    $ok.DialogResult = 'OK'
    $dialog.AcceptButton = $ok
    $dialog.Controls.Add($ok)
    $cancel = New-Object System.Windows.Forms.Button
    $cancel.SetBounds(298, 180, 88, 28)
    $cancel.Text = 'Cancelar'
    $cancel.DialogResult = 'Cancel'
    $dialog.CancelButton = $cancel
    $dialog.Controls.Add($cancel)
    try {
        while ($dialog.ShowDialog($form) -eq 'OK') {
            if ($first.Text.Length -ge 12 -and $first.Text.Trim().Length -gt 0 -and
                (-not $confirm -or $first.Text -ceq $second.Text)) {
                return $first.Text
            }
            [void][System.Windows.Forms.MessageBox]::Show(
                $dialog, 'Verifique o tamanho e a confirmação da senha.', $title)
            $first.Clear()
            $second.Clear()
        }
        return $null
    } finally {
        $first.Clear()
        $second.Clear()
        $dialog.Dispose()
    }
}

function Invoke-Backup([string]$action, [string]$path = '', [string]$password = '') {
    $form.Enabled = $false
    $form.UseWaitCursor = $true
    $status.Text = 'Aguarde. Não desligue o computador.'
    $form.Refresh()
    $process = New-Object Diagnostics.Process
    try {
        $info = New-Object Diagnostics.ProcessStartInfo
        $info.FileName = Join-Path $AppDir 'runtime\python.exe'
        $script = Join-Path $AppDir 'tools\windows_runtime.py'
        $info.Arguments = '-B "' + $script + '" ' + $action + ' --data-dir "' + $DataDir + '"'
        if ($path) {
            if ($path.Contains('"')) { throw 'Caminho inválido.' }
            $info.Arguments += ' --backup-file "' + $path + '"'
        }
        if ($action -eq 'backup-restore') { $info.Arguments += ' --confirmed' }
        $info.UseShellExecute = $false
        $info.CreateNoWindow = $true
        $info.RedirectStandardInput = $true
        $info.RedirectStandardOutput = $true
        $info.RedirectStandardError = $true
        $process.StartInfo = $info
        [void]$process.Start()
        $outputTask = $process.StandardOutput.ReadToEndAsync()
        $errorTask = $process.StandardError.ReadToEndAsync()
        if ($password) {
            $hex = [BitConverter]::ToString([Text.Encoding]::Unicode.GetBytes($password)).Replace('-', '')
            $process.StandardInput.WriteLine($hex)
            $hex = ''
        }
        $process.StandardInput.Close()
        $process.WaitForExit()
        $output = $outputTask.GetAwaiter().GetResult()
        $errors = $errorTask.GetAwaiter().GetResult()
        if ($process.ExitCode -ne 0) {
            $details = $errors.Trim()
            if ($details.Length -gt 1800) { $details = $details.Substring($details.Length - 1800) }
            throw ('Operação não concluída. Nenhum arquivo externo anterior foi sobrescrito.' + [Environment]::NewLine + $details)
        }
        $result = ConvertFrom-Json $output
        Show-Info ('Operação concluída.' + [Environment]::NewLine + $result.path)
        if ($action -eq 'backup-restore') {
            Show-Info 'Banco restaurado. Todos os usuários devem entrar novamente. Use as credenciais válidas na data do backup.'
        }
    } catch {
        [void][System.Windows.Forms.MessageBox]::Show($form, $_.Exception.Message, $title, 'OK', 'Error')
    } finally {
        $password = ''
        $process.Dispose()
        $status.Text = 'Selecione uma operação.'
        $form.UseWaitCursor = $false
        $form.Enabled = $true
        $form.Activate()
    }
}

$form = New-Object System.Windows.Forms.Form
$form.Text = $title
$form.StartPosition = 'CenterScreen'
$form.ClientSize = New-Object System.Drawing.Size(500, 280)
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false

$intro = New-Object System.Windows.Forms.Label
$intro.SetBounds(20, 16, 460, 48)
$intro.Text = 'Crie uma cópia protegida dos dados das crianças, dos responsáveis e do histórico. A restauração reinicia o servidor: faça-a fora do culto.'
$form.Controls.Add($intro)

$manual = New-Object System.Windows.Forms.Button
$manual.SetBounds(20, 75, 460, 42)
$manual.Text = 'Criar backup local agora'
$form.Controls.Add($manual)
$manual.Add_Click({ Invoke-Backup 'backup-create' })

$export = New-Object System.Windows.Forms.Button
$export.SetBounds(20, 125, 460, 42)
$export.Text = 'Exportar backup criptografado (pendrive)'
$form.Controls.Add($export)
$export.Add_Click({
    $file = New-Object System.Windows.Forms.SaveFileDialog
    try {
        $file.Filter = 'Backup protegido (*.cckb)|*.cckb'
        $file.DefaultExt = 'cckb'
        $file.AddExtension = $true
        $file.OverwritePrompt = $true
        $file.FileName = 'ChurchCityKids-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.cckb'
        if ($file.ShowDialog($form) -ne 'OK') { return }
        $secret = Get-BackupPassword $true
        if ($null -eq $secret) { return }
        Invoke-Backup 'backup-export' $file.FileName $secret
    } finally {
        $secret = ''
        $file.Dispose()
    }
})

$restore = New-Object System.Windows.Forms.Button
$restore.SetBounds(20, 175, 460, 42)
$restore.Text = 'Restaurar backup'
$form.Controls.Add($restore)
$restore.Add_Click({
    $file = New-Object System.Windows.Forms.OpenFileDialog
    try {
        $file.Filter = 'Backups (*.cckb;*.db)|*.cckb;*.db'
        $file.InitialDirectory = Join-Path $DataDir 'backups'
        $file.CheckFileExists = $true
        if ($file.ShowDialog($form) -ne 'OK') { return }
        $secret = ''
        if ([IO.Path]::GetExtension($file.FileName) -eq '.cckb') {
            $secret = Get-BackupPassword $false
            if ($null -eq $secret) { return }
        }
        $answer = [System.Windows.Forms.MessageBox]::Show(
            $form,
            'Os dados atuais serão substituídos pelos dados da data do backup. Será criada uma cópia de segurança antes da troca. O servidor será reiniciado e todos precisarão entrar novamente. Confirma?',
            $title, 'YesNo', 'Warning', 'Button2')
        if ($answer -eq 'Yes') { Invoke-Backup 'backup-restore' $file.FileName $secret }
    } finally {
        $secret = ''
        $file.Dispose()
    }
})

$status = New-Object System.Windows.Forms.Label
$status.SetBounds(20, 235, 460, 32)
$status.Text = 'Selecione uma operação.'
$form.Controls.Add($status)
try { [void]$form.ShowDialog() } finally { $form.Dispose() }
