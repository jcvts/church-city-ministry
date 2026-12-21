param(
    [Parameter(Mandatory=$true)][ValidateSet('list','allow','check','remove')][string]$Action,
    [Parameter(Mandatory=$true)][string]$AppDir,
    [string]$Address = '',
    [string]$Network = '',
    [string]$Mask = '',
    [string]$Adapter = ''
)
$ErrorActionPreference = 'Stop'
trap {
    [Console]::Error.WriteLine($_.ToString())
    [Console]::Error.WriteLine($_.InvocationInfo.PositionMessage)
    [Console]::Error.WriteLine($_.ScriptStackTrace)
    exit 1
}
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$exe = Join-Path $AppDir 'runtime\python.exe'
$allowName = 'ChurchCityKids-LAN-Private-Allow-v1'
$blockName = 'ChurchCityKids-LAN-Other-Block-v1'
$group = 'ChurchCityKids-LAN-v1'

function Get-Candidates {
    # Use native Windows network profiles.
    $env:PSModulePath = "$PSHOME\Modules;" +
        "$env:ProgramFiles\WindowsPowerShell\Modules"

    Import-Module NetConnection -ErrorAction Stop

    $private = @{}
    foreach ($profile in Get-NetConnectionProfile) {
        $index = [int]$profile.InterfaceIndex
        $isPrivate = (
            [string]$profile.NetworkCategory -eq 'Private'
        )
        if ($private.ContainsKey($index)) {
            $private[$index] = (
                $private[$index] -and $isPrivate
            )
        } else {
            $private[$index] = $isPrivate
        }
    }
    foreach ($nic in [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
        if ($nic.OperationalStatus -ne 'Up' -or
            $nic.NetworkInterfaceType -notin @('Ethernet','Wireless80211')) { continue }
        $id = ([Guid]$nic.Id).ToString('D')
        $ipv4 = $nic.GetIPProperties().GetIPv4Properties()
        if ($null -eq $ipv4) { continue }
        if (-not $private[[int]$ipv4.Index]) { continue }
        foreach ($entry in $nic.GetIPProperties().UnicastAddresses) {
            if ($entry.Address.AddressFamily -ne 'InterNetwork') { continue }
            if ($null -eq $entry.IPv4Mask) { continue }
            [PSCustomObject]@{
                address = $entry.Address.ToString()
                mask = $entry.IPv4Mask.ToString()
                adapter = $id
                name = $nic.Name
            }
        }
    }
}

function Assert-PrivateAdapter {
    $matches = @(Get-Candidates | Where-Object {
        $_.address -eq $Address -and $_.mask -eq $Mask -and $_.adapter -eq $Adapter
    })
    if ($matches.Count -ne 1) { throw 'Selected private network is unavailable or has changed.' }
}

function Get-OwnedRule([string]$name) {
    $matches = @($managedRules | Where-Object { $_.Name -eq $name })
    if ($matches.Count -gt 1) { throw 'Duplicate firewall rule name.' }
    if ($matches.Count -eq 1) {
        $rule = $matches[0]
        if ($rule.Grouping -ne $group -or $rule.ApplicationName -ne $exe) {
            throw 'Existing firewall rule is not owned by this installation.'
        }
        return $rule
    }
}

function Remove-OwnedRules {
    # Validate both before deleting either.
    $allow = Get-OwnedRule $allowName
    $block = Get-OwnedRule $blockName
    if ($null -ne $allow) { $policy.Rules.Remove($allowName) }
    if ($null -ne $block) { $policy.Rules.Remove($blockName) }
}

function Assert-Firewall {
    foreach ($profile in @(1, 2, 4)) {
        if (-not $policy.FirewallEnabled($profile)) { throw 'Windows Firewall must be enabled.' }
    }
    if ($policy.DefaultInboundAction(2) -ne 0) {
        throw 'Private profile default inbound action must be Block.'
    }
}

function Add-Rule([string]$name, [int]$profiles, [int]$ruleAction, [string]$remote) {
    $rule = New-Object -ComObject 'HNetCfg.FWRule'
    $rule.Name = $name
    $rule.Grouping = $group
    $rule.Description = 'Church City Kids private HTTPS (TCP 8443)'
    $rule.ApplicationName = $exe
    $rule.Protocol = 6
    $rule.LocalPorts = '8443'
    $rule.LocalAddresses = $Address
    $rule.RemoteAddresses = $remote
    $rule.Direction = 1
    $rule.Profiles = $profiles
    $rule.Action = $ruleAction
    $rule.EdgeTraversal = $false
    $rule.Enabled = $true
    $policy.Rules.Add($rule)
}

function Assert-Rule($rule, [int]$profiles, [int]$ruleAction, [string[]]$remote) {
    if ($null -eq $rule -or -not $rule.Enabled -or $rule.Profiles -ne $profiles -or
        $rule.Action -ne $ruleAction -or $rule.Protocol -ne 6 -or
        $rule.Direction -ne 1 -or $rule.LocalPorts -ne '8443' -or
        $rule.EdgeTraversal -or $rule.LocalAddresses -notin @(
            $Address, "$Address/32", "$Address/255.255.255.255") -or
        $rule.RemoteAddresses -notin $remote) {
        throw 'LAN firewall rule is absent or has changed.'
    }
}

if ($Action -eq 'list') {
    ConvertTo-Json -InputObject @(Get-Candidates) -Compress
    exit 0
}
$policy = New-Object -ComObject 'HNetCfg.FwPolicy2'
function Get-ManagedRules {
    @($policy.Rules | Where-Object { $_.Name -in @($allowName, $blockName) })
}
$managedRules = @(Get-ManagedRules)
if ($Action -eq 'remove') { Remove-OwnedRules; exit 0 }
Assert-PrivateAdapter
Assert-Firewall
if ($Action -eq 'allow') {
    Remove-OwnedRules
    try {
        Add-Rule $blockName 5 0 '*'
        Add-Rule $allowName 2 1 $Network
    } catch {
        $managedRules = @(Get-ManagedRules)
        Remove-OwnedRules
        throw
    }
    $managedRules = @(Get-ManagedRules)
}
$networkAddress = $Network.Split('/')[0]
Assert-Rule (Get-OwnedRule $allowName) 2 1 @($Network, "$networkAddress/$Mask")
Assert-Rule (Get-OwnedRule $blockName) 5 0 @('*')
