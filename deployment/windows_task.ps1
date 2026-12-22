param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('preflight','protect','protect-live','register','start','pause','resume','stop')]
    [string]$Action,
    [Parameter(Mandatory = $true)][string]$AppDir,
    [Parameter(Mandatory = $true)][string]$DataDir,
    [switch]$AutoStart
)
$ErrorActionPreference = 'Stop'
$taskName = 'ChurchCityKids-Server'
$exe = Join-Path $AppDir 'runtime\python.exe'
$arguments = '-B "' + (Join-Path $AppDir 'tools\windows_runtime.py') +
    '" serve-managed --data-dir "' + $DataDir + '"'

function Get-Task {
    foreach ($entry in $folder.GetTasks(1)) {
        if ($entry.Name -eq $taskName) { return $entry }
    }
}

function Assert-Owned($entry) {
    $definition = $entry.Definition
    if ($definition.Actions.Count -ne 1 -or
        $definition.Actions.Item(1).Path -ne $exe -or
        $definition.Actions.Item(1).Arguments -ne $arguments) {
        throw 'Existing task belongs to another installation.'
    }
}

function New-DataAcl([bool]$directory) {
    if ($directory) {
        $acl = [System.Security.AccessControl.DirectorySecurity]::new()
        $inherit = [System.Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
    } else {
        $acl = [System.Security.AccessControl.FileSecurity]::new()
        $inherit = [System.Security.AccessControl.InheritanceFlags]::None
    }
    $acl.SetAccessRuleProtection($true, $false)
    $acl.SetOwner([System.Security.Principal.SecurityIdentifier]'S-1-5-32-544')
    foreach ($sid in @('S-1-5-18','S-1-5-32-544','S-1-5-19')) {
        $rights = if ($sid -eq 'S-1-5-19') { 'Modify' } else { 'FullControl' }
        $rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
            ([System.Security.Principal.SecurityIdentifier]$sid),
            ([System.Security.AccessControl.FileSystemRights]$rights),
            $inherit,
            [System.Security.AccessControl.PropagationFlags]::None,
            [System.Security.AccessControl.AccessControlType]::Allow
        )
        $acl.AddAccessRule($rule)
    }
    return $acl
}

function Assert-NoReparse($item) {
    if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
        throw 'Reparse points are not supported in the data directory.'
    }
}

function Protect-Data {
    $expected = Join-Path ([Environment]::GetFolderPath('CommonApplicationData')) 'ChurchCityKids'
    if ([IO.Path]::GetFullPath($DataDir) -ne $expected) {
        throw 'Unexpected production data directory.'
    }
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($DataDir))
    if ($drive.DriveFormat -ne 'NTFS' -or $drive.DriveType -ne 'Fixed') {
        throw 'A local NTFS volume is required.'
    }
    $parent = Get-Item -LiteralPath (Split-Path -Parent $DataDir) -Force
    while ($null -ne $parent) {
        Assert-NoReparse $parent
        $parent = $parent.Parent
    }
    if (-not (Test-Path -LiteralPath $DataDir)) {
        [void][IO.Directory]::CreateDirectory($DataDir, (New-DataAcl $true))
    }
    $root = Get-Item -LiteralPath $DataDir -Force
    Assert-NoReparse $root
    if (-not $root.PSIsContainer) { throw 'Data path is not a directory.' }
    # Protect before any database creation; reject junctions before traversing.
    $root.SetAccessControl((New-DataAcl $true))
    $queue = New-Object 'System.Collections.Generic.Queue[string]'
    $queue.Enqueue($root.FullName)
    while ($queue.Count -gt 0) {
        foreach ($item in Get-ChildItem -LiteralPath ($queue.Dequeue()) -Force) {
            Assert-NoReparse $item
            $item.SetAccessControl((New-DataAcl $item.PSIsContainer))
            if ($item.PSIsContainer) { $queue.Enqueue($item.FullName) }
        }
    }
}

