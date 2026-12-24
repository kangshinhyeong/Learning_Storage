param(
    [ValidateSet('Status','Setup','Register','Daily','Notify')]
    [string]$Mode = 'Status'
)
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath $PSScriptRoot).Parent.Parent.FullName
$python = Join-Path $root '.venv\Scripts\python.exe'
$script = Join-Path $PSScriptRoot 'update_notion.py'
$taskName = 'Learning_Storage_Notion_0900'
$privateDir = Join-Path $env:LOCALAPPDATA 'Learning_Storage'
$secret = Join-Path $privateDir 'notion.dpapi'
$state = Join-Path $privateDir 'daily-status.txt'
$output = Join-Path $privateDir 'daily-output.log'
$errors = Join-Path $privateDir 'daily-stderr.log'
$history = Join-Path $privateDir 'daily-errors.log'
$notice = Join-Path $privateDir 'last-notice.txt'

function Write-UpdateStatus([string]$message) {
    $null = [IO.Directory]::CreateDirectory($privateDir)
    [IO.File]::WriteAllText($state, "$(Get-Date -Format s) $message")
}

function Show-Notice([string]$message) {
    # A failed notification must not change the update result.
    try {
        $null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
        $null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
        $text = [Security.SecurityElement]::Escape($message)
        $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
        $xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>Learn-in Crew - Notion</text><text>$text</text></binding></visual></toast>")
        $app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show((New-Object Windows.UI.Notifications.ToastNotification $xml))
    } catch {
        [IO.File]::AppendAllText($history, "$(Get-Date -Format s) Notification failed: $($_.Exception.GetType().Name)`r`n")
    }
}

function Complete-Update([int]$code, [string]$message) {
    # Keep every reason, but show the same held notes only once.
    if ($code -eq 0) {
        [IO.File]::WriteAllText($notice, '')
        return
    }
    if (-not $message) { $message = "Update failed. Exit $code" }
    [IO.File]::AppendAllText($history, "$(Get-Date -Format s) Exit $code`r`n$message`r`n")
    $last = ''
    if (Test-Path -LiteralPath $notice) { $last = [IO.File]::ReadAllText($notice) }
    if ($code -ne 3 -or $message -ne $last) { Show-Notice $message }
    [IO.File]::WriteAllText($notice, $message)
}

if ($Mode -eq 'Notify') {
    $null = [IO.Directory]::CreateDirectory($privateDir)
    Show-Notice 'Test notification. No Notion requests sent.'
    return
}

if ($Mode -eq 'Setup') {
    Add-Type -AssemblyName PresentationFramework
    $dialog = New-Object Windows.Window
    $dialog.Title = 'Learn-in Crew - Notion'
    $dialog.Width = 490
    $dialog.Height = 210
    $dialog.WindowStartupLocation = 'CenterScreen'
    $dialog.Topmost = $true
    $panel = New-Object Windows.Controls.StackPanel
    $panel.Margin = '20'
    $label = New-Object Windows.Controls.TextBlock
    $label.Text = 'Notion API token (encrypted for this Windows user)'
    $box = New-Object Windows.Controls.PasswordBox
    $box.Margin = '0,12,0,12'
    $box.Height = 30
    $save = New-Object Windows.Controls.Button
    $save.Content = 'Save'
    $save.Height = 30
    $save.IsDefault = $true
    $save.Add_Click({ if ($box.SecurePassword.Length -gt 0) { $dialog.DialogResult = $true } })
    foreach ($element in @($label, $box, $save)) { $null = $panel.Children.Add($element) }
    $dialog.Content = $panel
    $dialog.Add_ContentRendered({ $null = $box.Focus() })
    if ($dialog.ShowDialog() -ne $true) { return }
    $value = $box.SecurePassword
    $box.Clear()
    try {
        $encrypted = ConvertFrom-SecureString -SecureString $value
        $null = [IO.Directory]::CreateDirectory($privateDir)
        [IO.File]::WriteAllText($secret, $encrypted)
        Write-Output 'Saved for this Windows user. No Notion requests sent.'
    } finally {
        $value.Dispose()
    }
    return
}

if ($Mode -eq 'Daily') {
    try {
        if (-not (Test-Path -LiteralPath $secret)) {
            Write-UpdateStatus 'Token setup required'
            Complete-Update 2 'Token setup required'
            exit 2
        }
        $value = ConvertTo-SecureString -String ([IO.File]::ReadAllText($secret))
        $env:NOTION_CAMPUS_TOKEN = [Net.NetworkCredential]::new('', $value).Password
        $value.Dispose()
        $env:PYTHONUTF8 = '1'
        $env:HF_HUB_OFFLINE = '1'
        Write-UpdateStatus 'Running'
        # Exit 1 may be a temporary network error, so try once more after five minutes.
        foreach ($attempt in 1, 2) {
            $process = Start-Process -FilePath $python -ArgumentList '-X', 'utf8', "`"$script`"", '--once' -WorkingDirectory $root -NoNewWindow -Wait -PassThru -RedirectStandardOutput $output -RedirectStandardError $errors
            $result = $process.ExitCode
            if ($result -ne 1 -or $attempt -eq 2) { break }
            Write-UpdateStatus 'Retrying in 5 minutes'
            Start-Sleep -Seconds 300
        }
        # Only lines marked by the updater are safe and useful to show.
        $lines = @([IO.File]::ReadAllLines($errors) | Where-Object { $_.StartsWith('[!] ') } | ForEach-Object { $_.Substring(4) })
        Write-UpdateStatus "Exit $result"
        Complete-Update $result ($lines -join "`r`n")
        exit $result
    } catch {
        Write-UpdateStatus 'Failed. Check authentication and local storage.'
        Complete-Update 1 'Failed. Check authentication and local storage.'
        exit 1
    } finally {
        $env:NOTION_CAMPUS_TOKEN = $null
    }
}

if ($Mode -eq 'Register') {
    if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath $script)) {
        throw 'Missing project interpreter or updater.'
    }
    $arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -File "' + $PSCommandPath + '" -Mode Daily'
    $action = New-ScheduledTaskAction -Execute (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe') -Argument $arguments -WorkingDirectory $root
    $trigger = New-ScheduledTaskTrigger -Daily -At '09:00'
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $user = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    Register-ScheduledTask -TaskName $taskName -Trigger $trigger -Action $action -Principal $user -Settings $settings | Out-Null
}
$job = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($job) {
    $info = Get-ScheduledTaskInfo -TaskName $taskName
    [PSCustomObject]@{
        State = $job.State
        Daily = $job.Triggers[0].DaysInterval
        NextRun = $info.NextRunTime
        LastResult = $info.LastTaskResult
        CorrectProject = $job.Actions[0].WorkingDirectory -eq $root
        TokenConfigured = Test-Path -LiteralPath $secret
    } | Format-List
} else {
    Write-Output 'Task not registered'
}
