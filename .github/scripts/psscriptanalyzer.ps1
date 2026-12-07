# Used by the psscriptanalyzer pre-commit hook: analyses (never runs) the
# PowerShell files it is given, and fails if any has a warning or error.
$results = foreach ($path in $args) {
    Invoke-ScriptAnalyzer -Path $path -Severity Error, Warning
}
if ($results) {
    $results | Format-Table -AutoSize -Property ScriptName, Line, Severity, RuleName, Message |
        Out-String -Width 250
    exit 1
}