$service = New-Object -ComObject 'Schedule.Service'
$service.Connect()
$folder = $service.GetFolder('\')
$existing = Get-Task

switch ($Action) {
    'preflight' {
        if ($null -ne $existing) { throw 'An existing server task must be removed first.' }
    }
    'protect' {
        if ($null -ne $existing) { throw 'An existing server task must be removed first.' }
        Protect-Data
    }
    'protect-live' {
        if ($null -eq $existing) { throw 'Server task not found.' }
        Assert-Owned $existing
        if ($existing.Enabled -or $existing.GetInstances(0).Count -gt 0) {
            throw 'The server must be paused before protecting restored files.'
        }
        $expected = Join-Path ([Environment]::GetFolderPath('CommonApplicationData')) 'ChurchCityKids'
        if ([IO.Path]::GetFullPath($DataDir) -ne $expected) {
            throw 'Unexpected production data directory.'
        }
        $root = Get-Item -LiteralPath $DataDir -Force
        Assert-NoReparse $root
        foreach ($name in @('church_city_kids.db','jwt_secret.key')) {
            $item = Get-Item -LiteralPath (Join-Path $DataDir $name) -Force
            Assert-NoReparse $item
            if ($item.PSIsContainer) { throw 'Expected a data file.' }
            $item.SetAccessControl((New-DataAcl $false))
        }
    }
    'register' {
        if ($null -ne $existing) { throw 'An existing server task must be removed first.' }
        $definition = $service.NewTask(0)
        $definition.RegistrationInfo.Description = 'Church City Kids local server'
        $definition.Principal.UserId = 'S-1-5-19'
        $definition.Principal.LogonType = 5 # TASK_LOGON_SERVICE_ACCOUNT
        $definition.Principal.RunLevel = 0
        if ($AutoStart) { [void]$definition.Triggers.Create(8) } # TASK_TRIGGER_BOOT
        $definition.Settings.MultipleInstances = 2 # IgnoreNew
        $definition.Settings.ExecutionTimeLimit = 'PT0S'
        $definition.Settings.RestartInterval = 'PT1M'
        $definition.Settings.RestartCount = 3
        $definition.Settings.DisallowStartIfOnBatteries = $false
        $definition.Settings.StopIfGoingOnBatteries = $false
        $definition.Settings.AllowDemandStart = $true
        $definition.Settings.StartWhenAvailable = $true
        $run = $definition.Actions.Create(0)
        $run.Path = $exe
        $run.Arguments = $arguments
        $run.WorkingDirectory = $AppDir
        # Built-in Users may read/run the task, not modify or delete it.
        $sddl = 'D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GRGX;;;BU)(A;;GRGX;;;LS)'
        [void]$folder.RegisterTaskDefinition(
            $taskName, $definition, 2, 'S-1-5-19', $null, 5, $sddl)
    }
    'start' {
        if ($null -eq $existing) { throw 'Server task not found.' }
        Assert-Owned $existing
        if (-not $existing.Enabled) { throw 'Server task disabled.' }
        if ($existing.GetInstances(0).Count -eq 0) {
            [void]$existing.Run($null)
        }
    }
    'resume' {
        if ($null -eq $existing) { throw 'Server task not found.' }
        Assert-Owned $existing
        if (Test-Path -LiteralPath (Join-Path $DataDir 'stop.request')) {
            throw 'Pending stop request.'
        }
        $existing.Enabled = $true
        if ($existing.GetInstances(0).Count -eq 0) {
            [void]$existing.Run($null)
        }
    }
    { $_ -in @('pause','stop') } {
        if ($Action -eq 'pause' -and $null -eq $existing) { throw 'Server task not found.' }
        if ($null -ne $existing) {
            Assert-Owned $existing
            $existing.Enabled = $false
            $stop = Join-Path $DataDir 'stop.request'
            [IO.File]::WriteAllText($stop, 'stop')
            $deadline = [DateTime]::UtcNow.AddSeconds(55)
            while ($existing.GetInstances(0).Count -gt 0) {
                if ([DateTime]::UtcNow -ge $deadline) {
                    throw 'Server did not stop gracefully. No files were removed.'
                }
                Start-Sleep -Milliseconds 250
            }
            if ($Action -eq 'stop') { $folder.DeleteTask($taskName, 0) }
            Remove-Item -LiteralPath $stop -Force
        }
    }
}
