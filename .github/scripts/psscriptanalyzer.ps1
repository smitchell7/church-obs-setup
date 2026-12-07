# Used by the psscriptanalyzer pre-commit hook: analyses (never runs) the
# PowerShell files it is given, and fails if any has a warning or error.
$results = foreach ($path in $args) {
    Invoke-ScriptAnalyzer -Path $path -Settings (Join-Path $PSScriptRoot 'PSScriptAnalyzerSettings.psd1')
}
if ($results) {
    $results | Format-Table -AutoSize -Property ScriptName, Line, Severity, RuleName, Message |
        Out-String -Width 250
    exit 1
}
